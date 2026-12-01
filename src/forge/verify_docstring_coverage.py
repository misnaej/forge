"""verify-forge-docstring-coverage — measure docstring coverage % across the repo.

Third of three layered docstring enforcers (see FOUNDATION §8).
**Ruff D100-D107** are the actual blocking gate for missing
docstrings on modules, classes, and public functions / methods —
they fire on the modified files in every commit and refuse the
commit when a top-level public symbol lacks a docstring.
``verify-forge-docstrings`` is the correctness layer for docstrings
that exist (Args match signature, Returns present, etc.). This CLI
is the **non-blocking reporter** that surfaces the residue ruff
misses — primarily nested functions and closures — together with
aggregate % and an optional README badge.

The step is non-blocking by design (``step_docstring_coverage``
returns ``StepResult(non_blocking=True)``). Blocking here would
duplicate ruff's gate and mostly fire on nested-function edge cases
ruff already considers acceptable. The MISSING list in the log is
the dispatch contract: ``forge-precommit-fixer`` reads it and adds
docstrings per entry.

Reads ``[tool.interrogate]`` (the tool's own native section — forge
does not wrap it) for threshold + excludes (``fail-under`` default 90).
Scan roots default to the repo-wide layout
``[tool.forge].source_dirs + test_dirs`` (default ``src`` + ``tests``);
a per-tool ``[tool.forge.docstring_coverage].paths`` overrides them
(interrogate has no scan-root concept). ``[tool.forge.docstring_coverage]
.badge = true`` writes ``.badges/docstring-coverage.svg`` for README
embedding. Writes ``code_health/docstring_coverage.log``.

Exit codes:

- ``0`` — coverage meets or exceeds the threshold, OR the CLI
  self-skipped because no ``pyproject.toml`` / no ``src/`` was found.
- ``1`` — coverage is below the threshold. The wrapping precommit
  step is non-blocking so this still does not refuse the commit; the
  exit code only matters when the CLI is invoked standalone.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from interrogate.badge_gen import create as create_badge
from interrogate.config import InterrogateConfig
from interrogate.coverage import InterrogateCoverage

from forge.config import (
    read_pyproject_raw,
    resolve_tool_roots,
)
from forge.git_utils import capturing_to_step_log, configure_cli_logging


configure_cli_logging()
logger = logging.getLogger(__name__)


_DEFAULT_FAIL_UNDER = 90.0
_BADGE_DIR = ".badges"
_BADGE_FILENAME = "docstring-coverage.svg"


def _interrogate_config(data: dict) -> tuple[InterrogateConfig, float, list[str]]:
    """Build the interrogate config + threshold + excludes from TOML data.

    Args:
        data: Parsed ``pyproject.toml`` data.

    Returns:
        Tuple of ``(InterrogateConfig, fail_under, excludes)``.
        Missing keys fall back to interrogate / forge defaults so a
        consumer with no ``[tool.interrogate]`` section still runs.
    """
    interrogate_section = data.get("tool", {}).get("interrogate", {})
    fail_under = float(interrogate_section.get("fail-under", _DEFAULT_FAIL_UNDER))
    excludes = list(interrogate_section.get("exclude", []))
    config = InterrogateConfig(
        ignore_init_method=interrogate_section.get("ignore-init-method", False),
        ignore_init_module=interrogate_section.get("ignore-init-module", False),
        ignore_magic=interrogate_section.get("ignore-magic", False),
        ignore_module=interrogate_section.get("ignore-module", False),
        ignore_nested_classes=interrogate_section.get("ignore-nested-classes", False),
        ignore_nested_functions=interrogate_section.get(
            "ignore-nested-functions", False
        ),
        ignore_private=interrogate_section.get("ignore-private", False),
        ignore_property_decorators=interrogate_section.get(
            "ignore-property-decorators", False
        ),
        ignore_property_setters=interrogate_section.get(
            "ignore-property-setters", False
        ),
        ignore_semiprivate=interrogate_section.get("ignore-semiprivate", False),
        ignore_overloaded_functions=interrogate_section.get(
            "ignore-overloaded-functions", False
        ),
        fail_under=fail_under,
    )
    return config, fail_under, excludes


def _badge_enabled(data: dict) -> bool:
    """Return True when the consumer opted into badge generation.

    Args:
        data: Parsed ``pyproject.toml`` data.

    Returns:
        Value of ``[tool.forge.docstring_coverage].badge`` or ``False``
        when the key is missing.
    """
    # Deliberate exception to config.read_tool_forge_section: this
    # navigates an already-parsed dict shared with _interrogate_config,
    # so routing through the helper would re-read pyproject.toml.
    section = data.get("tool", {}).get("forge", {}).get("docstring_coverage", {})
    return bool(section.get("badge", False))


def _write_badge(repo_root: Path, results: object) -> Path:
    """Write a coverage SVG badge under ``.badges/`` and return its path.

    Args:
        repo_root: Repository root. Badge written to
            ``<repo_root>/.badges/docstring-coverage.svg``.
        results: :class:`interrogate.coverage.InterrogateResults` from
            the coverage run.

    Returns:
        Absolute path to the generated badge SVG.
    """
    badge_dir = repo_root / _BADGE_DIR
    badge_dir.mkdir(exist_ok=True)
    badge_path = badge_dir / _BADGE_FILENAME
    create_badge(str(badge_path), results)
    return badge_path


def _emit_missing_list(results: object) -> None:
    """Print a parseable ``MISSING:`` section listing every undocumented symbol.

    The format is one ``MISSING: <path>:<line>:<name>`` line per
    undocumented node, prefixed by a ``## Missing docstrings (N)``
    header. ``forge-precommit-fixer`` greps the section to dispatch
    docstring additions per symbol.

    Args:
        results: :class:`interrogate.coverage.InterrogateResults` with
            ``file_results`` carrying ``CovNode`` records.
    """
    missing_nodes: list[tuple[str, int, str]] = []
    for file_result in getattr(results, "file_results", []):
        filename = getattr(file_result, "filename", "")
        missing_nodes.extend(
            (filename, getattr(node, "lineno", 0), getattr(node, "name", "?"))
            for node in getattr(file_result, "nodes", [])
            if not getattr(node, "covered", True)
        )
    if not missing_nodes:
        return
    logger.info("")
    logger.info("## Missing docstrings (%d)", len(missing_nodes))
    for path, lineno, name in missing_nodes:
        logger.info("MISSING: %s:%s:%s", path, lineno, name)


def _scan_paths(repo_root: Path) -> list[str]:
    """Resolve the docstring-coverage scan roots via the shared resolver.

    Delegates to :func:`forge.config.resolve_tool_roots` — granular
    ``[tool.forge.docstring_coverage].paths`` → repo-wide
    ``[tool.forge].source_dirs + test_dirs`` → smart auto-detect — so the
    coverage reporter scans the same roots every other layout-aware forge
    tool does. Coverage spans source *and* tests, so test roots are
    included. The resolver already drops repo-escaping / non-existent
    paths; this returns absolute path strings for interrogate.

    Args:
        repo_root: Repository root the configured paths resolve against.

    Returns:
        Existing in-repo directory paths to scan, as absolute strings.
        Empty when none of the resolved roots exist.
    """
    roots = resolve_tool_roots(repo_root, "docstring_coverage", include_tests=True)
    return [str((repo_root / d).resolve()) for d in roots]


def main() -> int:
    """CLI entry point for ``verify-forge-docstring-coverage``.

    Returns:
        Process exit code. ``0`` when coverage meets the configured
        threshold or no config is found; ``1`` when below threshold.
    """
    argparse.ArgumentParser(
        prog="verify-forge-docstring-coverage",
        description=(
            "Measure docstring coverage with interrogate. Reads "
            "[tool.interrogate] for the gate and "
            "[tool.forge.docstring_coverage].badge for SVG output. "
            "Writes code_health/docstring_coverage.log."
        ),
    ).parse_args()

    repo_root = Path.cwd()
    with capturing_to_step_log(repo_root, "docstring_coverage"):
        data = read_pyproject_raw(repo_root)
        if not data:
            logger.info("(no pyproject.toml — skipped)")
            return 0

        config, fail_under, excludes = _interrogate_config(data)
        paths = _scan_paths(repo_root)
        if not paths:
            logger.info(
                "(none of the configured docstring_coverage paths exist — skipped)"
            )
            return 0

        cov = InterrogateCoverage(
            paths=paths,
            conf=config,
            excluded=tuple(excludes) if excludes else None,
        )
        results = cov.get_coverage()
        cov.print_results(results, output=None, verbosity=1)

        _emit_missing_list(results)

        if _badge_enabled(data):
            badge_path = _write_badge(repo_root, results)
            logger.info("badge written: %s", badge_path)

        # Both sides rounded to one decimal could print as equal while the
        # comparison is strict, so the counts carry the verdict: they cannot
        # read as a contradiction.
        if results.perc_covered < fail_under:
            logger.error(
                "docstring coverage is under fail-under %.1f%%: "
                "%d of %d symbol(s) undocumented",
                fail_under,
                results.missing,
                results.total,
            )
            return 1
        logger.info(
            "docstring coverage meets fail-under %.1f%%: %d of %d symbol(s) documented",
            fail_under,
            results.covered,
            results.total,
        )
        return 0


if __name__ == "__main__":
    sys.exit(main())
