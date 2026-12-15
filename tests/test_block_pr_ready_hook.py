"""Tests for the block_pr_ready guard — forward blocked, reverse allowed.

# MOCKING STRATEGY: the real hook script runs with a canned command on stdin;
# the lib/ scripts it sources ship next to it in src/forge/data/claude-hooks.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest


HOOK = Path(__file__).parent.parent / "src/forge/data/claude-hooks/block_pr_ready.sh"


def _run_hook(command: str) -> subprocess.CompletedProcess[str]:
    """Run the guard with *command* as the agent-typed input.

    Args:
        command: The command string fed on stdin.

    Returns:
        The completed process.
    """
    payload = json.dumps({"tool_input": {"command": command}})
    return subprocess.run(
        ["bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )


def test_bare_ready_is_blocked() -> None:
    """SCENARIO: `gh pr ready 5` at an invocation position.

    EXPECTED BEHAVIOR: exit 2, BLOCKED on stderr naming forge-pr-ready.
    """
    proc = _run_hook("gh pr ready 5")
    assert proc.returncode == 2
    assert "BLOCKED" in proc.stderr


def test_ready_undo_is_allowed_for_the_reverse_transition() -> None:
    """SCENARIO: `gh pr ready --undo 5` — the ready→draft direction.

    Withdrawing a readiness claim needs no wrap-up evidence, so the guard
    written for asserting readiness must not catch it (FOUNDATION §6
    mandates the transition on rework).
    EXPECTED BEHAVIOR: exit 0.
    """
    proc = _run_hook("gh pr ready --undo 5")
    assert proc.returncode == 0


def test_ready_mentioned_in_text_is_allowed() -> None:
    """SCENARIO: the command appears only as quoted text.

    EXPECTED BEHAVIOR: exit 0 — command_positions only matches invocations.
    """
    proc = _run_hook('echo "run gh pr ready 5 by hand"')
    assert proc.returncode == 0


@pytest.mark.parametrize("cmd", ["gh pr ready 5", "gh pr ready --repo o/r 5"])
def test_variants_still_blocked(cmd: str) -> None:
    """SCENARIO: option-bearing invocations of the forward transition.

    Args:
        cmd: The `gh pr ready` invocation to feed the hook.

    EXPECTED BEHAVIOR: exit 2.
    """
    assert _run_hook(cmd).returncode == 2
