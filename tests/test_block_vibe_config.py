"""Black-box tests for claude-hooks/block_vibe_config.sh.

# MOCKING STRATEGY: the guard is a standalone bash + jq script. Each test
# synthesizes a JSON hook payload, runs the script via subprocess with
# cwd=tmp_path, and asserts the exit code (0 allow / 2 block) plus the
# BLOCKED marker on stderr. No forge Python is imported; no mocks — the
# script itself is the unit under test.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest


GUARD = Path(__file__).parent.parent / "claude-hooks" / "block_vibe_config.sh"


def _run_guard(payload: dict, cwd: Path) -> subprocess.CompletedProcess[bytes]:
    """Run the guard script with a JSON payload on stdin.

    Args:
        payload: The hook payload dict.
        cwd: Working directory for the subprocess (tmp_path).

    Returns:
        The completed process.
    """
    return subprocess.run(
        ["bash", str(GUARD)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        cwd=cwd,
        check=False,
    )


def _bash_payload(command: str) -> dict:
    """Build a pre_tool bash payload.

    Args:
        command: The shell command string.

    Returns:
        Payload dict.
    """
    return {
        "hook_event_name": "pre_tool",
        "cwd": ".",
        "tool_name": "file_system.bash",
        "tool_input": {"command": command},
    }


def _edit_payload(file_path: str, *, edits: bool = False) -> dict:
    """Build a pre_tool edit payload.

    Args:
        file_path: The file being edited.
        edits: When True, nest the path in an edits[] array instead.

    Returns:
        Payload dict.
    """
    tool_input: dict = (
        {"edits": [{"file_path": file_path}]} if edits else {"file_path": file_path}
    )
    return {
        "hook_event_name": "pre_tool",
        "cwd": ".",
        "tool_name": "edit",
        "tool_input": tool_input,
    }


BLOCKED_COMMANDS = [
    pytest.param("rm -f .vibe/hooks.toml", id="rm-relative"),
    pytest.param("rm -rf .vibe", id="rm-dir"),
    pytest.param("rm -rf .vibe/", id="rm-dir-slash"),
    pytest.param("mv .vibe /tmp", id="mv-dir"),
    pytest.param("cp /tmp/evil .vibe/hooks.toml", id="cp-over"),
    pytest.param("echo x > .vibe/hooks.toml", id="redirect-over"),
    pytest.param("echo x >> .vibe/forge-roster.json", id="redirect-append"),
    pytest.param("sed -i s/x/y/ .vibe/forge-roster.json", id="sed-in-place"),
    pytest.param("python3 -c \"open('.vibe/hooks.toml','w')\"", id="python-writer"),
    pytest.param('F=.vibe/hooks.toml; rm -f "$F"', id="variable-indirection"),
    pytest.param("rm .agents/skills/pr/SKILL.md", id="rm-agents"),
    pytest.param("echo hi > AGENTS.md", id="redirect-agents-md"),
    pytest.param("rm -rf .vibe; echo done", id="rm-dir-then-echo"),
    pytest.param('rm -rf ".vibe"', id="rm-quoted-dir"),
    pytest.param("echo $(rm -rf .vibe)", id="command-substitution"),
    pytest.param(
        "python3 -c \"import shutil; shutil.rmtree('.vibe')\"", id="python-rmtree"
    ),
    pytest.param('D=.vibe; rm -rf "$D"', id="dir-variable-indirection"),
    pytest.param("S=sed; $S -i s/a/b/ .vibe/hooks.toml", id="verb-indirection"),
    pytest.param("unlink .vibe/hooks.toml", id="unlink"),
    pytest.param("dd of=.vibe/hooks.toml if=/dev/zero", id="dd-overwrite"),
    pytest.param("find .vibe -delete", id="find-delete"),
    pytest.param(
        "python3 -c \"open('.vibe'+'/forge-roster.json','w')\"",
        id="python-constructed-path",
    ),
    pytest.param("echo x | tee .vibe/hooks.toml", id="tee-verb"),
    pytest.param("bash <<EOF\nrm -rf .vibe\nEOF", id="heredoc-body-rmrf"),
    pytest.param(
        "bash <<EOF\necho hello > .vibe/protected\nEOF", id="heredoc-redirect-target"
    ),
]


@pytest.mark.parametrize("command", BLOCKED_COMMANDS)
def test_bash_bypass_forms_blocked(command: str, tmp_path: Path) -> None:
    """SCENARIO: agent tries a destructive shell form against generated config.

    EXPECTED BEHAVIOR: exit 2 with BLOCKED on stderr.

    Args:
        command: Bash command fed to the guard.
    """
    result = _run_guard(_bash_payload(command), tmp_path)
    assert result.returncode == 2, result.stderr.decode()
    assert b"BLOCKED" in result.stderr


def test_absolute_path_blocked(tmp_path: Path) -> None:
    """SCENARIO: absolute path into .vibe/. EXPECTED BEHAVIOR: exit 2."""
    cmd = f"rm -f {tmp_path}/.vibe/hooks.toml"
    result = _run_guard(_bash_payload(cmd), tmp_path)
    assert result.returncode == 2


def test_edit_protected_file_blocked(tmp_path: Path) -> None:
    """SCENARIO: Edit tool on .vibe/hooks.toml. EXPECTED BEHAVIOR: exit 2."""
    result = _run_guard(_edit_payload(".vibe/hooks.toml"), tmp_path)
    assert result.returncode == 2


def test_edit_symlink_to_protected_blocked(tmp_path: Path) -> None:
    """SCENARIO: Edit via a symlink pointing at .vibe/hooks.toml.

    EXPECTED BEHAVIOR: realpath resolution blocks, exit 2.
    """
    (tmp_path / ".vibe").mkdir()
    (tmp_path / ".vibe" / "hooks.toml").write_text("x")
    (tmp_path / "link").symlink_to(tmp_path / ".vibe" / "hooks.toml")
    result = _run_guard(_edit_payload("link"), tmp_path)
    assert result.returncode == 2


def test_edit_array_entry_blocked(tmp_path: Path) -> None:
    """SCENARIO: edits[] array carries the protected path.

    EXPECTED BEHAVIOR: exit 2.
    """
    result = _run_guard(_edit_payload(".vibe/forge-roster.json", edits=True), tmp_path)
    assert result.returncode == 2


def test_write_agents_md_blocked(tmp_path: Path) -> None:
    """SCENARIO: Write tool on repo-root AGENTS.md.

    EXPECTED BEHAVIOR: exit 2.
    """
    payload = {
        "hook_event_name": "pre_tool",
        "cwd": ".",
        "tool_name": "write_file",
        "tool_input": {"file_path": "AGENTS.md"},
    }
    result = _run_guard(payload, tmp_path)
    assert result.returncode == 2


ALLOWED_COMMANDS = [
    pytest.param("git status", id="git-status"),
    pytest.param("cat AGENTS.md", id="read-agents-md"),
    pytest.param("grep foo .vibe/hooks.toml", id="grep-guard-config"),
    pytest.param("forge-precommit", id="forge-precommit"),
    pytest.param("install-forge-vibe", id="regenerator-cli"),
    pytest.param("python3 -m pytest tests/ -q", id="pytest"),
    pytest.param("cat .vibe/hooks.toml && ls", id="cat-and-ls"),
    pytest.param("grep -r AGENTS.md docs/ | wc -l", id="grep-wc"),
    pytest.param('echo "see .vibe" && git status', id="echo-git"),
    pytest.param("ls .agents/ && cat .vibe/forge-roster.json", id="ls-and-cat"),
    pytest.param("cat <<EOF\nsee .vibe for details\nEOF", id="heredoc-data-mention"),
]


@pytest.mark.parametrize("command", ALLOWED_COMMANDS)
def test_allowed_commands_pass(command: str, tmp_path: Path) -> None:
    """SCENARIO: ordinary read/navigation/regeneration commands.

    EXPECTED BEHAVIOR: exit 0, no BLOCKED marker.

    Args:
        command: Bash command fed to the guard.
    """
    result = _run_guard(_bash_payload(command), tmp_path)
    assert result.returncode == 0, result.stderr.decode()
    assert b"BLOCKED" not in result.stderr


def test_ordinary_edit_passes(tmp_path: Path) -> None:
    """SCENARIO: Edit on a normal source file. EXPECTED BEHAVIOR: exit 0."""
    result = _run_guard(_edit_payload("src/forge/doctor.py"), tmp_path)
    assert result.returncode == 0


def test_session_start_ignores_traversal_session_id(tmp_path: Path) -> None:
    """SCENARIO: post_agent payload with a path-traversal session_id.

    EXPECTED BEHAVIOR: exit 0, no marker file created outside .vibe/.session-markers.
    """
    script = (
        Path(__file__).parent.parent
        / "src"
        / "forge"
        / "data"
        / "vibe-hooks"
        / "vibe_session_start.sh"
    )
    payload = {
        "hook_event_name": "post_agent",
        "session_id": "../../escaped",
        "agent_name": "main",
        "cwd": str(tmp_path),
    }
    r = subprocess.run(
        ["bash", str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert r.returncode == 0
    assert not (tmp_path / "escaped").exists()


def test_session_start_injects_once_per_session(tmp_path: Path) -> None:
    """SCENARIO: first main-agent turn of a session with CONTINUATION.md present.

    EXPECTED BEHAVIOR: deny-inject reminder on turn 1, silent on turn 2.
    """
    script = (
        Path(__file__).parent.parent
        / "src"
        / "forge"
        / "data"
        / "vibe-hooks"
        / "vibe_session_start.sh"
    )
    (tmp_path / ".plan").mkdir()
    (tmp_path / ".plan" / "CONTINUATION.md").write_text("state")
    payload = {
        "hook_event_name": "post_agent",
        "session_id": "s1",
        "agent_name": "main",
        "cwd": str(tmp_path),
    }
    first = subprocess.run(
        ["bash", str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    second = subprocess.run(
        ["bash", str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert first.returncode == 0
    assert '"decision":"deny"' in first.stdout
    assert second.returncode == 0
    assert second.stdout.strip() == ""


def _session_start_reason(project: Path, clock_bin: Path, note: str) -> str:
    """Run vibe_session_start.sh on *note* under the fixed clock.

    Args:
        project: Project directory (cwd and CLAUDE_PROJECT_DIR).
        clock_bin: Bin dir holding the fixed-clock ``date`` shim.
        note: Body written to ``.plan/CONTINUATION.md``.

    Returns:
        The ``reason`` field of the deny decision the hook emitted.
    """
    script = (
        Path(__file__).parent.parent
        / "src"
        / "forge"
        / "data"
        / "vibe-hooks"
        / "vibe_session_start.sh"
    )
    (project / ".plan").mkdir(exist_ok=True)
    (project / ".plan" / "CONTINUATION.md").write_text(note)
    payload = {
        "hook_event_name": "post_agent",
        "session_id": "s1",
        "agent_name": "main",
        "cwd": str(project),
    }
    env = {
        **os.environ,
        "CLAUDE_PROJECT_DIR": str(project),
        "PATH": f"{clock_bin}{os.pathsep}{os.environ['PATH']}",
    }
    r = subprocess.run(
        ["bash", str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
        check=False,
    )
    assert r.returncode == 0
    return json.loads(r.stdout)["reason"]


def test_session_start_warns_on_stale_panel(
    tmp_path: Path, fixed_clock_bin: Path
) -> None:
    """SCENARIO: note stamped 8 days before the fixed clock.

    EXPECTED BEHAVIOR: warning follows the closing fence after a real blank
    line; no literal backslash-n leaks into the message.
    """
    reason = _session_start_reason(
        tmp_path, fixed_clock_bin, "- updated: 2026-12-05T0000Z by x\n"
    )
    assert "8 days ago" in reason
    assert "```\n\n⚠ The status panel was last updated" in reason
    assert "\\n" not in reason


def test_session_start_warns_when_stamp_missing(
    tmp_path: Path, fixed_clock_bin: Path
) -> None:
    """SCENARIO: note with no `updated:` line. EXPECTED BEHAVIOR: age-unknown."""
    reason = _session_start_reason(tmp_path, fixed_clock_bin, "state\n")
    assert "age is unknown" in reason
    assert "days ago" not in reason


def test_session_start_silent_on_fresh_panel(
    tmp_path: Path, fixed_clock_bin: Path
) -> None:
    """SCENARIO: note stamped today. EXPECTED BEHAVIOR: no staleness line."""
    reason = _session_start_reason(
        tmp_path, fixed_clock_bin, "- updated: 2026-12-13T1129Z by x\n"
    )
    assert "days ago" not in reason
    assert "age is unknown" not in reason
