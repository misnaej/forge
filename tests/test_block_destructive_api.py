"""Tests for the block_destructive_api.sh guard hook."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from forge.instruction_files import shipped_path


def _run_guard(command: str) -> subprocess.CompletedProcess[str]:
    """Run block_destructive_api.sh on a Bash command payload.

    Args:
        command: The Bash command text in the tool payload.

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
        [str(shipped_path("claude-hooks") / "block_destructive_api.sh")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("gh api -X DELETE repos/o/r/releases/1", id="rest-delete-release"),
        pytest.param("gh api --method DELETE repos/o/r", id="rest-delete-repo"),
        pytest.param(
            "gh api -X delete repos/o/r/git/refs/tags/v1",
            id="rest-delete-tag-lowercase",
        ),
        pytest.param("gh release delete v1.0.0", id="wrapper-release-delete"),
        pytest.param("gh repo delete o/r --yes", id="wrapper-repo-delete"),
        pytest.param("gh run delete 123", id="wrapper-run-delete"),
        pytest.param(
            'gh api graphql -f query="mutation { deleteRef { x } }"',
            id="graphql-delete-ref",
        ),
    ],
)
def test_destructive_calls_are_blocked(command: str) -> None:
    """Behavior: every destructive gh form exits 2 with a BLOCKED message.

    Args:
        command: The destructive command under test.
    """
    result = _run_guard(command)
    assert result.returncode == 2, result.stderr
    assert "BLOCKED" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("gh api repos/o/r/releases", id="rest-get"),
        pytest.param("gh api -X PATCH repos/o/r/issues/1 -f title=x", id="rest-patch"),
        pytest.param(
            'gh api graphql -f query="{ viewer { login } }"', id="graphql-read"
        ),
        pytest.param("gh repo view o/r", id="gh-read"),
        pytest.param("git status", id="no-gh"),
        pytest.param('echo "gh api -X DELETE x"', id="quoted-mention"),
    ],
)
def test_non_destructive_calls_pass(command: str) -> None:
    """Behavior: read-only and quoted-mention commands exit 0.

    Args:
        command: The non-destructive command under test.
    """
    result = _run_guard(command)
    assert result.returncode == 0, result.stderr


def test_missing_lib_fails_closed(tmp_path: Path) -> None:
    """Behavior: a missing command-utils lib exits 2 (BLOCKED), never 127.

    Args:
        tmp_path: Directory holding the hook copy without its lib.
    """
    hook_dir = tmp_path / "hooks"
    hook_dir.mkdir()
    shutil.copy(
        shipped_path("claude-hooks") / "block_destructive_api.sh",
        hook_dir / "block_destructive_api.sh",
    )
    payload = {
        "agent_type": "agent",
        "agent_id": "",
        "session_id": "s1",
        "cwd": ".",
        "tool_input": {"command": "gh api -X DELETE repos/o/r"},
    }
    result = subprocess.run(
        [str(hook_dir / "block_destructive_api.sh")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "BLOCKED" in result.stderr
