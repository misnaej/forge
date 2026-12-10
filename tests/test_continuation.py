"""Tests for ``forge.continuation`` — the ``forge-continuation`` CLI.

# MOCKING STRATEGY: the panel itself is real (``tmp_path`` git repo with a
# gitignored ``.plan/``). Only ``read_pr_state`` — the GitHub seam — is
# stubbed where a test drives ``--with-pr``; ``gh`` is faked for the reader's
# own tests via ``forge.continuation.subprocess.run``.
"""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest

from forge import continuation as cont
from forge import continuation_state as cs
from forge.run_context import _CI_MARKERS
from tests.conftest import commit_all, init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def _not_in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear every CI marker so the CI guard is off unless a test sets it."""
    for name in _CI_MARKERS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def ignored_repo(tmp_path: Path) -> Path:
    """A git repo with one commit and ``.plan/`` gitignored.

    Returns:
        The repo root.
    """
    init_git_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".plan/\n", encoding="utf-8")
    commit_all(tmp_path, "ignore plan")
    return tmp_path


def _text(root: Path) -> str:
    """Return the handoff note under *root*.

    Args:
        root: The repository root path.

    Returns:
        The text content of the continuation note.
    """
    return (root / cs.CONTINUATION_PATH).read_text(encoding="utf-8")


def _stub_pr(monkeypatch: pytest.MonkeyPatch, state: cs.PrState | None) -> list[Path]:
    """Make the PR read return *state*; return the roots it was asked about.

    Args:
        monkeypatch: Pytest fixture for patching.
        state: The PR state to return from the stubbed read.

    Returns:
        A list that accumulates the root paths passed to read_pr_state.
    """
    calls: list[Path] = []

    def _read(root: Path) -> cs.PrState | None:
        calls.append(root)
        return state

    monkeypatch.setattr(cont, "read_pr_state", _read)
    return calls


def test_state_without_with_pr_never_reads_github(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The commit-path write is offline: no PR read, attempt recorded."""
    calls = _stub_pr(monkeypatch, None)
    rc = cont.main(["state", "--attempt", "blocked:ruff"], repo_root=ignored_repo)
    assert rc == 0
    assert calls == []
    assert "- last-attempt: blocked:ruff" in _text(ignored_repo)


def test_with_pr_refreshes_and_a_failed_read_keeps_the_last_fields(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--with-pr`` writes fresh fields; an unreadable PR reports unknown."""
    good = cs.PrState("61", "clean", "passed", "fresh", "abc1234")
    _stub_pr(monkeypatch, good)
    assert cont.main(["state", "--with-pr"], repo_root=ignored_repo) == 0
    assert "- pr: 61 (as of abc1234)" in _text(ignored_repo)
    _stub_pr(monkeypatch, None)
    assert cont.main(["state", "--with-pr"], repo_root=ignored_repo) == 0
    # A failed re-read must not carry the previous answer forward.
    assert "- pr: unknown" in _text(ignored_repo)


def test_state_exits_one_when_markers_refuse_the_write(ignored_repo: Path) -> None:
    """A refused write is a failing exit, not a silent skip."""
    path = ignored_repo / cs.CONTINUATION_PATH
    path.parent.mkdir()
    path.write_text(f"{cs.BEGIN_MARKER}\n{cs.BEGIN_MARKER}\n", encoding="utf-8")
    assert cont.main(["state"], repo_root=ignored_repo) == 1


def test_state_in_ci_exits_zero_and_writes_nothing(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI is a deliberate skip: success exit, no file, no PR read."""
    monkeypatch.setenv("CI", "1")
    calls = _stub_pr(monkeypatch, None)
    assert cont.main(["state", "--with-pr"], repo_root=ignored_repo) == 0
    assert calls == []
    assert not (ignored_repo / cs.CONTINUATION_PATH).exists()


def test_check_reports_usage_within_and_over_budget(
    ignored_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``check`` prints used/budget and the verdict, exiting 0."""
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    assert "1/3 lines (within budget)" in capsys.readouterr().out
    path = ignored_repo / cs.CONTINUATION_PATH
    path.write_text(_text(ignored_repo) + "\na\nb\nc\nd\n", encoding="utf-8")
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    assert "over budget" in capsys.readouterr().out


def test_check_exits_one_on_duplicate_markers(
    ignored_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Duplicate or mismatched markers fail ``check`` and are named."""
    path = ignored_repo / cs.CONTINUATION_PATH
    path.parent.mkdir()
    path.write_text(f"{cs.BEGIN_MARKER}\n{cs.BEGIN_MARKER}\n{cs.END_MARKER}\n")
    assert cont.main(["check"], repo_root=ignored_repo) == 1
    assert "expected one" in capsys.readouterr().out


def test_check_with_no_note_is_a_no_op(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An absent note is nothing to check, not an error."""
    assert cont.main(["check"], repo_root=tmp_path) == 0
    assert "absent" in capsys.readouterr().out


def _fake_gh_landed(
    monkeypatch: pytest.MonkeyPatch, payload: str, *, returncode: int = 1
) -> None:
    """Fake gh api graphql for staleness read, preserving gh-exit-1-with-data shape.

    A number that is only an issue or only a PR makes the other GraphQL
    alias a NOT_FOUND error, so real ``gh`` exits 1 while ``data`` is
    present; the fake reproduces that to lock the parse-anyway contract.

    Args:
        monkeypatch: Pytest fixture for patching.
        payload: The JSON stdout the fake returns.
        returncode: The fake's exit code (1 by default, matching GraphQL
            partial errors).
    """

    def _run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], returncode, payload, "NOT_FOUND")

    monkeypatch.setattr(cont.subprocess, "run", _run)


def test_check_reports_landed_reference(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A written line naming a closed issue prints the landed-work line; rc 0.

    Detects: staleness line missing/wrong.
    """
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)
    monkeypatch.setattr(cont, "github_slug", lambda _: "o/r")
    _fake_gh_landed(
        monkeypatch, '{"data":{"repository":{"i0":{"state":"CLOSED"},"p0":null}}}'
    )
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n- Fixed issue #1\n", encoding="utf-8")
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "1 line(s) name work that has landed" in out
    assert "written section 3/3 lines" in out


def test_check_with_no_refs_skips_gh(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No ``#refs`` prints a zero landed count without any gh call.

    Detects: gh called needlessly / wrong count.
    """
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)

    def _run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        msg = "gh must not run when the written section has no references"
        raise AssertionError(msg)

    monkeypatch.setattr(cont.subprocess, "run", _run)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n- Some text without refs\n", encoding="utf-8")
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "0 line(s) name work that has landed" in out
    assert "written section 3/3 lines" in out


def test_check_staleness_unavailable_without_gh(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unusable gh prints "staleness unavailable" beside the usage line; rc 0.

    Detects: crash or fake-zero on gh failure.
    """
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)
    monkeypatch.setattr(cont, "github_slug", lambda _: "o/r")
    _fake_gh_landed(monkeypatch, "", returncode=1)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n- Fixed issue #1\n", encoding="utf-8")
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "staleness unavailable (gh not usable)" in out
    assert "written section 3/3 lines" in out


def test_check_strict_exits_nonzero_on_landed_and_over_budget(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``--strict`` exits 1 on a landed ref and when over budget, 0 when clean.

    Detects: --strict gate wiring.
    """
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)
    monkeypatch.setattr(cont, "github_slug", lambda _: "o/r")
    _fake_gh_landed(
        monkeypatch, '{"data":{"repository":{"i0":{"state":"CLOSED"},"p0":null}}}'
    )
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n- Fixed issue #1\n", encoding="utf-8")
    assert cont.main(["check", "--strict"], repo_root=ignored_repo) == 1
    path.write_text(text + "\na\nb\nc\nd\n", encoding="utf-8")
    assert cont.main(["check", "--strict"], repo_root=ignored_repo) == 1
    path.write_text(text + "\n- Regular text\n", encoding="utf-8")
    assert cont.main(["check", "--strict"], repo_root=ignored_repo) == 0


def test_check_staleness_over_ref_cap_unavailable(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """More than the reference cap prints "staleness unavailable"; rc 0.

    Detects: cap behavior (no unbounded gh fan-out).
    """
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 60\n", encoding="utf-8"
    )
    cont.main(["state"], repo_root=ignored_repo)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    new_lines = "\n".join(f"- Fixed issue #{i}" for i in range(1, 12))
    path.write_text(text + "\n" + new_lines + "\n", encoding="utf-8")

    def _run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        msg = "gh must not run past the reference cap"
        raise AssertionError(msg)

    monkeypatch.setattr(cont.subprocess, "run", _run)
    assert cont.main(["check"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "staleness unavailable" in out


def _fake_gh(
    monkeypatch: pytest.MonkeyPatch, *, returncode: int, stdout: str, stderr: str = ""
) -> None:
    """Replace every subprocess call with one fixed ``gh`` result.

    Args:
        monkeypatch: Pytest fixture for patching.
        returncode: The return code to always return.
        stdout: The stdout to always return.
        stderr: The stderr to always return (defaults to empty string).
    """

    def _run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], returncode, stdout, stderr)

    monkeypatch.setattr(cont.subprocess, "run", _run)


def test_read_pr_state_reads_an_open_pr(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An open PR yields sanitized fields labelled with its head SHA."""
    view = {
        "number": 61,
        "state": "OPEN",
        "headRefOid": "abc1234deadbeef",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [],
    }
    _fake_gh(monkeypatch, returncode=0, stdout=json.dumps(view))
    monkeypatch.setattr(
        cont, "wrapup_freshness", lambda _n: type("F", (), {"fresh": True})()
    )
    state = cont.read_pr_state(ignored_repo)
    assert state is not None
    assert (state.number, state.as_of, state.wrapup) == ("61", "abc1234", "fresh")


def test_read_pr_state_skipped_draft_ci_reads_not_run(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A draft whose checks were all skipped never reads as passed in the panel."""
    view = {
        "number": 61,
        "state": "OPEN",
        "headRefOid": "abc1234deadbeef",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "isDraft": True,
        "statusCheckRollup": [
            {"name": "ci", "status": "COMPLETED", "conclusion": "SKIPPED"}
        ],
    }
    _fake_gh(monkeypatch, returncode=0, stdout=json.dumps(view))
    monkeypatch.setattr(
        cont, "wrapup_freshness", lambda _n: type("F", (), {"fresh": True})()
    )
    state = cont.read_pr_state(ignored_repo)
    assert state is not None
    assert state.ci == "CI-not-run-1-skipped-draft-PR"


def test_read_pr_state_failed_ci_token_ignores_the_name_code_span(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing check reads ``failed:-<name>``; the wrap-up's backticks drop out."""
    view = {
        "number": 61,
        "state": "OPEN",
        "headRefOid": "abc1234deadbeef",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [
            {"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}
        ],
    }
    _fake_gh(monkeypatch, returncode=0, stdout=json.dumps(view))
    monkeypatch.setattr(
        cont, "wrapup_freshness", lambda _n: type("F", (), {"fresh": True})()
    )
    state = cont.read_pr_state(ignored_repo)
    assert state is not None
    assert state.ci == "failed:-test"


def test_read_pr_state_no_pr_is_none_fields_and_other_errors_are_unreadable(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``no pull requests found`` means no PR; any other failure means unknown."""
    _fake_gh(
        monkeypatch,
        returncode=1,
        stdout="",
        stderr='no pull requests found for branch "x"',
    )
    state = cont.read_pr_state(ignored_repo)
    assert state is not None
    assert state.number == "none"
    _fake_gh(monkeypatch, returncode=1, stdout="", stderr="HTTP 502")
    assert cont.read_pr_state(ignored_repo) is None


def test_reset_replaces_written_section_with_skeleton(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``reset`` rewrites the written half to the five §10 headings, keeps the panel."""
    monkeypatch.delenv("CI", raising=False)
    cont.main(["state"], repo_root=ignored_repo)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\nold handoff content\nmore lines\n", encoding="utf-8")

    assert cont.main(["reset", "--force"], repo_root=ignored_repo) == 0

    new_text = path.read_text(encoding="utf-8")
    assert "## Intent" in new_text
    assert "## Next step" in new_text
    assert "old handoff content" not in new_text
    assert cs.BEGIN_MARKER in new_text
    assert cs.END_MARKER in new_text


def test_reset_refuses_on_dirty_tree_without_force(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dirty tree blocks reset; --force overrides."""
    monkeypatch.delenv("CI", raising=False)
    cont.main(["state"], repo_root=ignored_repo)
    (ignored_repo / "dirty.txt").write_text("wip\n", encoding="utf-8")

    assert cont.main(["reset"], repo_root=ignored_repo) == 1
    assert cont.main(["reset", "--force"], repo_root=ignored_repo) == 0


def test_reset_in_ci_is_a_noop(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI self-skips: exit 0, no file written."""
    monkeypatch.setenv("CI", "1")
    assert cont.main(["reset"], repo_root=ignored_repo) == 0
    assert not (ignored_repo / cs.CONTINUATION_PATH).exists()


def test_reset_uses_forward_only_skeleton(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``reset`` writes the four forward-only headings, not the old five."""
    monkeypatch.delenv("CI", raising=False)
    cont.main(["state"], repo_root=ignored_repo)
    assert cont.main(["reset", "--force"], repo_root=ignored_repo) == 0
    text = _note(ignored_repo).read_text(encoding="utf-8")
    assert "## Intent" in text
    assert "## Follow-ups (parked)" in text
    assert "## Constraints" in text
    assert "## Next step" in text
    assert "## Decisions and why" not in text
    assert "## What was rejected" not in text
    assert "## Open question" not in text


def test_check_reports_legacy_format(
    ignored_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``check`` names a legacy note and suggests the migration command."""
    path = ignored_repo / cs.CONTINUATION_PATH
    path.parent.mkdir()
    path.write_text(
        f"{cs.BEGIN_MARKER}\n{cs.END_MARKER}\n\n"
        "## Recent activity (auto-appended)\n- old line\n",
        encoding="utf-8",
    )
    cont.main(["check"], repo_root=ignored_repo)
    out = capsys.readouterr().out
    assert "legacy format detected" in out


def test_handoff_clean_note_exits_zero_and_prints_safe_line(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A clean note: handoff exits 0 and prints the safe-to-clear line."""
    monkeypatch.setattr(cont, "read_pr_state", lambda _root: None)
    assert cont.main(["handoff"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "handoff complete — /clear is safe now" in out


def test_handoff_collapses_landed_refs(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A written line naming a landed PR is collapsed to `- PR #N merged`."""
    monkeypatch.setattr(cont, "read_pr_state", lambda _root: None)
    cont.main(["state"], repo_root=ignored_repo)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n- Fixed issue #5\n- Some other line\n", encoding="utf-8")
    monkeypatch.setattr(cont, "github_slug", lambda _: "o/r")
    _fake_gh_landed(
        monkeypatch, '{"data":{"repository":{"i0":{"state":"CLOSED"},"p0":null}}}'
    )
    assert cont.main(["handoff"], repo_root=ignored_repo) == 0
    out = capsys.readouterr().out
    assert "handoff complete" in out
    new_text = path.read_text(encoding="utf-8")
    assert "- PR #5 merged" in new_text
    assert "- Fixed issue #5" not in new_text
    assert "- Some other line" in new_text


def test_handoff_blocked_on_over_budget_exits_one(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An over-budget note leaves blockers: handoff exits 1."""
    (ignored_repo / "pyproject.toml").write_text(
        "[tool.forge.continuation]\njudgment_max_lines = 3\n", encoding="utf-8"
    )
    monkeypatch.setattr(cont, "read_pr_state", lambda _root: None)
    cont.main(["state"], repo_root=ignored_repo)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\na\nb\nc\nd\n", encoding="utf-8")
    assert cont.main(["handoff"], repo_root=ignored_repo) == 1
    out = capsys.readouterr().out
    assert "blockers remain" in out


def test_handoff_refuses_on_legacy_note(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A legacy-format note is refused with the migration hint."""
    monkeypatch.setattr(cont, "read_pr_state", lambda _root: None)
    path = ignored_repo / cs.CONTINUATION_PATH
    path.parent.mkdir()
    path.write_text(
        f"{cs.BEGIN_MARKER}\n{cs.END_MARKER}\n\n"
        "## Recent activity (auto-appended)\n- old line\n",
        encoding="utf-8",
    )
    assert cont.main(["handoff"], repo_root=ignored_repo) == 1
    out = capsys.readouterr().out
    assert "legacy format detected" in out


def test_handoff_collapse_preserves_text_before_the_panel(
    ignored_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A note with prose before BEGIN_MARKER keeps it exactly once after collapse."""
    monkeypatch.setattr(cont, "read_pr_state", lambda _root: None)
    cont.main(["state"], repo_root=ignored_repo)
    path = ignored_repo / cs.CONTINUATION_PATH
    text = path.read_text(encoding="utf-8")
    span = cs.panel_span(text)
    assert span is not None
    prefixed = "# Continuation Log\n\n" + text
    path.write_text(prefixed + "\n- Fixed issue #7\n", encoding="utf-8")
    monkeypatch.setattr(cont, "github_slug", lambda _: "o/r")
    _fake_gh_landed(
        monkeypatch, '{"data":{"repository":{"i0":{"state":"CLOSED"},"p0":null}}}'
    )
    assert cont.main(["handoff"], repo_root=ignored_repo) == 0
    new_text = path.read_text(encoding="utf-8")
    assert new_text.count("# Continuation Log") == 1
    assert "- PR #7 merged" in new_text
    assert "- Fixed issue #7" not in new_text


def test_handoff_in_ci_is_a_noop(
    ignored_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI self-skips handoff: exit 0, no file written."""
    monkeypatch.setenv("CI", "1")
    assert cont.main(["handoff"], repo_root=ignored_repo) == 0
    assert not (ignored_repo / cs.CONTINUATION_PATH).exists()


def _note(root: Path) -> Path:
    """Return the handoff note path under *root*.

    Args:
        root: The repository root path.

    Returns:
        The path to the continuation note file.
    """
    return root / cs.CONTINUATION_PATH
