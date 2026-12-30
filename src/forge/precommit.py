"""forge-precommit — pre-commit dispatcher CLI.

Generic Python pre-commit check dispatcher. Auto-detects source
directories and runs an ordered sequence on every commit. The default
sequence: auto-rebuild (runs first — heals a stale editable install via a
configured ``rebuild_command`` before env-sync would block on it; opt-out
via ``FORGE_NO_AUTO_REBUILD``), env-sync (a deadly-fast install-freshness
gate — blocks when a declared ``[project.scripts]`` CLI is not installed,
i.e. a stale editable install), regen-docs (regenerates + re-stages the
otherwise-unwired generated docs — ``api-digest`` / ``cli-reference`` —
non-blocking), ruff (``ruff format`` + ``ruff check --fix
--unsafe-fixes`` in-place, with modified tracked files re-staged via
``git add``; report-only in CI: ``--check`` / ``--no-fix``), docstring
verification (over the diff vs main), test-name verification (over the
diff vs main), repo-structure verification
(``REPO_STRUCTURE.md`` vs the actual tree), a
CHANGELOG-history guard (fires only on a branch that merged the base
branch in — a promotion — so main's curated entries can't be dropped),
a vendored-integrity gate (vendored ``data/*.js`` blobs must match their
``VENDORED.md`` SHA-256), and ``pip-audit`` dependency vulnerability scan
(non-blocking — warns but does not refuse a commit). Shipped to consumers via the
``forge-scripts`` pip package and invoked by ``.githooks/pre-commit``
after ``install-forge-githooks``.

Further steps are **opt-in** (off by default): ``doctest``
(``pytest --doctest-modules``), ``typecheck`` (``pyrefly``),
``doc_consistency`` (doc claims vs repo state), ``c4`` (C4 diagram
drift; self-skips when no ``[tool.forge.c4]``), ``changelog_version``
(single-track CHANGELOG headings vs tags, stranded-entry detection) and
``changelog_updated`` (per-PR CHANGELOG freshness). Opt in by listing
them in ``[tool.forge.precommit] enable``. The same table's
``disable`` list force-skips any default step; ``--only`` / ``--skip``
do the same for a single run. This override layer sits on top of each
step's own self-skip — it never weakens one, and ``disable`` beats
``enable`` when a name appears in both.

Pytest is intentionally NOT in the default sequence — it is too slow for
pre-commit and belongs in CI. The opt-in ``doctest`` step runs pytest
only over docstring examples in configured paths, and is non-blocking by
default for the same speed reason. Consumers that want the full suite on
commit call ``pytest`` directly in ``.githooks/pre-commit``.

Step outputs are written to ``code_health/<step>.log`` per FOUNDATION §13
so downstream tooling can read the latest results without re-running.
Every run also times each step (monotonic clock) and writes the per-step
report to ``code_health/precommit_timing.log`` — newest full run overwrites;
a ``--only`` or ``--skip`` run writes ``code_health/precommit_only_timing.log``
instead, so a partial run never replaces the full-run evidence a wrap-up reads.

A step that selects its files from git never sees an untracked file. The
run does not add such files and does not pass over them in silence either:
the affected step logs, the closing summary and ``--verdict`` name them,
so whoever reads the result decides whether each is forgotten work or junk.

Usage:

- ``forge-precommit`` — run the default sequence
- ``forge-precommit --json`` — machine-readable summary on stdout (a list
  of step objects; each carries ``elapsed_s``, so the run total is the sum)
- ``forge-precommit --only ruff,doctest`` — run just these steps
- ``forge-precommit --skip pip_audit`` — default sequence minus a step

Consumers add repo-specific bash steps by editing ``.githooks/pre-commit``
directly — lines before the ``forge-precommit`` call run first; lines
after run only if the forge sequence passed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import logging
import os
import re
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Final

from forge import config, intake, pip_audit_json
from forge.audit import agents as agents_audit
from forge.changelog import (
    changelog_version_findings,
    released_deleted_versions,
    stranded_added_versions,
    wants_no_version,
)
from forge.changelog_fragments import (
    FRAGMENTS_DIR,
    branch_added_fragments,
    overlong_bullet_refusal,
    staged_fragment,
    verbose_entry_note,
)
from forge.changelog_fragments import check_pending as check_pending_fragments
from forge.changelog_fragments import check_staged as check_staged_fragments
from forge.config import (
    ConfigValueError,
    installed_console_scripts,
    resolve_model_section,
)
from forge.continuation_state import write_state
from forge.design_documents import DESIGNS_DIR, REQUIREMENTS_DIR
from forge.emergency_state import active_state
from forge.gen_common import CONFIG_DOC, CONFIG_DOC_START, HELP_UNAVAILABLE_MARKER
from forge.git_utils import (
    EVIDENCE_OUTPUT_CAP,
    SCOPE_ALL,
    SCOPE_DIFF,
    VALID_SCOPES,
    code_health_dir,
    console_script_modules,
    emit,
    fetch_tags_best_effort,
    forge_cli_argv,
    fork_point_time,
    get_modified_files,
    get_untracked_files,
    index_sha,
    is_ancestor,
    latest_v_tag,
    log_freshness,
    merge_base_with_head,
    merge_in_progress,
    parse_semver,
    require_cli,
    resolve_base_branch_ref,
    resolve_cli,
    resolve_current_branch,
    resolve_pr_base_ref,
    run_git,
    stage_modified_paths,
    working_tree_sha,
    write_step_log,
)
from forge.git_utils import repo_root as get_repo_root
from forge.install_claudemd import foundation_matches_installed
from forge.pr_delta import REGEN_COMMANDS
from forge.regen_docs import (
    API_DIGEST_DOC,
    CLI_REFERENCE_DOC,
    is_forge_repo,
    record_regenerated,
    regen_decisions,
)
from forge.run_context import is_ci, is_non_interactive
from forge.text_clip import truncate
from forge.version_surfaces import (
    DIST_NAME,
    SKEW_REMEDIATION,
    editable_install_origin,
    hook_sidecar_version,
    pip_version,
    release_order_key,
)


if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    from forge.regen_docs import RegenDecision

    StepFn = Callable[[Path], "StepResult"]


logger = logging.getLogger(__name__)


# ANSI colors (suppressed if stdout isn't a TTY — keep machine-readable).
def _color(code: str) -> str:
    r"""Return *code* if stdout is a TTY, else an empty string.

    Args:
        code: ANSI escape sequence (e.g. ``"\033[0;32m"``).

    Returns:
        Either *code* unchanged (interactive terminal) or ``""`` (piped),
        so colorized output never pollutes machine-readable consumers.
    """
    return code if sys.stdout.isatty() else ""


GREEN = _color("\033[0;32m")
RED = _color("\033[0;31m")
YELLOW = _color("\033[0;33m")
NC = _color("\033[0m")


@dataclass
class StepResult:
    """Outcome of a single pre-commit step.

    Attributes:
        name: Step display name (used in stdout and the log filename slug).
        passed: True if the step exited 0.
        output: Captured combined stdout+stderr of the underlying command.
        skipped: True if the step was skipped (e.g. conditional check did
            not apply). A skipped step counts as passed for exit-code
            purposes but is reported distinctly in the summary.
        non_blocking: True if a failure of this step should NOT fail the
            overall pre-commit run. Used for advisory checks (e.g.
            ``pip-audit``) where a non-zero result is informational, not
            grounds to refuse a commit. Reported as ``WARN`` instead of
            ``FAIL`` in the step summary.
        elapsed_s: Wall-clock seconds the step took (monotonic clock),
            stamped by ``run_all``. Steps it never invoked (release-lock
            skips) keep the ``0.0`` default.
    """

    name: str
    passed: bool
    output: str
    skipped: bool = False
    non_blocking: bool = False
    elapsed_s: float = 0.0


@dataclass(frozen=True)
class StepDef:
    """A registry entry: a step's name, function, default state, and content class.

    Co-locating the properties keeps the step registry a single source of
    truth — a name can't drift between a separate ordered list and a
    separate default-on set. ``default_on=False`` marks an opt-in step that
    runs only when listed in ``[tool.forge.precommit] enable`` (or
    ``--only``).

    Attributes:
        name: Step identifier used in config, CLI flags, and the log slug.
        fn: The ``step_*`` callable producing this step's ``StepResult``.
        default_on: Whether the step is part of the default sequence.
        checks_files: Whether the step judges repository files. ``False``
            for steps that check the installed environment: their log's
            tree stamp says nothing about their result, so
            ``--freshness`` reports them ``n/a``.
        reads_index: Whether the step reads staged (index) state rather than
            only the working tree. ``True`` makes the log's stamp carry an
            ``index=`` component and ``--freshness`` compare it, so staging
            a file invalidates the step's verdict.
    """

    name: str
    fn: StepFn
    default_on: bool = True
    checks_files: bool = True
    reads_index: bool = False


#: The value that makes a step block only where a human will never see a
#: warning scroll past.
BLOCKING_IN_CI: Final[str] = "ci"


def parse_blocking(raw: object, *, default: bool, where: str) -> bool:
    """Resolve a ``blocking`` setting to whether the step fails the commit.

    One reader for every step's gate, because ``bool()`` on a configured
    value accepts anything: ``blocking = "false"`` and ``blocking = "ci"``
    both read as true, so a typo silently makes an advisory step mandatory
    or a mandatory one unenforceable. Only a boolean or ``"ci"`` means
    anything here, and anything else is the author's mistake rather than a
    value to guess at.

    Args:
        raw: The configured value, or ``None`` when the key is absent.
        default: What an absent key means for this step.
        where: Dotted table name for the message, e.g. ``"tool.forge.doctest"``.

    Returns:
        ``True`` when the step must fail the commit. ``"ci"`` resolves
        through :func:`forge.run_context.is_ci`, so the same tree warns at a
        workstation and fails where nobody is watching the output.

    Raises:
        ConfigValueError: When the value is neither a boolean nor ``"ci"``.
    """
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if raw == BLOCKING_IN_CI:
        return is_ci()
    msg = (
        f"[{where}].blocking must be true, false or {BLOCKING_IN_CI!r}, "
        f"not {raw!r}. {BLOCKING_IN_CI!r} blocks in CI and advises locally."
    )
    raise ConfigValueError(msg)


def _step_is_blocking(repo_root: Path, step: str, *, default: bool) -> bool:
    """Return whether *step* must fail the commit, per its config.

    Args:
        repo_root: Git repo root.
        step: Step name, naming its ``[tool.forge.<step>]`` table.
        default: What an absent key means for this step.

    Returns:
        Whether a finding from this step fails the commit.

    Raises:
        ConfigValueError: When the configured value is unusable.
    """
    return parse_blocking(
        _forge_step_config(repo_root, step).get("blocking"),
        default=default,
        where=f"tool.forge.{step}",
    )


def _forge_step_config(repo_root: Path, step: str) -> dict[str, object]:
    """Return the ``[tool.forge.<step>]`` table, or ``{}`` when absent.

    Single navigation point for the repeated ``tool → forge → <step>``
    lookup every config-reading step performs. Uses the forgiving
    :func:`config.read_pyproject_raw` loader, so a missing or malformed
    ``pyproject.toml`` yields ``{}`` rather than raising.

    Args:
        repo_root: Git repo root.
        step: The ``[tool.forge.<step>]`` subsection name (e.g. ``"doctest"``).

    Returns:
        The subsection dict, or ``{}`` when any level is missing.
    """
    return config.read_tool_forge_section(repo_root, step)


def _resolve_scope(repo_root: Path, step: str) -> str:
    """Resolve a step's file-selection scope: per-step override → global → ``"all"``.

    Reads ``[tool.forge.precommit]``: a ``scope_overrides.<step>`` entry wins,
    else the global ``scope`` key, else the default ``"all"`` (the whole
    tracked source tree — the strict floor per FOUNDATION §4). An unknown
    value falls back to ``"all"`` rather than raising.

    Args:
        repo_root: Git repo root.
        step: Registry step name (e.g. ``"ruff"``, ``"test_naming_check"``).

    Returns:
        ``"all"`` or ``"diff"``.
    """
    cfg = _forge_step_config(repo_root, "precommit")
    overrides = cfg.get("scope_overrides")
    if isinstance(overrides, dict):
        per_step = overrides.get(step)
        if isinstance(per_step, str) and per_step in VALID_SCOPES:
            return per_step
    global_scope = cfg.get("scope")
    if isinstance(global_scope, str) and global_scope in VALID_SCOPES:
        return global_scope
    return SCOPE_ALL


def _resolve_argv(cmd: list[str]) -> list[str]:
    """Resolve *cmd*'s executable from the running install/env first.

    A bare name resolves through PATH, which on a machine with several
    Python installs can be a foreign copy (another checkout's forge, a
    system ruff) whose behavior differs while the step reports success.
    Forge's own console scripts launch via :func:`forge_cli_argv`
    (``sys.executable -m``); external binaries resolve env-adjacent first
    via :func:`forge.git_utils.resolve_cli`, PATH only as fallback. An
    argv already carrying a path (e.g. a ``forge_cli_argv`` result) is
    returned unchanged.

    Args:
        cmd: Argv list (no shell).

    Returns:
        The argv with cmd[0] resolved.
    """
    name = cmd[0]
    if Path(name).name != name:
        return cmd
    if name in (console_script_modules() or {}):
        return [*forge_cli_argv(name, caller="forge-precommit"), *cmd[1:]]
    return [resolve_cli(name) or name, *cmd[1:]]


def _run(
    cmd: list[str],
    cwd: Path,
) -> tuple[bool, str]:
    """Run *cmd* (resolved via :func:`_resolve_argv`) and capture output.

    Args:
        cmd: Argv list (no shell).
        cwd: Working directory.

    Returns:
        Tuple of (passed, combined-output). ``passed`` is True if the
        command exited 0.
    """
    proc = subprocess.run(
        _resolve_argv(cmd),
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    output = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    return proc.returncode == 0, output


# ---------------------------------------------------------------------------
# Individual steps
# ---------------------------------------------------------------------------


def _declared_scripts(repo_root: Path) -> tuple[str, set[str]] | None:
    """Return ``(package_name, declared [project.scripts] names)`` or ``None``.

    Args:
        repo_root: Git repo root.

    Returns:
        The repo package name and the set of its declared console-script
        names, or ``None`` when there is no usable ``[project.name]`` +
        ``[project.scripts]`` table to verify against.
    """
    project = config.read_pyproject_raw(repo_root).get("project") or {}
    name = project.get("name")
    scripts = project.get("scripts")
    if not isinstance(name, str) or not isinstance(scripts, dict) or not scripts:
        return None
    return name, set(scripts)


def missing_console_scripts(repo_root: Path) -> list[str]:
    """Declared ``[project.scripts]`` names not registered as console scripts.

    The shared staleness signal: ``step_env_sync`` blocks on it,
    ``step_auto_rebuild`` heals on it, ``step_regen_docs`` warns on it
    (stale cli-reference regeneration). Empty when there is nothing to compare
    — no ``[project.scripts]`` table, or the distribution is not installed at
    all (a fresh checkout that legitimately predates install, which neither
    step treats as stale).

    Args:
        repo_root: Git repo root.

    Returns:
        Sorted declared console-script names absent from the install.
    """
    declared = _declared_scripts(repo_root)
    if declared is None:
        return []
    name, scripts = declared
    installed = installed_console_scripts(name)
    if installed is None:
        return []
    return sorted(scripts - installed)


# Captures only a clean X.Y.Z, so a match always feeds parse_semver a valid
# triple (the `pin_v is None` guard below is defensive, not reachable here).
_FORGE_SCRIPTS_PIN_RE = re.compile(r"^forge-scripts\s*==\s*(\d+\.\d+\.\d+)\b")


def _forge_scripts_pin_drift(repo_root: Path) -> tuple[str, str] | None:
    """Return ``(pinned, installed)`` when forge-scripts is pinned ahead of install.

    Reads ``[project.dependencies]`` for an exact ``forge-scripts==X.Y.Z`` pin
    and compares it to the installed ``forge-scripts`` version. Bounded to the
    unambiguous ``==`` form: channel pins (``@main``/``@dev``), range
    specifiers (``>=``/``~=``), and extras (``forge-scripts[dev]==``) are not
    matched and produce no drift.

    Args:
        repo_root: Git repo root.

    Returns:
        ``(pinned_version, installed_version)`` only when the install is
        strictly older than an ``==`` pin; ``None`` otherwise — no pin, a
        non-``==`` form, forge-scripts not installed, an editable/setuptools-scm
        dev build (no meaningful comparison), or already current.
    """
    project = config.read_pyproject_raw(repo_root).get("project") or {}
    deps = project.get("dependencies")
    if not isinstance(deps, list):
        return None
    pinned = next(
        (
            m.group(1)
            for dep in deps
            if isinstance(dep, str) and (m := _FORGE_SCRIPTS_PIN_RE.match(dep.strip()))
        ),
        None,
    )
    if pinned is None:
        return None
    try:
        have = importlib.metadata.version("forge-scripts")
    except importlib.metadata.PackageNotFoundError:
        return None
    if "dev" in have or "+" in have:  # editable / setuptools-scm build — can't compare
        return None
    pin_v, have_v = parse_semver(pinned), parse_semver(have)
    if pin_v is None or have_v is None or have_v >= pin_v:
        return None
    return pinned, have


def step_auto_rebuild(repo_root: Path) -> StepResult:
    """Reinstall a stale editable install before ``env_sync`` blocks the commit.

    When a pulled change adds a ``[project.scripts]`` CLI, the editable
    install goes stale and ``env_sync`` blocks the very next commit (the
    papercut that forced a manual ``./dev/setup.sh`` mid-merge). This heals it
    first: when a declared console script is missing, it runs the configured
    ``[tool.forge.env_sync].rebuild_command`` so the later ``env_sync`` — and
    every ``require_cli`` in the same run — see a fresh install.

    Bounded so it never surprises (FOUNDATION §2): it acts only when something
    is actually missing, only with an **explicitly configured** rebuild
    command (never a defaulted ``pip install`` — a repo that sets no command is
    untouched), only interactively (self-skips CI / non-interactive per §15),
    and never when ``FORGE_NO_AUTO_REBUILD`` is set (the opt-out). A failed
    rebuild warns rather than blocking — ``env_sync`` still renders the
    actionable block.

    This step keeps ``is_non_interactive()`` while its sibling
    ``env_sync`` moved to ``is_ci()``, and the difference is deliberate
    rather than an oversight: that one *reports*, this one *acts*.
    Running a configured rebuild command inside an agent's commit would
    change the contributor's environment
    without them asking — the side effect FOUNDATION §2 guards. A
    skipped report is a missed warning; a skipped action is nothing
    happening, which is the safe direction for this one.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` (``non_blocking=True`` when it acts); skipped when
        disabled, in CI, opted out, nothing is missing, or no rebuild command
        is configured.
    """
    if is_non_interactive() or os.environ.get("FORGE_NO_AUTO_REBUILD"):
        return StepResult(
            name="auto_rebuild",
            passed=True,
            output="(CI / non-interactive or FORGE_NO_AUTO_REBUILD — skipped)",
            skipped=True,
        )
    command = _forge_step_config(repo_root, "env_sync").get("rebuild_command")
    if not isinstance(command, str) or not command.strip():
        return StepResult(
            name="auto_rebuild",
            passed=True,
            output="(no [tool.forge.env_sync].rebuild_command configured — skipped)",
            skipped=True,
        )
    missing = missing_console_scripts(repo_root)
    if not missing:
        return StepResult(
            name="auto_rebuild",
            passed=True,
            output="(install fresh — nothing to rebuild)",
            skipped=True,
        )
    emit(
        f"auto_rebuild: {len(missing)} stale console script(s) — running "
        f"`{command}` (set FORGE_NO_AUTO_REBUILD=1 to disable)…"
    )
    # shell=True is intentionally absent: the command is split with shlex and
    # run as argv, so shell metacharacters in it are literal args. Its trust
    # boundary is the repo's tracked pyproject.toml — the same level as every
    # other pre-commit step that runs repo code; review a rebuild_command change
    # with the scrutiny of a .githooks/pre-commit change (it runs at commit
    # time on whoever's branch it lands on).
    passed, output = _run(shlex.split(command), cwd=repo_root)
    note = "rebuilt" if passed else "rebuild FAILED — env_sync will block below"
    return StepResult(
        name="auto_rebuild",
        passed=passed,
        output=f"$ {command}\n{output.strip() or '(no output)'}\n\n{note}",
        non_blocking=True,
    )


def _check_clone_identity(repo_root: Path) -> StepResult | None:
    """Block when the editable install on ``PATH`` was built from another clone.

    Parallel dev clones each own a conda env; an env built from ``dev-1``
    but activated inside ``dev-0`` runs every gate — and every generator —
    against the other checkout's code, silently. Applies only where the
    repo *is* the distribution's source (``[project].name`` equals the
    install's name) and the install is editable; consumer repos and
    git/index installs have no clone to compare against and skip.

    A ``git worktree`` trips this too, and that is the intended answer
    rather than a false positive: an editable install records the
    original clone's path, so the worktree genuinely executes the other
    checkout's code. It went unobserved until this step began running on
    agent-driven commits.

    Paths are rendered relative to ``~`` because this message reaches
    ``code_health/env_sync.log`` and, when a contributor quotes a block
    they hit, potentially a public issue — an absolute path carries the
    account name (FOUNDATION §2).

    Args:
        repo_root: Git repo root.

    Returns:
        A blocking ``StepResult`` on mismatch; ``None`` when the install is
        this clone or not editable.
    """
    declared = _declared_scripts(repo_root)
    if declared is None or declared[0] != DIST_NAME:
        return None  # not forge-scripts' own source tree — nothing to compare
    origin = editable_install_origin()
    here = repo_root.resolve()
    if origin is None or origin == here:
        return None
    home = Path.home()
    shown = []
    for path in (origin, here):
        try:
            shown.append(f"~/{path.relative_to(home)}")
        except ValueError:
            shown.append(str(path))
    return StepResult(
        name="env_sync",
        passed=False,
        output=(
            f"⛔ The active forge-scripts install is editable from {shown[0]}, not "
            f"this clone ({shown[1]}). Every gate would run the other "
            "checkout's code. Activate this clone's env or refresh the install "
            f"here ({install_refresh_hint(repo_root)})."
        ),
    )


def _check_hook_sidecar(repo_root: Path) -> StepResult | None:
    """Block when the git hooks were last written by an older forge than the install.

    ``install-forge-githooks`` stamps ``.githooks/.forge-hook-version`` on
    every write and the post-merge hook self-refreshes it; a sidecar behind
    the installed package means that refresh failed and the hooks run
    older logic than the CLIs.

    Ordering comes from :func:`~forge.version_surfaces.release_order_key`,
    the one definition of which forge build is newer, so a sidecar written
    one commit before a release is not read as level with that release.
    On a bare triple it was, which is the shape this repo's own hooks are
    in for most of a release cycle.

    Args:
        repo_root: Git repo root.

    Returns:
        A blocking ``StepResult`` when the sidecar lags; ``None`` when it
        matches or leads, or when either surface is absent (nothing to
        compare).
    """
    recorded = hook_sidecar_version(repo_root)
    if recorded is None:
        return None  # hooks not forge-managed here — nothing to compare
    have = pip_version()
    if have is None:
        return None
    have_t, recorded_t = release_order_key(have), release_order_key(recorded)
    if have_t is None or recorded_t is None or recorded_t >= have_t:
        return None
    return StepResult(
        name="env_sync",
        passed=False,
        output=(
            f"⛔ Git hooks were written by forge {recorded}; installed is {have}. "
            f"The post-merge self-refresh did not land — run "
            f"`{SKEW_REMEDIATION['git hooks']}`."
        ),
    )


def _env_sync_precheck(repo_root: Path) -> StepResult | None:
    """Return the result that ends ``env_sync`` early, or ``None`` to continue.

    The CI self-skip (FOUNDATION §15) first, then the two blocking
    install-surface checks — each a complete ``StepResult`` so the step
    body stays a linear sequence.

    ``is_ci()``, never ``is_non_interactive()``: a stale local install is
    a workstation condition, and agent-driven commits are the standard
    path (FOUNDATION §3 routes commits through an agent). Gating on the
    tty-inclusive predicate skipped this step on every one of them, so
    the check that exists to catch a stale environment never ran where
    environments actually go stale.

    Args:
        repo_root: Git repo root.

    Returns:
        A skip or block result, or ``None`` when the entry-point and pin
        checks should run.
    """
    if is_ci():
        return StepResult(
            name="env_sync",
            passed=True,
            output="(CI — skipped)",
            skipped=True,
        )
    armed = _emergency_skip(repo_root, "env_sync")
    if armed is not None:
        return armed
    for check in (_check_clone_identity, _check_hook_sidecar):
        blocked = check(repo_root)
        if blocked is not None:
            return blocked
    return None


def _emergency_skip(repo_root: Path, step_name: str) -> StepResult | None:
    """Stand this step down while an emergency sentinel is armed.

    ``forge-emergency`` deliberately leaves the pre-commit battery
    enforced, on the reasoning that CI runs the same checks so a local
    bypass would only move the red downstream. That reasoning does not
    reach the two environment-sync steps: both self-skip in CI
    (FOUNDATION §15), so there is no downstream run to move anything to.
    Excluding them bought nothing and cost the one thing an emergency is
    for — a release commit was refused by a gate whose remedy could not
    be performed until that commit landed.

    Judged on whether the emergency is still running, not on whether
    its one publication has been spent: the conflicts and follow-up
    commits an expedited PR attracts all arrive after publication, and a
    stand-down that ends there ends too early.

    Args:
        repo_root: Git repo root.
        step_name: Step asking, used in the skip message.

    Returns:
        A skip result while the emergency is live, otherwise ``None``.
    """
    state = active_state(repo_root)
    if state is None:
        return None
    return StepResult(
        name=step_name,
        passed=True,
        output=f"(emergency mode armed — ledger #{state.ledger_issue} — skipped)",
        skipped=True,
    )


def step_env_sync(repo_root: Path) -> StepResult:
    """Fail fast when the local install is stale vs the repo's declared CLIs.

    Editable installs do **not** auto-register new ``[project.scripts]``
    entry points — they are baked into the distribution's metadata at
    install time. So when a PR adds a new CLI, every contributor who has
    not reinstalled is silently missing it: the gate runs old code and a
    later ``require_cli`` hard-fails deep in the sequence (the failure that
    blocked a merge commit when ``forge-gen-c4`` landed, #82). This step
    surfaces that **first**, with one in-process ``importlib.metadata``
    lookup (no subprocess, no network — sub-millisecond):

    - **Clone identity (blocking):** the editable install on ``PATH`` must
      be built from this clone, not a parallel one (see
      :func:`_check_clone_identity`).
    - **Hook sidecar freshness (blocking):** the git hooks' recorded forge
      version must not lag the installed package (see
      :func:`_check_hook_sidecar`).
    - **Entry-point freshness (blocking):** every declared
      ``[project.scripts]`` name must be an installed console script. A
      missing one means the install is stale; the message names the exact
      reinstall command. Block by default; ``[tool.forge.env_sync].blocking
      = false`` downgrades it to a WARN (consumer escape hatch, same shape
      as ``pip_audit``). It never auto-installs (FOUNDATION §2).
    - **forge-scripts version-pin drift (non-blocking WARN):** when the repo
      pins ``forge-scripts==X.Y.Z`` in ``[project.dependencies]`` and the
      installed version is older, warn with the reinstall command. Always a
      WARN (version comparison is fuzzier than the entry-point check), and
      self-skips channel pins / range specs / editable installs / no pin
      (see :func:`_forge_scripts_pin_drift`). The blocking entry-point
      failure takes priority over this advisory.

    Self-skips when there is nothing to verify (no ``[project.scripts]`` and
    no pin, package not installed at all), in CI (FOUNDATION §15 — a fresh
    runner checkout legitimately predates install), and while an emergency
    sentinel is armed (see :func:`_emergency_skip`).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` with ``passed=True`` for all self-skip paths. A
        missing entry point fails (``non_blocking`` = inverse of
        ``[tool.forge.env_sync].blocking``, default blocking); otherwise an
        install behind the forge-scripts ``==`` pin fails non-blocking (WARN).
    """
    early = _env_sync_precheck(repo_root)
    if early is not None:
        return early
    pin_drift = _forge_scripts_pin_drift(repo_root)
    declared = _declared_scripts(repo_root)

    missing: list[str] = []
    installed_known = False
    scripts_count = 0
    if declared is not None:
        name, scripts = declared
        installed = installed_console_scripts(name)
        if installed is not None:
            installed_known = True
            scripts_count = len(scripts)
            missing = missing_console_scripts(repo_root)

        # Blocking entry-point freshness takes priority over the pin advisory.
        if missing:
            blocking = bool(_step_is_blocking(repo_root, "env_sync", default=True))
            return StepResult(
                name="env_sync",
                passed=False,
                output=(
                    f"⛔ Stale install of '{name}': {len(missing)} declared "
                    f"console script(s) not registered — {', '.join(missing)}.\n\n"
                    "A [project.scripts] entry was added since you last installed, so "
                    "the gate may run old code. Refresh the install "
                    f"({install_refresh_hint(repo_root)}) to register the new "
                    "entry point(s)."
                ),
                non_blocking=not blocking,
            )

    # Secondary: forge-scripts pinned ahead of the install (always a WARN).
    if pin_drift is not None:
        pinned, have = pin_drift
        return StepResult(
            name="env_sync",
            passed=False,
            output=(
                f"⚠️  Installed forge-scripts {have} is behind the pin "
                f"forge-scripts=={pinned}. Refresh the install "
                f"({install_refresh_hint(repo_root)}) to install the pinned "
                "version."
            ),
            non_blocking=True,
        )

    if declared is None:
        return StepResult(
            name="env_sync",
            passed=True,
            output="(no [project.scripts] to verify — skipped)",
            skipped=True,
        )
    if not installed_known:
        return StepResult(
            name="env_sync",
            passed=True,
            output=f"({declared[0]} not installed — skipped)",
            skipped=True,
        )
    return StepResult(
        name="env_sync",
        passed=True,
        output=f"all {scripts_count} declared console script(s) installed.",
    )


def step_ruff(repo_root: Path) -> StepResult:
    """Run ``fix-forge-ruff`` — owns the ruff phase end-to-end.

    Thin shell-out so the orchestration logic (auto-detect dirs, ruff
    format, ruff check --fix --unsafe-fixes (report-only in CI), git-add
    re-stage, write log) lives in one place — ``forge.fix_ruff``. Same pattern as the
    other step CLIs (verify-forge-docstrings, verify-forge-test-naming,
    etc.).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring fix-forge-ruff's exit code. Skipped
        when no source dirs exist.

    Raises:
        SystemExit: If ``fix-forge-ruff`` is not on PATH.
    """
    scope = _resolve_scope(repo_root, "ruff")
    if scope == SCOPE_ALL and not config.resolve_tool_roots(
        repo_root, "ruff", include_tests=True
    ):
        return StepResult(
            name="ruff",
            passed=True,
            output="(no source dirs detected — skipped)",
            skipped=True,
        )
    require_cli("fix-forge-ruff", caller="forge-precommit")
    passed, output = _run(["fix-forge-ruff", "--scope", scope], cwd=repo_root)
    return StepResult(name="ruff", passed=passed, output=output)


def step_docstrings(repo_root: Path) -> StepResult:
    """Run ``verify-forge-docstrings`` over the resolved scope.

    Scope is ``all`` by default (the whole tracked source tree) and is
    switchable to ``diff`` (modified files vs main) per
    ``[tool.forge.precommit]`` — see :func:`_resolve_scope`. The resolved
    mode is forwarded as ``--scope``; the CLI owns file selection.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` for this step. The CLI itself reports "no files
        to check" cleanly when nothing matches — never silently skipped
        from this dispatcher.

    Raises:
        SystemExit: If ``verify-forge-docstrings`` is not on PATH.
    """
    require_cli("verify-forge-docstrings", caller="forge-precommit")
    scope = _resolve_scope(repo_root, "docstring_verification")
    passed, output = _run(["verify-forge-docstrings", "--scope", scope], cwd=repo_root)
    return StepResult(name="docstring_verification", passed=passed, output=output)


def step_docstring_coverage(repo_root: Path) -> StepResult:
    """Run ``verify-forge-docstring-coverage`` — full-codebase % reporter.

    Non-blocking by design. Ruff D100-D107 (enabled via
    ``select = ["ALL"]``) already block missing docstrings on
    modules, classes, public functions, and methods - the genuine
    enforcement layer for any repo using the foundation ruff config.
    This step adds aggregate % reporting, per-file table, badge
    generation, and catches the cases ruff misses (notably nested
    functions and closures). ``forge-precommit-fixer`` reads the log
    and addresses listed missing-docstring entries.

    When ``[tool.forge.docstring_coverage].badge = true`` the CLI
    also writes ``.badges/docstring-coverage.svg``.

    The CLI self-skips with exit 0 when ``pyproject.toml`` or
    ``src/`` is missing, so consumer repos that haven't opted in
    don't fail the hook.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code.

    Raises:
        SystemExit: If ``verify-forge-docstring-coverage`` is not on PATH.
    """
    require_cli("verify-forge-docstring-coverage", caller="forge-precommit")
    passed, output = _run(["verify-forge-docstring-coverage"], cwd=repo_root)
    skipped = "skipped" in output
    return StepResult(
        name="docstring_coverage",
        passed=passed,
        output=output,
        skipped=skipped,
        non_blocking=True,
    )


def step_test_naming(repo_root: Path) -> StepResult:
    """Run ``verify-forge-test-naming`` over the resolved scope.

    Scope is ``all`` by default (every tracked test file) and switchable to
    ``diff`` per ``[tool.forge.precommit]`` — see :func:`_resolve_scope`. The
    CLI is warning-only by design — it surfaces naming issues in the
    ``test_naming_check.log`` but always exits 0, so this step never
    refuses a commit.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` for this step.

    Raises:
        SystemExit: If ``verify-forge-test-naming`` is not on PATH.
    """
    require_cli("verify-forge-test-naming", caller="forge-precommit")
    scope = _resolve_scope(repo_root, "test_naming_check")
    passed, output = _run(["verify-forge-test-naming", "--scope", scope], cwd=repo_root)
    return StepResult(name="test_naming_check", passed=passed, output=output)


def step_repo_structure(repo_root: Path) -> StepResult:
    """Run ``verify-forge-repo-structure``; hard-fail if missing (FOUNDATION §2).

    The underlying CLI parses ``REPO_STRUCTURE.md`` and compares the paths
    it documents against the actual repository tree, reporting drift in
    both directions. It exits 1 on drift, so this step refuses a commit
    when ``REPO_STRUCTURE.md`` is out of sync.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` for this step. Skipped when no ``REPO_STRUCTURE.md``
        exists at the repo root.

    Raises:
        SystemExit: If ``verify-forge-repo-structure`` is not on PATH.
    """
    if not (repo_root / "REPO_STRUCTURE.md").is_file():
        return StepResult(
            name="repo_structure_check",
            passed=True,
            output="(no REPO_STRUCTURE.md — skipped)",
            skipped=True,
        )
    require_cli("verify-forge-repo-structure", caller="forge-precommit")
    passed, output = _run(["verify-forge-repo-structure"], cwd=repo_root)
    return StepResult(name="repo_structure_check", passed=passed, output=output)


def step_intake_check(repo_root: Path) -> StepResult:
    """Validate the intake entries — ``forge-intake check``, in process.

    Every entry is refused a secret-shaped string, since all are
    committed. Findings, which are filed upstream, also need their filing
    fields and a ``path:line`` or ``path:symbol`` in ``## Evidence``, and may carry no
    machine path or ``[tool.forge.intake].redact`` token; lessons are
    not checked for those.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` failing on any problem; skipped when the repo has
        no intake directory.
    """
    intake_dir = intake.configured_dir(repo_root)
    if not intake_dir.is_dir():
        return StepResult(
            name="intake_check",
            passed=True,
            output=f"(no {intake_dir.relative_to(repo_root)} — skipped)",
            skipped=True,
        )
    problems = intake.check(intake_dir, intake.configured_redact(repo_root))
    if problems:
        output = "\n".join([*problems, f"{len(problems)} intake problem(s)"])
        return StepResult(name="intake_check", passed=False, output=output)
    count = len(intake.discover(intake_dir))
    return StepResult(name="intake_check", passed=True, output=f"{count} entries OK")


def step_agent_word_cap(repo_root: Path) -> StepResult:
    """Fail the hook when any agent/skill doc exceeds the HARD word cap.

    Opt-in (``default_on=False``) like the other dogfooded gates; forge
    enables it via ``[tool.forge.precommit] enable``. The cap is
    suite-enforced regardless; this step enforces it locally so an
    over-cap doc never reaches CI. Runs in process and passes vacuously
    when a repo has no agent or skill docs.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` failing on any HARD word-cap finding.
    """
    findings = agents_audit.word_cap_findings(repo_root)
    if findings:
        output = "\n".join(f"{f.path}: {f.message}" for f in findings)
        return StepResult(name="agent_word_cap", passed=False, output=output)
    return StepResult(
        name="agent_word_cap",
        passed=True,
        output="all agent/skill docs under the hard word cap",
    )


def step_agent_design_check(repo_root: Path) -> StepResult:
    """Run delegation-marker + semantic checks on changed agent/skill files.

    Opt-in (``default_on=False``). Fires only when ``agents/`` or
    ``skills/`` files are in the diff; runs the mechanical delegation-
    marker resolution check from ``forge-audit-agents``. The semantic
    review (10 rules) is delegated to the ``agent-design-checker`` agent
    at PR finalization. Passes vacuously when no agent/skill files changed.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` failing on unresolved delegation markers in
        changed files.
    """
    changed = _changed_agent_files(repo_root)
    if changed is None:
        base_branch = config.load_config(repo_root).base_branch
        return StepResult(
            name="agent_design_check",
            passed=False,
            non_blocking=True,
            output=(
                f"unknown: base branch '{base_branch}' did not resolve to a "
                "merge-base — cannot determine changed agent/skill files"
            ),
        )
    if not changed:
        return StepResult(
            name="agent_design_check",
            passed=True,
            output="no agent/skill files changed — skipped",
            skipped=True,
        )
    findings = agents_audit.delegation_marker_findings(repo_root, changed)
    if findings:
        output = "\n".join(f"{f.path}: {f.message}" for f in findings)
        return StepResult(name="agent_design_check", passed=False, output=output)
    return StepResult(
        name="agent_design_check",
        passed=True,
        output=(
            f"{len(changed)} changed agent/skill file(s): delegation markers resolve"
        ),
    )


def _changed_agent_files(repo_root: Path) -> list[Path] | None:
    """Return agent/skill files changed vs the merge base.

    Args:
        repo_root: Git repo root.

    Returns:
        Absolute paths of staged agent/skill ``*.md`` files changed vs the
        configured base branch, or ``None`` when the base cannot be
        resolved (unknown — never a silent pass).
    """
    base_branch = config.load_config(repo_root).base_branch
    base = merge_base_with_head(repo_root, base_branch)
    if not base:
        return None
    result = subprocess.run(
        ["git", "diff", "--name-only", "--cached", base],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    changed: list[Path] = []
    for line in result.stdout.splitlines():
        p = repo_root / line
        if p.suffix == ".md" and (
            "/agents/" in line or "/skills/" in line or line.startswith("agents/")
        ):
            changed.append(p)
    return changed


def step_commit_types_parity(repo_root: Path) -> StepResult:
    """Run ``forge-gen-commit-types --check`` — managed-block parity guard.

    Verifies the conventional-commit alternation in
    ``claude-hooks/check_commit_format.sh`` matches the canonical
    ``CONVENTIONAL_COMMIT_TYPES`` tuple in ``forge.pr_squash_comment``.
    Self-skips when the hook file is absent (consumer repos that do
    not ship the forge Claude-plugin layout).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when ``claude-hooks/check_commit_format.sh`` is absent.

    Raises:
        SystemExit: If ``forge-gen-commit-types`` is not on PATH.
    """
    if not (repo_root / "claude-hooks" / "check_commit_format.sh").is_file():
        return StepResult(
            name="commit_types_parity",
            passed=True,
            output="(no claude-hooks/check_commit_format.sh — skipped)",
            skipped=True,
        )
    require_cli("forge-gen-commit-types", caller="forge-precommit")
    passed, output = _run(["forge-gen-commit-types", "--check"], cwd=repo_root)
    return StepResult(name="commit_types_parity", passed=passed, output=output)


def step_config_doc_check(repo_root: Path) -> StepResult:
    """Run ``forge-gen-config-doc --check`` — config-doc key-table drift guard.

    Keeps the key/default table in ``forge-docs/configuration.md`` equal
    to what ``forge-config`` declares. Forge-only: a consumer's
    ``CONFIG_KEYS`` come from the installed forge, not its own tree.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        outside forge's own repo or when the doc lacks the table marker.

    Raises:
        SystemExit: If the running forge-scripts does not declare
            ``forge-gen-config-doc``.
    """
    doc = repo_root / CONFIG_DOC
    if not (
        is_forge_repo(repo_root)
        and doc.is_file()
        and CONFIG_DOC_START in doc.read_text()
    ):
        return StepResult(
            name="config_doc_check",
            passed=True,
            output=f"(not forge's repo, or no config table marker in {CONFIG_DOC} "
            "— skipped)",
            skipped=True,
        )
    argv = forge_cli_argv("forge-gen-config-doc", caller="forge-precommit")
    passed, output = _run([*argv, "--check"], cwd=repo_root)
    return StepResult(name="config_doc_check", passed=passed, output=output)


def _run_gen_check(repo_root: Path, doc: str) -> tuple[bool, str]:
    """Run *doc*'s generator with ``--check`` from the running forge install.

    Launched through :func:`forge_cli_argv`, never by bare name: on a
    machine with several forge checkouts ``PATH`` can resolve another
    install's generator, which would judge the committed doc against the
    wrong forge's output.

    Args:
        repo_root: Git repo root.
        doc: Repo-relative generated doc, a key of ``REGEN_COMMANDS``.

    Returns:
        ``(passed, output)`` from the generator's ``--check`` run.
    """
    argv = forge_cli_argv(REGEN_COMMANDS[doc][0], caller="forge-precommit")
    return _run([*argv, "--check"], cwd=repo_root)


def step_c4(repo_root: Path) -> StepResult:
    """Run ``forge-gen-c4 --check`` — C4 model + README-block drift guard.

    Keeps ``docs/architecture.dsl`` and the managed README C4 block in sync
    with the actual import graph, so a structural change that is not
    regenerated fails the commit (and thus the PR). Self-skips when the repo
    has no ``[tool.forge.c4]`` model configured.

    ``blocking = false`` downgrades a failure to an advisory ``WARN``, for a
    repo restructuring its packages that wants drift reported without every
    move refusing the commit. It is read from the resolved model table, so it
    may sit inline under ``[tool.forge.c4]`` or in the model file beside
    ``strict_coverage``, and it covers every non-zero exit of the check:
    drift, an invalid model, and an unsatisfied ``required`` relationship
    alike.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code — advisory when
        ``blocking`` is false — or a skipped result when no C4 model is
        configured.

    Raises:
        SystemExit: If the running forge-scripts does not declare
            ``forge-gen-c4``.
    """
    model = resolve_model_section(repo_root)
    if model is None:
        return StepResult(
            name="c4",
            passed=True,
            output="(no [tool.forge.c4] model — skipped)",
            skipped=True,
        )
    blocking = parse_blocking(
        model.get("blocking"), default=True, where="tool.forge.c4"
    )
    passed, output = _run_gen_check(repo_root, "docs/architecture.dsl")
    return StepResult(
        name="c4",
        passed=passed,
        output=output,
        non_blocking=not blocking,
    )


def step_design_gate(repo_root: Path) -> StepResult:
    """Run ``forge-design-gate --changed`` — C4-model design-gate enforcement.

    Enforces the ``[design_gate]`` table of the C4 model (declared container
    edges, composes reach rules, component classification). Only findings in
    commit-touched paths block. Self-skips when the repo has not enabled
    the step (``--only`` bypasses step selection, so it is re-checked here)
    or when the model declares no ``[design_gate]`` table.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when no gate is configured.

    Raises:
        SystemExit: If ``forge-design-gate`` is not on PATH.
    """
    if not config.step_opted_in(repo_root, "design_gate"):
        return StepResult(
            name="design_gate",
            passed=True,
            output=(
                "(design_gate is not in [tool.forge.precommit].enable — "
                "nothing checked)"
            ),
            skipped=True,
        )
    model = resolve_model_section(repo_root)
    gate = model.get("design_gate") if model else None
    if not isinstance(gate, dict) or not gate:
        return StepResult(
            name="design_gate",
            passed=True,
            output="(no [design_gate] table in the C4 model — skipped)",
            skipped=True,
        )
    require_cli("forge-design-gate", caller="forge-precommit")
    cfg = config.load_config(repo_root)
    modified = get_modified_files(
        repo_root=repo_root, base_branch=cfg.base_branch, include_unstaged=False
    )
    passed, output = _run(
        ["forge-design-gate", "--changed", "--paths", *modified], cwd=repo_root
    )
    return StepResult(name="design_gate", passed=passed, output=output)


def _design_document_skip(
    repo_root: Path, name: str, directory: str
) -> StepResult | None:
    """Return the skipped result of a design-document step, if it skips.

    Args:
        repo_root: Git repo root.
        name: Step name, as listed in ``[tool.forge.precommit].enable``.
        directory: Repo-relative document directory the check reads.

    Returns:
        A skipped result when the step is not enabled (``--only`` bypasses
        step selection, so it is re-checked here) or the directory does not
        exist; None when the check should run.
    """
    if not config.step_opted_in(repo_root, name):
        return StepResult(
            name=name,
            passed=True,
            output=(
                f"({name} is not in [tool.forge.precommit].enable — nothing checked)"
            ),
            skipped=True,
        )
    if not (repo_root / directory).is_dir():
        return StepResult(
            name=name,
            passed=True,
            output=f"(no {directory}/ — skipped)",
            skipped=True,
        )
    return None


def step_design_requirements(repo_root: Path) -> StepResult:
    """Run ``forge-design requirements`` — requirement-file form check (opt-in).

    Takes no changed set: form does not depend on what the commit touches.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when the step is not enabled or ``docs/requirements/`` is absent.
    """
    name = "design_requirements"
    skipped = _design_document_skip(repo_root, name, REQUIREMENTS_DIR)
    if skipped is not None:
        return skipped
    argv = [*forge_cli_argv("forge-design", caller="forge-precommit"), "requirements"]
    passed, output = _run(argv, cwd=repo_root)
    return StepResult(name=name, passed=passed, output=output)


def step_design_records(repo_root: Path) -> StepResult:
    """Run ``forge-design records --context commit`` — record check (opt-in).

    The changed set is every path of the branch plus the index, whatever
    its suffix and whether or not it still exists: the check asks "did this
    change touch that record", and a deleted or renamed record was touched.
    That is why this does not go through ``select_diff_files``, which picks
    files to hand to a tool and so drops deletions and reads the working
    tree. Each path is passed as ``--paths=<path>`` so one that starts with
    a dash cannot be read as an option.

    Signatures are compared against ``HEAD``: at commit time the question
    is what this commit moves, and the staged API digest is the one the
    earlier ``regen_docs`` step just wrote.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when the step is not enabled or ``docs/designs/`` is absent.
    """
    name = "design_records"
    skipped = _design_document_skip(repo_root, name, DESIGNS_DIR)
    if skipped is not None:
        return skipped
    cfg = config.load_config(repo_root)
    modified = get_modified_files(
        suffix="",
        repo_root=repo_root,
        base_branch=cfg.base_branch,
        include_unstaged=False,
    )
    argv = [
        *forge_cli_argv("forge-design", caller="forge-precommit"),
        "records",
        "--context",
        "commit",
        "--base",
        "HEAD",
        "--paths",
        *(f"--paths={path}" for path in modified),
    ]
    passed, output = _run(argv, cwd=repo_root)
    return StepResult(name=name, passed=passed, output=output)


def step_api_digest_check(repo_root: Path) -> StepResult:
    """Run ``forge-gen-api-digest --check`` — api-digest drift guard (opt-in).

    The **blocking** counterpart to the non-blocking ``regen_docs`` step,
    which auto-writes ``docs/api-digest.md`` but never refuses a commit.
    Mirrors the ``c4`` step's ``--check`` gate: a repo that opts in has a
    stale or incomplete digest refused at commit time instead of shipping
    silently — closing the two paths a stale digest otherwise lands by
    (``regen_docs`` hitting a non-blocking generator error, or an
    amended/rebased commit that skipped the hook). Complements rather than
    replaces the auto-writer; a repo running ``forge-precommit`` in CI also
    catches the squash-merge case where the local hook never ran.

    Kept opt-in and separate from the auto-writer deliberately: the digest
    changes on nearly every code PR, so a blocking gate adds a
    regenerate-before-commit step to routine work — friction the
    rarely-changing C4 model does not carry.

    Opt-in only — runs when listed in ``[tool.forge.precommit] enable``.
    Self-skips when ``docs/api-digest.md`` does not exist (a repo not
    maintaining the digest is not forced to start).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result when
        no api-digest doc is present.

    Raises:
        SystemExit: If the running forge-scripts does not declare
            ``forge-gen-api-digest``.
    """
    if not (repo_root / API_DIGEST_DOC).exists():
        return StepResult(
            name="api_digest_check",
            passed=True,
            output=f"(no {API_DIGEST_DOC} — skipped)",
            skipped=True,
        )
    passed, output = _run_gen_check(repo_root, "docs/api-digest.md")
    return StepResult(name="api_digest_check", passed=passed, output=output)


def step_cli_reference_check(repo_root: Path) -> StepResult:
    """Run ``forge-gen-cli-reference --check`` — cli-reference drift guard (opt-in).

    Mirrors :func:`step_api_digest_check` for ``docs/cli-reference.md``,
    closing the "no drift gate of its own" gap. One of the provenance
    gates the ``/forge-pr`` regen-verified light path runs (``forge-precommit --only
    foundation_md_check,cli_reference_check,api_digest_check``)
    before letting a resync PR skip the reporter round.

    Opt-in only — runs when listed in ``[tool.forge.precommit] enable``
    or named via ``--only``. Self-skips when the doc does not exist.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when no cli-reference doc is present.

    Raises:
        SystemExit: If the running forge-scripts does not declare
            ``forge-gen-cli-reference``.
    """
    if not (repo_root / CLI_REFERENCE_DOC).exists():
        return StepResult(
            name="cli_reference_check",
            passed=True,
            output=f"(no {CLI_REFERENCE_DOC} — skipped)",
            skipped=True,
        )
    passed, output = _run_gen_check(repo_root, "docs/cli-reference.md")
    return StepResult(name="cli_reference_check", passed=passed, output=output)


def step_foundation_md_check(repo_root: Path) -> StepResult:
    """Verify ``FOUNDATION.md`` reproduces the installed foundation (opt-in).

    The provenance gate behind the ``/forge-pr`` regen-verified light path: a
    resync PR's ``FOUNDATION.md`` must byte-reproduce the shipped
    ``forge/data/FOUNDATION.md`` (the same byte-for-byte rule
    ``install-forge-claude-md`` syncs by; the banner carries no version).
    A hand edit, an unmanaged file, a stale copy, or one still carrying
    the older versioned banner FAILS — falling the PR back to the full
    review round.

    **Editable-install self-reference is skipped, not a verdict**: in
    forge's own repo the packaged copy is a symlink to the very file
    under review, so a byte-compare would vacuously approve any edit.
    Provenance is unverifiable there by construction, so the step
    reports n/a (skipped with its reason) rather than FAIL — a definite
    failure it has not earned. Consumer installs copy the file, so the
    byte-compare keeps its meaning there.

    Opt-in only — runs when listed in ``[tool.forge.precommit] enable``
    or named via ``--only``. Self-skips when no ``FOUNDATION.md``
    exists (repo does not adopt the foundation).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult``; blocking on divergence or a missing installed
        reference, skipped (n/a) on self-reference.
    """
    target = repo_root / "FOUNDATION.md"
    if not target.exists():
        return StepResult(
            name="foundation_md_check",
            passed=True,
            output="(no FOUNDATION.md — skipped)",
            skipped=True,
        )
    try:
        ref = resources.files("forge").joinpath("data/FOUNDATION.md")
        with resources.as_file(ref) as ref_path:
            self_referential = ref_path.exists() and target.samefile(ref_path)
        # Inside the same try: reading the installed foundation text can
        # itself raise (FileNotFoundError ⊂ OSError) when the resource
        # is absent — that must be the same clean FAIL, not a crash.
        matches = False if self_referential else foundation_matches_installed(target)
    except (ModuleNotFoundError, OSError) as exc:
        return StepResult(
            name="foundation_md_check",
            passed=False,
            output=(
                f"FAIL: installed forge foundation unavailable ({exc}) — "
                "provenance unverifiable."
            ),
        )
    if self_referential:
        return StepResult(
            name="foundation_md_check",
            passed=True,
            skipped=True,
            output=(
                "n/a: FOUNDATION.md and the installed copy are the same "
                "file (editable install) — provenance is unverifiable "
                "here by construction, so there is nothing to check."
            ),
        )
    if matches:
        return StepResult(
            name="foundation_md_check",
            passed=True,
            output=(
                "FOUNDATION.md byte-reproduces the installed forge-scripts foundation."
            ),
        )
    return StepResult(
        name="foundation_md_check",
        passed=False,
        output=(
            "FAIL: FOUNDATION.md does not match the installed foundation "
            "— hand-edited, stale, or unmanaged. Run "
            "install-forge-claude-md to resync, or take the full review "
            "path."
        ),
    )


# Maximum residual ``pip-audit`` advisories allowed before the WARN
# escalates to a loud banner. The check is non-blocking either way;
# above this threshold the output is prefixed with a visible nudge
# asking the contributor to file a tracking issue if there isn't one —
# quietly accumulating residuals are the failure mode this step exists
# to surface.
_PIP_AUDIT_LOUDNESS_THRESHOLD = 10

# Matches a full ``pip-audit`` advisory ID:
# - ``PYSEC-YYYY-N`` (year + sequence number, both digit-only)
# - ``GHSA-xxxx-yyyy-zzzz`` (three 4-char alphanumeric segments)
# The text output prints one such ID per finding line, so counting
# matches equals counting reported findings.
_ADVISORY_ID_RE = re.compile(
    r"\b(?:PYSEC-\d+-\d+|GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4})\b",
)


def _count_pip_audit_advisories(output: str) -> int:
    """Count advisory ID occurrences in a ``pip-audit`` text-mode output.

    Uses :func:`re.findall` over the canonical advisory-ID pattern
    (see :data:`_ADVISORY_ID_RE`) — every non-overlapping occurrence
    is counted. ``pip-audit`` prints exactly one advisory ID per
    finding line in its default text output, so the resulting count
    equals the number of reported findings.

    Args:
        output: Raw stdout/stderr captured from the ``pip-audit`` run.

    Returns:
        The number of advisory ID occurrences found.
    """
    return len(_ADVISORY_ID_RE.findall(output))


_PIP_AUDIT_FORCE_ENV = "FORGE_PIP_AUDIT_FORCE"


def _pip_audit_scan_age_hours(repo_root: Path) -> float | None:
    """Return how long ago the last CVE scan ran.

    Args:
        repo_root: Git repo root.

    Returns:
        Age in hours, or ``None`` when
        :func:`forge.pip_audit_json.sidecar_scanned_at` has no trustworthy
        time.
    """
    scanned_at = pip_audit_json.sidecar_scanned_at(repo_root)
    if scanned_at is None:
        return None
    return max(0.0, (datetime.now(tz=UTC).timestamp() - scanned_at) / 3600.0)


def _reuse_reason_hours(cfg: dict, age: float) -> str | None:
    """Return why an hours-cadence scan may be reused, or ``None`` to scan.

    Args:
        cfg: The ``[tool.forge.pip_audit]`` section.
        age: Age of the previous scan, in hours.

    Returns:
        A phrase for the reuse notice, or ``None`` — an unreadable
        ``max_age_hours`` scans rather than guessing.
    """
    try:
        max_age = float(cfg.get("max_age_hours") or 24.0)
    except (TypeError, ValueError):
        return None
    if age >= max_age:
        return None
    return f"under the {max_age:g}h cadence"


def _reuse_reason_branch(repo_root: Path) -> str | None:
    """Return why a branch-cadence scan may be reused, or ``None`` to scan.

    "Once per branch" means the sidecar was written after this branch
    left its base (:func:`forge.pip_audit_json.scan_postdates_fork`, the
    same test ``forge-pr-create`` refuses on). An unresolvable fork point
    scans.

    Args:
        repo_root: Git repo root.

    Returns:
        A phrase for the reuse notice, or ``None``.
    """
    forked_at = fork_point_time(repo_root, config.load_config(repo_root).base_branch)
    scanned_at = pip_audit_json.sidecar_scanned_at(repo_root)
    if not pip_audit_json.scan_postdates_fork(scanned_at, forked_at):
        return None
    return "already scanned on this branch"


def _pip_audit_reuse_reason(repo_root: Path) -> str | None:
    """Decide whether this commit can reuse the previous CVE scan.

    The scan's inputs are the installed packages and a remote advisory
    database, neither of which changes because a commit happened — so
    running it on every commit spends network time on an answer that
    cannot have moved. It runs once per branch by default; PR
    finalization runs it forced. This module does not enforce the
    forced run — ``forge-pr-create`` does, by refusing to publish a
    branch whose sidecar holds no scan since the branch left its base.

    Every uncertain case scans: no stamp, an unreadable one, a
    future-dated one, an unknown cadence.

    Args:
        repo_root: Git repo root.

    Returns:
        The reuse notice that opens the step's output when the previous
        scan still stands, otherwise ``None``.
    """
    if os.environ.get(_PIP_AUDIT_FORCE_ENV) == "1":
        return None
    cfg = _forge_step_config(repo_root, "pip_audit")
    cadence = str(cfg.get("cadence", "branch"))
    age = _pip_audit_scan_age_hours(repo_root)
    if cadence == "always" or age is None:
        return None
    if cadence == "hours":
        detail = _reuse_reason_hours(cfg, age)
    elif cadence == "branch":
        detail = _reuse_reason_branch(repo_root)
    else:
        detail = None
    if detail is None:
        return None
    return (
        f"(reused scan from {age:.1f}h ago, {detail} — its findings follow; "
        f"PR finalization forces a fresh scan, or run "
        f"`forge-precommit --only pip_audit` to scan now)"
    )


def step_pip_audit(repo_root: Path) -> StepResult:
    """Run ``pip-audit --skip-editable`` and report findings as non-blocking.

    ``pip-audit`` scans the current Python environment against the OSV
    vulnerability database. Findings are advisory — a CVE in a dev
    dependency should not refuse a commit, but the contributor should
    see it. Runs **once** in JSON mode (:func:`forge.pip_audit_json.run_json`),
    writes the parsed findings to the ``code_health/pip_audit.json`` sidecar
    that ``step_cve_usage`` reuses (#78), and renders the human log from the
    same JSON.

    Loudness escalation: when the residual advisory count exceeds
    :data:`_PIP_AUDIT_LOUDNESS_THRESHOLD`, the output is prefixed with
    a visible banner listing the count and nudging the contributor to
    file a tracking issue. The step remains non-blocking; only the
    rendering changes. Below the threshold the original short WARN
    line is preserved.

    Non-blocking by default: a failing audit (CVEs found) sets
    ``passed=False`` AND ``non_blocking=True`` so ``run_all`` reports
    ``WARN`` instead of ``FAIL`` and the overall exit code is unaffected.
    Set ``[tool.forge.pip_audit].blocking = true`` to make CVE findings a
    hard ``FAIL`` (same opt-in pattern as ``typecheck``/``doctest``). A
    missing ``pip-audit`` binary always renders as a non-blocking WARN
    regardless — that is a broken-install signal, not a CVE finding.

    ``pip-audit`` ships as a core forge dependency (it backs this default
    step — #71), so a missing binary signals a broken install rather than
    an unconfigured optional tool. That case renders as a **loud
    non-blocking WARN** — never a silent skip — because a security gate
    that quietly does nothing gives false assurance.

    A reused scan (see :func:`_pip_audit_reuse_reason`) reports exactly
    what a fresh one with the same findings would — the rendered report,
    its marker and the loudness banner — under a notice that it was
    reused. Reuse decides whether the network call is worth making again,
    never what the log says about the environment.

    Args:
        repo_root: Git repo root (used as working directory).

    Returns:
        ``StepResult`` for this step; ``non_blocking`` is the inverse of
        ``[tool.forge.pip_audit].blocking`` for CVE findings, always
        ``True`` when the binary is missing.
    """
    blocking = _step_is_blocking(repo_root, "pip_audit", default=False)
    reused = _reused_pip_audit(repo_root, blocking=blocking)
    if reused is not None:
        return reused
    run = pip_audit_json.run_json(repo_root)
    if run is None:
        return StepResult(
            name="pip_audit",
            passed=False,
            output=(
                "⚠️  pip-audit not on PATH — the CVE scan did NOT run. "
                "pip-audit ships as a core forge dependency; reinstall "
                "forge-scripts to restore it (`pip install -e '.[dev]'`, "
                "or your repo's equivalent)."
            ),
            non_blocking=True,
        )
    if run.data is None:
        return StepResult(
            name="pip_audit",
            passed=False,
            output=(
                "⚠️  pip-audit produced no parseable JSON — the CVE scan did "
                "not complete:\n\n" + (run.stderr.strip() or "(no stderr)")
            ),
            non_blocking=True,
        )
    _write_audit_sidecar(repo_root, run.data)
    return _pip_audit_result(run.data, blocking=blocking)


def _reused_pip_audit(repo_root: Path, *, blocking: bool) -> StepResult | None:
    """Return the previous scan's result when this commit may reuse it.

    A blocking repo whose reused scan has findings rescans instead: the
    commit would otherwise be refused on a result that may predate the
    pin bump meant to fix it. That rescan only happens when the step is
    already red, so it costs nothing on the passing path.

    Args:
        repo_root: Git repo root.
        blocking: ``[tool.forge.pip_audit].blocking``.

    Returns:
        The reused result, or ``None`` to scan — cadence says scan, or
        the sidecar is missing or unreadable, or a blocking repo's reused
        scan has findings.
    """
    notice = _pip_audit_reuse_reason(repo_root)
    if notice is None:
        return None
    data = pip_audit_json.read_sidecar(repo_root)
    if data is None or (blocking and pip_audit_json.has_vulns(data)):
        return None
    return _pip_audit_result(data, blocking=blocking, notice=notice)


def _pip_audit_result(data: dict, *, blocking: bool, notice: str = "") -> StepResult:
    """Build the pip_audit result from parsed scan data.

    The one place a scan becomes a log, a marker and a loudness banner, so
    a fresh scan and a reused one cannot disagree about the same findings.
    The banner counts the report alone — *notice* is prepended afterwards
    and never counted.

    Args:
        data: Parsed pip-audit JSON (``AuditRun.data`` or the sidecar).
        blocking: ``[tool.forge.pip_audit].blocking``.
        notice: Line opening the output, e.g. that the scan was reused.

    Returns:
        ``StepResult`` passing when there are no findings; otherwise
        failing, non-blocking unless *blocking*.
    """
    output = pip_audit_json.render_report(data)
    passed = not pip_audit_json.has_vulns(data)
    if not passed:
        count = _count_pip_audit_advisories(output)
        if count > _PIP_AUDIT_LOUDNESS_THRESHOLD:
            banner = (
                f"⚠️  pip_audit has {count} advisories "
                f"(> threshold {_PIP_AUDIT_LOUDNESS_THRESHOLD}). "
                "Consider filing a tracking issue if there isn't one — "
                "these accumulate silently.\n\n"
            )
            output = banner + output
    if notice:
        output = f"{notice}\n\n{output}"
    return StepResult(
        name="pip_audit",
        passed=passed,
        output=output,
        non_blocking=not blocking,
    )


def _write_audit_sidecar(repo_root: Path, data: dict) -> None:
    """Persist pip-audit's parsed JSON to the shared sidecar.

    Written by :func:`step_pip_audit` so :func:`step_cve_usage` can reuse the
    same scan (#78) instead of invoking pip-audit a second time. A write
    failure is swallowed with a warning rather than propagated: the sidecar is
    an optimization, and ``step_cve_usage`` already falls back to a standalone
    pip-audit run when it is absent — a non-blocking step must not crash the
    whole pre-commit run over an unwritable ``code_health/``.

    The scan time is written into the payload (``scanned_at``) so the
    reuse cadence reads when the scan ran, not when the file was last
    copied (:func:`forge.pip_audit_json.sidecar_scanned_at`). Every reader
    of the report looks only at its ``dependencies`` list, so the extra key
    is invisible to them.

    Args:
        repo_root: Git repo root.
        data: Parsed pip-audit JSON (``AuditRun.data``).
    """
    path = code_health_dir(repo_root) / pip_audit_json.SIDECAR_NAME
    payload = {
        **data,
        pip_audit_json.SCANNED_AT_KEY: datetime.now(tz=UTC).timestamp(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError as exc:
        emit(f"pip_audit: sidecar write failed ({exc}); cve_usage runs standalone")


def step_cve_usage(repo_root: Path) -> StepResult:
    """Run ``verify-forge-cve-usage`` — the usage-scoped second stage on pip_audit.

    Where ``pip_audit`` flags vulnerable *packages*, this flags vulnerable
    *usage*: it greps the source for the patterns of CVEs that pip-audit is
    *currently* reporting, surfacing only real matches with risk + mitigation
    (see :mod:`forge.verify_cve_usage`). **Opt-in by presence** of a
    ``cve_usage_patterns.toml`` map at the repo root — the CLI self-skips
    cleanly when it (or pip-audit) is absent, so consumers who haven't opted
    in never see it.

    **Non-blocking** (advisory), mirroring ``pip_audit``: a finding sets
    ``passed=False`` + ``non_blocking=True`` so ``run_all`` renders ``WARN``,
    not ``FAIL``. ``forge-precommit-fixer`` escalates findings at PR
    finalization (strict), same as ``pip_audit``.

    Reuses ``step_pip_audit``'s scan: when the ``code_health/pip_audit.json``
    sidecar exists (the normal case), it is passed via ``--audit-json`` so
    pip-audit is invoked **once** (#78). The sidecar is now routinely older
    than this commit — ``pip_audit`` runs once per branch by default — which
    is the intended reuse, not staleness: the packages installed and the
    advisory database are what it describes, and neither moves because a
    commit happened. If the sidecar is absent, the CLI falls
    back to running pip-audit itself, so the check still works standalone.
    The sidecar is trusted as current regardless of age, for the same
    reason: an explicit ``--skip pip_audit`` (never cadence, which is the
    routine case above) is the only way it goes stale, and even then this
    step reuses the prior scan rather than re-running one unnecessarily.

    A run the CLI did not carry out (pattern map unparseable, pip-audit
    unavailable) is recognised by the CLI's own
    :data:`forge.pip_audit_json.CVE_USAGE_SKIP_MARKER` line, matched as a
    whole line — never by a word that a package name or advisory text in
    a real run's output could also contain.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` for this step; ``non_blocking=True`` whenever the
        check actually ran, ``skipped`` when there is no pattern map or the
        CLI reports it did not run. A run that leaves any reported CVE
        unchecked exits non-zero, so it renders ``WARN``.
    """
    if not (repo_root / "cve_usage_patterns.toml").is_file():
        return StepResult(
            name="cve_usage",
            passed=True,
            output="(no cve_usage_patterns.toml — skipped)",
            skipped=True,
        )
    require_cli("verify-forge-cve-usage", caller="forge-precommit")
    cmd = ["verify-forge-cve-usage"]
    sidecar = code_health_dir(repo_root) / pip_audit_json.SIDECAR_NAME
    if sidecar.is_file():
        cmd += ["--audit-json", str(sidecar)]
    passed, output = _run(cmd, cwd=repo_root)
    skipped = pip_audit_json.CVE_USAGE_SKIP_MARKER in (
        line.strip() for line in output.splitlines()
    )
    return StepResult(
        name="cve_usage",
        passed=passed,
        output=output,
        skipped=skipped,
        non_blocking=True,
    )


def step_workflow_injection(repo_root: Path) -> StepResult:
    """Run ``verify-forge-workflow-injection`` — block unsafe ``run:`` interpolation.

    Fails when an attacker-controlled ``${{ ... }}`` context (e.g.
    ``github.head_ref``) is interpolated into a GitHub Actions ``run:``
    script, which executes it as shell code. Self-skips visibly when the
    repo has no ``.github/workflows`` directory. Opt-in via
    ``[tool.forge.precommit] enable``.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, skipped when no
        workflows directory exists.

    Raises:
        SystemExit: If the running forge-scripts does not declare
            ``verify-forge-workflow-injection``.
    """
    if not (repo_root / ".github" / "workflows").is_dir():
        return StepResult(
            name="workflow_injection",
            passed=True,
            output="(no .github/workflows directory — skipped)",
            skipped=True,
        )
    require_cli("verify-forge-workflow-injection", caller="forge-precommit")
    passed, output = _run(["verify-forge-workflow-injection"], cwd=repo_root)
    return StepResult(name="workflow_injection", passed=passed, output=output)


def step_cli_wiring(repo_root: Path) -> StepResult:
    """Run ``verify-forge-cli-wiring`` — assert every script has a real caller.

    The verifier greps the wiring source paths
    (``src/forge/install_bootstrap.py``, ``src/forge/precommit.py``,
    ``src/forge/audit/``, ``.githooks/``, ``claude-hooks/``, ``dev/``,
    ``agents/``, ``skills/``) for every ``[project.scripts]`` entry
    and fails on unreachable CLIs. Forge-specific wiring layout, so
    the step requires an explicit opt-in: add ``[tool.forge.cli_wiring]
    enabled = true`` to the consumer's ``pyproject.toml``. Self-skips
    otherwise so consumer repos with different layouts stay green.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result
        when the consumer has not opted in.

    Raises:
        SystemExit: If ``verify-forge-cli-wiring`` is not on PATH.
    """
    if not _cli_wiring_enabled(repo_root):
        return StepResult(
            name="cli_wiring",
            passed=True,
            output=(
                "(no [tool.forge.cli_wiring] enabled = true in "
                "pyproject.toml — skipped)"
            ),
            skipped=True,
        )
    require_cli("verify-forge-cli-wiring", caller="forge-precommit")
    passed, output = _run(["verify-forge-cli-wiring"], cwd=repo_root)
    return StepResult(name="cli_wiring", passed=passed, output=output)


def _cli_wiring_enabled(repo_root: Path) -> bool:
    """Return True when the repo has opted into the cli_wiring check.

    Opt-in marker: ``[tool.forge.cli_wiring] enabled = true`` in
    ``pyproject.toml``. Forge itself sets this; consumer repos must
    enable explicitly because the default :data:`WIRING_SOURCES`
    glob list is forge-layout-specific.

    Args:
        repo_root: Git repo root.

    Returns:
        ``True`` when the marker is present and truthy; ``False``
        otherwise (including when ``pyproject.toml`` is missing or
        malformed).
    """
    return bool(_forge_step_config(repo_root, "cli_wiring").get("enabled"))


def step_agent_doc(repo_root: Path) -> StepResult:
    """Run ``verify-forge-agent-doc`` — keep a hand-maintained agent doc in sync.

    Gates the deterministic floor under a repo's agent-architecture document
    (coverage of every agent/skill + no dangling hook/CLI/skill references).
    Requires opt-in — ``[tool.forge.agent_doc] path = "..."`` — because most
    repos have no such doc; self-skips otherwise so they stay green.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code, or a skipped result when
        the consumer has not configured an agent doc.

    Raises:
        SystemExit: If ``verify-forge-agent-doc`` is not on PATH.
    """
    if not _forge_step_config(repo_root, "agent_doc").get("path"):
        return StepResult(
            name="agent_doc",
            passed=True,
            output="(no [tool.forge.agent_doc].path in pyproject.toml — skipped)",
            skipped=True,
        )
    require_cli("verify-forge-agent-doc", caller="forge-precommit")
    passed, output = _run(["verify-forge-agent-doc"], cwd=repo_root)
    return StepResult(name="agent_doc", passed=passed, output=output)


def _cfg_str_list(cfg: dict[str, object], key: str, default: list[str]) -> list[str]:
    """Return a ``[tool.forge.*]`` list-valued key narrowed to ``list[str]``.

    TOML values arrive typed as ``object``; this coerces a list-valued key
    to ``list[str]`` (stringifying items) and falls back to *default* when
    the key is absent or not a list — so a scalar like ``paths = "src"`` is
    ignored rather than iterated character-by-character.

    Args:
        cfg: A ``[tool.forge.<step>]`` subsection.
        key: The list-valued key to read.
        default: Fallback when the key is absent or not a list.

    Returns:
        The key's items as strings, or a copy of *default*.
    """
    value = cfg.get(key)
    if isinstance(value, list):
        return [str(item) for item in value]
    return list(default)


def step_doctest(repo_root: Path) -> StepResult:
    """Run ``pytest --doctest-modules`` over docstring examples (opt-in).

    Executes the ``>>>`` examples embedded in docstrings so they cannot
    rot silently — forge already enforces docstring presence (ruff D),
    Args/Returns accuracy (``verify_docstrings``), and coverage
    (``docstring_coverage``), but not example *execution*. Scans the roots
    from :func:`forge.config.resolve_tool_roots` (``[tool.forge.doctest].parts``
    or ``[tool.forge].source_dirs`` or smart auto-detect, plus ``paths`` /
    additions), skipping when none resolve. Non-blocking unless
    ``blocking = true``: pytest is slow and a false failure that refuses a
    commit trains ``--no-verify``.

    Opt-in only — runs when listed in ``[tool.forge.precommit] enable``
    (or ``--only``). When pytest output contains ``"no tests ran"`` (no
    docstring examples collected), the step is treated as a skip rather
    than a failure.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` for the doctest run; ``non_blocking`` is the
        inverse of ``[tool.forge.doctest] blocking``.

    Raises:
        SystemExit: If ``pytest`` is not on PATH.
    """
    blocking = _step_is_blocking(repo_root, "doctest", default=False)
    paths = config.resolve_tool_roots(repo_root, "doctest")
    if not paths:
        return StepResult(
            name="doctest",
            passed=True,
            output="(no source dirs detected — skipped)",
            skipped=True,
        )
    require_cli("pytest", caller="forge-precommit", extra="test")
    passed, output = _run(
        ["pytest", "--doctest-modules", "--doctest-continue-on-failure", "--", *paths],
        cwd=repo_root,
    )
    # pytest>=8 prints "no tests ran" when zero examples were collected
    # (exit 5) — a skip for an advisory doctest sweep, not a failure.
    if "no tests ran" in output:
        return StepResult(name="doctest", passed=True, output=output, skipped=True)
    return StepResult(
        name="doctest", passed=passed, output=output, non_blocking=not blocking
    )


def _typecheck_file_set(repo_root: Path) -> str:
    """Return the configured ``[tool.forge.typecheck].file_set`` mode.

    Args:
        repo_root: Git repo root.

    Returns:
        ``"roots"`` (the default) or ``"tracked"``.

    Raises:
        ValueError: On an unknown value — a typo must not silently fall
            back to the default.
    """
    value = str(_forge_step_config(repo_root, "typecheck").get("file_set", "roots"))
    if value not in ("roots", "tracked"):
        msg = (
            f"invalid [tool.forge.typecheck].file_set: {value!r} "
            "(want 'roots' or 'tracked')"
        )
        raise ValueError(msg)
    return value


def _typecheck_include_tests(repo_root: Path) -> bool:
    """Return whether typecheck scans test dirs alongside source dirs.

    Reads ``[tool.forge.typecheck].include_tests`` (default ``False``) and
    feeds :func:`forge.config.resolve_tool_roots`'s ``include_tests``, so
    ``source_dirs`` + ``test_dirs`` become the scan roots. Moot when
    ``[tool.forge.typecheck].parts`` is set — the named parts are then the
    roots; ``paths`` adds to either way.

    Args:
        repo_root: Git repo root.

    Returns:
        ``True`` when test dirs join the typecheck roots.
    """
    return bool(_forge_step_config(repo_root, "typecheck").get("include_tests", False))


#: What a per-subtree override may set. Anything else is the author's
#: mistake rather than a key to ignore: a misspelled override that silently
#: does nothing is the failure this issue is about — which is also why this
#: holds only what is actually applied, rather than everything that might
#: one day be useful.
OVERRIDE_KEYS: Final[frozenset[str]] = frozenset({"blocking"})


def _validate_overrides(repo_root: Path, *, blocking: bool) -> dict[str, bool]:
    """Check every subtree override's shape, before anything is selected.

    Separate from grouping so a malformed override is reported whatever else
    is wrong: validating while grouping means an empty selection reports
    first and the author meets the real mistake only after fixing something
    unrelated.

    Args:
        repo_root: Git repo root.
        blocking: The step's own blocking, the default each override's own
            value falls back to.

    Returns:
        The effective blocking per path prefix, empty when no override is
        configured.

    Raises:
        ConfigValueError: When the table, one of its sections, or a
            section's ``blocking`` is unusable.
    """
    table = _forge_step_config(repo_root, "typecheck").get("overrides")
    if table is None:
        return {}
    if not isinstance(table, dict):
        msg = (
            "[tool.forge.typecheck.overrides] must be a table keyed by path "
            'prefix, e.g. [tool.forge.typecheck.overrides."src/legacy"].'
        )
        raise ConfigValueError(msg)
    resolved: dict[str, bool] = {}
    for prefix, section in table.items():
        where = f'tool.forge.typecheck.overrides."{prefix}"'
        if any(ch in prefix for ch in "\r\n"):
            # The prefix is echoed into failure text that names the table to
            # fix. A line break in it would let the key forge a second line
            # of output, and no real path prefix contains one.
            msg = (
                f"[tool.forge.typecheck.overrides] has a prefix containing a "
                f"line break ({prefix!r}); a path prefix cannot contain one."
            )
            raise ConfigValueError(msg)
        if not isinstance(section, dict):
            msg = f"[{where}] must be a table of settings."
            raise ConfigValueError(msg)
        if unknown := sorted(set(section) - OVERRIDE_KEYS):
            msg = (
                f"[{where}] sets {', '.join(unknown)}, which an override "
                f"cannot change. An override may set: "
                f"{', '.join(sorted(OVERRIDE_KEYS))}."
            )
            raise ConfigValueError(msg)
        resolved[prefix] = parse_blocking(
            section.get("blocking"), default=blocking, where=where
        )
    return resolved


def _override_groups(
    repo_root: Path,
    files: tuple[str, ...],
    *,
    blocking: bool,
    warn_unused: bool,
) -> tuple[tuple[bool, tuple[str, ...]], ...]:
    """Group *files* by the effective blocking their subtree override sets.

    The checker reports one exit code per run, so files whose severity
    differs cannot share a run. Grouping by effective blocking keeps the
    number of runs to the number of distinct severities — one, unless an
    override actually changes it.

    Longest matching prefix wins and there is no cascade, so a file's
    severity is decided by exactly one override and can be read off the
    config without composing several.

    Args:
        repo_root: Git repo root.
        files: The selected files, repo-relative.
        blocking: The step's own blocking, used where no override matches.
        warn_unused: Whether to name a prefix that matched nothing. Only
            true where *files* is every candidate: in a diff run most
            overrides are untouched by the commit, so warning there would
            fire on nearly every commit and say nothing.

    Returns:
        One pair per distinct effective blocking: whether it blocks, and the
        files under it. A single pair when no override applies.

    Raises:
        ConfigValueError: When an override sets an unsupported key, or its
            blocking value is unusable.
    """
    table = _forge_step_config(repo_root, "typecheck").get("overrides")
    if not isinstance(table, dict) or not table:
        return ((blocking, files),)
    groups: dict[bool, list[str]] = {}
    matched: set[str] = set()
    for path in files:
        prefixes: list[str] = [
            pre for pre in table if path.startswith(pre.rstrip("/") + "/")
        ]
        best = max(prefixes, key=len) if prefixes else None
        effective = blocking
        if best is not None:
            matched.add(best)
            section = table[best]
            effective = parse_blocking(
                section.get("blocking"),
                default=blocking,
                where=f'tool.forge.typecheck.overrides."{best}"',
            )
        groups.setdefault(effective, []).append(path)
    if warn_unused:
        for unused in sorted(set(table) - matched):
            logger.warning(
                "[tool.forge.typecheck.overrides] prefix %r matched none of "
                "the files checked — it may be misspelled or outside the "
                "scan roots.",
                unused,
            )
    return tuple((block, tuple(paths)) for block, paths in sorted(groups.items()))


@dataclass(frozen=True)
class TypecheckSelection:
    """What the type checker will look at, and why it might be nothing.

    One answer for both callers that need the selection: the step that runs
    the checker and the ``--list-files`` reporter. Deriving it twice from
    the same knobs let a knob mean one thing to the step and another to the
    report of it.

    Attributes:
        paths: Files to check, or directories when *walks_dirs* is true.
        walks_dirs: Whether the checker walks directories itself. It decides
            the argv, and only explicit files can carry per-file exclusions.
        empty_reason: Why nothing was selected, in words the author can act
            on, or ``None`` when something was.
        empty_is_finding: Whether selecting nothing is a problem rather than
            an ordinary quiet run. Nothing to check because the roots
            resolved away is a configuration fault; nothing to check because
            this commit touched no Python is not.
        is_diff: Whether the selection is one commit's changes rather than
            every candidate file. A reader of the selection cannot otherwise
            tell the difference, and some warnings only make sense when
            everything was in view.
    """

    paths: tuple[str, ...]
    walks_dirs: bool
    empty_reason: str | None = None
    empty_is_finding: bool = False
    is_diff: bool = False


def resolve_typecheck_selection(repo_root: Path) -> TypecheckSelection:
    """Resolve what the type checker checks, as one linear narrowing.

    Each stage narrows the previous stage's output and reads only its own
    setting, so the knobs compose instead of cancelling: the roots come from
    the layout and its parts, the scope narrows them to a diff, and the file
    set decides whether the checker is handed files or directories. A diff
    always hands files, so ``file_set`` only matters in ``all`` scope.

    Args:
        repo_root: Git repo root.

    Returns:
        The selection, including why it is empty when it is.

    Raises:
        ValueError: When ``file_set`` is not ``"roots"`` or ``"tracked"``.
        ConfigValueError: When a path setting or part name it reads is
            unusable.
    """
    # Every setting this reads is validated before anything is computed from
    # them, so a malformed value is reported whatever else is also wrong.
    # Resolving first would mask a typo behind an empty-roots finding, and
    # the author would meet the typo only after fixing something else.
    file_set = _typecheck_file_set(repo_root)
    roots = config.resolve_tool_roots(
        repo_root, "typecheck", include_tests=_typecheck_include_tests(repo_root)
    )
    if not roots:
        return TypecheckSelection(
            paths=(),
            walks_dirs=True,
            empty_reason=(
                "the declared roots resolved to nothing — a root may be "
                "renamed, deleted, or outside the repo. Check "
                "[tool.forge].source_dirs and any parts or paths under "
                "[tool.forge.typecheck]"
            ),
            empty_is_finding=True,
        )
    if _resolve_scope(repo_root, "typecheck") == SCOPE_DIFF:
        # Excludes apply here as they already do to the tracked set: a path
        # the repo excludes is excluded however the step arrived at it.
        files = config.select_diff_files(repo_root, roots=roots, apply_exclude=True)
        return TypecheckSelection(
            paths=tuple(files),
            walks_dirs=False,
            empty_reason="no modified files under the roots",
            is_diff=True,
        )
    if file_set == "tracked":
        files = config.tracked_files_under_roots(repo_root, roots)
        return TypecheckSelection(
            paths=tuple(files),
            walks_dirs=False,
            empty_reason=(
                "no tracked Python files under the roots — they may all be "
                "excluded by [tool.forge].exclude"
            ),
            empty_is_finding=True,
        )
    return TypecheckSelection(paths=tuple(roots), walks_dirs=True)


def _file_set_for_step(repo_root: Path, step: str) -> list[str] | None:
    """Return the exact paths *step* would hand its tool, or ``None``.

    The inspectability half of ``forge-precommit --list-files``: resolves
    the step's file set without running anything. Only steps with a
    file-set concept implement this today (typecheck); every other step
    returns ``None``.

    Args:
        repo_root: Git repo root.
        step: Registry step name.

    Returns:
        Repo-relative paths (or, for directory-walking modes, the roots)
        the step would pass to its tool, or ``None`` when the step has no
        file-set selection.
    """
    if step != "typecheck":
        return None
    return list(resolve_typecheck_selection(repo_root).paths)


def step_typecheck(repo_root: Path) -> StepResult:
    """Run pyrefly over the resolved scope (opt-in).

    pyrefly is forge's type checker — same Astral model as ruff (single
    Rust binary, pyproject-native, reads/migrates ``[tool.mypy]`` config),
    so it slots into forge's existing toolchain with no Node runtime.
    Scope is ``all`` by default — the roots from
    :func:`forge.config.resolve_tool_roots` (``[tool.forge.typecheck].parts``
    or ``[tool.forge].source_dirs`` or smart auto-detect, plus
    ``[tool.forge].test_dirs`` when ``include_tests`` is true and ``parts``
    is unset, plus ``paths``) — and switchable to
    ``diff`` per ``[tool.forge.precommit]``,
    see :func:`_resolve_scope`. ``diff`` checks only the modified files
    *under those same roots* (unlike the sibling diff steps, which take the
    whole diff), so it always selects a subset of what ``all`` would check.
    The selection itself is :func:`resolve_typecheck_selection`.

    In ``all`` scope the file set is chosen by
    ``[tool.forge.typecheck].file_set``: ``"roots"`` (default) hands pyrefly
    the root *directories* and pyrefly walks them itself — gitignore,
    dot-directory handling and ``project_excludes`` are then pyrefly's, and
    forge's ``[tool.forge].exclude`` is not applied. ``"tracked"`` makes
    forge select the git-tracked files under the roots
    (:func:`forge.config.tracked_files_under_roots`) and pass them
    explicitly — gitignored paths are never selected and tracked files in
    dot-directories are included. Whenever pyrefly is handed explicit files
    (``tracked`` mode and ``diff`` scope) it ignores ``project_excludes``
    from ``pyrefly.toml``, and forge's ``[tool.forge].exclude`` applies
    instead.

    Files are checked in one pyrefly run per distinct effective ``blocking``
    (:func:`_override_groups`): a subtree override may change it, and a run
    reports one exit code. Non-blocking unless ``blocking = true`` (or
    ``"ci"`` in CI): a type-checker false positive that refuses a commit
    trains ``--no-verify``, so the gate is advisory by default.

    Opt-in only — runs when listed in ``[tool.forge.precommit] enable``.
    When opted in but ``pyrefly`` is absent, fails loudly (the consumer
    opted in and must install it) rather than silently passing.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring pyrefly's exit codes; ``non_blocking`` is
        the inverse of ``blocking``, or, when subtree overrides split the
        run, false if any failing group blocks. Skipped (passing) only when
        ``diff`` scope selected no modified files under the roots. A failing
        result with no pyrefly output reports a selection or configuration
        fault: roots that resolved to nothing, ``tracked`` mode with no
        tracked files left, an invalid ``file_set``, ``blocking``, part name
        or override, or overrides combined with ``file_set = "roots"``.

    Raises:
        SystemExit: If ``pyrefly`` is not on PATH.
    """
    # Read before anything else, and outside the guard below: a gate whose
    # own severity cannot be parsed fails closed, because the alternative is
    # choosing a severity the author did not write.
    try:
        blocking = _step_is_blocking(repo_root, "typecheck", default=False)
    except ConfigValueError as exc:
        return StepResult(name="typecheck", passed=False, output=str(exc))
    try:
        _validate_overrides(repo_root, blocking=blocking)
        selection = resolve_typecheck_selection(repo_root)
    except ValueError as exc:
        # A malformed value is the author's to fix, but it is still only as
        # severe as the step they configured: an advisory gate stays advisory.
        return StepResult(
            name="typecheck",
            passed=False,
            output=str(exc),
            non_blocking=not blocking,
        )
    if not selection.paths:
        # Selecting nothing used to read as a pass whatever the cause, so a
        # renamed root disabled the gate and the run stayed green. Only a
        # commit that touched nothing in scope is genuinely a quiet run.
        if not selection.empty_is_finding:
            return StepResult(
                name="typecheck",
                passed=True,
                output=f"({selection.empty_reason} — skipped)",
                skipped=True,
            )
        return StepResult(
            name="typecheck",
            passed=False,
            output=f"no files selected to check: {selection.empty_reason}.",
            non_blocking=not blocking,
        )
    require_cli("pyrefly", caller="forge-precommit", extra="typecheck")
    if selection.walks_dirs:
        # The checker walks the directories itself, so forge never sees which
        # file sits under which subtree and an override could not be applied.
        # Refused rather than ignored: silently dropping the override is the
        # failure mode this issue is about.
        if _forge_step_config(repo_root, "typecheck").get("overrides"):
            return StepResult(
                name="typecheck",
                passed=False,
                output=(
                    "[tool.forge.typecheck.overrides] needs the checker to be "
                    'handed files, not directories. Set file_set = "tracked" '
                    "or use diff scope."
                ),
                non_blocking=not blocking,
            )
        groups = ((blocking, selection.paths),)
    else:
        groups = _override_groups(
            repo_root,
            selection.paths,
            blocking=blocking,
            warn_unused=not selection.is_diff,
        )
    outputs: list[str] = []
    failed_blocking = False
    for group_blocking, group_paths in groups:
        ok, group_output = _run(["pyrefly", "check", "--", *group_paths], cwd=repo_root)
        if not ok:
            label = "blocking" if group_blocking else "advisory"
            outputs.append(
                f"[{label}]\n{group_output}" if len(groups) > 1 else group_output
            )
            failed_blocking = failed_blocking or group_blocking
    # One result carries one severity, so it reports the worst: a failure in
    # a blocking subtree fails the commit even when another subtree's failure
    # would only have advised.
    return StepResult(
        name="typecheck",
        passed=not outputs,
        output="\n".join(outputs),
        non_blocking=not failed_blocking,
    )


def step_doc_consistency(repo_root: Path) -> StepResult:
    """Run ``verify-forge-doc-consistency`` — doc claims vs repo state (opt-in).

    Checks the machine-checkable subset of documentation claims: every
    ``[project.scripts]`` CLI name appears in ``docs/cli-reference.md``.
    Opt-in via ``[tool.forge.precommit] enable``; non-blocking (doc drift
    is a warning, not grounds to refuse a commit).

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult`` mirroring the CLI exit code; always ``non_blocking``.

    Raises:
        SystemExit: If ``verify-forge-doc-consistency`` is not on PATH.
    """
    require_cli("verify-forge-doc-consistency", caller="forge-precommit")
    passed, output = _run(["verify-forge-doc-consistency"], cwd=repo_root)
    return StepResult(
        name="doc_consistency", passed=passed, output=output, non_blocking=True
    )


# Generators whose tracked doc is kept fresh non-blockingly by
# step_regen_docs (regenerate + re-stage when the commit feeds the doc,
# otherwise check and warn). Both docs have only opt-in drift gates
# (step_cli_reference_check, step_api_digest_check, off by default), so
# they stay here too — the non-blocking refresh is the always-on baseline,
# the gates the strict superset a repo can enable.
_REGEN_DOCS: tuple[tuple[str, str], ...] = tuple(
    (REGEN_COMMANDS[rel][0], rel) for rel in (API_DIGEST_DOC, CLI_REFERENCE_DOC)
)


def step_regen_docs(repo_root: Path) -> StepResult:
    """Keep the generated docs fresh: regenerate what the commit feeds.

    ``docs/api-digest.md`` and ``docs/cli-reference.md`` come from
    deterministic generators whose drift gates are opt-in, so by default
    they rely on this always-on refresh. Only docs that **already exist**
    are touched (sync, never bootstrap a surprise tracked file in a
    consumer repo), and nothing here ever refuses a commit except the one
    held case below.

    Each doc gets one output line saying what happened and why; the
    decision and the per-clone record of past builds (under ``.git/``)
    live in :mod:`forge.regen_docs`. A doc whose inputs are unchanged
    since its last successful build is skipped. One that needs a rebuild
    is regenerated and staged, the way the ruff step refreshes formatting,
    only when this commit feeds it — the doc is staged, a merge is in
    progress, or a staged path is one of its inputs. Otherwise it is only
    checked (``--check``, nothing written or staged): in sync, the build
    is recorded; out of date, the step warns and names the command to
    regenerate it in a commit of its own, so a commit never carries a
    generated file nothing in it changed. Checking costs one generator
    run per needed rebuild the commit does not feed; it is accepted
    because forge's own commits almost always feed both docs, and a
    consumer keeps a CLI reference rarely.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult``, ``non_blocking=True`` except in the one held case
        below; skipped when neither doc exists, when nothing needs a
        rebuild, or when unstaged changes are present (partial commit —
        the generators read the worktree, which then differs from what
        the commit records). ``passed`` is False when a generator errored,
        a checked doc is out of date, or the install is stale (declared
        console scripts absent from the install the cli-reference
        generator reads; renders WARN). When a stale regeneration would
        also drop CLI sections ``HEAD`` documents, the doc is not staged
        and the result blocks (:func:`_held_cli_reference`).

    Raises:
        SystemExit: If the running forge does not declare a needed
            ``forge-gen-*`` CLI.
    """
    targets = [(cli, rel) for cli, rel in _REGEN_DOCS if (repo_root / rel).exists()]
    if not targets:
        return StepResult(
            name="regen_docs",
            passed=True,
            output="(no generated docs present — skipped)",
            skipped=True,
        )
    # Partial-commit guard: generators read the WORKTREE, so with unstaged
    # changes present the regenerated docs would describe a tree state that
    # is not what this commit records (and auto-staging them would smuggle
    # that state in). Any non-empty unstaged diff is the signal — not a
    # staged-vs-dirty set comparison, which misses the `git add -p`
    # same-file case (#363). Skip; the next full-tree commit refreshes.
    if run_git("diff", "--name-only", cwd=repo_root, check=False).strip():
        return StepResult(
            name="regen_docs",
            passed=True,
            output=(
                "(unstaged changes present — partial commit; regeneration "
                "skipped so generated docs never capture a tree state the "
                "commit does not record)"
            ),
            skipped=True,
        )
    decisions, currents = regen_decisions(repo_root, targets)
    sections = [
        f"{d.rel}: {_REGEN_ACTION_LABEL[d.action]} — {d.reason}" for d in decisions
    ]
    if all(d.action == "skip" for d in decisions):
        return StepResult(
            name="regen_docs",
            passed=True,
            output="\n".join(sections),
            skipped=True,
        )
    checked = _check_docs(repo_root, [d for d in decisions if d.action == "check"])
    generated = _generate_docs(
        repo_root, [d for d in decisions if d.action == "generate"]
    )
    sections.extend([*checked.sections, *generated.sections])
    # Recorded only after a passing check or a successful generate +
    # re-stage: a failed, skipped or held doc keeps its old entry, so the
    # next commit retries it.
    record_regenerated(
        repo_root, [*checked.recordable, *generated.recordable], currents
    )
    return StepResult(
        name="regen_docs",
        passed=checked.passed and generated.passed,
        output="\n\n".join(sections),
        non_blocking=not generated.held,
    )


# The step-output verb for each regen_docs action.
_REGEN_ACTION_LABEL: dict[str, str] = {
    "skip": "skipped",
    "generate": "regenerated",
    "check": "checked only (this commit does not feed it)",
}


@dataclass(frozen=True)
class _RegenOutcome:
    """What one regen_docs pass (check or generate) produced.

    Attributes:
        passed: Every doc in the pass succeeded.
        recordable: Docs whose build may be recorded.
        sections: Output blocks for the step result.
        held: A cli-reference held out of the commit — the step blocks.
    """

    passed: bool
    recordable: list[str]
    sections: list[str]
    held: bool = False


def _check_docs(repo_root: Path, decisions: list[RegenDecision]) -> _RegenOutcome:
    """Verify, never write, the docs this commit needs rebuilt but does not feed.

    An out-of-date doc gets advice that depends on why: a CLI reference
    checked against a stale install (or whose help could not be captured)
    is not genuinely out of date — regenerating it from that install would
    drop sections — so the advice is to refresh the install, never to
    regenerate and commit.

    Args:
        repo_root: Git repo root.
        decisions: The ``"check"`` decisions.

    Returns:
        The outcome; in-sync docs are recordable.
    """
    passed = True
    recordable: list[str] = []
    sections: list[str] = []
    for d in decisions:
        ok, output = _run_gen_check(repo_root, d.rel)
        if ok:
            recordable.append(d.rel)
            sections.append(f"{d.rel} is in sync (checked, nothing written).")
            continue
        passed = False
        if d.rel == CLI_REFERENCE_DOC and (
            HELP_UNAVAILABLE_MARKER in output or missing_console_scripts(repo_root)
        ):
            advice = (
                f"⚠️ {d.rel} could not be checked against a healthy install — "
                "some CLI help is unavailable or declared console scripts are "
                "missing from it. Do not regenerate it from this install (that "
                "would drop sections); refresh the install "
                f"({install_refresh_hint(repo_root)}) and commit again."
            )
        else:
            advice = (
                f"⚠️ {d.rel} is out of date ({d.reason}); not regenerated because "
                f"nothing in this commit feeds it; run `{d.cli}` and commit it "
                "on its own."
            )
        detail = output.strip() or "(no output)"
        sections.append(f"{advice}\n$ {d.cli} --check\n{detail}")
    return _RegenOutcome(passed=passed, recordable=recordable, sections=sections)


def _generate_docs(repo_root: Path, decisions: list[RegenDecision]) -> _RegenOutcome:
    """Regenerate and stage the docs this commit feeds.

    Only docs whose generator succeeded are staged: a failed run (for the
    CLI reference, a help capture that failed) writes nothing, so the
    committed page keeps every section it had.

    Args:
        repo_root: Git repo root.
        decisions: The ``"generate"`` decisions.

    Returns:
        The outcome; built, staged and not-held docs are recordable.
    """
    if not decisions:
        return _RegenOutcome(passed=True, recordable=[], sections=[])
    sections: list[str] = []
    # Stale-install advisory: forge-gen-cli-reference discovers CLIs from
    # INSTALLED entry points, and the healing steps (auto_rebuild,
    # env_sync) self-skip non-interactively — so a commit adding a
    # [project.scripts] entry can regenerate the doc from stale metadata,
    # silently omitting the new CLI. Detect and WARN (detection only, no
    # auto-install — FOUNDATION §2); _held_cli_reference blocks only when
    # that stale regeneration would drop sections the branch documents.
    stale = (
        missing_console_scripts(repo_root)
        if any(d.rel == CLI_REFERENCE_DOC for d in decisions)
        else []
    )
    passed = not stale
    if stale:
        sections.append(
            "⚠️ install is stale — declared console script(s) absent "
            "from the install that docs/cli-reference.md is regenerated "
            f"from: {', '.join(stale)}. Refresh the install "
            f"({install_refresh_hint(repo_root)}) and re-commit to include them."
        )
    # Launched from the running install, never by PATH name: on a machine
    # with several forge checkouts the bare name can resolve to another
    # checkout's older generator, which rewrites the doc from stale
    # knowledge while this step reports success.
    built: list[str] = []
    for d in decisions:
        argv = forge_cli_argv(d.cli, caller="forge-precommit")
        ok, output = _run(argv, cwd=repo_root)
        passed = passed and ok
        if ok:
            built.append(d.rel)
        sections.append(f"$ {d.cli}\n{output.strip() or '(no output)'}")
        if not ok and not stale and HELP_UNAVAILABLE_MARKER in output:
            sections.append(
                f"⚠️ {d.rel} left untouched — some CLI help could not be "
                "captured, which usually means a stale install. Refresh the "
                f"install ({install_refresh_hint(repo_root)}) and commit again."
            )
    held = _held_cli_reference(repo_root, stale=bool(stale), built=built)
    recordable = [rel for rel in built if not (held and rel == CLI_REFERENCE_DOC)]
    restaged = stage_modified_paths(repo_root, recordable)
    if restaged:
        sections.append("Re-staged: " + ", ".join(restaged))
    if held:
        sections.append(held)
    return _RegenOutcome(
        passed=passed, recordable=recordable, sections=sections, held=bool(held)
    )


# The generator (forge-gen-cli-reference) owns this format: one `## <cli>`
# heading per console script, nothing after the name. A heading shape it
# does not emit would make the hold silently blind, so tests pin it.
_CLI_REFERENCE_HEADING_RE = re.compile(r"^## (\S+)\s*$", re.MULTILINE)


def _cli_reference_lost_sections(repo_root: Path) -> list[str]:
    """Return the CLI sections ``HEAD`` documents that the worktree doc lacks.

    Each documented CLI is one ``## <name>`` heading, so a heading present
    at ``HEAD`` and absent now is a CLI the regenerated doc stopped
    describing.

    Args:
        repo_root: Git repo root.

    Returns:
        Sorted lost CLI names; empty when ``HEAD`` has no such doc (a new
        file loses nothing) or the worktree copy cannot be read.
    """
    before = run_git("show", f"HEAD:{CLI_REFERENCE_DOC}", cwd=repo_root, check=False)
    try:
        after = (repo_root / CLI_REFERENCE_DOC).read_text(encoding="utf-8")
    except OSError:
        return []
    lost = set(_CLI_REFERENCE_HEADING_RE.findall(before)) - set(
        _CLI_REFERENCE_HEADING_RE.findall(after)
    )
    return sorted(lost)


def _held_cli_reference(repo_root: Path, *, stale: bool, built: list[str]) -> str:
    """Decide whether a stale-install cli-reference must be held back.

    A stale install regenerates the doc from whatever entry points it
    still has, so it can silently delete the sections of CLIs it lacks.
    Staging that would commit the deletion, so the doc is held out of the
    commit and the step blocks. The file itself is left exactly as the
    generator wrote it — restoring it would destroy what the author may
    want to inspect, and choosing between regenerating and restoring is
    theirs.

    Args:
        repo_root: Git repo root.
        stale: Whether the install is missing declared console scripts.
        built: Docs whose generator succeeded this run.

    Returns:
        The blocking message to append, or ``""`` when nothing is held.
    """
    if not stale or CLI_REFERENCE_DOC not in built:
        return ""
    lost = _cli_reference_lost_sections(repo_root)
    if not lost:
        return ""
    return (
        f"⛔ {CLI_REFERENCE_DOC} NOT staged — regenerated from a stale "
        f"install, it would drop {len(lost)} section(s) HEAD documents: "
        f"{', '.join(lost)}. The regenerated file is left modified in your "
        "worktree, unstaged; this step did not restore it. Refresh the "
        f"install ({install_refresh_hint(repo_root)}), regenerate the doc "
        f"(`forge-gen-cli-reference`), stage it (`git add {CLI_REFERENCE_DOC}`) "
        "and commit again; with the doc left unstaged this step treats the "
        "commit as partial and skips."
    )


def install_refresh_hint(repo_root: Path) -> str:
    """Name the command that refreshes this repo's install.

    Forge's own repo has one sanctioned bootstrap; a consumer installs
    forge however its own environment tooling does, so naming forge's
    script there would send the reader to a file that does not exist.

    Args:
        repo_root: Git repo root.

    Returns:
        A short command phrase for the remediation sentence.
    """
    if is_forge_repo(repo_root):
        return "`./dev/setup.sh`; an agent runs it itself, never hands it to the user"
    return "reinstall forge-scripts the way this repo installs it"


_VENDORED_DATA_DIR = "src/forge/data"
_VENDORED_MD = "src/forge/data/VENDORED.md"
_VENDORED_SHA_RE = re.compile(r"\*\*SHA-256:\*\*\s*`([0-9a-f]{64})`")
_VENDORED_HEADER_RE = re.compile(r"^##\s+(\S+)\s*$")


def _vendored_documented_hashes(repo_root: Path) -> dict[str, str]:
    """Parse ``VENDORED.md`` into a ``{filename: sha256}`` map.

    Each ``## <filename>`` section documents one vendored asset; the
    ``**SHA-256:** `<hash>``` line beneath it records its expected digest.

    Args:
        repo_root: Git repo root.

    Returns:
        Mapping of vendored filename to documented lowercase SHA-256; empty
        when ``VENDORED.md`` is absent.
    """
    md = repo_root / _VENDORED_MD
    if not md.exists():
        return {}
    hashes: dict[str, str] = {}
    current: str | None = None
    for line in md.read_text(encoding="utf-8").splitlines():
        header = _VENDORED_HEADER_RE.match(line)
        if header:
            current = header.group(1)
            continue
        sha = _VENDORED_SHA_RE.search(line)
        if sha and current:
            hashes[current] = sha.group(1)
    return hashes


def _sha256_file(path: Path) -> str:
    """Return *path*'s SHA-256 hex digest, read in 64 KiB chunks.

    Chunked so a multi-megabyte vendored bundle never loads whole into
    memory.

    Args:
        path: File to hash.

    Returns:
        Lowercase 64-character hex digest.
    """
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def step_vendored_integrity(repo_root: Path) -> StepResult:
    """Verify each vendored ``data/*.js`` blob matches its ``VENDORED.md`` hash.

    The large third-party bundles under ``src/forge/data/`` (Mermaid, the ELK
    layout) carry a documented provenance SHA-256 in ``VENDORED.md``, but
    nothing enforces it — a silently swapped or corrupted blob, or a stale
    ``VENDORED.md`` after a manual re-bundle, would pass unnoticed. This turns
    the documented hash into an enforced invariant: a mismatch, or a vendored
    ``*.js`` with no documented hash, **fails the commit**. An orphaned entry
    (documented but the file is gone) is a non-fatal note.

    Args:
        repo_root: Git repo root.

    Returns:
        ``StepResult``; skipped when nothing to verify, otherwise blocking on
        any hash mismatch or undocumented blob.
    """
    data_dir = repo_root / _VENDORED_DATA_DIR
    blobs = sorted(data_dir.glob("*.js")) if data_dir.is_dir() else []
    documented = _vendored_documented_hashes(repo_root)
    if not blobs or not documented:
        return StepResult(
            name="vendored_integrity",
            passed=True,
            output="(no vendored *.js + VENDORED.md to verify — skipped)",
            skipped=True,
        )
    problems: list[str] = []
    for blob in blobs:
        expected = documented.get(blob.name)
        if expected is None:
            problems.append(f"{blob.name}: no SHA-256 entry in VENDORED.md")
            continue
        actual = _sha256_file(blob)
        if actual != expected:
            problems.append(
                f"{blob.name}: SHA-256 mismatch\n"
                f"    expected {expected}\n    actual   {actual}"
            )
    present = {b.name for b in blobs}
    orphans = [name for name in sorted(documented) if name not in present]
    lines = [f"Verified {len(blobs)} vendored asset(s) against VENDORED.md."]
    if orphans:
        lines.append("Note (documented but absent): " + ", ".join(orphans))
    if problems:
        lines.append("FAIL:\n  " + "\n  ".join(problems))
    return StepResult(
        name="vendored_integrity",
        passed=not problems,
        output="\n".join(lines),
    )


def _changelog_blocking(repo_root: Path) -> bool:
    """Return whether the changelog steps block the commit (default yes).

    Args:
        repo_root: Git repo root.

    Returns:
        ``[tool.forge.changelog].blocking``, defaulting to ``True`` — a
        freshness/consistency gate that only warns defeats its purpose;
        ``blocking = false`` exists for staged adoption. In fragments
        mode it covers the whole fragment gate, not the bullet ceiling
        alone: structure, the one-fragment rule and version-shaped
        strings warn too. Assembly and tagging still refuse a fragment
        that cannot be read, so nothing reaches a release on a warning.
    """
    return _step_is_blocking(repo_root, "changelog", default=True)


def _tag_only_on_base(repo_root: Path, tag: str, base_branch: str) -> bool:
    """Return whether *tag* is reachable from the base branch but not HEAD.

    The stale-branch signature for ``changelog_version``: the branch is
    merely behind a base that has been tagged since — nothing the author
    staged is wrong, and only a base merge can make the check pass.

    Args:
        repo_root: Git repo root.
        tag: The latest ``v*`` tag.
        base_branch: Configured base-branch name.

    Returns:
        True for the stale-branch case; False otherwise (including when
        the base ref cannot be resolved).
    """
    base_ref = resolve_base_branch_ref(repo_root, base_branch)
    if base_ref is None:
        return False
    return is_ancestor(repo_root, tag, base_ref) and not is_ancestor(
        repo_root, tag, "HEAD"
    )


def _added_fragment_body(repo_root: Path, added: list[str]) -> str | None:
    """Return the body of the one fragment this branch adds, or ``None``.

    Parsed once for both brevity checks below, from the index, because
    the index is what a commit carries. ``None`` unless the branch adds
    exactly one *valid* fragment: a length judgement on an entry that
    does not parse would bury the error that matters, and the scope is
    deliberately the added fragment alone — a long bullet already on the
    base branch must not start refusing every later commit, and no
    release or assembly path reads this.

    Args:
        repo_root: Repository root directory.
        added: Fragment paths the branch adds, relative to the root.

    Returns:
        The fragment body, or ``None``.
    """
    if len(added) != 1:
        return None
    # The index is what a commit carries, so the index copy is judged: a
    # bullet staged long and then shortened on disk must still refuse.
    # Every path branch_added_fragments reports has an index entry — an
    # untracked file never appears in its worktree diff — so there is no
    # disk copy to fall back to.
    # An intent-to-add entry is the exception: reported as added, empty
    # blob, so it parses as errors here. forge-commit stages the named
    # files properly, which turns it into a real blob before the commit.
    fragment, errors = staged_fragment(repo_root, added[0])
    if fragment is None or errors:
        return None
    return fragment.body


def _fragment_brevity_advisory(body: str | None) -> str:
    """Return a brevity advisory for this branch's fragment, or "".

    Appended to the gate's own output rather than failing it: over the
    ceiling the entry is still an entry, and the question is worth asking
    while it is cheap to cut.

    Args:
        body: The added fragment's body, or ``None``.

    Returns:
        A newline-prefixed advisory, or an empty string.
    """
    note = verbose_entry_note(body) if body else None
    return f"\n{note}" if note else ""


def _fragment_brevity_errors(body: str | None) -> list[str]:
    """Return the gate's refusal when a bullet has become prose, or [].

    The checkable half of the brevity rule, so it may refuse where the
    advisory may not: a bullet past twice its ceiling is prose whatever
    it says, and the cut is always available.

    Args:
        body: The added fragment's body, or ``None``.

    Returns:
        A one-item list carrying the refusal, or an empty list.
    """
    refusal = overlong_bullet_refusal(body) if body else None
    return [refusal] if refusal else []


def _changelog_version_skip_gate(repo_root: Path) -> StepResult | None:
    """Check all skip conditions for changelog_version step.

    Returns a complete StepResult to exit early, or None to continue
    with the main tag/stranded-entries validation logic.

    Args:
        repo_root: Git repo root.

    Returns:
        A StepResult to skip/fragment-gate the step, or None to continue.
    """
    name = "changelog_version"
    changelog = repo_root / "CHANGELOG.md"
    if not changelog.exists():
        return StepResult(
            name=name, passed=True, output="No CHANGELOG.md — skipped.", skipped=True
        )
    if _forge_step_config(repo_root, "changelog").get("mode") == "fragments":
        # Fragment mode: CHANGELOG.md is an OUTPUT of release, never an
        # input — no declared-version/stranded checks apply. The step
        # becomes the FRAGMENT GATE instead of a bare skip: every
        # pending fragment must parse (name, type, bump level) and carry
        # no version-shaped string, and the branch adds at most ONE
        # fragment (one unique file per PR; several bullets go in it).
        errors = check_pending_fragments(repo_root)
        base_ref = resolve_pr_base_ref(
            repo_root, config.load_config(repo_root).base_branch
        )
        added = branch_added_fragments(repo_root, base_ref=base_ref)
        if len(added) > 1:
            # Never phrase the remedy as merging the fragments: on a
            # stacked branch one of them is another PR's authored entry,
            # and "merge them" once led the fixer to propose deleting it.
            errors.append(
                f"{len(added)} fragments added since this branch's base "
                f"({', '.join(added)}) — a PR carries ONE fragment. If this "
                "PR is stacked on an unmerged PR, the parent's fragment is "
                "not yours: leave it and retarget or wait for the parent to "
                "merge. On a stacked branch whose PR does not exist yet, "
                "pass the real base explicitly — `forge-commit --base "
                "origin/<parent-branch> -m ... <files>` sets "
                "FORGE_PR_BASE_REF for the gate — or move your own bullets "
                "into a single <slug>.<type>.md (strongest bump level wins; "
                "the slug names the change, not the category — "
                "`fixes.fixed.md` collides with another PR's)."
            )
        body = _added_fragment_body(repo_root, added)
        errors.extend(_fragment_brevity_errors(body))
        advisory = _fragment_brevity_advisory(body)
        return StepResult(
            name=name,
            passed=not errors,
            output=(
                f"Fragment mode — validated pending changelog.d/ fragments "
                f"against base {base_ref or 'unresolved'}; branch adds "
                f"{len(added)} ({', '.join(added) or 'none'}) "
                "(CHANGELOG.md is assembled at release, never read as a "
                "version signal)." + advisory
                if not errors
                else "Fragment mode — changelog.d/ fragment(s) refused:\n"
                + "\n".join(errors)
            ),
            non_blocking=not _changelog_blocking(repo_root),
        )
    return None


def step_changelog_version(repo_root: Path) -> StepResult:
    """Gate ``CHANGELOG.md`` release headings against git tags (opt-in).

    The single-track declared-version invariant from
    ``docs/consumer-release.md`` "Changelog convention", enforced between
    releases rather than only at ``forge-release`` cut time: every ``##``
    heading is a recognized version, headings strictly decrease, the
    latest ``v*`` tag has an entry, the top heading is never behind the
    latest tag, and — on a feature branch — no entries gained under an
    already-released heading since the merge base (the stranded-entries
    race: a tag cut under an open PR leaves its bullets attributed to a
    release that does not contain the code, with no merge conflict to
    signal it) and none lost from one either (released history is
    immutable; a deletion under a tagged heading erases shipped content
    silently — see :func:`forge.changelog.released_deleted_versions`).
    Both checks are suppressed while a merge is in progress
    (``MERGE_HEAD`` present): mid-merge, the merge-base is the stale fork
    point, so the base's own entries would be misattributed to the
    branch; the structural checks still run.

    The gate compares against the **live** latest tag in every context:
    tags are refreshed best-effort before reading (CI included — a
    ``pull_request`` checkout may carry none), and branch resolution
    routes through :func:`forge.git_utils.resolve_current_branch`, so
    the stranded check stays live on a detached CI ``pull_request``
    checkout (``GITHUB_HEAD_REF``). Run as a required PR status check
    paired with branch protection's "require branches to be up to date
    before merging", it re-evaluates as the base advances — catching
    the stale-but-green stranding race pre-merge (recipe:
    ``forge-docs/ci-recipe.md``).

    Self-skips when there is no root ``CHANGELOG.md``. In fragments mode
    it becomes the fragment gate instead of skipping.

    Args:
        repo_root: Git repo root.

    Returns:
        StepResult; blocking unless ``[tool.forge.changelog].blocking``
        is ``false``.
    """
    skip_result = _changelog_version_skip_gate(repo_root)
    if skip_result is not None:
        return skip_result
    name = "changelog_version"
    cfg = config.load_config(repo_root)
    changelog = repo_root / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    # The gate's reference point is the live latest tag: a stale local
    # tag set wrongly accepts a behind-the-tag heading, and a CI
    # pull_request checkout may carry no tags at all — so the refresh
    # runs everywhere, degradations surfacing as notes.
    notes = fetch_tags_best_effort(repo_root)
    latest = latest_v_tag(repo_root)
    if latest is None:
        notes.append(
            "Note: no `v*` tag visible — structural checks only; the "
            "behind-tag and stranded-entries checks have no reference tag."
        )
    findings = changelog_version_findings(text, latest)
    resolved = resolve_current_branch(repo_root)
    current = resolved[0] if resolved is not None else ""
    if current and current != cfg.base_branch:
        if merge_in_progress(repo_root):
            # Mid-merge HEAD predates the merge commit, so the merge-base is
            # the stale fork point and every entry the base contributes would
            # appear as HEAD-gained (or lost). Skip only the stranded and
            # deleted-entries checks — the merge commit's own run and CI
            # validate the settled state.
            notes.append(
                "Note: merge in progress — stranded-entries and "
                "deleted-entries checks skipped (validated at the merge "
                "commit and by CI)."
            )
        else:
            merge_base = merge_base_with_head(repo_root, cfg.base_branch)
            if merge_base:
                # Old-side contents at the merge base; empty when the file
                # didn't exist there (new CHANGELOG) — skip: with no prior
                # state, "added after the tag" is undeterminable, and the
                # structural checks above still validate the headings.
                old_text = run_git(
                    "show",
                    f"{merge_base}:CHANGELOG.md",
                    cwd=repo_root,
                    check=False,
                )
                if old_text:
                    findings.extend(
                        f"Entries added under released heading {version} (not "
                        f"ahead of latest tag {latest}) — stranded; run "
                        "`forge-changelog restrand` (mechanical repair — "
                        "moves them under the next open `## vX.Y.Z` heading "
                        "and stages the result)."
                        for version in stranded_added_versions(old_text, text, latest)
                    )
                    findings.extend(
                        f"Entries deleted from released section {version} (at "
                        f"or below latest tag {latest}) — released history is "
                        "immutable; restore the removed lines."
                        for version in released_deleted_versions(old_text, text, latest)
                    )
    # Stale-branch trap: when the failing findings are tag-shaped AND the
    # tag lives on the base but not on HEAD, the branch is merely behind —
    # no staged change can fix it, and the intuitive escapes (hand-added
    # headings read as edits to released sections; [no-version] is
    # branch-durable) are rejected by this same gate. Name the one real cure.
    tag_shaped = latest is not None and any(
        f"{latest} has no" in f or "behind the latest tag" in f for f in findings
    )
    if (
        tag_shaped
        and latest is not None
        and _tag_only_on_base(repo_root, latest, cfg.base_branch)
    ):
        findings.append(
            f"Stale branch: tag {latest} exists on the base branch "
            f"'{cfg.base_branch}' but not on this branch — no commit can "
            "pass until the base is merged in. Cure: "
            f"`forge-update-branch --base {cfg.base_branch}` (never rebase; it "
            "checkpoints a dirty tree itself). "
            "Hand-adding the missing headings or a [no-version] marker "
            "will not work — both are rejected by this gate."
        )
    return StepResult(
        name=name,
        passed=not findings,
        output="\n".join(
            (findings or ["CHANGELOG release headings consistent with tags."]) + notes
        ),
        non_blocking=not _changelog_blocking(repo_root),
    )


def _changelog_updated_skip_gate(
    repo_root: Path, cfg: config.ForgeConfig
) -> StepResult | None:
    """Check all skip conditions for changelog_updated step.

    Returns a complete StepResult to exit early, or None to continue
    with the changelog-freshness validation logic.

    Args:
        repo_root: Git repo root.
        cfg: Loaded forge configuration.

    Returns:
        A StepResult to skip/defer the step, or None to continue.
    """
    name = "changelog_updated"
    changelog = repo_root / "CHANGELOG.md"
    if not changelog.exists():
        return StepResult(
            name=name, passed=True, output="No CHANGELOG.md — skipped.", skipped=True
        )
    resolved = resolve_current_branch(repo_root)
    current = resolved[0] if resolved is not None else ""
    if not current or current == cfg.base_branch:
        return StepResult(
            name=name,
            passed=True,
            output=(
                "Per-PR guard — base branch, or detached HEAD with no "
                "GITHUB_HEAD_REF; skipped."
            ),
            skipped=True,
        )
    signal = wants_no_version(repo_root)
    if signal is not None:
        return StepResult(
            name=name,
            passed=True,
            output=f"no-version opt-out — {signal}; skipped.",
            skipped=True,
        )
    step_cfg = _forge_step_config(repo_root, "changelog")
    enforce = bool(step_cfg.get("precommit_enforce", True))
    if not enforce and not is_ci():
        output = (
            "Deferred mode ([tool.forge.changelog].precommit_enforce = "
            "false) — no entry required yet; write the CHANGELOG bullet "
            "at PR wrap-up (just before merge). CI's changelog check "
            "stays red until then by design."
        )
        if not _changelog_blocking(repo_root):
            # Deferred mode's guarantee is CI staying red until the entry
            # lands; blocking=false degrades that failure to a WARN, so
            # the guarantee silently stops holding — surface it.
            output += (
                "\n⚠️  blocking = false too: CI's deferred check is only a "
                "WARN, so the red-until-wrap-up guarantee does NOT hold — "
                "set [tool.forge.changelog].blocking = true."
            )
        return StepResult(
            name=name,
            passed=True,
            output=output,
            skipped=True,
        )
    return None


def _changelog_triggers(
    files: list[str],
    require: tuple[str, ...],
    exempt: tuple[str, ...],
) -> list[str]:
    """Return changed files that require a changelog entry.

    Changelog artifacts themselves (``CHANGELOG.md``, ``changelog.d/``
    fragments) never trigger; ``require`` narrows to matching prefixes,
    otherwise ``exempt`` prefixes are excluded.

    Args:
        files: Changed files from the diff.
        require: Paths that require changelog entries.
        exempt: Paths exempt from requiring entries.

    Returns:
        The triggering subset of *files*, order preserved.
    """
    return [
        path
        for path in files
        if path != "CHANGELOG.md"
        and not path.startswith(f"{FRAGMENTS_DIR}/")
        and (
            (require and path.startswith(require))
            or not (exempt and path.startswith(exempt))
        )
    ]


def _handle_fragment_mode(
    repo_root: Path,
    files: list[str],
    require: tuple[str, ...],
    exempt: tuple[str, ...],
) -> StepResult:
    """Handle fragment-mode changelog validation.

    A trigger is any change in *files*, staged or not; the fragment that
    answers it must be committed or staged.

    Args:
        repo_root: Git repo root.
        files: Changed files from the diff.
        require: Paths that require changelog entries.
        exempt: Paths exempt from requiring entries.

    Returns:
        StepResult for the changelog_updated step.
    """
    name = "changelog_updated"
    triggers = _changelog_triggers(files, require, exempt)
    # Only a committed or staged fragment counts: one that exists only in
    # the working tree is not in the commit this gate guards, so counting
    # it would pass a commit that ships without its fragment. Whether
    # an unstaged fragment belongs to this work is the author's call, so
    # it is named below, never silently counted.
    fragment_prefix = f"{FRAGMENTS_DIR}/"
    in_commit = get_modified_files(
        suffix="",
        prefix=fragment_prefix,
        repo_root=repo_root,
        base_branch=config.load_config(repo_root).base_branch,
        include_unstaged=False,
    )
    has_fragment = bool(in_commit)
    if triggers and not has_fragment:
        blocking = _changelog_blocking(repo_root)
        not_staged = sorted(
            {p for p in files if p.startswith(fragment_prefix)}.union(
                get_untracked_files(
                    suffix="", prefix=fragment_prefix, repo_root=repo_root
                )
            )
            - set(in_commit)
        )
        unstaged_note = (
            f"\nNot staged, so not counted: {config.summarize_paths(not_staged)}"
            " — stage the one that belongs to this change."
            if not_staged
            else ""
        )
        return StepResult(
            name=name,
            passed=False,
            output=(
                f"{len(triggers)} changed file(s) require a changelog "
                f"fragment (first: {triggers[0]}). The fragment is the PR "
                "author's to write — the main agent, before this commit; "
                "anything that commits on the author's behalf reports this "
                "gate and stops instead of authoring one, because slug, type "
                f"and bump level choose the released version. Add "
                f"{FRAGMENTS_DIR}/<slug>.<type>.md "
                "with a 'bump: patch|minor|major' first line, then '- ' "
                "bullets, "
                "and include it in the commit "
                "(docs/consumer-release.md, fragments mode). "
                "No-version opt-outs apply unchanged." + unstaged_note
            ),
            non_blocking=not blocking,
        )
    frag_errors = check_pending_fragments(repo_root)
    # The commit carries the index, not the disk: a staged copy that
    # differs from the file on disk is validated as staged too.
    frag_errors += [
        f"{err} (staged copy)"
        for err in check_staged_fragments(repo_root, in_commit)
        if err not in frag_errors
    ]
    if frag_errors:
        return StepResult(
            name=name,
            passed=False,
            output="Invalid changelog.d/ fragment(s):\n" + "\n".join(frag_errors),
            non_blocking=not _changelog_blocking(repo_root),
        )
    return StepResult(
        name=name,
        passed=True,
        output=(
            "Changelog fragment present alongside the change set."
            if triggers
            else "No changelog-requiring changes."
        ),
    )


def _handle_standard_mode(
    repo_root: Path,
    files: list[str],
    *,
    enforce: bool,
    require: tuple[str, ...],
    exempt: tuple[str, ...],
) -> StepResult:
    """Handle standard-mode changelog validation.

    Args:
        repo_root: Git repo root.
        files: Changed files from the diff.
        enforce: Whether precommit enforcement is enabled.
        require: Paths that require changelog entries.
        exempt: Paths exempt from requiring entries.

    Returns:
        StepResult for the changelog_updated step.
    """
    name = "changelog_updated"
    triggers = _changelog_triggers(files, require, exempt)
    if triggers and "CHANGELOG.md" not in files:
        if enforce:
            output = (
                f"{len(triggers)} changed file(s) require a CHANGELOG.md entry "
                f"(first: {triggers[0]}). Add a bullet under the top "
                "`## vX.Y.Z` heading (docs/consumer-release.md). For a "
                "genuine no-version change, opt out with NO_VERSION=1 "
                "(local), a `no-version` branch token, or a [no-version] "
                "commit tag (CI-durable)."
            )
        else:
            output = (
                f"{len(triggers)} changed file(s) and no CHANGELOG.md entry "
                "yet — deferred mode: the bullet is written at wrap-up, just "
                "before merge. Add it now to turn this check green (or use a "
                "no-version opt-out). A red result earlier in the PR is "
                "expected."
            )
        blocking = _changelog_blocking(repo_root)
        if not enforce and not blocking:
            output += (
                "\n⚠️  blocking = false too: this failure is only a WARN, so "
                "the red-until-wrap-up guarantee does NOT hold — set "
                "[tool.forge.changelog].blocking = true."
            )
        return StepResult(
            name=name,
            passed=False,
            output=output,
            non_blocking=not blocking,
        )
    return StepResult(
        name=name,
        passed=True,
        output=(
            "CHANGELOG.md updated alongside the change set."
            if triggers
            else "No changelog-requiring changes."
        ),
    )


def step_changelog_updated(repo_root: Path) -> StepResult:
    """Require a changelog entry alongside code changes (opt-in).

    The per-PR freshness rule from ``docs/consumer-release.md``: every
    change with a user-facing effect adds its bullet in the same PR, so
    the changelog stays release-ready. Fails when the change set (branch
    commits + staged + unstaged vs the base branch) touches a
    changelog-requiring path but not ``CHANGELOG.md``.

    Path policy: ``[tool.forge.changelog].require_paths`` prefixes always
    require an entry (checked first), ``exempt_paths`` prefixes never do,
    everything else requires one. Timing policy:
    ``[tool.forge.changelog].precommit_enforce`` (default ``True``) gates
    every local commit; when ``False`` (deferred mode) local runs — human
    or agent — self-skip and the entry is written at PR wrap-up, while
    genuine CI keeps failing (with an expected-until-wrap-up message) so
    the entry cannot be forgotten — provided ``[tool.forge.changelog].blocking``
    stays ``True``; with both ``False`` the CI failure degrades to a
    non-blocking WARN and that guarantee no longer holds, so both the
    local skip notice and the CI output carry an explicit caveat pointing
    back at ``blocking = True``. Gated on ``is_ci()`` — NOT
    ``is_non_interactive()``: agent-driven local commits are the primary
    audience of the deferred skip and have a non-tty stdin (same
    reasoning as :func:`step_changelog_version`'s tag-fetch gate). The
    no-version opt-out
    (:func:`forge.changelog.wants_no_version`) skips the gate on any of
    three signals: a truthy ``NO_VERSION`` / ``SKIP_CHANGELOG_CHECK``
    env var (local-only — absent in CI), a delimited ``no-version``
    token in the branch name, or a ``[no-version]`` tag in a commit
    message over ``<base>..HEAD`` (the two CI-durable forms). Self-skips
    without a root ``CHANGELOG.md`` and on the base branch or a detached
    HEAD with no ``GITHUB_HEAD_REF`` (it is a per-PR guard; branch
    resolution via :func:`forge.git_utils.resolve_current_branch` keeps
    the gate live on CI ``pull_request`` checkouts).

    Args:
        repo_root: Git repo root.

    Returns:
        StepResult; blocking unless ``[tool.forge.changelog].blocking``
        is ``false``.
    """
    cfg = config.load_config(repo_root)
    skip_result = _changelog_updated_skip_gate(repo_root, cfg)
    if skip_result is not None:
        return skip_result
    step_cfg = _forge_step_config(repo_root, "changelog")
    exempt = tuple(_cfg_str_list(step_cfg, "exempt_paths", []))
    require = tuple(_cfg_str_list(step_cfg, "require_paths", []))
    fragments_mode = step_cfg.get("mode") == "fragments"
    # drop_deleted=False: a deleted file is still a change that may require
    # a changelog entry — the default would silently exempt deletions.
    files = config.select_diff_files(repo_root, suffix="", drop_deleted=False)
    if fragments_mode:
        return _handle_fragment_mode(repo_root, files, require, exempt)
    enforce = bool(step_cfg.get("precommit_enforce", True))
    return _handle_standard_mode(
        repo_root, files, enforce=enforce, require=require, exempt=exempt
    )


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def _write_log(repo_root: Path, result: StepResult) -> None:
    """Persist *result*'s output to ``code_health/<name>.log``.

    Thin wrapper over ``git_utils.write_step_log`` so every step writes
    via the shared helper.

    Args:
        repo_root: Git repo root.
        result: Step outcome to log.
    """
    write_step_log(repo_root, result.name, result.output)


def _step_marker(result: StepResult) -> str:
    """Return *result*'s bare status marker (``SKIP``/``PASS``/``WARN``/``FAIL``).

    The one canonical home of the marker mapping — the colored progress
    line and the timing log both render from it.

    Args:
        result: Step outcome.

    Returns:
        The marker string, without color codes.
    """
    if result.skipped:
        return "SKIP"
    if result.passed:
        return "PASS"
    if result.non_blocking:
        return "WARN"
    return "FAIL"


_MARKER_COLORS = {"SKIP": "", "PASS": GREEN, "WARN": YELLOW, "FAIL": RED}


def _print_step_line(result: StepResult) -> None:
    """Print a one-line status for *result* (SKIP/PASS/WARN/FAIL).

    Non-blocking failures render as ``WARN`` in yellow — visibly distinct
    from blocking ``FAIL`` so the contributor can tell at a glance that
    the commit is not blocked.

    Args:
        result: Step outcome.
    """
    marker = _step_marker(result)
    color = _MARKER_COLORS[marker]
    emit(f"{result.name:<24} {color}{marker}{NC}  {result.elapsed_s:.1f}s")


def _format_timing_log(results: list[StepResult]) -> str:
    """Render the per-step timing report for ``code_health/precommit_timing.log``.

    One line per step (name, elapsed seconds, marker) plus a total, so an
    operator can see which step costs a slow commit without stopwatching
    each one by hand.

    Args:
        results: All step outcomes from a run, in execution order.

    Returns:
        The full log body.
    """
    lines = ["forge-precommit per-step timing (newest run overwrites)", ""]
    lines += [f"{r.name:<28} {r.elapsed_s:>7.1f}s  {_step_marker(r)}" for r in results]
    total = sum(r.elapsed_s for r in results)
    lines += ["", f"{'total':<28} {total:>7.1f}s"]
    return "\n".join(lines)


# One step row of :func:`_format_timing_log`; the total row carries no marker.
_TIMING_ROW_RE = re.compile(
    r"^(?P<name>\S+)\s+[\d.]+s\s+(?P<marker>SKIP|PASS|WARN|FAIL)\s*$"
)


def timing_markers(text: str) -> dict[str, str]:
    """Return each step's marker from a ``precommit_timing.log`` body.

    The reader beside :func:`_format_timing_log`, so the row shape has one
    home; the stamp, header and total lines are skipped.

    Args:
        text: The timing log's contents.

    Returns:
        Step name → ``SKIP`` / ``PASS`` / ``WARN`` / ``FAIL``, in run order.
    """
    return {
        match.group("name"): match.group("marker")
        for line in text.splitlines()
        if (match := _TIMING_ROW_RE.match(line.strip()))
    }


# Ordered registry — the single source of truth for which steps exist,
# their run order, and which are on by default. Opt-in steps
# (default_on=False) run only when named in [tool.forge.precommit].enable
# or --only. auto_rebuild runs first (heals a stale install before env_sync
# would block on it); env_sync is the fast freshness gate; regen_docs and ruff
# follow because they mutate + re-stage files before any validator sees the
# diff (regen_docs refreshes generated docs, ruff reformats source).
_STEP_REGISTRY: tuple[StepDef, ...] = (
    StepDef("auto_rebuild", step_auto_rebuild, checks_files=False),
    StepDef("env_sync", step_env_sync, checks_files=False),
    StepDef("regen_docs", step_regen_docs, reads_index=True),
    StepDef("ruff", step_ruff),
    StepDef("docstring_verification", step_docstrings),
    StepDef("docstring_coverage", step_docstring_coverage),
    StepDef("test_naming_check", step_test_naming),
    StepDef("repo_structure_check", step_repo_structure),
    StepDef("intake_check", step_intake_check),
    StepDef("cli_wiring", step_cli_wiring),
    StepDef("agent_doc", step_agent_doc),
    StepDef("agent_word_cap", step_agent_word_cap, default_on=False),
    StepDef(
        "agent_design_check",
        step_agent_design_check,
        default_on=False,
        reads_index=True,
    ),
    StepDef("commit_types_parity", step_commit_types_parity),
    StepDef("config_doc_check", step_config_doc_check),
    StepDef("vendored_integrity", step_vendored_integrity),
    StepDef("pip_audit", step_pip_audit),
    StepDef("cve_usage", step_cve_usage),
    StepDef("workflow_injection", step_workflow_injection, default_on=False),
    StepDef("doctest", step_doctest, default_on=False),
    StepDef("typecheck", step_typecheck, default_on=False),
    StepDef("doc_consistency", step_doc_consistency, default_on=False),
    StepDef("c4", step_c4, default_on=False),
    StepDef("api_digest_check", step_api_digest_check, default_on=False),
    StepDef(
        "cli_reference_check",
        step_cli_reference_check,
        default_on=False,
    ),
    StepDef(
        "foundation_md_check",
        step_foundation_md_check,
        default_on=False,
    ),
    StepDef("design_gate", step_design_gate, default_on=False),
    StepDef("design_requirements", step_design_requirements, default_on=False),
    StepDef(
        "design_records",
        step_design_records,
        default_on=False,
        reads_index=True,
    ),
    StepDef(
        "changelog_version",
        step_changelog_version,
        default_on=False,
        reads_index=True,
    ),
    StepDef(
        "changelog_updated",
        step_changelog_updated,
        default_on=False,
        reads_index=True,
    ),
)

_DEFAULT_ON: frozenset[str] = frozenset(d.name for d in _STEP_REGISTRY if d.default_on)


def _validate_step_names(names: Sequence[str]) -> None:
    """Raise ``ValueError`` listing any *names* that are not registered steps.

    Args:
        names: Step names referenced by config or CLI flags.

    Raises:
        ValueError: When one or more names are unknown; the message names
            the offenders and lists every valid step.
    """
    unknown = sorted(set(names) - {d.name for d in _STEP_REGISTRY})
    if unknown:
        valid = ", ".join(d.name for d in _STEP_REGISTRY)
        msg = f"unknown step name(s): {unknown}. Valid names: {valid}"
        raise ValueError(msg)


def resolve_steps(
    repo_root: Path,
    *,
    skip: Sequence[str] = (),
    only: Sequence[str] = (),
) -> list[StepDef]:
    """Resolve which steps to run, in registry order.

    ``--only`` selects the base set (those steps instead of the defaults);
    otherwise the base set is the default-on steps plus
    ``[tool.forge.precommit] enable``, minus ``[tool.forge.precommit]
    disable``. ``skip`` then subtracts from **either** base — so
    ``--only X --skip X`` runs nothing, and ``--skip`` is never silently
    ignored. An explicit exclusion wins: ``disable`` / ``skip`` beat
    ``enable`` when a name appears in both. Every referenced name is
    validated against the registry; an unknown name raises ``ValueError``
    so the caller prints one clean message instead of leaking a traceback
    on a config typo.

    Args:
        repo_root: Git repo root.
        skip: Step names to force-skip for this run (CLI ``--skip``).
        only: When non-empty, the exact set of steps to run (CLI ``--only``).

    Returns:
        The selected ``StepDef`` entries in registry order.

    Raises:
        ValueError: When any referenced name is not a registered step.
    """
    enable, disable = config.precommit_step_lists(repo_root)
    _validate_step_names([*enable, *disable, *skip, *only])
    base = set(only) if only else (_DEFAULT_ON | set(enable)) - set(disable)
    chosen = base - set(skip)
    return [d for d in _STEP_REGISTRY if d.name in chosen]


# Steps that take their files from git — the tracked set, or the diff
# against the base — and so never see a file until it is added: the
# scopes in which each is blind, and what an untracked file then is to
# it. Left out because they do read untracked files: ruff and typecheck in
# ``all`` scope (their roots go to a tool that walks the disk) and
# repo_structure_check. ``changelog_updated`` always reads the diff, so
# it is blind whatever the scope setting says; the fragment a changelog
# check skips is still format-validated on disk, so it is "not counted",
# not unchecked.
_UNTRACKED_BLIND_SCOPES: dict[str, tuple[frozenset[str], str]] = {
    "ruff": (frozenset({SCOPE_DIFF}), "not checked"),
    "docstring_verification": (frozenset(VALID_SCOPES), "not checked"),
    "test_naming_check": (frozenset(VALID_SCOPES), "not checked"),
    "typecheck": (frozenset({SCOPE_DIFF}), "not checked"),
    "changelog_updated": (frozenset(VALID_SCOPES), "not counted"),
}


def _untracked_in_reach(
    repo_root: Path, step: str, scope: str, untracked: list[str]
) -> list[str]:
    """Return the *untracked* files *step* would select if they were tracked.

    Mirrors each step's own file selection — roots, suffix and exclusions
    — so the note names the files the step passed over, and not one it
    would have ignored anyway. A parity test holds each branch to the
    step's real selector. The one gap is ruff run with ``force-exclude``
    (see the ruff branch).

    Args:
        repo_root: Git repo root.
        step: A step named in :data:`_UNTRACKED_BLIND_SCOPES`.
        scope: The step's resolved scope.
        untracked: Every untracked, non-gitignored file.

    Returns:
        The subset *step* would have selected, in input order.
    """
    if step == "changelog_updated":
        return config.filter_under_roots(untracked, [str(FRAGMENTS_DIR)])
    py = [f for f in untracked if f.endswith(".py")]
    exclude = config.load_config(repo_root).exclude
    if step == "docstring_verification":
        if scope == SCOPE_ALL:
            py = config.filter_under_roots(
                py,
                config.resolve_tool_roots(
                    repo_root, "docstring_verification", include_tests=True
                ),
            )
        return config.filter_excluded(py, exclude)
    if step == "test_naming_check":
        roots = config.resolve_test_naming_roots(repo_root)
        return config.filter_excluded(config.filter_under_roots(py, roots), exclude)
    if step == "typecheck":
        roots = config.resolve_tool_roots(
            repo_root, "typecheck", include_tests=_typecheck_include_tests(repo_root)
        )
        return config.filter_excluded(config.filter_under_roots(py, roots), exclude)
    # ruff in diff scope: fix-forge-ruff hands ruff every modified .py by
    # name, with no [tool.forge].exclude filter, and ruff checks a file
    # named on its command line even when its own `exclude` matches it.
    # The one divergence is a ruff config with `force-exclude = true`:
    # then the note may also name a file ruff itself would have dropped.
    return py


def _step_does_work(repo_root: Path, step: str) -> bool:
    """Return whether an enabled *step* would do work rather than self-skip.

    A step that skips checks nothing, so attributing an untracked file to
    it would claim a selection it never made. Uses the steps' own skip
    predicates; the other steps in :data:`_UNTRACKED_BLIND_SCOPES` never
    skip before selecting files.

    Args:
        repo_root: Git repo root.
        step: A step named in :data:`_UNTRACKED_BLIND_SCOPES`.

    Returns:
        ``False`` when the step would skip on this repo and branch.
    """
    if step == "changelog_updated":
        return config.is_fragments_mode(repo_root) and (
            _changelog_updated_skip_gate(repo_root, config.load_config(repo_root))
            is None
        )
    return True


def relevant_untracked_files(
    repo_root: Path,
    *,
    skip: Sequence[str] = (),
    only: Sequence[str] = (),
) -> list[tuple[str, tuple[str, ...]]]:
    """List untracked files that an enabled step passed over, and which steps.

    An untracked file is either forgotten work or junk, and only its
    author can tell which — so a run never adds one, and never stays
    silent about one either: this is the list it reports. A file appears
    only when a step that would otherwise select it is enabled for this
    run and would not self-skip; a gitignored file never appears (``git
    ls-files --others --exclude-standard`` is the one query made).

    Args:
        repo_root: Git repo root.
        skip: Steps force-skipped for this run, as for :func:`resolve_steps`.
        only: The exact steps of this run, as for :func:`resolve_steps`.

    Returns:
        ``(path, steps)`` pairs sorted by path, *steps* in run order. Empty
        on a clean tree, and outside a git work tree because the ``git``
        query fails there and yields no output.
    """
    untracked = get_untracked_files(suffix="", repo_root=repo_root)
    if not untracked:
        return []
    by_file: dict[str, list[str]] = {}
    for step_def in resolve_steps(repo_root, skip=skip, only=only):
        entry = _UNTRACKED_BLIND_SCOPES.get(step_def.name)
        if entry is None:
            continue
        scope = _resolve_scope(repo_root, step_def.name)
        if scope not in entry[0] or not _step_does_work(repo_root, step_def.name):
            continue
        for path in _untracked_in_reach(repo_root, step_def.name, scope, untracked):
            by_file.setdefault(path, []).append(step_def.name)
    return [(path, tuple(steps)) for path, steps in sorted(by_file.items())]


def _untracked_note(untracked: Sequence[tuple[str, tuple[str, ...]]]) -> str:
    """Return the one-line note naming untracked files some steps skipped.

    Shared by the run summary and ``--verdict`` so both say the same thing.
    The wording is a decision put to the reader, never a pass, and names
    what each step did *not* do — other steps may well have read the file.

    Args:
        untracked: :func:`relevant_untracked_files` output.

    Returns:
        The note, or ``""`` when *untracked* is empty.
    """
    if not untracked:
        return ""
    by_verb: dict[str, list[str]] = {}
    for step in dict.fromkeys(s for _, names in untracked for s in names):
        by_verb.setdefault(_UNTRACKED_BLIND_SCOPES[step][1], []).append(step)
    skipped_by = "; ".join(
        f"{verb} by {', '.join(steps)}" for verb, steps in by_verb.items()
    )
    paths = [path for path, _ in untracked]
    return (
        f"{len(paths)} untracked file(s) skipped by some steps ({skipped_by}): "
        f"{config.summarize_paths(paths)} — add them if they belong to this "
        "work, leave them out if not"
    )


def _note_untracked_in_output(
    result: StepResult, untracked: Sequence[tuple[str, tuple[str, ...]]]
) -> None:
    """Append the per-step untracked line to *result*'s log output.

    A skipped step checked nothing at all, so the line would add nothing
    its skip message does not already say.

    Args:
        result: A finished step's result, mutated in place.
        untracked: :func:`relevant_untracked_files` output for the run.
    """
    if result.skipped:
        return
    mine = [path for path, steps in untracked if result.name in steps]
    if not mine:
        return
    verb = _UNTRACKED_BLIND_SCOPES[result.name][1]
    line = (
        f"NOTE: {len(mine)} untracked file(s) {verb} by this step: "
        f"{config.summarize_paths(mine)}"
    )
    result.output = f"{result.output.rstrip()}\n{line}\n" if result.output else line


def run_all(
    repo_root: Path | None = None,
    *,
    print_progress: bool = True,
    skip: Sequence[str] = (),
    only: Sequence[str] = (),
    untracked: Sequence[tuple[str, tuple[str, ...]]] | None = None,
) -> list[StepResult]:
    """Run the resolved step sequence in order and return their results.

    The sequence is resolved from the registry via :func:`resolve_steps`
    (``[tool.forge.precommit] enable/disable`` plus ``skip`` / ``only``).
    ``step_auto_rebuild`` runs first (heals a stale editable install before
    ``step_env_sync``'s freshness gate would block on it); ``step_regen_docs``
    and ``step_ruff`` follow and mutate + re-stage files (regenerated docs,
    ruff fixes) before any validator sees the diff; the rest verify only.

    Each invoked step is wall-clocked (monotonic) into its result's
    ``elapsed_s``, and the run's per-step timing report is (re)written to
    ``code_health/precommit_timing.log`` before returning — or, for an
    ``only`` or ``skip`` run, to ``code_health/precommit_only_timing.log``:
    a partial run must never replace the full-run record that readers treat
    as the whole battery's result.

    A step that passed over untracked files says so in its own log: one
    ``NOTE:`` line naming them, appended after the step's output.

    Args:
        repo_root: Override the auto-detected git repo root. Useful in tests.
        print_progress: Print one-line PASS/FAIL/SKIP per step. Disable for
            JSON output to keep stdout machine-readable.
        skip: Step names to force-skip for this run.
        only: When non-empty, run exactly these steps.
        untracked: :func:`relevant_untracked_files` for this run, when the
            caller already computed it; ``None`` computes it here.

    Returns:
        List of ``StepResult``, one per executed step, in execution order.

    Raises:
        ValueError: When ``skip`` / ``only`` / config names an unknown step.
    """
    root = repo_root if repo_root is not None else get_repo_root()
    results: list[StepResult] = []
    this_module = sys.modules[__name__]
    steps = resolve_steps(root, skip=skip, only=only)
    if untracked is None:
        untracked = relevant_untracked_files(root, skip=skip, only=only)
    for step_def in steps:
        # Resolve each step by name through the module namespace rather than
        # calling ``step_def.fn`` directly. The registry captured the
        # original function objects at import time, so a test that does
        # ``monkeypatch.setattr(precommit, "step_ruff", stub)`` would be
        # invisible to a direct ``step_def.fn`` call. Re-resolving by name is
        # the load-bearing seam that keeps per-step monkeypatching working.
        fn = getattr(this_module, step_def.fn.__name__)
        started = time.monotonic()
        result = fn(root)
        result.elapsed_s = time.monotonic() - started
        _note_untracked_in_output(result, untracked)
        if print_progress:
            _print_step_line(result)
        _write_log(root, result)
        results.append(result)
    timing_log = "precommit_only_timing" if (only or skip) else "precommit_timing"
    write_step_log(root, timing_log, _format_timing_log(results))
    return results


def _split_csv(values: Sequence[str]) -> list[str]:
    """Flatten repeatable / comma-separated CLI values into a clean name list.

    ``--skip a,b --skip c`` and ``--skip a --skip b --skip c`` both yield
    ``["a", "b", "c"]``. Empty fragments (from stray commas) are dropped.

    Args:
        values: Raw ``append``-collected argument values.

    Returns:
        Flattened, stripped, non-empty tokens in order.
    """
    out: list[str] = []
    for value in values:
        out.extend(token.strip() for token in value.split(",") if token.strip())
    return out


def _capped(output: str) -> str:
    """Return *output* trimmed to the shared evidence cap.

    A failing lint or type-check step can carry thousands of lines, and
    this text goes to a CI log rather than a file, so it is bounded the
    same way embedded evidence is elsewhere.

    Args:
        output: A step's captured combined stdout and stderr.

    Returns:
        The text, truncated with a marker when it exceeds the cap.
    """
    return truncate(
        output.rstrip(),
        EVIDENCE_OUTPUT_CAP,
        suffix="\n… (truncated; full output in the log)",
    )


def _echo_ci_output_enabled(repo_root: Path) -> bool:
    """Return ``[tool.forge.precommit].echo_ci_output``, defaulting to ``True``.

    Echoing a failing step's output is what makes a CI failure readable
    where the log is gone, so only an explicit ``false`` turns it off —
    a repo whose step output is too large or too sensitive for a public
    CI log. Any non-boolean value keeps the default rather than reading
    a string such as ``"false"`` as truthy.

    Args:
        repo_root: Git repo root.

    Returns:
        ``False`` only when the key is the boolean ``false``.
    """
    value = _forge_step_config(repo_root, "precommit").get("echo_ci_output", True)
    return value is not False


def _emit_human_summary(
    results: list[StepResult],
    *,
    untracked: Sequence[tuple[str, tuple[str, ...]]] = (),
    echo_ci_output: bool = True,
    timing_log: str = "precommit_timing",
) -> None:
    """Print the human-readable pre-commit summary (non-JSON mode).

    The blocking and non-blocking sets are filters of ``results``, so the
    summary derives them here rather than taking them as parameters a
    caller could pass out of step with the results it prints.

    Args:
        results: All step results.
        untracked: :func:`relevant_untracked_files` for the run; when
            non-empty, one line names them so a pass is never read as
            covering them.
        echo_ci_output: In CI, print each blocking failure's own output
            after its log pointer (:func:`_echo_ci_output_enabled`).
        timing_log: Stem of the timing log this run wrote. A partial run
            leaves the full-run log untouched, so naming that one would
            send the reader to a file describing a different run.
    """
    blocking_failures = [r for r in results if not r.passed and not r.non_blocking]
    non_blocking_warnings = [r for r in results if not r.passed and r.non_blocking]
    emit("")
    if blocking_failures:
        emit(f"{RED}Pre-commit checks failed:{NC}")
        for r in blocking_failures:
            emit(f"  - {r.name}: see code_health/{r.name}.log")
            # In CI that log is on a machine that no longer exists by
            # the time anyone reads the run, so the failure names
            # itself and never says what was wrong. Echo the step's
            # own output — blocking failures only, to bound volume.
            # `is_ci()`, never `is_non_interactive()`: the latter is
            # true in any non-tty local shell and would dump logs
            # into every commit.
            if echo_ci_output and is_ci() and r.output.strip():
                emit(_capped(r.output))
        if non_blocking_warnings:
            emit(
                f"{YELLOW}Plus {len(non_blocking_warnings)} non-blocking "
                f"warning(s) — see code_health/ logs.{NC}",
            )
    elif non_blocking_warnings:
        emit(
            f"{YELLOW}All blocking checks passed. "
            f"{len(non_blocking_warnings)} non-blocking warning(s):{NC}",
        )
        for r in non_blocking_warnings:
            emit(f"  - {r.name}: see code_health/{r.name}.log")
    else:
        emit(f"{GREEN}All checks passed.{NC}")
    note = _untracked_note(untracked)
    if note:
        emit(f"{YELLOW}{note}.{NC}")
    total_elapsed = sum(r.elapsed_s for r in results)
    emit(f"total {total_elapsed:.1f}s (per-step: code_health/{timing_log}.log)")


@contextmanager
def _forced_steps(only: list[str]) -> Iterator[None]:
    """Force explicitly named steps to run, then restore the environment.

    A step function receives only ``repo_root``, so a cadence self-skip
    cannot see ``--only`` on its own; the force travels as an env var.
    That is an in-process channel, not a process boundary like
    ``FORGE_WIP_SYNC``'s — it is affordable for one flag on one step,
    and a second cadence-forced step is the signal to thread a force set
    through ``run_all`` instead of copying this. It is restored
    afterwards rather than left set, so the flag does not outlive the
    run it was meant for — this process exits immediately, but nothing
    about the contract should depend on that.

    Not thread-safe: ``os.environ`` is process-global, so two concurrent
    in-process runs would clobber each other's value. Nothing calls
    ``run_all`` that way today; a parallel runner would need a different
    channel.

    Args:
        only: Step names the caller asked for.

    Yields:
        Nothing; the environment is set for the duration.
    """
    previous = os.environ.get(_PIP_AUDIT_FORCE_ENV)
    if "pip_audit" in only:
        os.environ[_PIP_AUDIT_FORCE_ENV] = "1"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(_PIP_AUDIT_FORCE_ENV, None)
        else:
            os.environ[_PIP_AUDIT_FORCE_ENV] = previous


# Append-only logs accumulate records from many trees; one stamp cannot
# describe them.
_HISTORY_LOG_SUFFIX = "_history.log"

# Runtime logs that describe a running process rather than a tree. They
# live here because `code_health_dir` is the one directory a test can
# redirect, but no step produces them and no stamp would mean anything:
# freshness skips them entirely rather than calling them orphaned, which
# would put a bogus row in every evidence pack for every watched PR.
_RUNTIME_LOG_PREFIXES = ("pr_watch_",)

# Logs written by something other than a registered step. A log matching
# neither these nor a step name has no producer left — typically a step
# that was removed — and its stamp is evidence of nothing.
_NON_STEP_LOGS = frozenset(
    {"precommit_timing", "precommit_only_timing", "pr_evidence", "pytest", "smart_test"}
)
_NON_STEP_LOG_PREFIXES = ("audit_", "telemetry")


def _log_has_producer(stem: str, step_names: frozenset[str]) -> bool:
    """Return whether something forge runs still writes ``<stem>.log``.

    Args:
        stem: Log name without ``.log``.
        step_names: Every registered step's name.

    Returns:
        ``True`` for a step's log, a known non-step log, or one under a
        non-step prefix (the audits, telemetry).
    """
    return (
        stem in step_names
        or stem in _NON_STEP_LOGS
        or stem.startswith(_NON_STEP_LOG_PREFIXES)
    )


def freshness_verdicts(root: Path) -> dict[str, str]:
    """Return each ``code_health/`` log's freshness verdict against the working tree.

    A log of a step that checks the environment rather than files reports
    ``n/a`` — its stamp says nothing about its result. A log nothing forge
    runs still writes reports ``orphaned``: a fresh stamp on it would read
    as current evidence for a check that no longer exists. Append-only
    history logs and runtime logs (``_RUNTIME_LOG_PREFIXES``) are left
    out: they describe no single tree.

    Args:
        root: Repo root.

    Returns:
        Log name (without ``.log``) → ``fresh``, ``stale``, ``unstamped``,
        ``unknown``, ``n/a`` or ``orphaned``, in name order.
    """
    log_dir = code_health_dir(root)
    current = working_tree_sha(root)
    step_names = frozenset(step.name for step in _STEP_REGISTRY)
    environment_steps = {step.name for step in _STEP_REGISTRY if not step.checks_files}
    index_steps = {step.name for step in _STEP_REGISTRY if step.reads_index}
    current_index = index_sha(root) if index_steps else None
    verdicts: dict[str, str] = {}
    for path in sorted(log_dir.glob("*.log")):
        if path.name.endswith(_HISTORY_LOG_SUFFIX) or path.name.startswith(
            _RUNTIME_LOG_PREFIXES
        ):
            continue
        if path.stem in environment_steps:
            verdicts[path.stem] = "n/a"
        elif not _log_has_producer(path.stem, step_names):
            verdicts[path.stem] = "orphaned"
        elif path.stem in index_steps:
            verdicts[path.stem] = log_freshness(
                path, current, current_index=current_index, require_index=True
            )
        else:
            verdicts[path.stem] = log_freshness(path, current)
    return verdicts


_PASSING_MARKERS = frozenset({"PASS", "WARN", "SKIP"})
# Freshness verdicts under which a log is NOT evidence for the current
# tree. One definition: `verdict()` fails on them and the PR wrap-up marks
# them unverified, so the two can never disagree about the same log.
NOT_VERIFIED = frozenset({"stale", "unstamped", "unknown"})


def verdict(root: Path) -> tuple[bool, list[str]]:
    """Return whether every enabled step passed on the current tree.

    The mechanical answer to "did pre-commit pass here?" — read from the
    full-run timing log and the logs' freshness, never from anyone's
    summary of them. A step passes only when the last full run recorded
    PASS, WARN or SKIP for it and neither that run nor the step's own log
    describes another tree; an enabled step the run never reached fails.
    An untracked file some step never looked at fails it too: what was not
    checked is unknown, and unknown is never a pass (FOUNDATION §13).

    Args:
        root: Repo root.

    Returns:
        ``(passed, lines)`` — one line per finding (``STALE``/``MISSING``/
        ``FAIL``/the step's marker), then a ``NOTE`` line when untracked
        files went unchecked, ending ``verdict: PASS`` or
        ``verdict: FAIL — <cause>``. The cause stays behind the literal
        ``verdict: FAIL`` the ``require_fixer_verdict`` hook matches.
    """
    verdicts = freshness_verdicts(root)
    timing = code_health_dir(root) / "precommit_timing.log"
    timing_missing = not timing.is_file()
    markers = (
        timing_markers(timing.read_text(encoding="utf-8")) if not timing_missing else {}
    )
    lines: list[str] = []
    failing: list[str] = []
    missing: list[str] = []
    # A missing timing log is not a stale one: there is no run to describe
    # another tree, so it gets its own MISSING line and the closing cause
    # names "missing", never "describes another tree".
    stale_timing = not timing_missing and verdicts.get("precommit_timing") != "fresh"
    stale = stale_timing
    # Staleness is split by cause, because the cure differs. An index-reading
    # step goes stale when the index alone moves — staging the files the run
    # already saw — and then only those steps need re-running. Anything else
    # stale means the tree itself moved, which only a full run replaces.
    index_stale: list[str] = []
    other_stale: list[str] = []
    if timing_missing:
        missing.append("precommit_timing")
        lines.append("MISSING precommit_timing (no full run recorded)")
    elif stale:
        lines.append("STALE precommit_timing (last full run describes another tree)")
    for step in resolve_steps(root):
        marker = markers.get(step.name)
        if marker is None:
            missing.append(step.name)
            lines.append(f"MISSING {step.name}")
            continue
        if marker not in _PASSING_MARKERS:
            failing.append(step.name)
            lines.append(f"FAIL {step.name}")
            continue
        lines.append(f"{marker} {step.name}")
        # A skipped step checked nothing on this tree, so its log is a
        # leftover from an earlier run — unless the step reads the index:
        # its SKIP still vouches for the index it ran against, so a moved
        # index fails it.
        if (marker != "SKIP" or step.reads_index) and verdicts.get(
            step.name
        ) in NOT_VERIFIED:
            stale = True
            if step.reads_index:
                index_stale.append(step.name)
            else:
                other_stale.append(step.name)
            lines.append(f"STALE {step.name}")
    # Computed now, not read from the run: the question is what the current
    # tree holds that no step looked at. It sits above the closing line,
    # which stays last.
    untracked = relevant_untracked_files(root)
    note = _untracked_note(untracked)
    if note:
        lines.append(f"NOTE {note}")
    unchecked = list(dict.fromkeys(s for _, names in untracked for s in names))
    lines.append(
        _verdict_closing_line(
            tree_stale=stale_timing or bool(other_stale),
            index_stale=index_stale,
            failing=failing,
            missing=missing,
            unchecked=unchecked,
        )
    )
    return not (stale or failing or missing or unchecked), lines


def index_reading_steps() -> frozenset[str]:
    """Return the names of the steps judged against the index, not the tree.

    These are the steps a bare ``git add`` can stale on its own, so a
    caller that stages (``forge-commit``) can tell an index move apart
    from a real tree change without reaching into the registry.

    Returns:
        The step names whose evidence must describe the current index.
    """
    return frozenset(step.name for step in _STEP_REGISTRY if step.reads_index)


def _verdict_closing_line(
    *,
    tree_stale: bool,
    index_stale: list[str],
    failing: list[str],
    missing: list[str],
    unchecked: list[str],
) -> str:
    """Return the verdict's closing line, naming the cause of a FAIL.

    The cause sits on the last line because that is the line a reader
    quotes: listed above it among dozens of PASS rows, a lone STALE or
    FAIL row is easy to miss and a harmless WARN easy to blame. Stale
    evidence outranks failing steps — markers from a run that describes
    another tree say nothing about this one. Untracked files come last:
    they matter only once the run itself is current and complete.

    A moved index gets its own cause, because the advice differs and the
    wrong advice is expensive: when the tree is unchanged and only
    index-reading steps went stale, re-running those steps is enough, and
    a reader told to "finish all edits, then one full run" pays a whole
    battery for two steps. It takes nothing else being wrong — a failing
    or missing step outranks it, since "re-run these two" would leave
    that failure unnamed, and ``forge-commit`` refuses to retry then too.

    Args:
        tree_stale: Evidence describes another tree: the full-run timing
            log or a stale step that reads the working tree.
        index_stale: Stale steps that read the index (a moved index alone
            explains them when nothing else is stale).
        failing: Enabled steps the last full run recorded as FAIL.
        missing: Enabled steps the last full run never reached.
        unchecked: Steps that passed over untracked files on this tree.

    Returns:
        ``verdict: PASS``, or ``verdict: FAIL — <cause>``.
    """
    if index_stale and not tree_stale and not failing and not missing:
        names = ", ".join(index_stale)
        return (
            f"verdict: FAIL — the index moved since the run: {names} read "
            "staged state and no longer describe it. The working tree is "
            "unchanged, so re-run those steps alone — forge-precommit "
            f"--only {','.join(index_stale)} — not the whole battery"
        )
    if tree_stale:
        return (
            "verdict: FAIL — evidence describes another tree; finish all "
            "edits, then one full forge-precommit run"
        )
    causes = []
    if failing:
        causes.append(f"failing: {', '.join(failing)}")
    if missing:
        causes.append(f"missing: {', '.join(missing)}")
    if causes:
        return f"verdict: FAIL — {'; '.join(causes)}"
    if unchecked:
        return (
            "verdict: FAIL — untracked files not checked by "
            f"{', '.join(unchecked)}; add them if they belong to this work, "
            "gitignore them if not"
        )
    return "verdict: PASS"


def _report_list_files(root: Path, only: list[str]) -> int:
    """Print each selected step's file set, one ``<step>: <path>`` per line.

    Runs nothing and requires no tool binaries — the inspectability
    counterpart of a step run (``forge-precommit --list-files``). Steps
    without a file-set selection contribute no lines.

    Args:
        root: Repo root.
        only: Step names to report; empty reports every registered step
            that has a file-set selection, enabled or not.

    Returns:
        ``0`` — the report informs; it never gates.
    """
    registry = {step.name for step in _STEP_REGISTRY}
    names = only or sorted(registry)
    for name in names:
        if name not in registry:
            continue
        files = _file_set_for_step(root, name)
        if files is None:
            continue
        for path in files:
            emit(f"{name}: {path}")
    return 0


def _report_freshness(only: list[str], *, as_json: bool) -> int:
    """Report each ``code_health/`` log's freshness against the working tree.

    Read-only and step-free, so any agent may run it to decide whether a
    log is evidence for the tree in front of it (FOUNDATION §13).

    Beyond the tree verdicts, a log of a step that checks the environment
    rather than files reports ``n/a`` (its stamp says nothing about its
    result), and a name requested in *only* reports ``missing`` when no log
    exists or ``history`` for an append-only history log — so a caller
    checking one specific log never gets silence or a false absence.

    Args:
        only: Log names (without ``.log``) to report; empty reports all.
        as_json: Emit a ``{name: verdict}`` map instead of one line per log.

    Returns:
        ``0`` — the report informs a reader; it never gates.
    """
    root = get_repo_root()
    log_dir = code_health_dir(root)
    verdicts = {
        name: verdict
        for name, verdict in freshness_verdicts(root).items()
        if not only or name in only
    }
    for name in only:
        if name not in verdicts:
            verdicts[name] = (
                "history" if (log_dir / f"{name}.log").is_file() else "missing"
            )
    if as_json:
        emit(json.dumps(verdicts, indent=2))
    else:
        for name, verdict in verdicts.items():
            # A log name is a file name: keep terminal control bytes off stdout.
            shown = "".join(ch for ch in name if ch.isprintable())
            emit(f"{verdict:<10} {shown}.log")
    return 0


def _attempt_outcome(results: Sequence[StepResult]) -> str:
    """Name a finished run's result for the continuation status panel.

    Args:
        results: The run's step results, in execution order.

    Returns:
        ``passed``, or ``blocked:<step>`` naming the first blocking failure.
    """
    blocking = next((r for r in results if not r.passed and not r.non_blocking), None)
    return "passed" if blocking is None else f"blocked:{blocking.name}"


def _write_continuation_panel(outcome: str) -> None:
    """Record this commit attempt in ``.plan/CONTINUATION.md``'s status panel.

    Runs whatever the outcome — a blocked commit loop is exactly what the
    next session needs to see — and never changes pre-commit's exit code:
    any failure is logged and swallowed. Skipped in CI, where nobody
    resumes from the note.

    Args:
        outcome: ``passed``, ``blocked:<step>``, ``error`` or ``interrupted``.
    """
    if is_ci():
        return
    try:
        write_state(get_repo_root(), attempt=outcome)
    except Exception:
        logger.exception(
            "forge-precommit: could not update the continuation status panel"
        )


def _worktree_dirs(root: Path) -> tuple[str, str] | None:
    """Return ``(common_dir, git_dir)`` when *root* is a linked worktree.

    A linked worktree's ``.git`` is a file pointing into the main
    checkout's common dir, so ``--git-common-dir`` and ``--git-dir``
    resolve to different directories; in the main checkout they are the
    same. A non-repo or a failed rev-parse is not a worktree.

    Args:
        root: Repo root to inspect.

    Returns:
        The differing directory pair, or ``None`` in the main checkout.
    """
    common = run_git(
        "rev-parse", "--git-common-dir", cwd=root, check=False, log_errors=False
    )
    git_dir = run_git("rev-parse", "--git-dir", cwd=root, check=False, log_errors=False)
    if not common or not git_dir:
        return None
    if Path(common).resolve() == Path(git_dir).resolve():
        return None
    return common, git_dir


def _sync_short_circuit(root: Path) -> int | None:
    """Return the exit code for a merge/wip sync that skips the gate.

    Args:
        root: Repo root.

    Returns:
        ``0`` for a ``FORGE_MERGE_SYNC`` mid-merge or ``FORGE_WIP_SYNC``
        checkpoint, else ``None`` to run the full battery.
    """
    # forge-update-branch commits a merge it resolved itself without the
    # gate, like a merge git completes on its own; honoured only mid-merge,
    # and agents cannot type it (check_commit_format refuses it).
    if os.environ.get("FORGE_MERGE_SYNC") == "1" and merge_in_progress(root):
        emit(
            f"{YELLOW}base merge resolved by forge-update-branch — no local "
            f"gate; CI and the next commit check the merged tree.{NC}"
        )
        return 0

    if os.environ.get("FORGE_WIP_SYNC") == "1":
        emit(
            f"{YELLOW}wip-sync checkpoint — full gate deferred to the next "
            f"real commit.{NC}"
        )
        emit(
            "This commit only secures in-progress work before a base merge "
            "(FOUNDATION §2 base sync); every non-wip commit and the PR "
            "squash still run the full battery."
        )
        return 0
    return None


def _read_only_report(args: argparse.Namespace) -> int | None:
    """Run the read-only report selected by *args*' report flags, if any.

    Args:
        args: Parsed CLI arguments (``freshness``, ``verdict``,
            ``list_files``, ``only``, ``json``).

    Returns:
        The report's exit code, or ``None`` when no report flag was given.
    """
    if args.freshness:
        return _report_freshness(_split_csv(args.only), as_json=args.json)
    if args.verdict:
        passed, lines = verdict(get_repo_root())
        for line in lines:
            emit(line)
        return 0 if passed else 1
    if args.list_files:
        return _report_list_files(get_repo_root(), _split_csv(args.only))
    return None


def main() -> int:
    """CLI entry point.

    Returns:
        ``0`` if every non-skipped step passed (or the run was a
        ``FORGE_WIP_SYNC=1`` checkpoint, which runs no steps); ``1``
        otherwise; ``2`` when run inside a linked git worktree.
    """
    parser = argparse.ArgumentParser(
        prog="forge-precommit",
        description=(
            "Run the forge pre-commit check sequence: ruff (format + check, "
            "self-healing with --unsafe-fixes on failure; "
            "report-only in CI) + docstring "
            "verification (diff vs main) + test-name verification (diff vs "
            "main) + repo-structure verification (REPO_STRUCTURE.md vs the "
            "tree) + pip-audit (non-blocking) — when applicable. Locally, ruff "
            "fixes apply automatically on every run and fixed files are "
            "re-staged; in CI ruff only reports. Pytest "
            "is not in the default sequence — run it in CI or wire it into "
            ".githooks/pre-commit explicitly. Used by any repo that adopts "
            "forge via install-forge-githooks."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a JSON summary on stdout instead of human output.",
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="STEP[,STEP...]",
        help="Force-skip these steps for this run (repeatable or comma-separated).",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="STEP[,STEP...]",
        help=(
            "Run exactly these steps (repeatable or comma-separated). With "
            "--freshness: report only these log names."
        ),
    )
    parser.add_argument(
        "--freshness",
        action="store_true",
        help=(
            "Run no steps: report each code_health/*.log (except the "
            "append-only *_history.log files) as fresh, stale, unstamped or "
            "unknown against the current working tree, or n/a for a step that "
            "checks the environment rather than files, or orphaned when "
            "nothing forge runs still writes it. A log named in --only "
            "reports missing when absent and history when it is an append-only "
            "log. Always exits 0."
        ),
    )
    parser.add_argument(
        "--verdict",
        action="store_true",
        help=(
            "Run no steps: print each enabled step's result from the last "
            "full run and exit 1 unless every one passed (PASS/WARN/SKIP) "
            "and that run and the step logs describe the current tree "
            "and no untracked file went unchecked. A NOTE line names "
            "those files and the steps that skipped them. "
            "Paste its output instead of summarising pre-commit results."
        ),
    )
    parser.add_argument(
        "--list-files",
        action="store_true",
        help=(
            "Run no steps and require no tool binaries: print each selected "
            "step's file set as '<step>: <path>' lines (steps named in "
            "--only, or every step with a file-set selection), i.e. exactly "
            "what the step would hand its tool. Steps without a file-set "
            "selection print nothing. Always exits 0."
        ),
    )
    args = parser.parse_args()

    # In a linked worktree repo_root() resolves to the worktree, so hooks
    # and code_health would hit the wrong tree; fail loud instead of
    # silently checking the wrong checkout (probe with forge-scratch-repo,
    # FOUNDATION §11).
    worktree = _worktree_dirs(get_repo_root())
    if worktree is not None:
        emit(
            "forge-precommit: refusing to run in a git worktree "
            f"(--git-common-dir {worktree[0]} != --git-dir {worktree[1]}). "
            "Run from the main checkout; probe with forge-scratch-repo."
        )
        return 2

    # Read-only reports: they must not reach the wip-sync banner or the
    # step-forcing environment below.
    if (rc := _read_only_report(args)) is not None:
        return rc

    if (rc := _sync_short_circuit(get_repo_root())) is not None:
        return rc

    skip = _split_csv(args.skip)
    only = _split_csv(args.only)
    results: list[StepResult] = []
    untracked: list[tuple[str, tuple[str, ...]]] = []
    outcome: str | None = None
    try:
        root = get_repo_root()
        untracked = relevant_untracked_files(root, skip=skip, only=only)
        with _forced_steps(only):
            results = run_all(
                repo_root=root,
                print_progress=not args.json,
                skip=skip,
                only=only,
                untracked=untracked,
            )
        outcome = _attempt_outcome(results)
    except ValueError as exc:
        outcome = "error"
        emit(f"{RED}forge-precommit: {exc}{NC}")
        return 1
    finally:
        # A partial (--only or --skip) run is not a commit attempt.
        if not (only or skip):
            _write_continuation_panel(outcome or "interrupted")

    blocking_failures = [r for r in results if not r.passed and not r.non_blocking]
    if args.json:
        emit(json.dumps([asdict(r) for r in results], indent=2))
    else:
        _emit_human_summary(
            results,
            untracked=untracked,
            echo_ci_output=_echo_ci_output_enabled(root),
            timing_log=(
                "precommit_only_timing"
                if (args.only or args.skip)
                else "precommit_timing"
            ),
        )

    return 1 if blocking_failures else 0


if __name__ == "__main__":
    sys.exit(main())
