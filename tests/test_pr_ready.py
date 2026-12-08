"""Tests for forge.pr_ready — ready a PR only with posted verification evidence.

# MOCKING STRATEGY: the GitHub surface is faked at the two seams the CLI
# uses — `list_marker_comments` (per marker) and `subprocess.run` (the
# final `gh pr ready`) — while HEAD resolution is stubbed at `_head_sha`,
# so no ephemeral repo or gh auth is needed. `wrapup_names_head` runs for
# real on the canned comment bodies, since that prefix match is the gate's
# load-bearing check.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from forge import pr_ready
from forge.gh_comments import SQUASH_MARKER, WRAPUP_MARKER


if TYPE_CHECKING:
    from pathlib import Path

    import pytest

HEAD = "abc1234def5678"


def _run_main(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    wrapups: list[dict[str, object]] | None,
    squash: list[dict[str, object]] | None,
    head: str | None = HEAD,
) -> tuple[int, list[list[str]]]:
    """Run `forge-pr-ready 7` with the GitHub surface stubbed.

    Args:
        monkeypatch: Pytest's monkeypatch fixture.
        tmp_path: Pytest's per-test temporary directory.
        wrapups: Value returned for the WRAPUP_MARKER listing (`None`
            simulates a failed listing).
        squash: Value returned for the SQUASH_MARKER listing.
        head: Stubbed HEAD sha; `None` simulates "not a git checkout".

    Returns:
        The exit code and the recorded `gh` argvs.
    """
    monkeypatch.setattr(pr_ready, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(pr_ready, "_head_sha", lambda _root: head)

    def _fake_list(pr_number: int, marker: str, **kwargs: object) -> object:
        if marker == WRAPUP_MARKER:
            return wrapups
        if marker == SQUASH_MARKER:
            return squash
        msg = f"unexpected marker {marker}"
        raise AssertionError(msg)

    monkeypatch.setattr(pr_ready, "list_marker_comments", _fake_list)
    monkeypatch.setattr(sys, "argv", ["forge-pr-ready", "7"])
    calls: list[list[str]] = []
    real_run = subprocess.run

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[int]:
        if cmd[:3] == ["gh", "pr", "ready"]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)
        return real_run(cmd, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pr_ready.subprocess, "run", _fake_run)
    return pr_ready.main(), calls


def test_pr_ready_readies_when_wrapup_names_head_and_squash_posted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: wrap-up verified-at naming HEAD + squash comment → gh runs, exit 0."""
    wrapups = [{"body": f"verified-at: {HEAD}\n\ntext\n{WRAPUP_MARKER}"}]
    squash = [{"body": f"title\n\n{SQUASH_MARKER}"}]
    code, calls = _run_main(monkeypatch, tmp_path, wrapups=wrapups, squash=squash)
    assert code == 0
    assert calls == [["gh", "pr", "ready", "7"]]


def test_pr_ready_refuses_when_no_wrapup_names_head(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: a wrap-up naming another SHA exits 2, gh never called."""
    wrapups = [{"body": "verified-at: 0000000ffff\n" + WRAPUP_MARKER}]
    code, calls = _run_main(
        monkeypatch, tmp_path, wrapups=wrapups, squash=[{"body": SQUASH_MARKER}]
    )
    assert code == 2
    assert calls == []


def test_pr_ready_refuses_without_a_squash_comment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: wrap-up verified but no squash comment exits 2, gh never called."""
    wrapups = [{"body": f"verified-at: {HEAD}\n{WRAPUP_MARKER}"}]
    code, calls = _run_main(monkeypatch, tmp_path, wrapups=wrapups, squash=[])
    assert code == 2
    assert calls == []


def test_pr_ready_refuses_when_the_comment_listing_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: an unreadable comment list is a refusal, never a pass."""
    code, calls = _run_main(
        monkeypatch,
        tmp_path,
        wrapups=None,
        squash=[{"body": SQUASH_MARKER}],
    )
    assert code == 2
    assert calls == []


def test_pr_ready_refuses_when_the_listing_throws(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: an exception from the comment listing fails closed — exit 2."""
    monkeypatch.setattr(pr_ready, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(pr_ready, "_head_sha", lambda _root: HEAD)

    def _boom(pr_number: int, marker: str, **kwargs: object) -> object:
        msg = "gh exploded"
        raise RuntimeError(msg)

    monkeypatch.setattr(pr_ready, "list_marker_comments", _boom)
    monkeypatch.setattr(sys, "argv", ["forge-pr-ready", "7"])
    calls: list[list[str]] = []

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[int]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(pr_ready.subprocess, "run", _fake_run)
    assert pr_ready.main() == 2
    assert calls == []


def test_pr_ready_refuses_outside_a_git_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Behavior: no HEAD means nothing to verify against — exit 2."""
    code, calls = _run_main(
        monkeypatch,
        tmp_path,
        wrapups=[{"body": f"verified-at: {HEAD}\n{WRAPUP_MARKER}"}],
        squash=[{"body": SQUASH_MARKER}],
        head=None,
    )
    assert code == 2
    assert calls == []
