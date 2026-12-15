"""Tests for forge.update_branch — base sync with mechanical conflict resolution."""

# MOCKING STRATEGY: git runs for real against a bare `origin` in tmp_path (no
# network). Faked only where the real tool is out of scope: the generator
# (`regenerate_artifact`, `regen_commands`) and the version-slot resolver
# deterministic writer. The pre-commit gate is a stub hook script that
# records `FORGE_MERGE_SYNC`.

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from forge import update_branch
from forge.git_utils import unmerged_paths
from forge.pr_plan import WrapupFreshness
from forge.update_branch import UpdateRefusedError
from tests.conftest import GIT_ENV, commit_all, git_stdout, init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


_SHARED = "one\ntwo\nthree\n"


def _repo_with_origin(tmp_path: Path) -> tuple[Path, Path]:
    """Build a checkout on `feature/x` whose `origin/main` is a real bare remote.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        The checkout root and the bare origin's path.
    """
    origin = tmp_path / "origin.git"
    origin.mkdir()
    git_stdout(origin, "init", "-q", "--bare", "-b", "main")
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    (repo / "shared.txt").write_text(_SHARED)
    commit_all(repo, "add shared")
    git_stdout(repo, "remote", "add", "origin", str(origin))
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "-b", "feature/x")
    return repo, origin


def _advance_origin(tmp_path: Path, origin: Path, files: dict[str, str]) -> None:
    """Push one commit writing *files* to `origin/main` from a second clone.

    Args:
        tmp_path: Pytest's per-test temporary directory.
        origin: The bare remote to push to.
        files: Repo-relative path to new content.
    """
    other = tmp_path / "other"
    if other.exists():
        git_stdout(other, "pull", "-q", "origin", "main")
    else:
        git_stdout(tmp_path, "clone", "-q", str(origin), str(other))
        git_stdout(other, "config", "user.name", "t")
        git_stdout(other, "config", "user.email", "t@t")
    for name, text in files.items():
        (other / name).parent.mkdir(parents=True, exist_ok=True)
        (other / name).write_text(text)
    commit_all(other, "base moves")
    git_stdout(other, "push", "-q", "origin", "main")


def _conflicted_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Build a repo where the branch and `origin/main` edit the same line.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        The checkout root and the bare origin's path.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"shared.txt": "one\nmain\nthree\n"})
    return repo, origin


def _merge_in_progress(repo: Path) -> bool:
    """Return whether a merge is paused in a checkout (MERGE_HEAD present).

    Args:
        repo: The checkout root to inspect.

    Returns:
        True when `.git/MERGE_HEAD` exists in `repo`.
    """
    return (repo / ".git" / "MERGE_HEAD").exists()


def _parents(repo: Path) -> list[str]:
    """Return the parent SHAs of the HEAD commit of a checkout.

    Args:
        repo: The checkout root to inspect.

    Returns:
        The parent SHAs of HEAD, in order.
    """
    return git_stdout(repo, "log", "-1", "--format=%P").split()


def _lessons(repo: Path) -> list[Path]:
    """Return the intake lesson files written under a checkout, sorted.

    Args:
        repo: The checkout root to inspect.

    Returns:
        Paths of `docs/intake/lessons/*.md` in `repo`, sorted by name.
    """
    return sorted((repo / "docs" / "intake" / "lessons").glob("*.md"))


def test_start_merges_commits_but_does_not_push_and_is_idempotent(
    tmp_path: Path,
) -> None:
    """SCENARIO: branch has one own commit; base gains an unrelated file; run twice.

    EXPECTED BEHAVIOR: first run commits a two-parent merge locally but
    leaves the remote untouched (origin's branch stays at its old tip);
    second run is up to date and adds no commit.
    """
    repo, origin = _repo_with_origin(tmp_path)
    git_stdout(repo, "push", "-q", "origin", "feature/x")
    remote_before = git_stdout(origin, "rev-parse", "feature/x").strip()
    (repo / "own.txt").write_text("mine\n")
    commit_all(repo, "branch own commit")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})

    assert update_branch.start(repo, None) == 0

    assert len(_parents(repo)) == 2
    head = git_stdout(repo, "rev-parse", "HEAD").strip()
    assert head != remote_before
    assert git_stdout(origin, "rev-parse", "feature/x").strip() == remote_before
    assert (repo / "unrelated.txt").read_text() == "moved\n"

    assert update_branch.start(repo, None) == 0
    assert git_stdout(repo, "rev-parse", "HEAD").strip() == head


def test_start_logs_that_the_merge_is_not_pushed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """SCENARIO: branch has one own commit; clean merge committed locally.

    EXPECTED BEHAVIOR: the log names the gated publish path
    (`forge-commit`), not a push.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "own.txt").write_text("mine\n")
    commit_all(repo, "branch own commit")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})

    with caplog.at_level("INFO"):
        assert update_branch.start(repo, None) == 0

    assert "not pushed" in caplog.text


def test_start_fast_forwards_a_branch_with_no_commits_of_its_own(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """SCENARIO: branch forked at the base tip, no own commits; base advanced.

    EXPECTED BEHAVIOR: HEAD moves to `origin/main` with no merge commit (an
    empty one would read "ahead 1" with nothing in it); the base's file is
    present, no merge is left in progress, the log says it fast-forwarded
    with nothing to merge, and a second run changes nothing.
    """
    repo, origin = _repo_with_origin(tmp_path)
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})

    with caplog.at_level("INFO"):
        assert update_branch.start(repo, None) == 0

    assert len(_parents(repo)) == 1
    head = git_stdout(repo, "rev-parse", "HEAD").strip()
    assert head == git_stdout(repo, "rev-parse", "origin/main").strip()
    assert (repo / "unrelated.txt").read_text() == "moved\n"
    assert not _merge_in_progress(repo)
    assert "fast-forwarded" in caplog.text
    assert "nothing to merge" in caplog.text

    assert update_branch.start(repo, None) == 0
    assert git_stdout(repo, "rev-parse", "HEAD").strip() == head


def test_finish_reports_staleness_when_wrapup_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SCENARIO: base advanced; the branch's open PR has a stale posted wrap-up.

    MOCK SETUP: `_open_pr_number` fakes PR #42; `wrapup_freshness` fakes a
    stale verdict naming the old and new SHAs.

    EXPECTED BEHAVIOR: the merge still commits and exits 0, and the log
    warns that PR #42's wrap-up is stale after the merge, with the reason.
    """
    repo, origin = _repo_with_origin(tmp_path)
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    verdict = WrapupFreshness(
        fresh=False,
        head_oid="abc123def",
        latest_verified_at="old456",
        reason=(
            "wrap-up verified at old456 but PR head is abc123def; "
            "re-run /forge-pr 42 to post a refreshed wrap-up"
        ),
    )
    monkeypatch.setattr(update_branch, "_open_pr_number", lambda _root, _branch: 42)
    monkeypatch.setattr(update_branch, "wrapup_freshness", lambda _pr: verdict)

    with caplog.at_level("INFO"):
        assert update_branch.start(repo, None) == 0

    assert "PR #42" in caplog.text
    assert "stale" in caplog.text
    assert "old456" in caplog.text


def test_finish_skips_staleness_report_without_an_open_pr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SCENARIO: base advanced; no PR is open for the branch.

    EXPECTED BEHAVIOR: the merge exits 0 and `wrapup_freshness` is never
    consulted — no PR means there is no wrap-up to report on.
    """
    repo, origin = _repo_with_origin(tmp_path)
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    monkeypatch.setattr(update_branch, "_open_pr_number", lambda _root, _branch: None)

    def _must_not_be_called(_pr: int) -> WrapupFreshness:
        error_msg = "wrapup_freshness called without an open PR"
        raise AssertionError(error_msg)

    monkeypatch.setattr(update_branch, "wrapup_freshness", _must_not_be_called)

    with caplog.at_level("INFO"):
        assert update_branch.start(repo, None) == 0

    assert "stale" not in caplog.text


def test_start_does_not_take_a_base_revert_as_already_seen(tmp_path: Path) -> None:
    """SCENARIO: base reverts a file to a version the branch held before forking.

    Base sets `shared.txt` to Y, the branch forks there and edits it to Z,
    base reverts it to the original X. X is in the branch's history only
    through base commits.
    EXPECTED BEHAVIOR: exit 3, merge in progress, `shared.txt` still
    unmerged. Without the `MERGE_HEAD..HEAD` range limit the rule would
    take the branch side silently.
    """
    repo, origin = _repo_with_origin(tmp_path)
    _advance_origin(tmp_path, origin, {"shared.txt": "one\nY\nthree\n"})
    git_stdout(repo, "fetch", "-q", "origin", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "origin/main")
    (repo / "shared.txt").write_text("one\nZ\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"shared.txt": _SHARED})

    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED

    assert _merge_in_progress(repo)
    assert unmerged_paths(repo) == ["shared.txt"]


def test_start_checkpoints_a_dirty_tree_before_merging(tmp_path: Path) -> None:
    """SCENARIO: uncommitted work present when the base moved.

    EXPECTED BEHAVIOR: a `wip-sync:` commit is the merge's first parent
    and the tree ends clean.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "scratch.txt").write_text("wip\n")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})

    assert update_branch.start(repo, None) == 0

    first_parent = git_stdout(repo, "log", "-1", "--format=%s", "HEAD^1").strip()
    assert first_parent.startswith("wip-sync:")
    assert git_stdout(repo, "status", "--porcelain").strip() == ""


def test_start_takes_the_branch_side_for_a_parent_already_squash_merged(
    tmp_path: Path,
) -> None:
    """SCENARIO: stacked branch C (off parent P) after P was squash-merged to main.

    P edits line two of `shared.txt`, C edits it further, main gets P's
    content as an unrelated-ancestry commit. Git sees both sides change
    the same line; P's version is already in C's history.
    EXPECTED BEHAVIOR: no stop, no intake lesson, C's version kept. Without
    the already-seen rule the run exits 3 and `shared.txt` holds markers.
    """
    repo, origin = _repo_with_origin(tmp_path)
    git_stdout(repo, "checkout", "-q", "-b", "feature/parent")
    (repo / "shared.txt").write_text("one\nparent\nthree\n")
    commit_all(repo, "parent edit")
    git_stdout(repo, "checkout", "-q", "-b", "feature/child")
    (repo / "shared.txt").write_text("one\nchild\nthree\n")
    commit_all(repo, "child edit")
    _advance_origin(tmp_path, origin, {"shared.txt": "one\nparent\nthree\n"})

    assert update_branch.start(repo, None) == 0

    assert (repo / "shared.txt").read_text() == "one\nchild\nthree\n"
    assert not _merge_in_progress(repo)
    assert _lessons(repo) == []
    assert "Kept the branch side" in git_stdout(repo, "log", "-1", "--format=%B")


def test_start_stops_on_a_genuine_conflict_and_records_a_lesson(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """SCENARIO: both sides change the same line; no earlier history explains it.

    EXPECTED BEHAVIOR: exit 3, merge left in progress, one intake lesson
    written, log names `--continue`.
    """
    repo, _ = _conflicted_repo(tmp_path)

    with caplog.at_level("WARNING", logger=update_branch.__name__):
        code = update_branch.start(repo, None)

    assert code == update_branch.EXIT_STOPPED
    assert _merge_in_progress(repo)
    lessons = _lessons(repo)
    assert len(lessons) == 1
    assert "shared.txt" in lessons[0].read_text()
    assert "--continue" in caplog.text


def _stub_gate(repo: Path, tmp_path: Path) -> Path:
    """Install a pre-commit hook recording `FORGE_MERGE_SYNC`.

    Args:
        repo: Repo to install the hook in.
        tmp_path: Directory for the hooks dir and the record file.

    Returns:
        The file the hook writes to.
    """
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    record = tmp_path / "gate.txt"
    hook = hooks / "pre-commit"
    hook.write_text(f'#!/bin/sh\necho "${{FORGE_MERGE_SYNC:-unset}}" > "{record}"\n')
    hook.chmod(0o755)
    git_stdout(repo, "config", "core.hooksPath", str(hooks))
    return record


@pytest.mark.parametrize(
    ("resolved", "gate_seen"),
    [
        pytest.param("one\nmerged\nthree\n", "0", id="hand-edited-is-gated"),
        pytest.param("one\nbranch\nthree\n", "1", id="one-side-exactly-is-ungated"),
        pytest.param("one\nmain\nthree\n", "1", id="other-side-exactly-is-ungated"),
    ],
)
def test_resume_commits_a_hand_resolved_merge(
    tmp_path: Path, resolved: str, gate_seen: str
) -> None:
    """SCENARIO: stop on a conflict, edit the file without `git add`, `--continue`.

    MOCK SETUP: stub pre-commit hook records `FORGE_MERGE_SYNC`.
    EXPECTED BEHAVIOR: marker-free file is staged by resume, merge commit
    created locally but not pushed. New content runs the gate
    (`FORGE_MERGE_SYNC=0`); content equal to a side commits ungated
    (`FORGE_MERGE_SYNC=1`). Without the stage step the commit would see an
    unmerged index; without the env split both cases would record the same
    value.

    Args:
        resolved: Hand-written content for the conflicted file.
        gate_seen: Expected `FORGE_MERGE_SYNC` value the hook recorded.
    """
    repo, origin = _conflicted_repo(tmp_path)
    git_stdout(repo, "push", "-q", "origin", "feature/x")
    remote_before = git_stdout(origin, "rev-parse", "feature/x").strip()
    assert update_branch.start(repo, None) == 3
    record = _stub_gate(repo, tmp_path)
    (repo / "shared.txt").write_text(resolved)

    assert update_branch.resume(repo, None) == 0

    assert len(_parents(repo)) == 2
    assert not _merge_in_progress(repo)
    assert record.read_text().strip() == gate_seen
    head = git_stdout(repo, "rev-parse", "HEAD").strip()
    assert head != remote_before
    assert git_stdout(origin, "rev-parse", "feature/x").strip() == remote_before


def test_resume_gates_a_hand_edit_even_when_the_env_defers_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `FORGE_MERGE_SYNC=1` exported in the caller's environment.

    MOCK SETUP: stub pre-commit hook records `FORGE_MERGE_SYNC`.
    EXPECTED BEHAVIOR: a hand-edited resume still runs the gate with the
    deferral pinned off (hook records `0`, not the inherited `1`).
    """
    monkeypatch.setenv("FORGE_MERGE_SYNC", "1")
    repo, _ = _conflicted_repo(tmp_path)
    assert update_branch.start(repo, None) == 3
    record = _stub_gate(repo, tmp_path)
    (repo / "shared.txt").write_text("one\nmerged\nthree\n")

    assert update_branch.resume(repo, None) == 0

    assert record.read_text().strip() == "0"


def test_resume_stages_a_file_with_a_bare_equals_line(tmp_path: Path) -> None:
    """SCENARIO: hand-resolved file holds a `=======` line (RST underline).

    EXPECTED BEHAVIOR: not mistaken for a conflict marker; resume stages it
    and commits the merge.
    """
    repo, _ = _conflicted_repo(tmp_path)
    assert update_branch.start(repo, None) == 3
    (repo / "shared.txt").write_text("one\nTitle\n=======\nthree\n")

    assert update_branch.resume(repo, None) == 0

    assert not _merge_in_progress(repo)
    assert "=======" in (repo / "shared.txt").read_text()


def _foreign_merge(repo: Path) -> None:
    """Leave a merge of an unrelated branch in progress.

    Args:
        repo: The checkout on `feature/x` to merge `side` into.
    """
    git_stdout(repo, "checkout", "-q", "-b", "side", "main")
    (repo / "side.txt").write_text("side\n")
    commit_all(repo, "side work")
    git_stdout(repo, "checkout", "-q", "feature/x")
    (repo / "mine.txt").write_text("mine\n")
    commit_all(repo, "mine work")
    subprocess.run(
        ["git", "merge", "--no-commit", "--no-ff", "side"],
        cwd=repo,
        env=GIT_ENV,
        check=True,
        capture_output=True,
    )


def _staged_outside(repo: Path) -> None:
    """Stop on a conflict, resolve it, and also stage an unrelated edit.

    Args:
        repo: The conflicted checkout to resolve and stage in.
    """
    assert update_branch.start(repo, None) == 3
    (repo / "shared.txt").write_text("one\nmerged\nthree\n")
    (repo / "extra.txt").write_text("sneaked in\n")
    git_stdout(repo, "add", "extra.txt")


@pytest.mark.parametrize(
    ("setup", "remedy"),
    [
        pytest.param(None, "forge-update-branch", id="no-merge-in-progress"),
        pytest.param(_foreign_merge, "--base", id="merge-not-of-base"),
        pytest.param(_staged_outside, "git restore --staged", id="staged-outside"),
    ],
)
def test_continue_refuses_and_names_a_remedy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    setup: object,
    remedy: str,
) -> None:
    """SCENARIO: `--continue` in a state it must not commit.

    EXPECTED BEHAVIOR: exit 1 through `main`, nothing committed, the
    refusal names the remedy possible in that state.

    Args:
        setup: Callable that leaves the repo in the state under test, or None.
        remedy: Substring the refusal must name.
    """
    repo, _ = _conflicted_repo(tmp_path)
    if callable(setup):
        setup(repo)
    head = git_stdout(repo, "rev-parse", "HEAD").strip()
    # repo_root() is process-cached; pin it to this test's repo.
    monkeypatch.setattr(update_branch, "repo_root", lambda: repo)

    with caplog.at_level("WARNING", logger=update_branch.__name__):
        code = update_branch.main(["--continue"])

    assert code == 1
    assert remedy in caplog.text
    assert git_stdout(repo, "rev-parse", "HEAD").strip() == head


def test_start_regenerates_a_generated_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: both sides change a generated artifact; nothing else conflicts.

    MOCK SETUP: `regen_commands` names `gen.txt`; `regenerate_artifact`
    writes deterministic content.
    EXPECTED BEHAVIOR: no stop; file holds the regenerated content; merge
    commit names it. Without regeneration the run stops with exit 3.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "gen.txt").write_text("base\n")
    commit_all(repo, "add gen")
    git_stdout(repo, "push", "-q", "origin", "feature/x")
    git_stdout(repo, "checkout", "-q", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "feature/x")
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "feature/x")
    (repo / "gen.txt").write_text("branch\n")
    commit_all(repo, "branch gen")
    _advance_origin(tmp_path, origin, {"gen.txt": "main\n"})

    def _fake_regenerate(root: Path, path: str, _argv: tuple[str, ...]) -> bool:
        (root / path).write_text("generated\n")
        return True

    monkeypatch.setattr(update_branch, "regen_commands", lambda _r: {"gen.txt": ("g",)})
    monkeypatch.setattr(update_branch, "regenerate_artifact", _fake_regenerate)

    assert update_branch.start(repo, None) == 0

    assert (repo / "gen.txt").read_text() == "generated\n"
    assert "Regenerated: gen.txt" in git_stdout(repo, "log", "-1", "--format=%B")


def test_generated_path_waits_for_source_conflicts_then_regenerates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: a source file and a generated artifact both conflict.

    MOCK SETUP: `regen_commands` names `gen.txt`; `regenerate_artifact`
    records each call and writes deterministic content.
    EXPECTED BEHAVIOR: start stops (exit 3) without regenerating; `gen.txt`
    stays unmerged. After the source is hand-resolved, resume regenerates
    it and commits the merge. Without the sources-first rule the generator
    would run on a half-merged tree.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "gen.txt").write_text("base\n")
    commit_all(repo, "add gen")
    git_stdout(repo, "checkout", "-q", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "feature/x")
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "feature/x")
    (repo / "gen.txt").write_text("branch\n")
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits both")
    _advance_origin(
        tmp_path, origin, {"gen.txt": "main\n", "shared.txt": "one\nmain\nthree\n"}
    )
    calls: list[str] = []

    def _fake_regenerate(root: Path, path: str, _argv: tuple[str, ...]) -> bool:
        calls.append(path)
        (root / path).write_text("generated\n")
        return True

    monkeypatch.setattr(update_branch, "regen_commands", lambda _r: {"gen.txt": ("g",)})
    monkeypatch.setattr(update_branch, "regenerate_artifact", _fake_regenerate)

    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    assert calls == []
    assert "gen.txt" in unmerged_paths(repo)

    (repo / "shared.txt").write_text("one\nmerged\nthree\n")
    assert update_branch.resume(repo, None) == 0

    assert calls == ["gen.txt"]
    assert (repo / "gen.txt").read_text() == "generated\n"
    assert not _merge_in_progress(repo)
    assert len(_parents(repo)) == 2


def test_resume_does_not_auto_stage_a_modify_delete_conflict(tmp_path: Path) -> None:
    """SCENARIO: branch modifies `shared.txt`, base deletes it; nobody decides.

    EXPECTED BEHAVIOR: after the stop, resume leaves the (marker-free)
    file unmerged and exits 3. Without the both-sides-hold-it guard the
    file would be staged as a silent keep.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    other = tmp_path / "other"
    git_stdout(other, "rm", "-q", "shared.txt")
    commit_all(other, "base deletes shared")
    git_stdout(other, "push", "-q", "origin", "main")

    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    assert unmerged_paths(repo) == ["shared.txt"]

    assert update_branch.resume(repo, None) == update_branch.EXIT_STOPPED

    assert unmerged_paths(repo) == ["shared.txt"]
    assert _merge_in_progress(repo)


def test_start_refuses_when_a_merge_is_already_in_progress(tmp_path: Path) -> None:
    """A second `start` mid-merge refuses and points at `--continue`."""
    repo, _ = _conflicted_repo(tmp_path)
    assert update_branch.start(repo, None) == 3

    with pytest.raises(UpdateRefusedError, match=r"--continue"):
        update_branch.start(repo, None)


def _stage_conflicted_content(repo: Path, path: str) -> None:
    """Stage a conflicted file exactly as git left it, markers included.

    Args:
        repo: The checkout mid-merge.
        path: Repo-relative conflicted path.
    """
    assert "<<<<<<<" in (repo / path).read_text()
    git_stdout(repo, "add", "--", path)


def test_continue_refuses_a_path_staged_with_git_conflicted_content(
    tmp_path: Path,
) -> None:
    """SCENARIO: stop on a conflict, then stage the file with its markers intact.

    EXPECTED BEHAVIOR: `--continue` refuses, names the path, and commits
    nothing; the merge stays in progress. Without the staged-marker check
    nothing is left unmerged, so the markers would be committed.
    """
    repo, _ = _conflicted_repo(tmp_path)
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    _stage_conflicted_content(repo, "shared.txt")
    head = git_stdout(repo, "rev-parse", "HEAD").strip()

    with pytest.raises(
        UpdateRefusedError, match=r"conflict markers staged.*shared\.txt"
    ):
        update_branch.resume(repo, None)

    assert _merge_in_progress(repo)
    assert git_stdout(repo, "rev-parse", "HEAD").strip() == head


def test_a_generator_that_restages_the_conflicted_file_cannot_finish_the_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: the only conflict is a generated artifact whose generator is a no-op.

    The real case: a generated file built from a copy that links back to it
    is "regenerated" from itself, exits 0, and stages its own markers.
    MOCK SETUP: `regen_commands` names `shared.txt`; `regenerate_artifact`
    stages the file untouched and reports success.
    EXPECTED BEHAVIOR: the path is in `done.automatic`, yet the merge is
    refused naming it, and nothing is committed.
    """
    repo, _ = _conflicted_repo(tmp_path)
    head = git_stdout(repo, "rev-parse", "HEAD").strip()

    def _restage_itself(root: Path, path: str, _argv: tuple[str, ...]) -> bool:
        git_stdout(root, "add", "--", path)
        return True

    monkeypatch.setattr(
        update_branch, "regen_commands", lambda _r: {"shared.txt": ("g",)}
    )
    monkeypatch.setattr(update_branch, "regenerate_artifact", _restage_itself)

    with pytest.raises(
        UpdateRefusedError, match=r"conflict markers staged.*shared\.txt"
    ):
        update_branch.start(repo, None)

    assert _merge_in_progress(repo)
    assert git_stdout(repo, "rev-parse", "HEAD").strip() == head


def _source_and_generated_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, list[str]]:
    """Build a merge where `shared.txt` (source) and `gen.txt` (generated) conflict.

    Args:
        tmp_path: Pytest's per-test temporary directory.
        monkeypatch: Used to name `gen.txt` as generated and record regeneration.

    Returns:
        The checkout root and the list of paths regenerated so far.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "gen.txt").write_text("base\n")
    commit_all(repo, "add gen")
    git_stdout(repo, "checkout", "-q", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "feature/x")
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "feature/x")
    (repo / "gen.txt").write_text("branch\n")
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits both")
    _advance_origin(
        tmp_path, origin, {"gen.txt": "main\n", "shared.txt": "one\nmain\nthree\n"}
    )
    calls: list[str] = []

    def _fake_regenerate(root: Path, path: str, _argv: tuple[str, ...]) -> bool:
        calls.append(path)
        return True

    monkeypatch.setattr(update_branch, "regen_commands", lambda _r: {"gen.txt": ("g",)})
    monkeypatch.setattr(update_branch, "regenerate_artifact", _fake_regenerate)
    return repo, calls


def test_a_generated_artifact_is_deferred_not_reported_as_judgment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SCENARIO: one source conflict and one generated artifact are both unmerged.

    MOCK SETUP: `regen_commands` names `gen.txt`; `regenerate_artifact`
    records calls.
    EXPECTED BEHAVIOR: `remaining` holds only the source, `deferred` only
    the artifact; the stop message names the source as needing judgment,
    omits the artifact from that list, and logs the deferred line. Nothing
    regenerates while a source still holds markers.
    """
    repo, calls = _source_and_generated_conflict(tmp_path, monkeypatch)

    with caplog.at_level("INFO", logger=update_branch.__name__):
        assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    done = update_branch.resolve(repo)

    assert done.remaining == ["shared.txt"]
    assert done.deferred == ["gen.txt"]
    assert calls == []
    judgment = next(
        r.getMessage() for r in caplog.records if "need judgment" in r.getMessage()
    )
    assert "shared.txt" in judgment
    assert "gen.txt" not in judgment.split("\n")[0]
    deferred = next(r.getMessage() for r in caplog.records if "deferred" in r.message)
    assert "gen.txt" in deferred
    assert "regenerated by `--continue`, do not edit" in deferred


def _repo_with_dir_a(tmp_path: Path) -> tuple[Path, Path]:
    """Build a checkout whose base (on `origin/main` and the branch) holds `a/f`.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        The checkout root (on `feature/x`) and the bare origin's path.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "a").mkdir()
    (repo / "a" / "f").write_text("one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
    commit_all(repo, "add a/f")
    git_stdout(repo, "checkout", "-q", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "feature/x")
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "feature/x")
    return repo, origin


def _begin_merge(repo: Path) -> None:
    """Fetch and start `git merge --no-commit` of `origin/main`, tolerating exit 1.

    Args:
        repo: The checkout to merge into.
    """
    git_stdout(repo, "fetch", "-q", "origin", "main")
    subprocess.run(
        ["git", "merge", "--no-commit", "--no-ff", "origin/main"],
        cwd=repo,
        env=GIT_ENV,
        check=False,
        capture_output=True,
    )
    assert _merge_in_progress(repo)


def test_an_add_the_other_side_moved_with_its_directory_is_staged_and_added(
    tmp_path: Path,
) -> None:
    """SCENARIO: ours renames directory `a` to `b`; theirs adds `a/n`.

    Git relocates the new file to `b/n` and leaves it unmerged at stage 3
    only, with no base. Neither tree holds `b/n` under that name (theirs
    holds `a/n`), so tree membership cannot tell this genuine add from a
    directory/file artifact; the `~<label>` suffix is the only signal git
    gives, and `b/n` has none.
    EXPECTED BEHAVIOR: `resolve` stages theirs' content and lists `b/n` in
    `added`, not `seen`; nothing remains unmerged.
    """
    repo, origin = _repo_with_dir_a(tmp_path)
    git_stdout(repo, "mv", "a", "b")
    commit_all(repo, "branch moves a to b")
    _advance_origin(tmp_path, origin, {"a/n": "new module\n"})
    _begin_merge(repo)
    assert unmerged_paths(repo) == ["b/n"]
    assert git_stdout(repo, "ls-files", "-u").split()[2] == "3"

    done = update_branch.resolve(repo)

    assert done.added == ["b/n"]
    assert done.seen == []
    assert done.remaining == []
    assert unmerged_paths(repo) == []
    assert (repo / "b" / "n").read_text() == "new module\n"


def test_the_merge_message_says_a_one_side_add_was_taken_not_already_seen(
    tmp_path: Path,
) -> None:
    """SCENARIO: theirs adds `a/n` while ours moves `a` to `b`; the merge completes.

    The content committed at `b/n` is theirs', never the branch's, so a
    message claiming the branch side was kept would assert false provenance.
    EXPECTED BEHAVIOR: the merge commit says the path was "Taken from the only
    side that had it" and carries no "Kept the branch side" line.
    """
    repo, origin = _repo_with_dir_a(tmp_path)
    git_stdout(repo, "mv", "a", "b")
    commit_all(repo, "branch moves a to b")
    _advance_origin(tmp_path, origin, {"a/n": "new module\n"})

    assert update_branch.start(repo, None) == 0

    message = git_stdout(repo, "log", "-1", "--format=%B")
    assert "Taken from the only side that had it: b/n" in message
    assert "Kept the branch side" not in message


def test_an_add_of_ours_that_the_other_side_moved_is_staged_and_added(
    tmp_path: Path,
) -> None:
    """SCENARIO: theirs renames directory `a` to `b`; ours adds `a/n`.

    The mirror of the previous case: `b/n` is left at stage 2 only, no base.
    EXPECTED BEHAVIOR: `resolve` stages our content and lists `b/n` in
    `added`, not `seen`; nothing remains unmerged.
    """
    repo, origin = _repo_with_dir_a(tmp_path)
    (repo / "a" / "n").write_text("our module\n")
    commit_all(repo, "branch adds a/n")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    other = tmp_path / "other"
    git_stdout(other, "mv", "a", "b")
    commit_all(other, "base moves a to b")
    git_stdout(other, "push", "-q", "origin", "main")
    _begin_merge(repo)
    assert unmerged_paths(repo) == ["b/n"]
    assert git_stdout(repo, "ls-files", "-u").split()[2] == "2"

    done = update_branch.resolve(repo)

    assert done.added == ["b/n"]
    assert done.seen == []
    assert done.remaining == []
    assert unmerged_paths(repo) == []
    assert (repo / "b" / "n").read_text() == "our module\n"


def test_a_directory_file_conflict_artifact_stays_judgment(tmp_path: Path) -> None:
    """SCENARIO: ours adds file `x`; theirs adds directory `x/y`.

    Git leaves a single side at stage 2 under the invented name `x~HEAD`,
    with no base: the same stage shape as a clean one-side add. Taking that
    side would stage the artifact and lose the real path. Tree membership
    cannot separate the two (neither tree holds `x~HEAD`, as neither holds
    `b/n` in the rename case); the `~<label>` suffix, with `x` existing in
    a tree, is the only signal git gives.
    EXPECTED BEHAVIOR: `resolve` leaves `x~HEAD` unstaged in `remaining`
    and out of `seen`.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "x").write_text("a file\n")
    commit_all(repo, "branch adds file x")
    _advance_origin(tmp_path, origin, {"x/y": "a dir\n"})
    _begin_merge(repo)
    assert unmerged_paths(repo) == ["x~HEAD"]

    done = update_branch.resolve(repo)

    assert done.remaining == ["x~HEAD"]
    assert done.seen == []
    assert unmerged_paths(repo) == ["x~HEAD"]


def test_a_path_with_a_base_blob_and_one_side_missing_stays_judgment(
    tmp_path: Path,
) -> None:
    """SCENARIO: branch modifies `shared.txt`, base deletes it (modify/delete).

    EXPECTED BEHAVIOR: `resolve` neither stages nor marks it seen; it stays
    in `remaining`. This boundary is what keeps one-side-add safe.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    other = tmp_path / "other"
    git_stdout(other, "rm", "-q", "shared.txt")
    commit_all(other, "base deletes shared")
    git_stdout(other, "push", "-q", "origin", "main")
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED

    done = update_branch.resolve(repo)

    assert done.remaining == ["shared.txt"]
    assert done.seen == []
    assert unmerged_paths(repo) == ["shared.txt"]


@pytest.mark.parametrize(
    ("blobs", "expected"),
    [
        pytest.param({2: "a"}, True, id="ours-only"),
        pytest.param({3: "a"}, True, id="theirs-only"),
        pytest.param({2: "a", 3: "b"}, False, id="add-add"),
        pytest.param({1: "a", 2: "b"}, False, id="base-and-ours-only"),
        pytest.param({1: "a", 3: "b"}, False, id="base-and-theirs-only"),
        pytest.param({1: "a"}, False, id="deleted-by-both"),
    ],
)
def test_added_by_one_side_needs_no_base_and_exactly_one_side(
    blobs: dict[int, str], *, expected: bool
) -> None:
    """EXPECTED BEHAVIOR: true only for no stage 1 and exactly one of stage 2 / 3.

    Args:
        blobs: Index stage blobs for the path.
        expected: Whether the path counts as added by one side.
    """
    assert update_branch._added_by_one_side(blobs) is expected


def test_merge_that_will_not_start_quotes_git(tmp_path: Path) -> None:
    """SCENARIO: the merge cannot start (index lock held), with a clean `git status`.

    EXPECTED BEHAVIOR: the refusal carries git's own stderr, and the old
    guess about an untracked file is gone.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "own.txt").write_text("mine\n")
    commit_all(repo, "branch own commit")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    (repo / ".git" / "index.lock").write_text("")

    with pytest.raises(UpdateRefusedError) as excinfo:
        update_branch.start(repo, None)

    text = str(excinfo.value)
    assert "index.lock" in text
    assert "did not start" in text
    assert "untracked file" not in text


def test_a_deliberate_keep_in_a_modify_delete_conflict_still_finishes(
    tmp_path: Path,
) -> None:
    """SCENARIO: branch modifies `shared.txt`, base deletes it; the author keeps it.

    EXPECTED BEHAVIOR: staging the modified file is a real resolution, so
    `--continue` commits the merge; it holds no conflict markers to refuse.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    other = tmp_path / "other"
    git_stdout(other, "rm", "-q", "shared.txt")
    commit_all(other, "base deletes shared")
    git_stdout(other, "push", "-q", "origin", "main")
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    git_stdout(repo, "add", "--", "shared.txt")

    assert update_branch.resume(repo, None) == 0

    assert not _merge_in_progress(repo)


def test_a_conflicting_merge_is_not_mistaken_for_a_failure_to_start(
    tmp_path: Path,
) -> None:
    """SCENARIO: the merge exits 1 on a genuine conflict.

    EXPECTED BEHAVIOR: no refusal; `start` proceeds to `resolve` and stops
    with the merge in progress.
    """
    repo, _ = _conflicted_repo(tmp_path)

    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    assert _merge_in_progress(repo)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        pytest.param("a\n<<<<<<< HEAD\nb\n", True, id="marker-with-label"),
        pytest.param("a\n<<<<<<<\nb\n", True, id="marker-at-end-of-line"),
        pytest.param("Title\n=======\nbody\n", False, id="bare-equals-line"),
        pytest.param("plain\n", False, id="no-marker"),
    ],
)
def test_has_markers_follows_the_shared_marker_rule(
    tmp_path: Path, content: str, *, expected: bool
) -> None:
    """EXPECTED BEHAVIOR: marker rule is `git_utils.has_conflict_markers`'s.

    Args:
        content: File text to scan.
        expected: Whether it reads as unresolved.
    """
    target = tmp_path / "f.txt"
    target.write_text(content)

    assert update_branch._has_markers(target) is expected


def test_has_markers_fails_closed_on_an_unreadable_file(tmp_path: Path) -> None:
    """EXPECTED BEHAVIOR: a file that cannot be decoded or found reads as unresolved."""
    binary = tmp_path / "b.bin"
    binary.write_bytes(b"\xff\xfe\x00\x80")

    assert update_branch._has_markers(binary) is True
    assert update_branch._has_markers(tmp_path / "missing.txt") is True


def _modify_delete_repo(tmp_path: Path) -> Path:
    """Build a merge-ready repo: branch edits `shared.txt`, base deletes it.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        The checkout root.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "shared.txt").write_text("one\nbranch\nthree\n")
    commit_all(repo, "branch edits shared")
    _advance_origin(tmp_path, origin, {"unrelated.txt": "moved\n"})
    other = tmp_path / "other"
    git_stdout(other, "rm", "-q", "shared.txt")
    commit_all(other, "base deletes shared")
    git_stdout(other, "push", "-q", "origin", "main")
    return repo


def test_a_binary_conflicted_path_resolved_by_taking_a_side_finishes(
    tmp_path: Path,
) -> None:
    """SCENARIO: both sides change a binary file (NUL and non-UTF-8 bytes).

    The author resolves by taking the branch side and staging it.
    EXPECTED BEHAVIOR: `--continue` commits the merge. The staged content
    is not text, so it cannot hold markers; the check must reach a verdict
    instead of dying on a decode error.
    """
    repo, origin = _repo_with_origin(tmp_path)
    (repo / "blob.bin").write_bytes(b"\x00\xff\xfe base")
    commit_all(repo, "add binary")
    git_stdout(repo, "push", "-q", "origin", "feature/x")
    git_stdout(repo, "checkout", "-q", "main")
    git_stdout(repo, "merge", "-q", "--ff-only", "feature/x")
    git_stdout(repo, "push", "-q", "origin", "main")
    git_stdout(repo, "checkout", "-q", "feature/x")
    (repo / "blob.bin").write_bytes(b"\x00\xff\xfe branch")
    commit_all(repo, "branch edits binary")
    other = tmp_path / "other"
    git_stdout(tmp_path, "clone", "-q", str(origin), str(other))
    git_stdout(other, "config", "user.name", "t")
    git_stdout(other, "config", "user.email", "t@t")
    (other / "blob.bin").write_bytes(b"\x00\xff\xfe main")
    commit_all(other, "base edits binary")
    git_stdout(other, "push", "-q", "origin", "main")
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    assert unmerged_paths(repo) == ["blob.bin"]
    git_stdout(repo, "checkout", "--ours", "--", "blob.bin")
    git_stdout(repo, "add", "--", "blob.bin")

    assert update_branch.resume(repo, None) == 0

    assert not _merge_in_progress(repo)
    assert (repo / "blob.bin").read_bytes() == b"\x00\xff\xfe branch"


def test_a_modify_delete_conflict_resolved_as_a_deletion_finishes(
    tmp_path: Path,
) -> None:
    """SCENARIO: branch modifies `shared.txt`, base deletes it; the author deletes it.

    EXPECTED BEHAVIOR: `--continue` commits the merge. The path has no
    staged content, so there is nothing to scan and nothing to refuse.
    """
    repo = _modify_delete_repo(tmp_path)
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    git_stdout(repo, "rm", "-q", "--", "shared.txt")

    assert update_branch.resume(repo, None) == 0

    assert not _merge_in_progress(repo)
    assert not (repo / "shared.txt").exists()


def test_a_resolved_file_with_a_line_start_marker_is_refused(tmp_path: Path) -> None:
    """SCENARIO: a deliberately kept line begins `<<<<<<< ` in the resolved file.

    A known, accepted false positive: the content is the author's choice,
    yet it is indistinguishable from an unresolved hunk opener. It is
    deliberate that this is refused, because the alternative was a guard
    that never fires. There is no override; the escape is re-wording the
    line (for example indenting it).
    EXPECTED BEHAVIOR: `--continue` refuses, naming the path, and the
    merge stays in progress.
    """
    repo, _ = _conflicted_repo(tmp_path)
    assert update_branch.start(repo, None) == update_branch.EXIT_STOPPED
    (repo / "shared.txt").write_text("one\n<<<<<<< kept on purpose\nthree\n")
    git_stdout(repo, "add", "--", "shared.txt")

    with pytest.raises(
        UpdateRefusedError, match=r"conflict markers staged.*shared\.txt"
    ):
        update_branch.resume(repo, None)

    assert _merge_in_progress(repo)


def test_a_vendor_named_branch_is_refused_before_any_merge_starts(
    tmp_path: Path,
) -> None:
    """SCENARIO: the current branch name carries a bare vendor token; base has moved.

    The branch name is known at entry, so the attribution check runs before
    fetch/merge: a refusal must leave no merge staged, or --continue would
    refuse on the same string and the loop would close on itself.
    EXPECTED BEHAVIOR: `start` raises UpdateRefusedError, MERGE_HEAD absent.
    """
    repo, origin = _repo_with_origin(tmp_path)
    git_stdout(repo, "checkout", "-q", "-b", "fix/claude-thing")
    _advance_origin(tmp_path, origin, {"other.txt": "base moved\n"})
    with pytest.raises(UpdateRefusedError, match="AI attribution"):
        update_branch.start(repo, None)
    assert not _merge_in_progress(repo)


def test_the_merge_message_checks_the_body_not_the_machine_written_subject(
    tmp_path: Path,
) -> None:
    """SCENARIO: `_message` with a vendor-named branch and a clean body.

    The subject line interpolates ref names that the entry-point check
    already validated; judging it again here would re-refuse after the merge
    is staged. Only the generated body is checked.
    EXPECTED BEHAVIOR: no raise; returned message carries the subject unchanged.
    """
    done = update_branch.Resolution()
    done.added = ["a/n"]
    message = update_branch._message("origin/main", "fix/claude-thing", done)
    assert message.splitlines()[0] == "Merge origin/main into fix/claude-thing"
    assert "a/n" in message
