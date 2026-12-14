"""Tests for the forge-scratch-repo carve-out in the git guard hooks (#1165)."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from forge.instruction_files import shipped_path


def _run_guard(script: str, command: str) -> subprocess.CompletedProcess[str]:
    """Run a shipped guard hook on a Bash command payload.

    Args:
        script: Guard file name in the shipped hooks directory.
        command: The Bash command in the payload.

    Returns:
        The completed process with stdout/stderr as text.
    """
    env = {k: v for k, v in os.environ.items() if k != "FORGE_HOOK_AGENT"}
    payload = {
        "agent_type": "agent",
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


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    """A real git repo carrying the forge.scratchRepo marker.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        Path of the scratch repo.
    """
    repo = tmp_path / "forge-scratch-x"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "forge.scratchRepo", "true"], check=True
    )
    return repo


@pytest.fixture
def plain_repo(tmp_path: Path) -> Path:
    """A real git repo WITHOUT the marker (must never be carved out).

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        Path of the unmarked repo.
    """
    repo = tmp_path / "plain"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    return repo


def test_scratch_commit_allowed(scratch: Path) -> None:
    """Git -C <scratch> commit passes block_raw_git.

    Args:
        scratch: Marked scratch repo fixture.
    """
    result = _run_guard("block_raw_git.sh", f"git -C {scratch} commit -m x")
    assert result.returncode == 0, result.stderr


def test_real_checkout_commit_blocked(scratch: Path, tmp_path: Path) -> None:
    """Git commit without a scratch path stays blocked.

    Args:
        scratch: Marked scratch repo (unused, keeps tmp_path shared).
        tmp_path: Pytest's per-test temporary directory.
    """
    result = _run_guard("block_raw_git.sh", "git commit -m x")
    assert result.returncode == 2
    assert "BLOCKED" in result.stderr


def test_scratch_push_still_blocked(scratch: Path) -> None:
    """Push is never carved out, even addressed at a scratch repo.

    Args:
        scratch: Marked scratch repo fixture.
    """
    result = _run_guard("block_raw_git.sh", f"git -C {scratch} push origin main")
    assert result.returncode == 2


def test_unmarked_repo_not_carved_out(plain_repo: Path) -> None:
    """A repo without the marker is treated as the real checkout.

    Args:
        plain_repo: Unmarked repo fixture.
    """
    result = _run_guard("block_raw_git.sh", f"git -C {plain_repo} commit -m x")
    assert result.returncode == 2


def test_symlink_spoof_blocked(scratch: Path, tmp_path: Path) -> None:
    """A forge-scratch-* symlink pointing elsewhere does not carve out.

    Args:
        scratch: Marked scratch repo (target of the spoof is the cwd).
        tmp_path: Pytest's per-test temporary directory.
    """
    spoof = tmp_path / "forge-scratch-spoof"
    spoof.symlink_to(Path.cwd())
    result = _run_guard("block_raw_git.sh", f"git -C {spoof} commit -m x")
    assert result.returncode == 2


def test_scratch_reset_allowed(scratch: Path) -> None:
    """Git -C <scratch> reset --hard passes block_git_destructive.

    Args:
        scratch: Marked scratch repo fixture.
    """
    result = _run_guard("block_git_destructive.sh", f"git -C {scratch} reset --hard")
    assert result.returncode == 0, result.stderr


def test_scratch_rebase_allowed(scratch: Path) -> None:
    """Git -C <scratch> rebase passes block_git_rebase.

    Args:
        scratch: Marked scratch repo fixture.
    """
    result = _run_guard("block_git_rebase.sh", f"git -C {scratch} rebase main")
    assert result.returncode == 0, result.stderr


def test_real_checkout_rebase_blocked() -> None:
    """Git rebase without a scratch path stays blocked."""
    result = _run_guard("block_git_rebase.sh", "git rebase main")
    assert result.returncode == 2


def test_mixed_command_still_blocks_real_half(scratch: Path) -> None:
    """A mixed command (scratch commit + real commit) still blocks.

    Args:
        scratch: Marked scratch repo fixture.
    """
    result = _run_guard(
        "block_raw_git.sh", f"git -C {scratch} commit -m x; git commit -m y"
    )
    assert result.returncode == 2
