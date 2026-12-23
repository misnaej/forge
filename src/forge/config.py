"""Read a repo's configuration: forge's own, and pytest's where it matters.

Mostly the ``[tool.forge]`` table. :func:`read_pytest_ignores` is the
exception and reads *pytest's* native config instead, because the rules
it needs are pytest's to define (FOUNDATION §8's config-home rule).

Loader for the ``[tool.forge]`` table. **Forge sets this in its own
repo to support its internal release workflow; consumer repos do not
need a ``[tool.forge]`` block.** Defaults collapse every CLI to
standard single-branch behaviour pointing at ``main``, so consumers
who never touch this stay on the conventional flow.

```toml
[tool.forge]
base_branch = "main"   # default
```

The shell hook ``claude-hooks/block_protected_branches.sh`` carries an
intentionally parallel inline-Python implementation that reads the
same key (so the hook has no ``forge-scripts`` dependency at
git-invocation time). If you add a new ``[tool.forge]`` key here,
mirror it there.
"""

from __future__ import annotations

import configparser
import fnmatch
import logging
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from forge.git_utils import (
    console_script_modules,
    get_modified_files,
    get_tracked_files,
    get_untracked_files,
    path_escapes_repo,
)
from forge.run_context import is_non_interactive


if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


logger = logging.getLogger(__name__)


# Single-branch flow: every CLI / hook points at one protected base
# branch. Backwards-compatible with every existing consumer repo that
# has no ``[tool.forge]`` block.
DEFAULT_BASE_BRANCH = "main"

# Repo-wide project layout. ``[tool.forge].source_dirs`` / ``test_dirs`` are
# the single ground truth for "what are this repo's source / test roots",
# shared by every layout-consuming tool (ruff, api-digest, docstring-coverage,
# doctest, typecheck) via :func:`resolve_tool_roots` so the answer lives in
# one place. Split into source vs test (semantic) rather than a flat union, so
# a tool that wants only source roots (e.g. api-digest) takes ``source_dirs``
# without test dirs leaking in.
#
# These constants are the ``ForgeConfig`` field defaults (bare construction);
# real reads against a repo with neither key set fall back to *smart detection*
# (:func:`detect_source_dirs` / :func:`detect_test_dirs`) rather than a fixed
# name list — forge used to guess from a broad 8-name tuple that scanned
# phantom dirs and ignored the configured roots.
DEFAULT_SOURCE_DIRS = ("src",)
DEFAULT_TEST_DIRS = ("tests",)

# Where agent definitions live, unioned: ``agents/`` is forge's own plugin
# layout; ``.claude/agents/`` is where Claude Code loads consumer agents
# (FOUNDATION §3/§16 name it for wrappers). A repo with both — a consumer
# vendoring agents — gets both scanned. Shared by every layout-aware tool
# (`forge-audit-agents`, `verify-forge-agent-doc`) so a new agent-root type
# is one edit here, not one per tool.
AGENT_DEFINITION_DIRS = ("agents", ".claude/agents")

# Same union for skills and Claude Code hooks: the first entry is forge's
# plugin layout, the second the consumer-side location (FOUNDATION §11
# "Consumer Claude Code hook path convention"). Shared so the roster in
# `verify-forge-agent-doc` and its diff-scope watch list cannot drift.
SKILL_DEFINITION_DIRS = ("skills", ".claude/skills")
HOOK_DEFINITION_DIRS = ("claude-hooks", ".claude/hooks")


def is_agent_definition(path: Path) -> bool:
    """Say whether a Markdown file in an agents dir defines an agent.

    The one rule every tool that lists agents applies, so they cannot
    drift: an underscore-prefixed file (``_TEMPLATE.md``) is a template,
    and a ``README.md`` (any case) without frontmatter describes the
    folder. A README that *opens* with a ``---`` frontmatter block is
    something Claude Code may load as an agent, so it stays an agent —
    skipping it would hide a live agent from every check. An unreadable
    README also stays an agent, so the failure surfaces downstream
    instead of vanishing here.

    Args:
        path: A ``*.md`` file found under one of
            :data:`AGENT_DEFINITION_DIRS` (or an explicit scan root).

    Returns:
        ``False`` for underscore-prefixed stems and for a ``README.md``
        whose first line is not ``---``; ``True`` otherwise.
    """
    if path.stem.startswith("_"):
        return False
    if path.stem.lower() != "readme":
        return True
    try:
        with path.open(encoding="utf-8-sig") as handle:
            first_line = handle.readline()
    except (OSError, UnicodeDecodeError):
        return True
    return first_line.rstrip("\r\n").rstrip() == "---"


def detect_source_dirs(repo_root: Path) -> list[str]:
    """Smart-detect the repo's source roots when ``source_dirs`` is unset.

    Mirrors how a packaging tool locates code instead of guessing from a
    fixed name list: ``src/`` when it exists (the src-layout), otherwise
    every top-level directory that is an importable package (contains an
    ``__init__.py``).

    Args:
        repo_root: Git repo root.

    Returns:
        Repo-relative source-root names. ``["src"]`` for a src-layout repo;
        the sorted top-level package names for a flat layout; ``[]`` when
        neither is found.
    """
    if (repo_root / "src").is_dir():
        return ["src"]
    return sorted(
        p.name
        for p in repo_root.iterdir()
        if p.is_dir() and (p / "__init__.py").is_file()
    )


def detect_test_dirs(repo_root: Path) -> list[str]:
    """Smart-detect the repo's test roots when ``test_dirs`` is unset.

    Args:
        repo_root: Git repo root.

    Returns:
        The existing subset of the conventional test roots ``("tests",
        "test")``, in that preference order; ``[]`` when neither exists.
    """
    return [d for d in ("tests", "test") if (repo_root / d).is_dir()]


@dataclass(frozen=True)
class ForgeConfig:
    """Repo configuration sourced from ``[tool.forge]``.

    Release-channel semantics live in FOUNDATION §6; the project-layout
    rationale in §8 / `forge-docs/configuration.md`. This class carries the
    `[tool.forge]` values forge reads repo-wide.

    Attributes:
        base_branch: Name of the protected base branch (typically
            ``"main"``).
        source_dirs: Repo source roots. ``load_config`` smart-detects these
            when ``source_dirs`` is absent from ``pyproject.toml`` (``src/``
            when present, otherwise top-level packages); the field default
            ``["src"]`` applies only to bare dataclass construction.
        test_dirs: Repo test roots. ``load_config`` smart-detects these when
            ``test_dirs`` is absent from ``pyproject.toml`` (``tests/`` then
            ``test/``); the field default ``["tests"]`` applies only to bare
            dataclass construction.
        exclude: Repo-wide glob patterns (fnmatch, matched against
            repo-relative paths) that whole-tree file-selecting steps
            (``docstring_verification``, ``test_naming_check``) skip. The
            single place to name paths — vendored / generated Python a repo
            does not author — that are already excluded from ruff /
            interrogate and should not be scanned or blocked here either.
            Empty by default. See :func:`filter_excluded`.
    """

    base_branch: str = DEFAULT_BASE_BRANCH
    source_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_SOURCE_DIRS))
    test_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_TEST_DIRS))
    exclude: list[str] = field(default_factory=list)


def read_pyproject_raw(repo_root: Path) -> dict:
    """Return the full parsed ``pyproject.toml`` dict, or ``{}`` on failure.

    The canonical "load the whole TOML, degrade to empty on missing /
    unreadable / unparseable" reader shared by every forge config
    consumer (``load_config`` here, plus the docstring-coverage step and
    the ``forge-config`` advisor). Deliberately forgiving — config reads
    happen in hot paths and any failure should degrade to defaults, not
    block the workflow.

    Args:
        repo_root: Git repo root containing ``pyproject.toml``.

    Returns:
        Parsed TOML data, or an empty dict when the file is missing,
        unreadable, or not valid TOML.
    """
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.is_file():
        return {}
    try:
        text = pyproject.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        # A file saved in another encoding counts as unreadable here: it
        # degrades to defaults rather than taking the caller down. The
        # parse guard below does not cover it, since a decode error is
        # raised by the read.
        logger.debug("forge.config: could not read %s (%s)", pyproject, exc)
        return {}
    try:
        return tomllib.loads(text)
    except ValueError as exc:
        logger.debug("forge.config: could not parse %s (%s)", pyproject, exc)
        return {}


@dataclass(frozen=True)
class PytestIgnores:
    """What pytest's own configuration says not to collect.

    Read from pytest's native config rather than a forge key, per
    FOUNDATION §8's config-home rule. Forge has to apply these itself:
    it hands pytest an explicit list of file paths, and pytest's
    ``--ignore`` / ``norecursedirs`` rules filter *collection of
    directories*, so a file named on the command line is collected
    whatever those settings say.

    Attributes:
        paths: ``--ignore`` values, as repo-relative POSIX paths. A path
            ignores itself and everything under it.
        globs: ``--ignore-glob`` patterns. A pattern containing ``/`` is
            matched against the whole repo-relative path; one without is
            matched against the file name alone, which is how pytest
            applies it (its ``fnmatch_ex``). ``scratch_*`` therefore hides
            ``tests/scratch_a.py``, as it does under pytest.
        norecursedirs: Patterns matched against each *directory name* in
            a path, which is how pytest applies them — not against the
            path as a whole.
    """

    paths: frozenset[str] = frozenset()
    globs: tuple[str, ...] = ()
    norecursedirs: tuple[str, ...] = ()

    def ignores(self, relpath: str) -> bool:
        """Return whether pytest's config excludes *relpath*.

        Args:
            relpath: Repo-relative POSIX path of a test file.

        Returns:
            True when any of the three rules excludes it.
        """
        if any(relpath == i or relpath.startswith(f"{i}/") for i in self.paths):
            return True
        name = PurePosixPath(relpath).name
        if any(
            fnmatch.fnmatch(relpath if "/" in pattern else name, pattern)
            for pattern in self.globs
        ):
            return True
        parents = PurePosixPath(relpath).parent.parts
        return any(
            fnmatch.fnmatch(part, pattern)
            for part in parents
            for pattern in self.norecursedirs
        )


def _ignores_from_settings(settings: Mapping[str, object]) -> PytestIgnores:
    """Build :class:`PytestIgnores` from one config file's pytest settings.

    Args:
        settings: The ``addopts`` / ``norecursedirs`` values as that file
            spelled them: strings from an ini-style file, possibly lists
            from TOML.

    Returns:
        The ignore rules those settings express.
    """
    addopts = settings.get("addopts", "")
    if isinstance(addopts, (list, tuple)):
        words = list(addopts)
    else:
        try:
            words = shlex.split(str(addopts))
        except ValueError as exc:
            # An unbalanced quote. pytest rejects the same string, so the
            # run is broken either way — but it must fail as pytest's own
            # error, not as a traceback out of a selection helper.
            logger.debug("forge.config: could not split addopts (%s)", exc)
            return PytestIgnores()
    paths: set[str] = set()
    globs: list[str] = []
    pending: str | None = None
    for word in (str(w) for w in words):
        if pending is not None:
            if pending == "--ignore":
                paths.add(word.rstrip("/"))
            else:
                globs.append(word)
            pending = None
        elif word in {"--ignore", "--ignore-glob"}:
            # The space-separated form; its value is the next word.
            pending = word
        elif word.startswith("--ignore="):
            paths.add(word.removeprefix("--ignore=").rstrip("/"))
        elif word.startswith("--ignore-glob="):
            globs.append(word.removeprefix("--ignore-glob="))
    norecurse = settings.get("norecursedirs", ())
    dirs = (
        [str(d) for d in norecurse]
        if isinstance(norecurse, (list, tuple))
        else str(norecurse).split()
    )
    return PytestIgnores(
        paths=frozenset(paths), globs=tuple(globs), norecursedirs=tuple(dirs)
    )


def _ini_pytest_settings(path: Path, section: str) -> dict[str, object] | None:
    """Return one ini-style file's pytest section, or None when it has none.

    Args:
        path: The config file.
        section: Section name holding pytest's settings.

    Returns:
        The section as a dict, or None when the file is missing,
        unreadable, unparseable, or carries no such section.
    """
    if not path.is_file():
        return None
    # `interpolation=None` because these are pytest's settings, not
    # configparser's: pytest reads them without interpolation, so a
    # legitimate `addopts = --ignore-glob=*%*` must not raise here.
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path)
    except (OSError, UnicodeDecodeError, configparser.Error) as exc:
        # A decode error is an unreadable file like any other: a config
        # saved in another encoding must degrade to "no rules", never
        # take down the test run that asked.
        logger.debug("forge.config: could not read %s (%s)", path, exc)
        return None
    if not parser.has_section(section):
        return None
    return dict(parser[section])


def _toml_table(path: Path, keys: tuple[str, ...]) -> dict[str, object] | None:
    """Read one nested table out of a TOML file.

    Args:
        path: The TOML file.
        keys: The table path to walk, e.g. ``("pytest",)``.

    Returns:
        The table, or None when the file is missing, unreadable,
        unparseable, or carries no such table — every one of which means
        "no rules" to the caller.
    """
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("forge.config: could not read %s (%s)", path, exc)
        return None
    try:
        data: object = tomllib.loads(text)
    except ValueError as exc:
        logger.debug("forge.config: could not parse %s (%s)", path, exc)
        return None
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data if isinstance(data, dict) else None


def _pyproject_pytest_settings(repo_root: Path) -> dict[str, object] | None:
    """Return pyproject's pytest settings table, or None when it has none.

    Args:
        repo_root: Git repo root.

    Returns:
        The ``[tool.pytest.ini_options]`` table when present, else the
        native ``[tool.pytest]`` table (without ``ini_options``) when it
        carries any key, else None.
    """
    tool = read_pyproject_raw(repo_root).get("tool")
    if not isinstance(tool, dict):
        return None
    pytest_table = tool.get("pytest")
    if not isinstance(pytest_table, dict):
        return None
    ini_options = pytest_table.get("ini_options")
    if isinstance(ini_options, dict):
        return ini_options
    # pytest 9's TOML mode: `[tool.pytest]` carries the settings directly,
    # with native types rather than strings.
    native = {k: v for k, v in pytest_table.items() if k != "ini_options"}
    return native or None


def read_pytest_ignores(repo_root: Path) -> PytestIgnores:
    """Return the ignore rules from whichever config file pytest would use.

    Only the *first* file that counts is read: settings do not merge
    across files, so neither does this. The order is pytest's own
    (``_pytest.config.findpaths``) — ``pytest.toml``, ``.pytest.toml``,
    ``pytest.ini`` and ``.pytest.ini`` are the source whenever they
    exist, even carrying no settings at all; then ``pyproject.toml``
    with either a ``[tool.pytest]`` or a ``[tool.pytest.ini_options]``
    table; then ``tox.ini`` with ``[pytest]``; then ``setup.cfg`` with
    ``[tool:pytest]``. The TOML forms give real lists where the ini
    forms give one string, and both are accepted.

    What it does not read, each failing open — no rules, so nothing is
    filtered: a file named by ``-c``, and a ``rootdir`` that differs
    from the repo root, neither of which smart-test produces, since it
    runs pytest itself from the repo root. ``testpaths`` is skipped
    because it only applies when pytest is given no paths, and
    smart-test always names files. Setting ``norecursedirs`` in pytest
    replaces its defaults (``build``, ``dist``, ``node_modules``,
    ``.*`` and more); only the configured value is read here, so those
    defaults are left to the git-visibility filter, which covers them in
    practice.

    Args:
        repo_root: Git repo root.

    Returns:
        The rules, or empty rules when no config file carries any — which
        every caller reads as "filter nothing".
    """
    for name in ("pytest.toml", ".pytest.toml"):
        toml_file = repo_root / name
        if toml_file.is_file():
            table = _toml_table(toml_file, ("pytest",))
            return _ignores_from_settings(table or {})
    for name in ("pytest.ini", ".pytest.ini"):
        ini = repo_root / name
        if ini.is_file():
            return _ignores_from_settings(_ini_pytest_settings(ini, "pytest") or {})
    pyproject_settings = _pyproject_pytest_settings(repo_root)
    if pyproject_settings is not None:
        return _ignores_from_settings(pyproject_settings)
    for name, section in (("tox.ini", "pytest"), ("setup.cfg", "tool:pytest")):
        settings = _ini_pytest_settings(repo_root / name, section)
        if settings is not None:
            return _ignores_from_settings(settings)
    return PytestIgnores()


def is_fragments_mode(repo_root: Path) -> bool:
    """Return whether the repo runs changelog fragments mode.

    The one predicate for ``[tool.forge.changelog].mode == "fragments"``
    — mode-dispatching call sites share it instead of re-deriving the
    config read.

    Args:
        repo_root: Git repo root.

    Returns:
        ``True`` when fragments mode is configured.
    """
    return read_tool_forge_section(repo_root, "changelog").get("mode") == "fragments"


def read_tool_forge_section(repo_root: Path, section: str = "") -> dict:
    """Return a ``[tool.forge.<section>]`` table, or ``{}`` when absent.

    The single navigation point for the ``tool → forge → <section>``
    lookup (FOUNDATION §12) — every module that previously hand-rolled
    the two-level ``.get`` chain routes here. An empty *section* returns
    the whole ``[tool.forge]`` table. Forgiving like
    :func:`read_pyproject_raw`: any missing level degrades to ``{}``.

    Args:
        repo_root: Git repo root containing ``pyproject.toml``.
        section: Subsection name (e.g. ``"precommit"``, ``"pr"``), or
            empty for the whole ``[tool.forge]`` table.

    Returns:
        The requested table, or ``{}`` when any level is missing or not
        a table.
    """
    forge = (read_pyproject_raw(repo_root).get("tool") or {}).get("forge") or {}
    if not isinstance(forge, dict):
        return {}
    if not section:
        return forge
    sub = forge.get(section) or {}
    return sub if isinstance(sub, dict) else {}


def precommit_step_lists(repo_root: Path) -> tuple[list[str], list[str]]:
    """Return the repo's ``[tool.forge.precommit]`` enable and disable lists.

    The one reader of the pair, so step selection and a CLI asking whether
    its own step was adopted cannot disagree. A non-list value degrades to
    empty rather than being iterated character by character.

    Args:
        repo_root: Git repo root containing ``pyproject.toml``.

    Returns:
        ``(enable, disable)`` step names, each empty when unset.
    """
    section = read_tool_forge_section(repo_root, "precommit")
    enable, disable = (
        [str(name) for name in value] if isinstance(value, list) else []
        for value in (section.get("enable"), section.get("disable"))
    )
    return enable, disable


def step_opted_in(repo_root: Path, step: str) -> bool:
    """Report whether the repo opted in to an opt-in pre-commit step.

    For a step reachable outside ``forge-precommit`` (a shipped agent runs
    its CLI directly), where step selection alone would not hold it back.

    Args:
        repo_root: Git repo root containing ``pyproject.toml``.
        step: Pre-commit step name.

    Returns:
        True when *step* is enabled and not disabled; ``disable`` wins.
    """
    enable, disable = precommit_step_lists(repo_root)
    return step in enable and step not in disable


DEFAULT_C4_MODEL_FILE = "c4.toml"


def _read_toml_file(path: Path) -> dict | None:
    """Parse a standalone TOML file, degrading to ``None`` on any failure.

    Args:
        path: Path to the TOML model file.

    Returns:
        Parsed table, or ``None`` when the file is missing, unreadable, or
        not valid TOML.
    """
    if not path.is_file():
        return None
    try:
        return tomllib.loads(path.read_text())
    except (OSError, ValueError):
        logger.exception("Could not read C4 model file %s", path)
        return None


def _deep_merge(base: dict, overlay: dict) -> dict:
    """Overlay *overlay* onto *base*, merging nested tables key by key.

    Tables merge so that overriding one knob leaves its siblings in
    *base* intact. Every other value — scalars and arrays alike — is
    replaced outright: an array of tables (``[[component]]`` and the
    rest) describes a whole set, so merging element-wise would need an
    identity rule the model does not define.

    Args:
        base: Lower-precedence table (the model file).
        overlay: Higher-precedence table (the inline ``[tool.forge.c4]``).

    Returns:
        A new merged table; neither argument is mutated.
    """
    merged = dict(base)
    for key, value in overlay.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def _log_model_overrides(base: dict, overlay: dict, source: str) -> None:
    """Log, at debug level, the keys where the inline table wins.

    Debug rather than info because the resolver is pure and called several
    times per commit — by the ``c4`` step, the generator it shells out to,
    the bootstrap opt-in probe and ``forge-config``. The overlay itself is
    explained where a reader acts on it: ``forge-config --list`` labels the
    section, and the configuration reference states the precedence.

    Args:
        base: The model file's table.
        overlay: The inline ``[tool.forge.c4]`` table.
        source: Model file path, for the message.
    """
    shadowed = sorted(set(base) & set(overlay))
    if shadowed:
        logger.debug(
            "C4 model: inline [tool.forge.c4] overrides %r for %s.",
            source,
            ", ".join(repr(key) for key in shadowed),
        )


def _model_file_in_repo(repo_root: Path, relative: str) -> Path | None:
    """Resolve a model-file path, refusing one that leaves the repository.

    Applied to both model-file sources, including the conventional
    ``c4.toml``: the name is fixed, but a symlink at that name is followed
    by :meth:`~pathlib.Path.is_file` and :meth:`~pathlib.Path.read_text`,
    so resolving before the check is what makes the refusal hold. A model
    read from outside the tree would describe code the repo does not
    contain, and the drift verdict drawn from it would be meaningless.

    Args:
        repo_root: Repository root directory.
        relative: Repo-relative path to the model file.

    Returns:
        The resolved path, or ``None`` when it lands outside *repo_root*.
    """
    candidate = (repo_root / relative).resolve()
    if not candidate.is_relative_to(repo_root.resolve()):
        logger.error(
            "C4 model path %r escapes the repository root — refusing to read.",
            relative,
        )
        return None
    return candidate


def resolve_model_section(repo_root: Path) -> dict | None:
    """Resolve the C4 model table — a model file overlaid with inline keys.

    A model file supplies the base table:

    1. ``[tool.forge.c4].config`` — an explicit path to a standalone TOML
       model file (the model's tables live at that file's top level).
    2. A conventional ``c4.toml`` at the repo root (used when present and
       ``[tool.forge.c4]`` carries no inline ``system``).

    The inline ``[tool.forge.c4]`` table is then overlaid on it, so a key
    kept in ``pyproject.toml`` beside the pointer takes effect rather than
    sitting inert: nested tables merge key by key, arrays replace. A repo
    whose inline table declares ``system`` is the model itself, and no file
    is consulted.

    Keeping the verbose model out of ``pyproject.toml`` is the point of
    (1)/(2): a Structurizr model is its own artifact, like ``ruff.toml``.
    ``config`` itself is never part of the merged table — it selects the
    file, so it can only be read from ``pyproject.toml``.

    Args:
        repo_root: Repository root directory.

    Returns:
        The merged model table, or ``None`` when C4 generation is not opted
        into — no inline ``system`` and no model file that is readable and
        inside the repository.
    """
    section = read_tool_forge_section(repo_root, "c4")
    overlay = {key: value for key, value in section.items() if key != "config"}
    configured = section.get("config")
    if configured:
        source = str(configured)
    elif not section.get("system"):
        source = DEFAULT_C4_MODEL_FILE
    else:
        return section
    candidate = _model_file_in_repo(repo_root, source)
    if candidate is None:
        return None
    base = _read_toml_file(candidate)
    if base is None:
        return None
    _log_model_overrides(base, overlay, source)
    return _deep_merge(base, overlay)


def load_config(repo_root: Path) -> ForgeConfig:
    """Read ``[tool.forge]`` from *repo_root*'s ``pyproject.toml``.

    Returns the defaults when the file is missing, can't be read,
    lacks a ``[tool.forge]`` table, or doesn't parse as TOML.
    Deliberately forgiving — config reads happen in hot paths (hooks,
    agents, pre-commit) and any failure should degrade to default
    behaviour, not block the workflow.

    Args:
        repo_root: Git repo root.

    Returns:
        Populated :class:`ForgeConfig`. With no overrides,
        ``base_branch`` defaults to ``"main"``.
    """
    section = read_tool_forge_section(repo_root)
    source_dirs = (
        str_list(section, "source_dirs", where="tool.forge")
        if "source_dirs" in section
        else detect_source_dirs(repo_root)
    )
    test_dirs = (
        str_list(section, "test_dirs", where="tool.forge")
        if "test_dirs" in section
        else detect_test_dirs(repo_root)
    )
    exclude = str_list(section, "exclude", where="tool.forge")
    return ForgeConfig(
        base_branch=section.get("base_branch", DEFAULT_BASE_BRANCH),
        source_dirs=source_dirs,
        test_dirs=test_dirs,
        exclude=exclude,
    )


class ConfigValueError(ValueError):
    """A ``[tool.forge]`` value has a shape it cannot be used with.

    Raised rather than degraded, because the degradation is what hides the
    mistake: a bare string where a list belongs iterates into its own
    characters, every character drops as a missing path, and a gate reading
    the result reports nothing to do. The reader turns this into its own
    loud failure (a step into a failing result, a CLI into a non-zero exit).
    """


def str_list(section: dict, key: str, *, where: str) -> list[str]:
    """Read *key* from *section* as a list of strings, refusing other shapes.

    The one place a configured string list is read, so the bare-string footgun
    (``source_dirs = "src"``, brackets forgotten) is caught the same way
    wherever it appears instead of each caller degrading it differently.

    Args:
        section: The TOML table to read from.
        key: Key within *section*; absent means an empty list, which is a
            legitimate "nothing configured", unlike a malformed value.
        where: Dotted table name for the message, e.g. ``"tool.forge"``.

    Returns:
        The values as strings, in declared order; empty when *key* is absent.

    Raises:
        ConfigValueError: When the value is present but not a list, or holds
            an entry that is not a string.
    """
    if key not in section:
        return []
    raw = section[key]
    if isinstance(raw, str) or not isinstance(raw, list):
        shown = raw if isinstance(raw, str) else type(raw).__name__
        msg = (
            f"[{where}].{key} must be a list of strings, not {shown!r}. "
            f"Write {key} = [{raw!r}] rather than {key} = {raw!r}."
            if isinstance(raw, str)
            else f"[{where}].{key} must be a list of strings, not {shown}."
        )
        raise ConfigValueError(msg)
    bad = [entry for entry in raw if not isinstance(entry, str)]
    if bad:
        msg = (
            f"[{where}].{key} must hold only strings; found "
            f"{', '.join(repr(entry) for entry in bad)}."
        )
        raise ConfigValueError(msg)
    return [str(entry) for entry in raw]


#: Roots already reported this process, so a root dropped once is named
#: once. Every layout-aware tool resolves roots, and the resolver runs more
#: than once per commit, so warning per call would print the same line a
#: dozen times and train the reader to skip it.
_WARNED_ROOTS: set[tuple[str, str]] = set()


def _warn_dropped_root(root: str, reason: str) -> None:
    """Warn once that *root* was dropped from a scan, with *reason*.

    Args:
        root: The configured path that will not be scanned.
        reason: Why it was dropped, in words the author can act on.
    """
    if (root, reason) in _WARNED_ROOTS:
        return
    _WARNED_ROOTS.add((root, reason))
    logger.warning(
        "scan root %r is %s — it will not be scanned. A renamed or deleted "
        "root silently shrinks what every layout-aware check looks at.",
        root,
        reason,
    )


def _existing_dirs(repo_root: Path, dirs: list[str]) -> list[str]:
    """Filter *dirs* to existing in-repo paths, de-duplicated, order-preserving.

    Args:
        repo_root: Git repo root the paths must stay within.
        dirs: Candidate repo-relative paths.

    Returns:
        The subset that resolves inside *repo_root* and exists on disk, with
        duplicates removed and original order kept. Dropped: blank entries,
        option-like entries (leading ``-``, which would be parsed as a flag
        by the consuming tool), and paths escaping the repo (absolute or
        ``..``) — so the scan never reaches outside and no configured value
        can inject a flag into a tool's argv.
    """
    root = repo_root.resolve()
    out: list[str] = []
    for d in dict.fromkeys(dirs):
        if not d.strip() or d.lstrip().startswith("-"):
            _warn_dropped_root(d, "blank or option-like")
            continue
        resolved = (repo_root / d).resolve()
        if not (resolved.is_relative_to(root) and resolved.exists()):
            _warn_dropped_root(d, "outside the repo or missing")
            continue
        out.append(d)
    return out


#: Tools already told that ``paths`` adds rather than replaces, so the
#: notice lands once per tool per process instead of once per resolution.
_WARNED_PATHS: set[str] = set()


def _warn_paths_additive(tool: str) -> None:
    """Warn once that *tool*'s ``paths`` now adds to the declared roots.

    Args:
        tool: Config section name the key was read from.
    """
    if tool in _WARNED_PATHS:
        return
    _WARNED_PATHS.add(tool)
    logger.warning(
        "[tool.forge.%s].paths adds to the declared roots; it no longer "
        "replaces them. To scan only part of the tree, declare that part "
        "under [tool.forge.parts] and select it with parts = [...].",
        tool,
    )


def _part_dirs(
    repo_root: Path, forge: dict, selected: list[str], *, where: str
) -> list[str]:
    """Resolve named layout *selected* parts to their declared directories.

    ``source`` and ``tests`` are implicit parts naming the layout already
    declared, so selecting a part is one mechanism rather than a third
    naming concept beside ``source_dirs`` and ``test_dirs``.

    Args:
        repo_root: Git repo root.
        forge: The ``[tool.forge]`` table.
        selected: Part names the tool asked for, in order.
        where: Dotted table name of the selecting tool, for messages.

    Returns:
        The directories the named parts resolve to, in selection order.

    Raises:
        ConfigValueError: When a name is neither implicit nor declared under
            ``[tool.forge.parts]``, or a declared part reuses an implicit
            name — either way the tool would scan something other than what
            the author named.
    """
    table = forge.get("parts") if isinstance(forge.get("parts"), dict) else {}
    if clashes := sorted(set(table) & {"source", "tests"}):
        msg = (
            f"[tool.forge.parts] redefines the built-in part(s) "
            f"{', '.join(clashes)}; rename them. 'source' and 'tests' always "
            "mean source_dirs and test_dirs."
        )
        raise ConfigValueError(msg)
    implicit = {
        "source": lambda: (
            str_list(forge, "source_dirs", where="tool.forge")
            or detect_source_dirs(repo_root)
        ),
        "tests": lambda: (
            str_list(forge, "test_dirs", where="tool.forge")
            or detect_test_dirs(repo_root)
        ),
    }
    out: list[str] = []
    for name in selected:
        if name in implicit:
            out += implicit[name]()
        elif name in table:
            out += str_list(table, name, where="tool.forge.parts")
        else:
            known = ", ".join(sorted({*implicit, *table})) or "none declared"
            msg = (
                f"[{where}].parts names {name!r}, which is not a declared "
                f"part. Known parts: {known}."
            )
            raise ConfigValueError(msg)
    return out


def resolve_tool_roots(
    repo_root: Path,
    tool: str,
    *,
    include_tests: bool = False,
) -> list[str]:
    """Resolve the scan roots a layout-consuming *tool* should use.

    The single resolution every path-scanning forge tool shares (ruff,
    api-digest, docstring-coverage, doctest, typecheck), so "where is the
    code" is answered in one place. The result is a base plus additions, in
    this order:

    1. Base, first match wins:

       - ``[tool.forge.<tool>].parts`` — named groups from
         ``[tool.forge.parts]`` (``source`` and ``tests`` are implicit);
         *include_tests* does not apply, the named parts are the roots.
       - ``[tool.forge].source_dirs`` (plus ``test_dirs`` when
         *include_tests*) — the repo-wide definition every tool shares.
       - Smart auto-detect (:func:`detect_source_dirs` /
         :func:`detect_test_dirs`) — when neither of the above is set.

    2. Additions: ``[tool.forge.<tool>].paths`` adds to the base and never
       replaces it; it logs a one-time notice per tool, because it used to
       replace.

    Explicit CLI arguments (e.g. ``--roots``, ruff's positional dirs) are a
    higher override still and are handled by each CLI before calling this.

    Args:
        repo_root: Git repo root.
        tool: The ``[tool.forge.<tool>]`` subsection name (e.g. ``"ruff"``,
            ``"api_digest"``, ``"docstring_coverage"``).
        include_tests: When ``True``, append the resolved test roots to the
            source roots (for tools that lint / scan tests too, e.g. ruff).

    Returns:
        Existing in-repo directory paths to scan, de-duplicated. ``[]`` when
        nothing resolves (the caller decides whether that is a skip).

    Raises:
        ConfigValueError: When ``parts`` or ``paths`` is not a list of
            strings, or ``parts`` names an unknown part.
    """
    forge = read_tool_forge_section(repo_root)
    raw_section = forge.get(tool)
    tool_section = raw_section if isinstance(raw_section, dict) else {}
    where = f"tool.forge.{tool}"

    selected = str_list(tool_section, "parts", where=where)
    if selected:
        base = _part_dirs(repo_root, forge, selected, where=where)
    else:
        declared = declared_layout_dirs(repo_root, include_tests=include_tests)
        if declared is None:
            base = detect_source_dirs(repo_root)
            if include_tests:
                base += detect_test_dirs(repo_root)
        else:
            base = declared

    extra = str_list(tool_section, "paths", where=where)
    if extra:
        _warn_paths_additive(tool)
    return _existing_dirs(repo_root, [*base, *extra])


def declared_layout_dirs(
    repo_root: Path,
    *,
    include_tests: bool = True,
) -> list[str] | None:
    """Return the explicitly declared layout dirs, or ``None`` if undeclared.

    The shared "declared ``[tool.forge].source_dirs`` (+ ``test_dirs``)"
    tier of root resolution — one implementation for
    :func:`resolve_tool_roots` and the audit pack's ``resolve_roots``, so
    the declared-vs-fallback boundary cannot drift between them.
    Declaring ``source_dirs`` (even ``[]``) is the opt-in signal; each
    undeclared half of the pair falls back to smart detection.

    Args:
        repo_root: Git repo root.
        include_tests: Append the test roots to the source roots.

    Returns:
        Existing in-repo dirs, or ``None`` when ``source_dirs`` is not
        declared at all (callers pick their own fallback).
    """
    forge = read_tool_forge_section(repo_root)
    if "source_dirs" not in forge:
        return None
    roots = str_list(forge, "source_dirs", where="tool.forge")
    if include_tests:
        if "test_dirs" in forge:
            roots += str_list(forge, "test_dirs", where="tool.forge")
        else:
            roots += detect_test_dirs(repo_root)
    return _existing_dirs(repo_root, roots)


def resolve_test_naming_roots(repo_root: Path) -> list[str]:
    """Resolve the *test-only* roots the test-naming check scans.

    Mirrors :func:`resolve_tool_roots`'s rule but for the test tree alone:
    the repo-wide ``[tool.forge].test_dirs``, plus whatever
    ``[tool.forge.test_naming_check].paths`` adds (it does not replace
    ``test_dirs``). Test naming scans tests only,
    so it must not pull in source roots the way
    ``resolve_tool_roots(include_tests=True)`` would. Shared by the check
    itself and by pre-commit's untracked-file note, which must name the
    same files the check would have selected.

    Args:
        repo_root: Repository root path.

    Returns:
        Repo-relative test-directory roots.

    Raises:
        ConfigValueError: When ``paths`` is not a list of strings.
    """
    forge = read_tool_forge_section(repo_root)
    tool = forge.get("test_naming_check")
    section = tool if isinstance(tool, dict) else {}
    where = "tool.forge.test_naming_check"
    extra = str_list(section, "paths", where=where)
    if extra:
        _warn_paths_additive("test_naming_check")
    # Not routed through `resolve_tool_roots`: this check scans test roots
    # only, where that resolver answers source-or-source-plus-tests. The
    # `paths` rule is the shared one either way, so it is read the same way
    # here rather than kept as a second meaning of one key.
    return [*load_config(repo_root).test_dirs, *extra]


def filter_under_roots(files: list[str], roots: list[str]) -> list[str]:
    """Keep only *files* that live under one of *roots* (source-tree scoping).

    The Option-3 half of the whole-tree exclude story (issue #83): a
    ``--scope all`` step means "whole *source* tree", not "every tracked
    file", so a file outside the repo's declared source / test roots
    (``.devcontainer/`` scripts, root-level tooling, vendored trees) is
    never scanned. Aligns the git-ls-files steps
    (``docstring_verification``, ``test_naming_check``) with how ruff /
    api-digest / coverage already scope via :func:`resolve_tool_roots`.

    Args:
        files: Repo-relative file paths (typically from
            :func:`forge.git_utils.get_tracked_files`).
        roots: Repo-relative directory roots to keep files under. An empty
            list keeps nothing — the caller resolves roots before calling.

    Returns:
        The subset of *files* under some root, original order preserved. A
        file matches a root when it equals the root or sits beneath it
        (``root/…``); a bare root name never partial-matches a sibling
        (``src`` does not admit ``src_extra/x.py``).
    """
    return [f for f in files if path_under_roots(f, roots, empty=False)]


def path_under_roots(
    path: str,
    roots: Sequence[str],
    *,
    empty: bool,
    repo_root: Path | None = None,
) -> bool:
    """Return whether *path* lies under one of the declared *roots*.

    The single definition of root membership, so every caller agrees on
    what "under ``src``" means: the path equals the root or sits beneath it
    (``root/…``), and a root never partial-matches a sibling (``src`` does
    not admit ``src_extra/x.py``) or a same-named directory deeper down
    (``vendor/src/x.py`` is not under ``src``).

    Matching is lexical: ``..`` segments are not resolved and symlinks are
    not followed, so inputs must already be normalised (git listings and
    coverage keys are). It scopes reports and scans; it is not an access
    check.

    Args:
        path: The path to test — repo-relative, or absolute.
        roots: Repo-relative directory roots; a trailing ``/`` is ignored.
        empty: The answer when *roots* is empty. Callers disagree on
            purpose — a scan scoped to nothing should keep nothing, while
            a report that cannot resolve a layout should keep everything —
            so each states its policy rather than inheriting one.
        repo_root: Repo root that absolute paths are made relative to.

    Returns:
        ``True`` when *path* is under some root. An absolute path is
        ``False`` when it lies outside *repo_root* or no *repo_root* is
        given — which part of it is repo-relative is then unknowable.
    """
    if not roots:
        return empty
    candidate = Path(path)
    if candidate.is_absolute():
        if repo_root is None:
            return False
        try:
            candidate = candidate.relative_to(repo_root)
        except ValueError:
            return False
    posix = candidate.as_posix()
    return any(
        posix == bare or posix.startswith(f"{bare}/")
        for bare in (root.rstrip("/") for root in roots)
    )


def filter_excluded(files: list[str], globs: list[str]) -> list[str]:
    """Drop *files* matching any exclude *glob*.

    The shared matcher behind every forge exclude list —
    ``[tool.forge].exclude`` (a repo-wide, uniformly-honored exclude so a
    directory already excluded from ruff / interrogate can be skipped by
    forge's whole-tree steps too, without editing forge source) and
    tool-scoped lists such as ``[tool.forge.audit_agents].exclude``. A
    pattern matches a repo-relative path either as an fnmatch glob
    (``*.gen.py``, ``vendor/**``) or as a directory prefix — a bare
    directory name (``vendor`` or ``vendor/``) excludes its whole subtree.

    Args:
        files: Repo-relative file paths.
        globs: Exclude patterns, e.g. from ``[tool.forge].exclude``.

    Returns:
        The subset of *files* matching no pattern, original order preserved.
        When *globs* is empty, *files* is returned as-is (same list object —
        no copy is made).
    """
    if not globs:
        return files
    dir_prefixes = tuple(f"{g.rstrip('/')}/" for g in globs)
    dir_names = {g.rstrip("/") for g in globs}
    return [
        f
        for f in files
        if not (
            f in dir_names
            or f.startswith(dir_prefixes)
            or any(fnmatch.fnmatch(f, g) for g in globs)
        )
    ]


def select_diff_files(
    repo_root: Path,
    *,
    roots: list[str] | None = None,
    apply_exclude: bool = False,
    drop_deleted: bool = True,
    suffix: str = ".py",
) -> list[str]:
    """Select the modified files a diff-scoped step should check.

    The single home for every step's ``scope = "diff"`` file selection —
    ruff, docstring_verification, test_naming_check, typecheck all route
    here instead of each hand-rolling a ``get_modified_files`` recipe. The
    knobs stay per-step *by design*, not accident: root-restriction and
    exclude-globbing legitimately differ (test-naming only wants test dirs;
    ``[tool.forge].exclude`` is applied by the two whole-tree steps and by
    typecheck, while ruff owns its exclusions via ``ruff.toml``).
    ``drop_deleted`` is the one behavior every step
    shares: a path deleted in the diff still appears in
    ``git diff --name-only`` but errors when handed to a tool that opens it.

    The selection is git's diff, so an untracked file is never in it; the
    pre-commit run lists such files as not checked instead of passing over
    them in silence.

    Args:
        repo_root: Git repo root (threaded through to ``get_modified_files``
            so an in-process caller is not at the mercy of the cwd-cached
            global root).
        roots: When given, restrict the diff to files under these roots
            (each becomes a path prefix). A root of ``"."`` — or ``None`` —
            means no restriction (the whole diff).
        apply_exclude: Apply the ``[tool.forge].exclude`` globs. The two
            whole-tree steps and typecheck set this; ruff leaves it off.
        drop_deleted: Drop paths that no longer exist on disk (deletions in
            the diff). Default on — a deleted file has nothing to check.
        suffix: File suffix filter, forwarded to ``get_modified_files``.

    Returns:
        Repo-relative modified-file paths matching the selected filters,
        every one guaranteed to resolve inside *repo_root*. Empty when
        nothing in scope changed — the caller decides the skip. The diff
        base is the repo's configured ``[tool.forge].base_branch``.
    """
    prefixes: tuple[str, ...] | None = None
    if roots is not None:
        norm = [r.rstrip("/") for r in roots]
        if "." not in norm:
            prefixes = tuple(f"{r}/" for r in norm)
    modified = get_modified_files(
        prefix=prefixes,
        suffix=suffix,
        repo_root=repo_root,
        base_branch=load_config(repo_root).base_branch,
    )
    files: list[str] = []
    for f in modified:
        # Defense-in-depth: a `git diff` path is always repo-relative, but a
        # diff-scoped step must never hand its tool a path that escapes the
        # repo. Drop (don't raise) — this is a library selector shared by four
        # in-process steps, and an escaping path is an anomaly to skip, not
        # grounds to abort the whole pre-commit. Untrusted argv keeps its
        # fail-loud guard in `fix_ruff._validate_paths` (the `scope=all` path).
        if path_escapes_repo(repo_root, f):
            continue
        if drop_deleted and not (repo_root / f).is_file():
            continue
        files.append(f)
    if apply_exclude:
        files = filter_excluded(files, load_config(repo_root).exclude)
    return files


def tracked_files_under_roots(
    repo_root: Path,
    roots: list[str],
    *,
    suffix: str = ".py",
) -> list[str]:
    """Select the git-tracked files under *roots*, minus repo-wide excludes.

    The one "which source files apply" selector every whole-tree
    file-scanning forge tool shares — the composition of
    :func:`forge.git_utils.get_tracked_files` (the tracked set — never a
    raw filesystem walk), :func:`filter_under_roots` (source-tree scoping),
    and :func:`filter_excluded` (the ``[tool.forge].exclude`` half). Sourcing
    from the tracked set is what makes output reproducible across machines
    (issue #161): an untracked / gitignored file — a locally-cloned vendored
    repo, a machine-local data dir — is by definition not part of the
    committed source surface, so it must never be indexed or checked. The
    docstring-verification, test-naming, and api-digest whole-tree passes all
    route through here so the guarantee is uniform rather than re-derived
    (and drifting) per tool.

    Side effect (dev-loop only): emits one ``logger.warning`` via
    :func:`_warn_untracked_under_roots` naming any *untracked, non-gitignored*
    source under *roots* the tracked-set scan skipped — the "forgot to
    ``git add``" case (issue #164). The returned list is unaffected; the
    warning self-skips in CI. A gitignored file is deliberately silent (it is
    declared out of scope, per #161).

    Args:
        repo_root: Git repo root — the source of ``[tool.forge].exclude``.
        roots: Repo-relative directory roots to keep files under (as produced
            by :func:`resolve_tool_roots`). An empty list keeps nothing.
        suffix: File suffix to select. Defaults to ``".py"``.

    Returns:
        Repo-relative tracked file paths under some root, with
        ``[tool.forge].exclude`` globs removed, sorted (the
        :func:`get_tracked_files` order).
    """
    tracked = get_tracked_files(suffix=suffix, repo_root=repo_root)
    files = filter_under_roots(tracked, roots)
    _warn_untracked_under_roots(repo_root, roots, suffix)
    return filter_excluded(files, load_config(repo_root).exclude)


def _warn_untracked_under_roots(repo_root: Path, roots: list[str], suffix: str) -> None:
    """Warn (dev-loop only) when untracked source under *roots* goes unscanned.

    Side effect: emits one ``logger.warning`` naming the count of untracked,
    non-gitignored ``suffix`` files under *roots* the tracked-set scan skipped
    — the "forgot to ``git add``" case (issue #164). Self-skips in
    non-interactive / CI contexts (FOUNDATION §15): the warning recommends a
    manual ``git add``, meaningless on a CI checkout. Gitignored files are
    deliberately out of scope (issue #161) and never warned about.

    Args:
        repo_root: Git repo root — where the untracked-set query runs.
        roots: Repo-relative directory roots the scan is scoped to.
        suffix: File suffix the scan selects (e.g. ``".py"``).
    """
    if is_non_interactive():
        return
    untracked = filter_under_roots(
        get_untracked_files(suffix=suffix, repo_root=repo_root),
        roots,
    )
    if untracked:
        logger.warning(
            "%d untracked %s file(s) under %s not indexed — 'git add' to "
            "include (only git-tracked files are scanned, for reproducibility).",
            len(untracked),
            suffix,
            ", ".join(roots),
        )


def summarize_paths(paths: list[str], *, limit: int = 10) -> str:
    """Render *paths* as one bounded, printable line of quoted names.

    Shared by every untracked-file note (pre-commit step logs, the run
    summary, ``--verdict``, the audit logs) so they name files the same
    way. A file name is untrusted data that lands in logs agents read as
    evidence, so each is quoted as a code span (its own backticks
    escaped), capped in length, and stripped of non-printable characters
    — it can neither start a line of its own nor read as prose.

    Args:
        paths: Repo-relative paths, in the order to show them.
        limit: How many names to show before summarising the rest.

    Returns:
        The backtick-quoted names, comma-separated, ending
        ``… (+N more)`` past *limit*.
    """
    shown = [f"`{_quotable_name(p)}`" for p in paths[:limit]]
    more = len(paths) - limit
    tail = f", … (+{more} more)" if more > 0 else ""
    return ", ".join(shown) + tail


_NAME_CAP = 80


def _quotable_name(path: str) -> str:
    r"""Return *path* made safe to quote inside a backtick code span.

    Args:
        path: One untrusted repo-relative path.

    Returns:
        The path with non-printables as ``?``, anything past
        :data:`_NAME_CAP` characters cut to an ellipsis, and backslashes
        then backticks escaped — backslashes first, so a name ending in
        ``\\`` cannot escape the closing backtick.
    """
    text = "".join(ch if ch.isprintable() else "?" for ch in path)
    if len(text) > _NAME_CAP:
        text = text[: _NAME_CAP - 1] + "…"
    return text.replace("\\", "\\\\").replace("`", "\\`")


def installed_console_scripts(name: str) -> set[str] | None:
    """Return *name*'s installed ``console_scripts`` entry-point names.

    Shared environment-introspection seam (§12) for every tool comparing a
    declared CLI surface against what pip actually installed: the
    ``env_sync`` pre-commit step, ``forge-doctor``'s skew report, and the
    ``verify-forge-agent-doc`` roster's known-CLI enrichment.

    Args:
        name: Distribution name (``[project.name]``).

    Returns:
        The set of installed console-script names, or ``None`` when the
        distribution is not installed at all (nothing to compare against).
    """
    modules = console_script_modules(name)
    return None if modules is None else set(modules)
