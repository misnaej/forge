"""verify-forge-workflow-injection — fail on attacker-controlled ``run:`` interpolation.

GitHub Actions substitutes ``${{ ... }}`` expressions into a step's ``run:``
script *before* the shell parses it, so a value like
``${{ github.head_ref }}`` in a ``run:`` line executes the attacker-controlled
string (a fork PR's branch name) as shell code — remote code execution in CI.
Routing the value through ``env:`` and referencing ``"$VAR"`` instead treats it
as inert data.

This CLI scans ``.github/workflows/*.{yml,yaml}`` and fails on any
``${{ ... }}`` expression inside a ``run:`` whose context is not on the
safe allowlist below. The allowlist fails closed: ``github.event.*`` and every
unrecognized context are findings, so a new dangerous context blocks until it
is explicitly classified. Interpolations outside ``run:`` (``if:``, ``env:``,
``concurrency:``, ``ref:``) are not shell-executed and are out of scope.

PyYAML is a core dependency precisely so this security check can never
silently no-op: an unparseable workflow file is a finding, not a skip. When
the repo has no ``.github/workflows`` directory the CLI prints a visible skip
line and exits 0. Writes ``code_health/workflow_injection.log``.

Usage:

- ``verify-forge-workflow-injection`` — scan the repo's workflows, write the
  log, exit 1 on findings, 0 when clean or skipped.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path
from typing import NamedTuple

import yaml

from forge.git_utils import (
    configure_cli_logging,
    repo_root,
    write_step_log,
)


configure_cli_logging()
logger = logging.getLogger(__name__)


WORKFLOWS_DIR = Path(".github") / "workflows"

#: ``github.*`` contexts safe to interpolate into a ``run:`` script. Anything
#: else under ``github.`` — including all of ``github.event.*`` — is
#: attacker-influenceable and fails closed.
SAFE_GITHUB_CONTEXTS = frozenset(
    {
        "github.actor",
        "github.api_url",
        "github.graphql_url",
        "github.job",
        "github.ref",
        "github.repository",
        "github.run_id",
        "github.run_number",
        "github.server_url",
        "github.sha",
        "github.workflow",
    }
)

#: Non-``github`` context roots whose values the workflow author controls and
#: which are not shell-executed from event data in normal use.
SAFE_CONTEXT_PREFIXES = ("env.", "job.", "matrix.", "needs.", "runner.", "strategy.")

_EXPRESSION_RE = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")

#: Marker printed when the repo has no workflows directory (the visible skip).
SKIP_MARKER = "(no .github/workflows directory — skipped)"


class Finding(NamedTuple):
    """One dangerous ``run:`` interpolation.

    Attributes:
        file: Workflow file path relative to the repo root.
        line: 1-based line of the offending expression in the raw file.
        step: Name or id of the step carrying the ``run:`` block.
        expression: The full ``${{ ... }}`` expression as written.
        context: The context the expression reads (e.g. ``github.head_ref``).
    """

    file: str
    line: int
    step: str
    expression: str
    context: str


def _context_of(expression_body: str) -> str:
    """Extract the root context path from an expression body.

    Args:
        expression_body: Text between ``${{`` and ``}}`` (may be a filter
            chain; the first dotted path wins).

    Returns:
        The leading dotted context, e.g. ``github.head_ref`` or ``env.FOO``.
    """
    return expression_body.strip().split("|")[0].strip()


def _is_safe(context: str) -> bool:
    """Return whether *context* may be interpolated into a ``run:`` script.

    Args:
        context: Dotted context path from :func:`_context_of`.

    Returns:
        True when *context* is an allowlisted ``github.*`` name or a safe
        non-``github`` prefix. Fails closed on anything unrecognized.
    """
    if context in SAFE_GITHUB_CONTEXTS:
        return True
    if context.startswith("github."):
        return False
    return context.startswith(SAFE_CONTEXT_PREFIXES)


def _line_of(text: str, needle: str) -> int:
    """Return the 1-based line of the first occurrence of *needle* in *text*.

    Args:
        text: Raw file text.
        needle: Substring to locate.

    Returns:
        1-based line number, or 0 when absent.
    """
    for index, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return index
    return 0


def scan_workflow_file(path: Path, rel: str) -> list[Finding]:
    """Scan one workflow file for dangerous ``run:`` interpolations.

    Args:
        path: Absolute path of the workflow file.
        rel: Repo-relative path used in findings.

    Returns:
        Findings for every ``${{ ... }}`` in a ``run:`` block whose context
        is not safe. An unparseable file yields a single finding naming it.
    """
    raw = path.read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        return [Finding(rel, 0, "(file)", f"(unparseable YAML: {exc})", "(file)")]
    findings: list[Finding] = []
    jobs = data.get("jobs", {}) if isinstance(data, dict) else {}
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps", []) or []:
            if not isinstance(step, dict):
                continue
            run = step.get("run")
            if not isinstance(run, str):
                continue
            step_name = str(step.get("name") or step.get("id") or job_id)
            for match in _EXPRESSION_RE.finditer(run):
                context = _context_of(match.group(1))
                if not _is_safe(context):
                    findings.append(
                        Finding(
                            rel,
                            _line_of(raw, match.group(0)),
                            step_name,
                            match.group(0),
                            context,
                        )
                    )
    return findings


def scan_workflows(
    root: Path, workflows_dir: Path | None = None
) -> tuple[list[Finding], bool]:
    """Scan every workflow file under *root*.

    Args:
        root: Repo root containing the workflows directory.
        workflows_dir: Workflows directory override (default
            ``.github/workflows`` under *root*).

    Returns:
        ``(findings, skipped)`` — all findings across workflow files, and
        True when no workflows directory exists (visible skip).
    """
    workflows = root / (workflows_dir or WORKFLOWS_DIR)
    if not workflows.is_dir():
        return [], True
    findings: list[Finding] = []
    for path in sorted(workflows.glob("*.y*ml")):
        findings.extend(scan_workflow_file(path, str(workflows / path.name)))
    return findings, False


def main() -> int:
    """Scan workflows for dangerous ``run:`` interpolations and write the log.

    Returns:
        1 when any unsafe interpolation is found, 0 when clean or when the
        repo has no workflows directory (visible skip).
    """
    parser = argparse.ArgumentParser(
        prog="verify-forge-workflow-injection",
        description=(
            "Fail when an attacker-controlled ${{ ... }} context is "
            "interpolated into a GitHub Actions run: script. Exits 1 on "
            "findings; visible skip + exit 0 without .github/workflows."
        ),
    )
    parser.add_argument(
        "--workflows-dir",
        default=None,
        help="Override the workflows directory (default .github/workflows).",
    )
    args = parser.parse_args()

    root = repo_root()
    workflows_dir = Path(args.workflows_dir) if args.workflows_dir else None
    findings, skipped = scan_workflows(root, workflows_dir)
    if skipped:
        write_step_log(root, "workflow_injection", SKIP_MARKER)
        logger.info("%s", SKIP_MARKER)
        return 0
    if findings:
        lines = [
            f"{f.file}:{f.line}: step {f.step}: {f.expression} "
            f"reads unsafe context {f.context!r} in a run: script — "
            'route it through env: and reference "$VAR" instead'
            for f in findings
        ]
        output = "\n".join(lines)
        write_step_log(root, "workflow_injection", output)
        logger.error("%s", output)
        return 1
    output = "(no unsafe run: interpolations)"
    write_step_log(root, "workflow_injection", output)
    logger.info("%s", output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
