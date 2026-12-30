"""Module for testing forge-continuation hooks."""

import json
import os
import re
import shlex
import shutil
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from forge.instruction_files import generated_name, shipped_path
from tests.conftest import FIXED_NOW_EPOCH


@pytest.fixture
def bin_with_fake_forge_continuation(tmp_path: Path) -> Path:
    """Fake bin dir with an executable forge-continuation writing a marker.

    The real script redirects forge-continuation's output to /dev/null, so
    the fake records its run in the file named by ``FAKE_CONTINUATION_MARKER``
    instead of echoing.

    Returns:
        The bin directory path.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    shim = bin_dir / "forge-continuation"
    shim.write_text('#!/bin/sh\necho "ran $1" >> "$FAKE_CONTINUATION_MARKER"\nexit 0\n')
    shim.chmod(0o755)
    return bin_dir


def _run_agent_guard(
    script: str, agent_type: str, command: str, scoped_agent: str | None
) -> subprocess.CompletedProcess[str]:
    """Run a shipped guard script on a payload from *agent_type*.

    Args:
        script: Guard file name in the shipped hooks directory.
        agent_type: The `agent_type` the payload carries.
        command: The Bash command in the payload.
        scoped_agent: Value for `FORGE_HOOK_AGENT`, or ``None`` to leave it unset.

    Returns:
        The completed process, stdout and stderr as text.
    """
    env = {k: v for k, v in os.environ.items() if k != "FORGE_HOOK_AGENT"}
    if scoped_agent is not None:
        env["FORGE_HOOK_AGENT"] = scoped_agent
    payload = {
        "agent_type": agent_type,
        "agent_id": "",
        "session_id": "s1",
        "cwd": ".",
        "tool_input": {"command": command},
    }
    return subprocess.run(
        [str(shipped_path("claude-hooks") / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


_FIXER = generated_name("precommit-fixer")
_OTHER = generated_name("design-checker")


@pytest.mark.parametrize(
    ("script", "unset_exit"),
    [
        pytest.param("block_fixer_recon.sh", 0, id="block_fixer_recon"),
        pytest.param("require_fixer_verdict.sh", 0, id="require_fixer_verdict"),
    ],
)
def test_agent_scoped_guard_gate(script: str, unset_exit: int) -> None:
    """Behavior: scoped guards act on the named agent only and report a missing scope.

    Args:
        script: The guard under test.
        unset_exit: Exit code the guard gives when `FORGE_HOOK_AGENT` is unset.

    SCENARIO: payloads from a different agent with the scope set, and from
    the scoped agent with it unset.
    EXPECTED BEHAVIOR: another agent passes (exit 0); an unset scope names
    `FORGE_HOOK_AGENT` on stderr rather than passing silently.
    """
    other = _run_agent_guard(script, _OTHER, "git status", _FIXER)
    assert other.returncode == 0

    unset = _run_agent_guard(script, _FIXER, "git status", None)
    assert unset.returncode == unset_exit
    assert "FORGE_HOOK_AGENT" in unset.stderr


def test_fixer_recon_guard_blocks_off_allowlist_command_for_scoped_agent() -> None:
    """Behavior: the scoped agent's Bash outside the step CLIs exits 2."""
    result = _run_agent_guard("block_fixer_recon.sh", _FIXER, "git status", _FIXER)

    assert result.returncode == 2
    assert "BLOCKED" in result.stderr


def test_fixer_recon_guard_allows_api_digest_regen() -> None:
    """Behavior: the fixer agent may run forge-gen-api-digest."""
    result = _run_agent_guard(
        "block_fixer_recon.sh", _FIXER, "forge-gen-api-digest", _FIXER
    )
    assert result.returncode == 0


# Hooks whose declare -F completeness check for the command-utils lib sits
# immediately after `source "$CMD_LIB"`, before parse_command_segment runs.
_STALE_LIB_HOOKS = [
    "block_branch_deletion.sh",
    "block_continuation_delete.sh",
    "block_fixer_recon.sh",
    "block_force_push.sh",
    "block_git_destructive.sh",
    "block_install_deps.sh",
    "block_protected_branches.sh",
    "block_raw_ruff.sh",
    "check_commit_format.sh",
]


@pytest.mark.parametrize("script", _STALE_LIB_HOOKS)
def test_hook_fails_closed_on_stale_command_utils_lib(
    script: str, tmp_path: Path
) -> None:
    """Behavior: a lib lacking parse_command_segment exits 2 with BLOCKED, not 127.

    Regression bound for #1208: the declare -F check must sit between
    `source "$CMD_LIB"` and the first helper call — otherwise a stale lib
    makes the undefined-function call exit 127, which the PreToolUse
    contract does not read as a block.

    Args:
        script: The guard under test.
        tmp_path: Pytest's per-test temporary directory holding the hook
            copy and its stale lib.
    """
    hook_dir = tmp_path / "hooks"
    (hook_dir / "lib").mkdir(parents=True)
    shutil.copy(shipped_path("claude-hooks") / script, hook_dir / script)
    shutil.copy(
        shipped_path("claude-hooks") / "git_anchor.sh", hook_dir / "git_anchor.sh"
    )
    # A stale lib: readable, but defines no helper the hooks call. The
    # fail-closed check lives once in git_anchor.sh, right after it sources
    # this lib.
    (hook_dir / "lib" / "command_utils.sh").write_text("# stale lib\n")
    payload = {"tool_input": {"command": "git status"}}
    result = subprocess.run(
        [str(hook_dir / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "BLOCKED" in result.stderr
    assert "command-utils lib" in result.stderr


# --- load_continuation.sh: panel staleness warning --------------------------

#: Derived, never restated: a second copy of the shim's "now" could drift
#: from it, and every expected day count below is measured against this.
_NOW = datetime.fromtimestamp(FIXED_NOW_EPOCH, UTC).date()
_STALE_FRAGMENT = "days ago"
_UNKNOWN_FRAGMENT = "age is unknown"


def _run_load_continuation(
    project: Path, clock_bin: Path, note: str
) -> subprocess.CompletedProcess[str]:
    """Run load_continuation.sh against *note* under the fixed clock.

    Args:
        project: Directory used as ``CLAUDE_PROJECT_DIR``.
        clock_bin: Bin dir holding the fixed-clock ``date`` shim.
        note: Body written to ``.plan/CONTINUATION.md``.

    Returns:
        The completed process, stdout as text.
    """
    (project / ".plan").mkdir(exist_ok=True)
    (project / ".plan" / "CONTINUATION.md").write_text(note)
    env = {
        **os.environ,
        "CLAUDE_PROJECT_DIR": str(project),
        "PATH": f"{clock_bin}{os.pathsep}{os.environ['PATH']}",
    }
    return subprocess.run(
        ["bash", str(shipped_path("claude-hooks") / "load_continuation.sh")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _panel_note_with_stamp(stamp: str) -> str:
    """Build a panel note carrying one stamp.

    Args:
        stamp: Value written after `updated:`.

    Returns:
        A one-panel CONTINUATION.md body.
    """
    return f"# Status\n\n- updated: {stamp} by tester\n- branch: main\n"


@pytest.mark.parametrize(
    "stamp",
    [
        "2020-01-01",
        "2024-02-29",
        "2026-01-01",
        "2026-03-01",
        "2026-08-09",
    ],
)
def test_load_continuation_reports_age_in_days(
    stamp: str, tmp_path: Path, fixed_clock_bin: Path
) -> None:
    """SCENARIO: stale stamps incl. leap day, March boundary, `08`/`09` fields.

    EXPECTED BEHAVIOR: reports the oracle's day count; no age-unknown line.

    Args:
        stamp: Date (YYYY-MM-DD) written into the note's `updated:` line.
    """
    y, m, d = (int(p) for p in stamp.split("-"))
    expected = (_NOW - date(y, m, d)).days
    result = _run_load_continuation(
        tmp_path, fixed_clock_bin, _panel_note_with_stamp(f"{stamp}T0000Z")
    )
    assert result.returncode == 0
    assert f"{expected} days ago" in result.stdout
    assert _UNKNOWN_FRAGMENT not in result.stdout


@pytest.mark.parametrize(
    ("stamp", "warns"),
    [
        ("2026-12-13T1129Z", False),
        ("2026-12-06T0000Z", False),  # exactly 7 days
        ("2026-12-05T0000Z", True),  # 8 days
    ],
)
def test_load_continuation_stale_threshold(
    stamp: str, tmp_path: Path, fixed_clock_bin: Path, *, warns: bool
) -> None:
    """SCENARIO: stamps at and around the 7-day threshold.

    EXPECTED BEHAVIOR: warns only past 7 days; never age-unknown.

    Args:
        stamp: Full timestamp written into the note's `updated:` line.
        warns: Whether the stale-panel warning is expected in the output.
    """
    result = _run_load_continuation(
        tmp_path, fixed_clock_bin, _panel_note_with_stamp(stamp)
    )
    assert (_STALE_FRAGMENT in result.stdout) is warns
    assert _UNKNOWN_FRAGMENT not in result.stdout


@pytest.mark.parametrize(
    "note",
    [
        "# Status\n\n- updated: not-a-stamp\n",
        "# Status\n\n- updated: \n",
        "# Status\n\n- branch: main\n",
        "# Status\n\n- updated: 2026-12-13T11:29Z\n",
    ],
    ids=["garbage", "empty-value", "no-updated-line", "colon-form"],
)
def test_load_continuation_unreadable_stamp_says_age_unknown(
    note: str, tmp_path: Path, fixed_clock_bin: Path
) -> None:
    """SCENARIO: stamp missing or not in the written shape.

    EXPECTED BEHAVIOR: age-unknown warning, no day-count warning.

    Args:
        note: Full panel note text whose stamp is missing or malformed.
    """
    result = _run_load_continuation(tmp_path, fixed_clock_bin, note)
    assert result.returncode == 0
    assert _UNKNOWN_FRAGMENT in result.stdout
    assert _STALE_FRAGMENT not in result.stdout


def test_panel_age_days_identical_in_both_session_hooks() -> None:
    """SCENARIO: the two hooks each define panel_age_days().

    EXPECTED BEHAVIOR: the function bodies are byte-identical.

    The copies are deliberate — neither SessionStart hook may block, so
    neither sources a shared library. This locks them together instead,
    the validating glob included: loosening it in one copy alone would
    give that hook an arithmetic path out of an untrusted file.
    """
    pattern = re.compile(r"^panel_age_days\(\) \{\n.*?^\}\n", re.MULTILINE | re.DOTALL)
    blocks = []
    for directory, name in (
        ("claude-hooks", "load_continuation.sh"),
        ("vibe-hooks", "vibe_session_start.sh"),
    ):
        match = pattern.search((shipped_path(directory) / name).read_text())
        assert match, f"panel_age_days() not found in {name}"
        blocks.append(match.group(0))
    assert blocks[0] == blocks[1]
    assert "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T" in blocks[0]


def test_age_unknown_warning_identical_in_both_session_hooks() -> None:
    """SCENARIO: both hooks warn when the stamp will not parse.

    EXPECTED BEHAVIOR: they emit the same sentence.

    Outside panel_age_days(), so the function-equality test above does
    not cover it; a reader who meets the line in one harness should not
    meet different words in the other.
    """
    sentence = (
        "⚠ The status panel's updated: stamp is missing or unreadable "
        "— its age is unknown. Verify against the live repo."
    )
    for directory, name in (
        ("claude-hooks", "load_continuation.sh"),
        ("vibe-hooks", "vibe_session_start.sh"),
    ):
        assert sentence in (shipped_path(directory) / name).read_text(), name


_TERSE_FRAGMENT = "Terse mode is on for this session"


def _run_vibe_session_start(
    project: Path, agent: str = "default", session: str = "s1"
) -> subprocess.CompletedProcess[str]:
    """Run vibe_session_start.sh against a payload in *project*.

    Args:
        project: Directory used as ``CLAUDE_PROJECT_DIR``.
        agent: The ``agent_name`` the payload carries. Real Vibe post_agent
            payloads carry the configured agent name, never the ``main``
            alias, so the default is a realistic configured name.
        session: The ``session_id`` the payload carries.

    Returns:
        The completed process, stdout and stderr as text.
    """
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    payload = {"agent_name": agent, "session_id": session}
    return subprocess.run(
        ["bash", str(shipped_path("vibe-hooks") / "vibe_session_start.sh")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_vibe_session_start_injects_terse_once_per_session(tmp_path: Path) -> None:
    """SCENARIO: a main-session payload, with and without a continuation note.

    EXPECTED BEHAVIOR: the first run of a session denies with the terse
    instruction in the reason; a second run in the same session prints
    nothing (marker file). Main-session-only is the hook matcher's job
    (match = "main"), not the script's, so no agent_name variant is
    asserted here.

    Args:
        tmp_path: Project dir used as ``CLAUDE_PROJECT_DIR``.
    """
    first = _run_vibe_session_start(tmp_path)
    assert first.returncode == 0
    decision = json.loads(first.stdout)
    assert decision["decision"] == "deny"
    assert _TERSE_FRAGMENT in decision["reason"]

    second = _run_vibe_session_start(tmp_path)
    assert second.returncode == 0
    assert second.stdout == ""


def test_vibe_session_start_terse_with_continuation_note(tmp_path: Path) -> None:
    """SCENARIO: a continuation note exists alongside the terse injection.

    EXPECTED BEHAVIOR: the once-per-session reason carries both the fenced
    note and the terse instruction.

    Args:
        tmp_path: Project dir used as ``CLAUDE_PROJECT_DIR``.
    """
    (tmp_path / ".plan").mkdir()
    (tmp_path / ".plan" / "CONTINUATION.md").write_text(
        _panel_note_with_stamp("2026-01-01T0000Z")
    )
    result = _run_vibe_session_start(tmp_path)
    assert result.returncode == 0
    decision = json.loads(result.stdout)
    assert decision["decision"] == "deny"
    assert "CONTINUATION.md" in decision["reason"]
    assert _TERSE_FRAGMENT in decision["reason"]


def _run_vibe_continuation_state(
    project: Path, bin_dir: Path, agent: str = "default"
) -> subprocess.CompletedProcess[str]:
    """Run vibe_continuation_state.sh against a payload in *project*.

    Args:
        project: Directory used as ``CLAUDE_PROJECT_DIR``.
        bin_dir: Bin dir prepended to ``PATH`` (fake ``forge-continuation``).
        agent: The ``agent_name`` the payload carries; the script no longer
            reads it, so any configured name must behave identically.

    Returns:
        The completed process, stdout and stderr as text.
    """
    env = {
        **os.environ,
        "CLAUDE_PROJECT_DIR": str(project),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_CONTINUATION_MARKER": str(project / ".fake-ran"),
    }
    payload = {"agent_name": agent, "session_id": "s1"}
    return subprocess.run(
        ["bash", str(shipped_path("vibe-hooks") / "vibe_continuation_state.sh")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_vibe_continuation_state_ignores_agent_name(
    tmp_path: Path, bin_with_fake_forge_continuation: Path
) -> None:
    """SCENARIO: payloads with different configured agent names.

    EXPECTED BEHAVIOR: identical behavior — the script refreshes the panel
    when the note and forge-continuation exist, regardless of agent_name;
    main-session-only is the hook matcher's job (match = "main").

    Args:
        tmp_path: Project dir used as ``CLAUDE_PROJECT_DIR``.
        bin_with_fake_forge_continuation: Fake bin dir fixture.
    """
    (tmp_path / ".plan").mkdir()
    (tmp_path / ".plan" / "CONTINUATION.md").write_text(
        _panel_note_with_stamp("2026-01-01T0000Z")
    )
    for agent in ("default", "some-subagent"):
        result = _run_vibe_continuation_state(
            tmp_path, bin_with_fake_forge_continuation, agent=agent
        )
        assert result.returncode == 0
    assert (tmp_path / ".fake-ran").read_text().count("ran state") == 2


def test_vibe_continuation_state_silent_without_note(
    tmp_path: Path, bin_with_fake_forge_continuation: Path
) -> None:
    """SCENARIO: no .plan/CONTINUATION.md in the project.

    EXPECTED BEHAVIOR: exit 0, no output, forge-continuation never run.

    Args:
        tmp_path: Project dir used as ``CLAUDE_PROJECT_DIR``.
        bin_with_fake_forge_continuation: Fake bin dir fixture.
    """
    result = _run_vibe_continuation_state(tmp_path, bin_with_fake_forge_continuation)
    assert result.returncode == 0
    assert result.stdout == ""
    assert not (tmp_path / ".fake-ran").exists()


def test_vibe_continuation_state_finds_cli_via_generated_path_prefix(
    tmp_path: Path, bin_with_fake_forge_continuation: Path
) -> None:
    """SCENARIO: hook environment PATH lacks the CLI's bin dir (#1299).

    EXPECTED BEHAVIOR: run through the generated command form —
    ``PATH=<env bin>:$PATH <absolute script>`` — with a base PATH that does
    NOT contain the CLI, the script still finds forge-continuation via the
    prefix and refreshes the panel. Without the prefix the same environment
    silently no-ops (the reproduced bug).

    Args:
        tmp_path: Project dir used as ``CLAUDE_PROJECT_DIR``.
        bin_with_fake_forge_continuation: Fake bin dir fixture, standing in
            for the generating env's bin that the generator bakes in.
    """
    (tmp_path / ".plan").mkdir()
    (tmp_path / ".plan" / "CONTINUATION.md").write_text(
        _panel_note_with_stamp("2026-01-01T0000Z")
    )
    script = shipped_path("vibe-hooks") / "vibe_continuation_state.sh"
    fake_bin = bin_with_fake_forge_continuation
    # Exact generated form: PATH prefix + shlex-quoted absolute script path,
    # executed via sh -c relying on the script's shebang and exec bit.
    command = f"PATH={shlex.quote(str(fake_bin))}:$PATH {shlex.quote(str(script))}"
    env = {
        "PATH": "/usr/bin:/bin",
        "CLAUDE_PROJECT_DIR": str(tmp_path),
        "FAKE_CONTINUATION_MARKER": str(tmp_path / ".fake-ran"),
    }
    payload = json.dumps({"agent_name": "default", "session_id": "s1"})

    without_prefix = subprocess.run(
        ["bash", str(script)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert without_prefix.returncode == 0
    assert not (tmp_path / ".fake-ran").exists()  # the bug: silent no-op

    with_prefix = subprocess.run(
        ["sh", "-c", command],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert with_prefix.returncode == 0
    assert "ran state" in (tmp_path / ".fake-ran").read_text()
