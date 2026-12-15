"""Tests for forge.pr_draft — return a ready PR to draft, no evidence gate.

# MOCKING STRATEGY: `subprocess.run` is faked to record the `gh` argv; the
# point under test is that no wrap-up/squash listing is consulted at all.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from forge import pr_draft


if TYPE_CHECKING:
    import pytest


def test_pr_draft_calls_gh_ready_undo_without_any_evidence_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SCENARIO: `forge-pr-draft 7`; no comments listed anywhere.

    Withdrawing readiness verifies nothing, so the CLI must not consult the
    wrap-up/squash markers — a reworked PR's wrap-up names the old head by
    construction.
    EXPECTED BEHAVIOR: exit 0, argv ["gh", "pr", "ready", "--undo", "7"].
    """
    monkeypatch.setattr(sys, "argv", ["forge-pr-draft", "7"])
    calls: list[list[str]] = []

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[int]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(pr_draft.subprocess, "run", _fake_run)

    def _forbidden(*args: object, **kwargs: object) -> None:
        msg = "pr_draft must not list PR comments — no evidence gate"
        raise AssertionError(msg)

    monkeypatch.setattr(pr_draft, "list_marker_comments", _forbidden, raising=False)
    assert pr_draft.main() == 0
    assert calls == [["gh", "pr", "ready", "--undo", "7"]]


def test_pr_draft_returns_2_when_gh_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """SCENARIO: `gh pr ready --undo` exits non-zero.

    EXPECTED BEHAVIOR: exit 2.
    """
    monkeypatch.setattr(sys, "argv", ["forge-pr-draft", "7"])

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[int]:
        return subprocess.CompletedProcess(cmd, 1)

    monkeypatch.setattr(pr_draft.subprocess, "run", _fake_run)
    assert pr_draft.main() == 2
