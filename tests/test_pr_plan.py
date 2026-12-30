"""Tests for forge.pr_plan — /pr finalization-path classifier.

# MOCKING STRATEGY: most cases exercise `classify()` against a real,
# ephemeral git repo (no network/remote) built by the helpers below — the
# thresholds and glob decisions live in `forge.pr_delta` and are already
# unit-tested in `test_pr_delta.py`, so here the concern is `pr_plan`'s
# composition (diff extraction, mode precedence, `classified_at` stamping).
# Only the delta path's `gh` seam (`_latest_verified_sha`), the
# `wrapup_freshness()` / `--freshness` `gh` seam (`gh_pr_view`), `_base_sync`'s
# imported `behind_ahead` / `gh_pr_view` seams, and `main()`'s `repo_root` seam
# are monkeypatched, since those touch real subprocesses. `_base_sync`'s real
# repo case leaves `behind_ahead` unpatched and verifies the git count itself.
# The `--evidence` cases below add two more: `pr_plan.write_pack`
# and `pr_plan.gh_pr_view` are monkeypatched so `_write_evidence` never builds
# a real evidence pack (`pr_evidence` has its own suite, test_pr_evidence.py) —
# only the JSON-first / exception-swallowed / pr-body-forwarding contract
# `_write_evidence` and `main()` own is exercised here.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict
from typing import TYPE_CHECKING

import pytest

from forge import pr_plan
from forge.git_utils import code_health_dir
from forge.pr_delta import PROVENANCE_GATE_STEPS
from tests.conftest import GIT_ENV, CapturedCalls, init_git_repo, make_fake_run


if TYPE_CHECKING:
    from pathlib import Path


# --- repo-building helpers ---------------------------------------------


def _init_feature_repo(tmp_path: Path) -> Path:
    """Create a real git repo with an empty ``main`` and a checked-out ``feature``."""
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    return repo


def _commit_files(repo: Path, files: dict[str, str | bytes], message: str) -> str:
    """Write *files* to *repo* and commit them, returning the new ``HEAD`` SHA.

    Args:
        repo: Git repo working tree.
        files: Mapping of repo-relative path to content — ``str`` for text
            files, ``bytes`` for a binary file.
        message: Commit message.

    Returns:
        The full (40-char) ``HEAD`` SHA after the commit.
    """
    for relpath, content in files.items():
        path = repo / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        subprocess.run(["git", "add", relpath], cwd=repo, env=GIT_ENV, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", message], cwd=repo, env=GIT_ENV, check=True
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _repo_with_branch_diff(tmp_path: Path, feature_files: dict[str, str]) -> Path:
    """Build a real repo with a ``main``/``feature`` diff of exactly *feature_files*.

    Shared by the ``classify()`` mode-precedence cases: a ``main`` branch
    with one empty commit, and a ``feature`` branch one commit ahead that
    adds *feature_files* — no remote needed since ``classify()`` diffs two
    local refs directly.

    Args:
        tmp_path: Pytest ``tmp_path`` fixture directory to build the repo under.
        feature_files: Mapping of repo-relative path to text content,
            committed together on ``feature``.

    Returns:
        The repo root, checked out on ``feature``.
    """
    repo = _init_feature_repo(tmp_path)
    _commit_files(repo, feature_files, "feature commit")
    return repo


def _repo_with_modified_file(
    tmp_path: Path, path: str, initial: str, modified: str
) -> Path:
    """Build a repo where *path* is MODIFIED on ``feature``, never added.

    Seeds *path* with *initial* content on ``main`` before branching, so
    the ``main``/``feature`` diff is a pure modify (``--diff-filter=M``)
    with no entry in ``--diff-filter=A`` — the light-code path's
    added-file refusal must not fire on this diff.

    Args:
        tmp_path: Pytest ``tmp_path`` fixture directory to build the repo under.
        path: Repo-relative path to seed on ``main`` and modify on ``feature``.
        initial: Content committed to *path* on ``main``.
        modified: Content committed to *path* on ``feature``.

    Returns:
        The repo root, checked out on ``feature``.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    _commit_files(repo, {path: initial}, "seed on main")
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    _commit_files(repo, {path: modified}, "modify on feature")
    return repo


def _repo_with_base_merge(
    tmp_path: Path, branch_work_after_merge: str | None = None
) -> tuple[Path, str]:
    """Build a feature branch that merged a large ``main`` after being verified.

    The shape a routine base sync produces, and the one linear-history
    fixtures cannot express: ``<verified>..HEAD`` is dominated by commits
    the branch never authored (200 lines plus an ``agents/`` path), while
    the branch's own file moved only if *branch_work_after_merge* says so.

    Args:
        tmp_path: Pytest ``tmp_path`` fixture directory to build under.
        branch_work_after_merge: Content committed to the branch's own
            file after the merge; ``None`` leaves it at the verified
            content.

    Returns:
        ``(repo root checked out on feature, verified branch SHA)``.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    _commit_files(repo, {"tests/fixture.py": "x = 1\n"}, "seed on main")
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    verified_sha = _commit_files(repo, {"tests/fixture.py": "x = 2\n"}, "branch work")
    subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, env=GIT_ENV, check=True)
    bulk = "\n".join(f"line {i}" for i in range(200)) + "\n"
    _commit_files(
        repo,
        {"docs/bulk.md": bulk, "agents/other.md": "shipped behavior\n"},
        "large unrelated main work",
    )
    subprocess.run(
        ["git", "checkout", "-q", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    subprocess.run(
        ["git", "merge", "-q", "--no-edit", "main"], cwd=repo, env=GIT_ENV, check=True
    )
    if branch_work_after_merge is not None:
        _commit_files(
            repo, {"tests/fixture.py": branch_work_after_merge}, "more branch work"
        )
    return repo, verified_sha


def _repo_with_base_ahead(tmp_path: Path, commits: int) -> Path:
    """Build the house base-merge repo with *commits* newer base commits.

    The existing `_repo_with_base_merge` shape is reused, then ``main``
    advances without being merged into ``feature`` again. The returned repo
    is checked out on ``feature``, so ``main`` is ahead by exactly *commits*.

    Args:
        tmp_path: Pytest temporary directory to build under.
        commits: Number of commits to add to ``main`` after the merge.

    Returns:
        The repo root, checked out on ``feature``.
    """
    repo, _ = _repo_with_base_merge(tmp_path)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, env=GIT_ENV, check=True)
    for number in range(commits):
        _commit_files(
            repo,
            {f"docs/base-advance-{number}.md": f"base {number}\n"},
            f"base advance {number}",
        )
    subprocess.run(
        ["git", "checkout", "-q", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    return repo


def _git_short_sha(repo: Path, ref: str = "HEAD") -> str:
    """Return the short SHA of *ref* via a real ``git rev-parse``.

    Independent verification path for ``classified_at`` assertions —
    deliberately not reusing ``pr_plan``'s own git helper.

    Args:
        repo: Git repo root.
        ref: Commit-ish to resolve. Defaults to ``HEAD``.

    Returns:
        The short SHA string.
    """
    return subprocess.run(
        ["git", "rev-parse", "--short", ref],
        cwd=repo,
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


# --- classify(): mode precedence ----------------------------------------


def test_classify_docs_only_diff_returns_light_docs(tmp_path: Path) -> None:
    """A diff of only markdown files takes the light-docs path."""
    repo = _repo_with_branch_diff(tmp_path, {"README.md": "# hi\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "light-docs"
    assert plan.reporters == list(pr_plan.DOCS_ONLY_REPORTERS)
    assert plan.precommit_scope == list(pr_plan.DOCS_ONLY_PRECOMMIT_STEPS)
    assert plan.classified_at == _git_short_sha(repo)


def test_classify_foundation_only_diff_returns_light_regen(tmp_path: Path) -> None:
    """A diff of only FOUNDATION.md takes the regen-verified light path.

    FOUNDATION.md is high-blast-radius (disqualifying light-docs) but is
    also a managed regen artifact, so it earns eligibility for light-regen
    instead — gated on the provenance steps, not skipped outright.
    """
    repo = _repo_with_branch_diff(tmp_path, {"FOUNDATION.md": "# Foundation\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "light-regen"
    assert plan.reporters == []
    assert plan.precommit_scope == list(PROVENANCE_GATE_STEPS)
    assert any("ELIGIBILITY ONLY" in r for r in plan.reasons)
    assert plan.classified_at == _git_short_sha(repo)


def test_classify_mixed_diff_returns_full(tmp_path: Path) -> None:
    """A diff mixing docs and source files falls through to the full round."""
    repo = _repo_with_branch_diff(
        tmp_path, {"README.md": "# hi\n", "src/foo.py": "x = 1\n"}
    )

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "full"
    assert plan.reporters == list(pr_plan.FULL_REPORTERS)
    assert plan.precommit_scope == []
    assert any("not docs-only:" in r for r in plan.reasons)
    assert any("not regen-only:" in r for r in plan.reasons)
    assert plan.classified_at == _git_short_sha(repo)


def test_classify_docs_glob_precedence_over_regen_glob(tmp_path: Path) -> None:
    """A file matching both docs and managed-regen globs takes light-docs first.

    ``docs/cli-reference.md`` is both doc-shaped (``*.md``) and a managed
    regen artifact (:data:`forge.pr_delta.MANAGED_REGEN_PATHS`) — pinning
    the docs-first branch order in :func:`pr_plan.classify`.
    """
    repo = _repo_with_branch_diff(tmp_path, {"docs/cli-reference.md": "content\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "light-docs"


# --- classify(): light-code path ------------------------------------------


def test_classify_small_non_source_modify_returns_light_code(tmp_path: Path) -> None:
    """A small, non-blast, non-source MODIFY takes the light-code path."""
    repo = _repo_with_modified_file(tmp_path, "tests/fixture.py", "x = 1\n", "x = 2\n")

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "light-code"
    assert plan.reporters == []
    assert plan.precommit_scope == []
    assert any(r.startswith("light-code:") for r in plan.reasons)


def test_classify_added_small_file_returns_full(tmp_path: Path) -> None:
    """A small added (non-doc) file disqualifies light-code — full round instead.

    The prior-art gate must run on any added file, however small, so
    `light_wrapup_decision` refuses on `added_paths` before the line
    threshold is even considered.
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/new_module.py": "x = 1\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "full"
    reason = next(r for r in plan.reasons if r.startswith("not light-code:"))
    assert "src/new_module.py" in reason
    assert "prior-art" in reason


def test_classify_modified_source_path_returns_full(tmp_path: Path) -> None:
    """A small MODIFY under `src/` disqualifies light-code — full round instead."""
    repo = _repo_with_modified_file(
        tmp_path, "src/forge/existing.py", "x = 1\n", "x = 2\n"
    )

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "full"
    reason = next(r for r in plan.reasons if r.startswith("not light-code:"))
    assert "src/forge/existing.py" in reason


@pytest.mark.parametrize(
    ("changed_path", "expected"),
    [("agents/a.md", True), ("src/forge/new_mod.py", False)],
)
def test_classify_rule_surface_flag_follows_changed_paths(
    tmp_path: Path, changed_path: str, *, expected: bool
) -> None:
    """The plan reports rule_surface for an agents/ change, not a src-only one.

    Args:
        tmp_path: Pytest ``tmp_path`` fixture directory.
        changed_path: The single file the feature branch adds.
        expected: The ``rule_surface`` value the plan must carry.
    """
    repo = _repo_with_branch_diff(tmp_path, {changed_path: "x\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.rule_surface is expected
    assert asdict(plan)["rule_surface"] is expected


def test_classify_renamed_file_returns_full(tmp_path: Path) -> None:
    """A rename-plus-edit disqualifies light-code — `--find-renames` catches it.

    `added_paths` uses `--diff-filter=ACR`, not the narrower `A`: a rename
    is a new module in a new place exactly as an add is, and the
    prior-art gate must run on it too.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    _commit_files(repo, {"src/forge/old_name.py": "x = 1\n"}, "seed on main")
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    subprocess.run(
        ["git", "mv", "src/forge/old_name.py", "src/forge/new_name.py"],
        cwd=repo,
        env=GIT_ENV,
        check=True,
    )
    (repo / "src/forge/new_name.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "src/forge/new_name.py"], cwd=repo, env=GIT_ENV, check=True
    )
    subprocess.run(
        ["git", "commit", "-q", "-m", "rename and tweak"],
        cwd=repo,
        env=GIT_ENV,
        check=True,
    )

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "full"
    reason = next(r for r in plan.reasons if r.startswith("not light-code:"))
    assert "src/forge/new_name.py" in reason


# --- classify(): delta path ----------------------------------------------


def test_classify_delta_eligible_small_diff_since_verified_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A small, non-blast diff since the last verified SHA takes delta mode.

    MOCK SETUP: ``pr_plan._latest_verified_sha`` is monkeypatched to a real
    earlier commit in the tmp repo (not a fake `gh` round-trip) — the delta
    decision itself is exercised against real git.
    """
    repo = _init_feature_repo(tmp_path)
    verified_sha = _commit_files(repo, {"src/foo.py": "x = 1\n"}, "verified commit")
    _commit_files(repo, {"src/bar.py": "y = 2\nz = 3\n"}, "small follow-up")
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: verified_sha)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "delta"
    assert plan.reporters == []
    assert plan.precommit_scope == []


def test_classify_delta_ineligible_over_line_threshold_falls_back_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A follow-up diff over DELTA_LINE_THRESHOLD lines forces the full round."""
    repo = _init_feature_repo(tmp_path)
    verified_sha = _commit_files(repo, {"src/foo.py": "x = 1\n"}, "verified commit")
    big_content = "\n".join(f"line{i}" for i in range(60)) + "\n"
    _commit_files(repo, {"src/bar.py": big_content}, "large follow-up")
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: verified_sha)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "full"
    assert any("full re-check required" in r for r in plan.reasons)


def test_classify_delta_ineligible_blast_radius_path_falls_back_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A follow-up diff touching a high-blast-radius path forces the full round."""
    repo = _init_feature_repo(tmp_path)
    verified_sha = _commit_files(repo, {"src/foo.py": "x = 1\n"}, "verified commit")
    _commit_files(repo, {"agents/newfile.md": "docs\n"}, "hot-path follow-up")
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: verified_sha)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "full"
    assert any("high-blast-radius" in r for r in plan.reasons)


def test_classify_delta_outranks_light_code_for_verified_pr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Delta wins over light-code when both are eligible — the cheaper path.

    SCENARIO: the whole PR diff (``main...feature``) is itself small enough
    to qualify for light-code (a non-source, non-blast MODIFY), but a PR
    already exists and has a resolvable ``verified-at:`` comment whose
    since-diff is also tiny — so delta, which ``classify()`` tries first,
    must win instead of falling through to the light-code check.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning a ``gh``-shaped ``verified-at:`` comment naming the real
    intermediate commit's short SHA — the same seam
    ``test_latest_verified_sha_returns_last_sha_across_multiple_comments``
    exercises — so ``_latest_verified_sha`` resolves without a direct
    monkeypatch of the function itself.
    EXPECTED BEHAVIOR: ``classify()`` returns mode ``"delta"``, never
    reaching the light-code branch.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    _commit_files(repo, {"tests/fixture.py": "x = 1\n"}, "seed on main")
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=GIT_ENV, check=True
    )
    _commit_files(repo, {"tests/fixture.py": "x = 2\n"}, "verified commit")
    verified_sha = _git_short_sha(repo)
    _commit_files(repo, {"tests/fixture.py": "x = 3\n"}, "small follow-up")
    stdout = json.dumps(
        {"comments": [{"body": f"verified-at: {verified_sha} wrap-up\n"}]}
    )
    fake_gh = make_fake_run(stdout=stdout)
    real_run = subprocess.run

    def _gh_fake_git_real(cmd: list[str], **kwargs: object) -> object:
        # git's NUL-separated diffs need real bytes; only `gh` is faked.
        if cmd[0] == "gh":
            return fake_gh(cmd, **kwargs)
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(pr_plan.subprocess, "run", _gh_fake_git_real)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "delta"
    assert plan.reporters == []
    assert plan.precommit_scope == []


def test_classify_no_pr_number_marks_delta_ineligible(tmp_path: Path) -> None:
    """Omitting --pr (no existing PR) disqualifies delta with an exact reason."""
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})

    plan = pr_plan.classify(repo, "main", None)

    assert plan.mode == "full"
    assert "delta: no --pr given (no existing PR); ineligible" in plan.reasons


def test_classify_delta_no_verified_sha_falls_back_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No verified-at: SHA found on the PR degrades delta eligibility to full.

    MOCK SETUP: ``pr_plan._latest_verified_sha`` returns ``None``,
    simulating a PR with no reporter wrap-up comment yet (or an
    unauthenticated/missing ``gh``, already covered at the unit level
    below).
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: None)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "full"
    assert any("no verified-at: SHA found" in r for r in plan.reasons)


def test_classify_delta_unresolvable_sha_falls_back_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verified-at SHA that no longer resolves degrades delta eligibility to full.

    MOCK SETUP: ``pr_plan._latest_verified_sha`` returns a SHA-shaped string
    absent from the tmp repo's object store — simulating a stale comment
    referencing a since-rewritten or since-deleted commit.
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: "deadbeef")

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "full"
    assert any("does not resolve" in r for r in plan.reasons)


def test_classify_delta_survives_base_merge_with_unchanged_branch_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A base merge alone never costs the branch its delta eligibility.

    SCENARIO: after the wrap-up was posted the branch merged a large
    ``main`` carrying 200 lines and a high-blast-radius path. The
    branch's own file is byte-identical to the verified tree, so the
    reviewed content did not move — an unscoped ``<sha>..HEAD`` reading
    would measure the merge and force a full re-review of work the branch
    did not author.

    MOCK SETUP: ``pr_plan._latest_verified_sha`` returns the real
    pre-merge branch commit, the same seam the other delta cases use.
    """
    repo, verified_sha = _repo_with_base_merge(tmp_path)
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: verified_sha)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "delta"
    assert any("differs only by a base merge" in r for r in plan.reasons)


def test_classify_delta_after_base_merge_still_sees_branch_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scoping to the branch's own files never hides the branch's own work.

    SCENARIO: the same base merge, but the branch then rewrote its own
    file past ``DELTA_LINE_THRESHOLD`` — that IS unreviewed content, so
    the full round is correct even though the merge's lines are excluded.
    """
    big = "\n".join(f"y{i} = {i}" for i in range(60)) + "\n"
    repo, verified_sha = _repo_with_base_merge(tmp_path, branch_work_after_merge=big)
    monkeypatch.setattr(pr_plan, "_latest_verified_sha", lambda _pr: verified_sha)

    plan = pr_plan.classify(repo, "main", 7)

    assert plan.mode == "full"
    assert any("full re-check required" in r for r in plan.reasons)


# --- gh_pr_view() -----------------------------------------------------------
# Syntactically-invalid JSON is already pinned indirectly, elsewhere in
# this file, by test_latest_verified_sha_returns_none_on_invalid_json and
# test_wrapup_freshness_returns_none_on_invalid_json (same
# json.JSONDecodeError branch inside `gh_pr_view`) — not duplicated here.


def test_gh_pr_view_returns_none_for_valid_json_that_is_not_an_object(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Syntactically valid JSON that decodes to a non-object also degrades to `None`.

    SCENARIO: ``gh pr view --json`` prints a JSON array — a shape no
    caller here expects, but one ``json.loads`` accepts without raising.
    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning that array as stdout.
    EXPECTED BEHAVIOR: ``gh_pr_view`` returns ``None`` rather than raising
    or handing the array back as if it were a mapping.
    """
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout="[]"))

    assert pr_plan.gh_pr_view(42, "comments") is None


def test_gh_pr_view_returns_none_and_logs_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unreachable `gh` degrades to `None` instead of hanging the caller.

    SCENARIO: `gh pr view` outlasts the call's bound — modelled here by
    `subprocess.run` raising `TimeoutExpired` directly, since the fake
    never actually blocks for the real duration.
    MOCK SETUP: `pr_plan.subprocess.run` is replaced with a fake that
    records its `timeout` kwarg before raising `TimeoutExpired`.
    EXPECTED BEHAVIOR: `gh_pr_view` returns `None`, logs a warning naming
    the PR, and the call was bounded by `pr_plan.GH_TIMEOUT_S`.
    """
    calls: list[dict[str, object]] = []

    def _fake_run(cmd: list[str], **kwargs: object) -> object:
        calls.append(kwargs)
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=pr_plan.GH_TIMEOUT_S)

    monkeypatch.setattr(pr_plan.subprocess, "run", _fake_run)

    with caplog.at_level("WARNING", logger="forge.pr_plan"):
        result = pr_plan.gh_pr_view(42, "comments")

    assert result is None
    assert "could not read PR #42" in caplog.text
    assert calls[0]["timeout"] == pr_plan.GH_TIMEOUT_S


# --- _latest_verified_sha(): happy path -----------------------------------


def test_latest_verified_sha_returns_last_sha_across_multiple_comments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Among several ``verified-at:`` comments, the newest posted one wins.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with
    ``make_fake_run`` returning ``gh``-shaped JSON carrying two separate
    ``comments`` entries, each with its own header ``verified-at:`` line
    — simulating multiple reporter wrap-up comments on the same PR,
    newest last.
    """
    stdout = json.dumps(
        {
            "comments": [
                {"body": "verified-at: aaaa111 first wrap-up\n"},
                {"body": "some other comment body\n"},
                {"body": "verified-at: bbbb222 second wrap-up\n"},
            ]
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    assert pr_plan._latest_verified_sha(42) == "bbbb222"


def test_latest_verified_sha_header_wins_over_embedded_older_stamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a comment's FIRST ``verified-at:`` counts — quoted sub-reports don't.

    Regression for the PR #462 bug: a wrap-up comment's header names its
    own SHA but embeds the reporter sub-reports it summarizes, each
    stamped at its own (older) SHA. The delta baseline must resolve to
    the header SHA, not the last match in the joined text.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with
    ``make_fake_run`` returning a single ``gh``-shaped comment whose body
    carries the header stamp followed by two older embedded stamps.
    """
    stdout = json.dumps(
        {
            "comments": [
                {
                    "body": (
                        "verified-at: 0a028ea wrap-up\n"
                        "...\n"
                        "verified-at: fb18a67 design report\n"
                        "verified-at: fb18a67 security report"
                    )
                }
            ]
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    assert pr_plan._latest_verified_sha(42) == "0a028ea"


def test_latest_verified_sha_returns_none_on_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unparseable `gh pr view` stdout degrades to None, not a raise.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning non-JSON ``stdout``, simulating a corrupted or truncated
    ``gh`` response.
    """
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout="not json"))

    assert pr_plan._latest_verified_sha(42) is None


# --- _latest_verified_sha(): gh failure modes ----------------------------


def test_latest_verified_sha_returns_none_on_called_process_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing `gh pr view` (non-zero exit) degrades to None, not a raise.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with a stub that
    raises ``subprocess.CalledProcessError``, simulating an
    unauthenticated or unknown-PR ``gh`` invocation.
    """

    def _raise(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.CalledProcessError(1, ["gh"])

    monkeypatch.setattr(pr_plan.subprocess, "run", _raise)

    assert pr_plan._latest_verified_sha(42) is None


def test_latest_verified_sha_returns_none_when_gh_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing `gh` binary (FileNotFoundError) also degrades to None.

    MOCK SETUP: ``pr_plan.subprocess.run`` raises ``FileNotFoundError``,
    simulating ``gh`` not being installed on PATH.
    """

    def _raise(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        msg = "gh not found"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(pr_plan.subprocess, "run", _raise)

    assert pr_plan._latest_verified_sha(42) is None


# --- _line_count() --------------------------------------------------------


def test_line_count_ignores_binary_file_rows(tmp_path: Path) -> None:
    """Binary numstat rows ("-" counts) are skipped; only text lines count."""
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    before = _git_short_sha(repo, "HEAD")
    _commit_files(
        repo,
        {"notes.txt": "one\ntwo\nthree\n", "blob.bin": b"\x00\x01\x02binary"},
        "add text and binary files",
    )

    count = pr_plan._line_count(repo, f"{before}..HEAD")

    assert count == 3


# --- _base_sync() ----------------------------------------------------------


def test_base_sync_real_repo_counts_base_ahead_and_skips_gh_without_pr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behavior: real git supplies the behind count; no PR means UNKNOWN.

    MOCK SETUP: `gh_pr_view` fails if called, pinning the no-PR early path.
    The repo reuses `_repo_with_base_merge`, then advances `main` twice
    without merging it back into `feature`.
    Long by design: real-git integration reuses the multi-commit house fixture.
    """
    repo = _repo_with_base_ahead(tmp_path, 2)

    def _no_gh(*_args: object, **_kwargs: object) -> None:
        pytest.fail("gh_pr_view must not be called without a PR number")

    monkeypatch.setattr(pr_plan, "gh_pr_view", _no_gh)

    assert pr_plan._base_sync(repo, "main", None) == {
        "behind_by": 2,
        "mergeable": "UNKNOWN",
    }


def test_base_sync_unreadable_behind_count_is_null(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behavior: a failed behind/ahead read degrades to null, not zero."""
    repo = _init_feature_repo(tmp_path)
    monkeypatch.setattr(pr_plan, "behind_ahead", lambda *_args: None)

    assert pr_plan._base_sync(repo, "main", None) == {
        "behind_by": None,
        "mergeable": "UNKNOWN",
    }


@pytest.mark.parametrize(
    ("view", "expected"),
    [
        ({"mergeable": "MERGEABLE"}, "MERGEABLE"),
        (None, "UNKNOWN"),
        ({"mergeable": None}, "UNKNOWN"),
    ],
    ids=["mergeable", "view-unreadable", "null-mergeable"],
)
def test_base_sync_mergeable_states(
    view: dict[str, object] | None,
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Behavior: only a readable non-null GitHub mergeable value is propagated.

    Args:
        view: Canned `gh_pr_view` result.
        expected: Expected mergeable verdict.
    """
    repo = _init_feature_repo(tmp_path)
    calls: list[tuple[int, str]] = []
    monkeypatch.setattr(pr_plan, "behind_ahead", lambda *_args: (0, 1))

    def _view(number: int, fields: str) -> dict[str, object] | None:
        calls.append((number, fields))
        return view

    monkeypatch.setattr(pr_plan, "gh_pr_view", _view)

    assert pr_plan._base_sync(repo, "main", 7) == {
        "behind_by": 0,
        "mergeable": expected,
    }
    assert calls == [(7, "mergeable")]


# --- main() ----------------------------------------------------------------


def test_main_rejects_dash_prefixed_base(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A `--base` value shaped like a flag is rejected before any git call.

    Pure unit test — no repo needed; ``classify()`` never runs, so nothing
    reaches stdout.
    """
    rc = pr_plan.main(["--base=-evil"])

    assert rc == 2
    assert capsys.readouterr().out == ""


def test_main_rejects_nonexistent_base_ref(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A `--base` ref git cannot resolve exits 2 with no stdout, not a traceback.

    Locks the security-review fix: `classify()`'s `git diff` raises
    `subprocess.CalledProcessError` on an unresolvable ref; `main()` must
    catch it and return the documented exit code instead of leaking a
    traceback.
    """
    repo = _init_feature_repo(tmp_path)
    _commit_files(repo, {"src/foo.py": "x = 1\n"}, "initial commit")
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    rc = pr_plan.main(["--base", "no-such-ref-xyz"])

    assert rc == 2
    assert capsys.readouterr().out == ""


def test_main_base_with_space_stays_one_argv_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A space-containing --base never splits into option-injecting argv tokens.

    SCENARIO: a base like ``main --output=<path>`` would, if shell-interpreted,
    let an attacker inject a second git flag. Because argv is always a list
    (never passed through a shell), the whole string stays ONE token inside
    the diff range and simply fails as an invalid revision.
    EXPECTED BEHAVIOR: exit 2 and no file created at the injected path.
    """
    repo = _init_feature_repo(tmp_path)
    _commit_files(repo, {"src/foo.py": "x = 1\n"}, "initial commit")
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)
    pwned = tmp_path / "pwned.txt"

    rc = pr_plan.main(["--base", f"main --output={pwned}"])

    assert rc == 2
    assert not pwned.exists()


def test_main_happy_path_emits_full_plan_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`main()` on a mixed-diff feature branch emits the full-mode plan as JSON.

    MOCK SETUP: ``pr_plan.repo_root`` — an ``lru_cache``'d function bound
    into this module's namespace at import time — is monkeypatched
    directly on ``pr_plan``, not on ``forge.git_utils``: patching the
    origin module would not reach the name ``pr_plan.main`` already looked
    up.
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    rc = pr_plan.main(["--base", "main"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "full"
    assert payload["reporters"] == list(pr_plan.FULL_REPORTERS)
    assert payload["precommit_scope"] == []
    assert any("not docs-only:" in r for r in payload["reasons"])
    assert payload["classified_at"] == _git_short_sha(repo)
    assert payload["base_sync"] == {"behind_by": 0, "mergeable": "UNKNOWN"}
    assert set(payload["base_sync"]) == {"behind_by", "mergeable"}


# --- classified_at regression ---------------------------------------------


def test_classify_classified_at_changes_across_new_commit(tmp_path: Path) -> None:
    """classified_at tracks HEAD — a follow-up commit changes the stamped SHA."""
    repo = _repo_with_branch_diff(tmp_path, {"README.md": "# hi\n"})
    plan1 = pr_plan.classify(repo, "main", None)

    _commit_files(repo, {"README.md": "# hi again\n"}, "second commit")
    plan2 = pr_plan.classify(repo, "main", None)

    assert plan1.classified_at != plan2.classified_at
    assert plan1.classified_at == _git_short_sha(repo, "HEAD~1")
    assert plan2.classified_at == _git_short_sha(repo)


# --- wrapup_freshness(): happy paths --------------------------------------


def test_wrapup_freshness_returns_fresh_when_verified_sha_prefixes_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The latest `verified-at:` SHA prefixing the PR head reports `fresh=True`."""
    stdout = json.dumps(
        {
            "headRefOid": "deadbeefcafefeed0000000000000000000000",
            "comments": [{"body": "verified-at: deadbee wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert result.head_oid == "deadbeefcafefeed0000000000000000000000"
    assert result.latest_verified_at == "deadbee"


def test_wrapup_freshness_returns_stale_when_verified_sha_does_not_prefix_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `verified-at:` SHA that does not prefix the head reports `fresh=False`.

    The reason names both SHAs so a reader can see the mismatch at a
    glance, and points at ``/pr`` as the remedy.
    """
    stdout = json.dumps(
        {
            "headRefOid": "1234567890abcdef0000000000000000000000",
            "comments": [{"body": "verified-at: fffffff wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is False
    assert "fffffff" in result.reason
    assert "1234567890abcdef0000000000000000000000" in result.reason
    assert "re-run /forge-pr" in result.reason


def test_wrapup_freshness_last_comment_wins_over_earlier_fresh_comment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Among several `verified-at:` comments, the LAST posted one is authoritative.

    SCENARIO: the first comment's SHA matches the head (would read fresh
    on its own), but a second, later comment posts a different SHA that
    does not match — posting order must win over comment order in the
    list, mirroring ``_latest_verified_sha``'s own "last wins" contract.
    """
    stdout = json.dumps(
        {
            "headRefOid": "aaaa1110000000000000000000000000000000",
            "comments": [
                {"body": "verified-at: aaaa111 first wrap-up"},
                {"body": "verified-at: bbbb222 second wrap-up"},
            ],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.latest_verified_at == "bbbb222"
    assert result.fresh is False


def test_wrapup_freshness_header_wins_over_embedded_older_stamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a comment's FIRST ``verified-at:`` counts — quoted sub-reports don't.

    Regression for the PR #462 bug: the wrap-up comment's header names
    its own SHA (``0a028ea``) but embeds the reporter sub-reports it
    summarizes, each stamped at its own older SHA (``fb18a67``). Reading
    the last match in the joined comment text picked the embedded stamp
    and produced a false stale alert; the header rule fixes it.
    """
    stdout = json.dumps(
        {
            "headRefOid": "0a028ea6272000000000000000000000000000",
            "comments": [
                {
                    "body": (
                        "verified-at: 0a028ea wrap-up\n"
                        "...\n"
                        "verified-at: fb18a67 design report\n"
                        "verified-at: fb18a67 security report"
                    )
                }
            ],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert result.latest_verified_at == "0a028ea"


# --- wrapup_freshness(): degrade paths ------------------------------------


def test_wrapup_freshness_returns_none_on_called_process_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing `gh pr view` (non-zero exit) degrades to `fresh=None`, not a raise.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with a stub that
    raises ``subprocess.CalledProcessError``, simulating an
    unauthenticated or unknown-PR ``gh`` invocation.
    """

    def _raise(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.CalledProcessError(1, ["gh"])

    monkeypatch.setattr(pr_plan.subprocess, "run", _raise)

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is None
    assert result.latest_verified_at is None
    assert result.head_oid == ""


def test_wrapup_freshness_returns_none_when_gh_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing `gh` binary (`FileNotFoundError`) also degrades to `fresh=None`.

    MOCK SETUP: ``pr_plan.subprocess.run`` raises ``FileNotFoundError``,
    simulating ``gh`` not being installed on PATH.
    """

    def _raise(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        msg = "gh not found"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(pr_plan.subprocess, "run", _raise)

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is None


def test_wrapup_freshness_returns_none_on_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unparseable `gh pr view` stdout degrades to `fresh=None`, reason names why.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning non-JSON ``stdout``, simulating a corrupted or truncated
    ``gh`` response.
    """
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout="not json"))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is None
    assert "JSON" in result.reason


def test_wrapup_freshness_returns_none_when_head_oid_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing/empty `headRefOid` degrades to `fresh=None` even with a real comment.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning ``gh``-shaped JSON with no ``headRefOid`` key — simulating an
    unexpected ``gh`` response shape.
    EXPECTED BEHAVIOR: an unknown head can never be reported stale (a false
    alert costs a needless refresh), so the SHA comparison never runs even
    though a ``verified-at:`` comment is present.
    """
    stdout = json.dumps({"comments": [{"body": "verified-at: cafebab wrap-up"}]})
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is None
    assert result.latest_verified_at is None
    assert "headRefOid" in result.reason


def test_wrapup_freshness_returns_none_when_no_verified_at_comment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing `verified-at:` comment: `fresh=None`, `head_oid` set.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning a ``gh``-shaped payload with a real head and no comments,
    simulating a PR that has never received a wrap-up.
    """
    stdout = json.dumps(
        {"headRefOid": "abcdef0000000000000000000000000000000000", "comments": []}
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is None
    assert result.head_oid == "abcdef0000000000000000000000000000000000"


# --- wrapup_freshness(): cause field ---------------------------------------


def test_wrapup_freshness_cause_ok_on_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh verdict carries cause=ok."""
    stdout = json.dumps(
        {
            "headRefOid": "cafebabe1234",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert result.cause == "ok"


def test_wrapup_freshness_cause_ok_on_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale verdict carries cause=ok (the question was answerable)."""
    stdout = json.dumps(
        {
            "headRefOid": "deadbeef9999",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is False
    assert result.cause == "ok"


def test_wrapup_freshness_cause_no_pr_view_on_gh_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A gh failure with a repo resolved degrades with cause=no-pr-view."""

    def _raise(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.CalledProcessError(1, ["gh"])

    monkeypatch.setattr(pr_plan.subprocess, "run", _raise)

    result = pr_plan.wrapup_freshness(7, repo="o/r")

    assert result.fresh is None
    assert result.cause == "no-pr-view"


def test_wrapup_freshness_cause_no_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing headRefOid degrades with cause=no-head."""
    stdout = json.dumps({"comments": []})
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7, repo="o/r")

    assert result.fresh is None
    assert result.cause == "no-head"


def test_wrapup_freshness_cause_no_verified_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No verified-at comment degrades with cause=no-verified-at."""
    stdout = json.dumps(
        {"headRefOid": "abcdef0000", "comments": [{"body": "no stamp here"}]}
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7, repo="o/r")

    assert result.fresh is None
    assert result.cause == "no-verified-at"


# --- wrapup_freshness(): local unpushed rework (#1160) --------------------


def _gh_only_run(monkeypatch: pytest.MonkeyPatch, stdout: str) -> None:
    """Fake only ``gh`` argvs; git calls (the rework probe) stay real.

    Args:
        monkeypatch: Pytest's monkeypatch fixture.
        stdout: The canned gh stdout.
    """
    real_run = subprocess.run

    def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        if cmd and cmd[0] == "gh":
            return make_fake_run(stdout=stdout)(cmd)
        return real_run(cmd, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(pr_plan.subprocess, "run", fake_run)


def _repo_with_unpushed_feature(tmp_path: Path) -> tuple[Path, str]:
    """Build a repo whose ``feature`` branch has one commit its upstream lacks.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        ``(repo, head_sha)`` with ``origin/feature`` pinned one commit
        behind ``HEAD`` and the upstream configured.
    """
    repo = _init_feature_repo(tmp_path)
    head = _commit_files(repo, {"f.txt": "rework"}, "local rework commit")
    for args in (
        ["config", "remote.origin.url", "https://example.com/x.git"],
        ["config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"],
        ["update-ref", "refs/remotes/origin/feature", "main"],
        ["config", "branch.feature.remote", "origin"],
        ["config", "branch.feature.merge", "refs/heads/feature"],
    ):
        subprocess.run(["git", *args], cwd=repo, env=GIT_ENV, check=True)
    return repo, head


def test_wrapup_freshness_reports_local_unpushed_rework(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#1160: a fresh verdict still names unpushed local commits on the PR branch.

    SCENARIO: the pushed head matches ``verified-at:`` (fresh), but the
    local ``feature`` branch holds one commit its upstream lacks.
    EXPECTED BEHAVIOR: ``fresh`` stays ``True`` (report, never block) and the
    reason says the PR is not verified at what the author is about to
    push.
    """
    repo, head = _repo_with_unpushed_feature(tmp_path)
    stdout = json.dumps(
        {
            "headRefOid": head,
            "headRefName": "feature",
            "comments": [{"body": f"verified-at: {head[:7]} wrap-up"}],
        }
    )
    _gh_only_run(monkeypatch, stdout)
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert "1 unpushed commit(s)" in result.reason
    assert "not verified at what the author is about to push" in result.reason


def test_wrapup_freshness_quiet_when_nothing_is_unpushed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#1160: with the upstream at HEAD the reason carries no rework clause."""
    repo, head = _repo_with_unpushed_feature(tmp_path)
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/feature", "HEAD"],
        cwd=repo,
        env=GIT_ENV,
        check=True,
    )
    stdout = json.dumps(
        {
            "headRefOid": head,
            "headRefName": "feature",
            "comments": [{"body": f"verified-at: {head[:7]} wrap-up"}],
        }
    )
    _gh_only_run(monkeypatch, stdout)
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert "unpushed" not in result.reason


def test_wrapup_freshness_rework_note_only_on_the_prs_own_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#1160: local commits on a DIFFERENT branch are not the PR's rework.

    Watching a PR from ``main`` while ``main`` has local commits must not
    claim the PR is being reworked.
    """
    repo, head = _repo_with_unpushed_feature(tmp_path)
    stdout = json.dumps(
        {
            "headRefOid": head,
            "headRefName": "some-other-branch",
            "comments": [{"body": f"verified-at: {head[:7]} wrap-up"}],
        }
    )
    _gh_only_run(monkeypatch, stdout)
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert "unpushed" not in result.reason


def test_main_freshness_threads_repo_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--repo is passed as --repo to gh in the freshness path."""
    captured: list[list[str]] = []
    stdout = json.dumps(
        {
            "headRefOid": "cafebabe1234",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )

    def fake_run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        captured.append(cmd)
        return make_fake_run(stdout=stdout)(cmd)

    monkeypatch.setattr(pr_plan.subprocess, "run", fake_run)

    pr_plan.main(["--freshness", "--pr", "7", "--repo", "myorg/myrepo"])

    out = json.loads(capsys.readouterr().out)
    assert out["fresh"] is True
    gh_call = next(c for c in captured if "pr" in c)
    assert "--repo" in gh_call
    assert "myorg/myrepo" in gh_call


# --- main(): --freshness usage errors -------------------------------------


def test_main_freshness_without_pr_exits_two() -> None:
    """`--freshness` without `--pr` is a usage error (argparse `parser.error`)."""
    with pytest.raises(SystemExit) as exc_info:
        pr_plan.main(["--freshness"])

    assert exc_info.value.code == 2


def test_main_without_base_or_freshness_exits_two() -> None:
    """Neither `--base` nor `--freshness` given is a usage error."""
    with pytest.raises(SystemExit) as exc_info:
        pr_plan.main([])

    assert exc_info.value.code == 2


# --- main(): --freshness happy path ----------------------------------------


def test_main_freshness_happy_path_emits_verdict_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`main(["--freshness", "--pr", "7"])` emits the freshness verdict as JSON.

    MOCK SETUP: ``pr_plan.subprocess.run`` is replaced with ``make_fake_run``
    returning a ``gh``-shaped ``headRefOid``/``comments`` payload, recording
    the argv via ``CapturedCalls`` — this path never calls ``repo_root()``
    (only the classify path does), so no repo fixture is needed at all.
    """
    stdout = json.dumps(
        {
            "headRefOid": "cafebabe1234567890000000000000000000000",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )
    captured = CapturedCalls()
    monkeypatch.setattr(
        pr_plan.subprocess, "run", make_fake_run(stdout=stdout, captured=captured)
    )
    # main() resolves the repo from the checkout before the gh call; stub
    # repo_root to raise so the auto-resolution degrades to None cleanly.
    monkeypatch.setattr(
        pr_plan, "repo_root", lambda: (_ for _ in ()).throw(SystemExit(1))
    )

    rc = pr_plan.main(["--freshness", "--pr", "7"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {
        "fresh",
        "head_oid",
        "latest_verified_at",
        "reason",
        "cause",
        "verified_base",
        "current_base",
    }
    assert payload["fresh"] is True
    assert payload["head_oid"] == "cafebabe1234567890000000000000000000000"
    assert payload["latest_verified_at"] == "cafebab"
    assert captured.calls == [
        [
            "gh",
            "pr",
            "view",
            "7",
            "--json",
            "headRefOid,headRefName,comments,baseRefName",
        ]
    ]


def test_main_freshness_ignores_base(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--freshness` never validates or touches `--base`, even a dash-prefixed one.

    A dash-prefixed ``--base`` is rejected on the classify path (would
    reach git as an option); the freshness path takes a wholly different
    branch in ``main()`` and must not run that check at all — pins the
    help text's own "ignores --base" claim.
    """
    stdout = json.dumps(
        {
            "headRefOid": "cafebabe1234567890000000000000000000000",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    rc = pr_plan.main(["--freshness", "--pr", "7", "--base=-bogus"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fresh"] is True


# --- main(): --evidence ------------------------------------------------


def test_main_evidence_flag_leaves_plan_json_and_exit_unchanged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--evidence` never changes the emitted JSON, the exit code, or its timing.

    MOCK SETUP: `pr_plan.write_pack` is replaced with a fake that reads
    `capsys.readouterr()` from *inside itself* — the only way to prove the
    plan JSON was already flushed to stdout before the pack build ran,
    not just that it appears somewhere in the final output.
    EXPECTED BEHAVIOR: the JSON captured at that instant equals a plain
    (no `--evidence`) run's output byte-for-byte, and both runs exit 0.
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    rc_plain = pr_plan.main(["--base", "main"])
    plain_out = capsys.readouterr().out

    stdout_at_pack_time: dict[str, str] = {}

    def _fake_write_pack(root: Path, _inputs: pr_plan.PackInputs) -> Path:
        stdout_at_pack_time["out"] = capsys.readouterr().out
        return code_health_dir(root) / "pr_evidence.log"

    monkeypatch.setattr(pr_plan, "write_pack", _fake_write_pack)

    rc_evidence = pr_plan.main(["--base", "main", "--evidence"])

    assert rc_evidence == rc_plain == 0
    assert stdout_at_pack_time["out"] == plain_out
    assert capsys.readouterr().out == ""  # already consumed by the fake


def test_main_without_evidence_flag_never_writes_a_pack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Omitting `--evidence` never calls `write_pack` at all."""
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)
    monkeypatch.setattr(
        pr_plan,
        "write_pack",
        lambda *_a, **_kw: pytest.fail("write_pack must not run without --evidence"),
    )

    rc = pr_plan.main(["--base", "main"])

    assert rc == 0
    capsys.readouterr()
    assert not (code_health_dir(repo) / "pr_evidence.log").exists()


def test_main_evidence_pack_failure_is_logged_not_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A `write_pack` exception is logged; the plan JSON and exit code stand.

    `_write_evidence` is the publish hook's contract boundary: the plan
    JSON is already on stdout and the exit code already decided, so
    nothing the pack does may change either — only `logger.exception`
    records the failure.
    """
    repo = _repo_with_branch_diff(tmp_path, {"src/foo.py": "x = 1\n"})
    monkeypatch.setattr(pr_plan, "repo_root", lambda: repo)

    def _boom(*_a: object, **_kw: object) -> Path:
        msg = "disk full"
        raise RuntimeError(msg)

    monkeypatch.setattr(pr_plan, "write_pack", _boom)

    with caplog.at_level("ERROR", logger="forge.pr_plan"):
        rc = pr_plan.main(["--base", "main", "--evidence"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "full"
    assert "evidence pack was not written" in caplog.text


@pytest.mark.parametrize(
    ("pr_number", "gh_view", "expected_body"),
    [
        (None, None, None),
        (7, {"body": "Closes #12"}, "Closes #12"),
    ],
)
def test_write_evidence_forwards_pr_body_only_with_a_pr_number(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pr_number: int | None,
    gh_view: dict[str, str] | None,
    expected_body: str | None,
) -> None:
    """`_write_evidence` reads the PR body via `gh_pr_view` only when `--pr` is given.

    Args:
        pr_number: The `--pr` value under test (`None` when omitted).
        gh_view: Canned `gh_pr_view` return value for a real PR number.
        expected_body: The `pr_body` `write_pack` should receive.

    MOCK SETUP: `pr_plan.gh_pr_view` is a recording fake; `pr_plan.write_pack`
    records the `pr_body` it was called with. No `gh` or evidence-pack code
    runs — this is `_write_evidence`'s own composition, not `pr_evidence`'s
    (covered in test_pr_evidence.py).
    """
    repo = _init_feature_repo(tmp_path)
    gh_calls: list[tuple[int, str]] = []
    write_pack_calls: dict[str, object] = {}

    def _fake_gh_pr_view(number: int, fields: str) -> dict[str, str] | None:
        gh_calls.append((number, fields))
        return gh_view

    def _fake_write_pack(root: Path, inputs: pr_plan.PackInputs) -> Path:
        write_pack_calls["pr_body"] = inputs.pr_body
        return code_health_dir(root) / "pr_evidence.log"

    monkeypatch.setattr(pr_plan, "gh_pr_view", _fake_gh_pr_view)
    monkeypatch.setattr(pr_plan, "write_pack", _fake_write_pack)

    pr_plan._write_evidence(repo, "main", pr_plan.PrPlan(mode="full"), pr_number)

    assert gh_calls == ([] if pr_number is None else [(pr_number, "body")])
    assert write_pack_calls["pr_body"] == expected_body


def test_main_freshness_ignores_evidence_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--freshness --evidence` behaves exactly like `--freshness` alone.

    `write_pack` is a fail-if-called fake: the freshness branch returns
    before `classify()` or `_write_evidence` are ever reached, so no pack
    is ever attempted.
    """
    stdout = json.dumps(
        {
            "headRefOid": "cafebabe1234567890000000000000000000000",
            "comments": [{"body": "verified-at: cafebab wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))
    monkeypatch.setattr(
        pr_plan,
        "write_pack",
        lambda *_a, **_kw: pytest.fail("write_pack must not run under --freshness"),
    )

    rc = pr_plan.main(["--freshness", "--pr", "7", "--evidence"])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fresh"] is True


_AWKWARD_NAMES = ["café.py", " lead space.py", "two words.py"]


def test_changed_paths_and_added_paths_return_awkward_names_verbatim(
    tmp_path: Path,
) -> None:
    """Both listings name non-ASCII and whitespace-bearing files exactly.

    Behavior: newline-separated output C-quoted `café.py` and a split on
    whitespace would have cut `two words.py`; either made the file vanish
    from the classifier's scope.
    """
    repo = _repo_with_branch_diff(tmp_path, dict.fromkeys(_AWKWARD_NAMES, "x = 1\n"))

    assert sorted(pr_plan._changed_paths(repo, "main...HEAD")) == sorted(_AWKWARD_NAMES)
    assert sorted(pr_plan.added_paths(repo, "main...HEAD")) == sorted(_AWKWARD_NAMES)


def test_changed_paths_pathspec_scope_is_literal_for_awkward_names(
    tmp_path: Path,
) -> None:
    """A pathspec naming `café.py` selects exactly it, not its neighbours."""
    repo = _repo_with_branch_diff(tmp_path, dict.fromkeys(_AWKWARD_NAMES, "x = 1\n"))

    assert pr_plan._changed_paths(repo, "main...HEAD", ["café.py"]) == ["café.py"]


def test_changed_paths_failure_raises_instead_of_reading_as_no_change(
    tmp_path: Path,
) -> None:
    """A bad range is an error, never an empty (apparently clean) diff."""
    repo = _repo_with_branch_diff(tmp_path, {"a.py": "x = 1\n"})

    with pytest.raises(subprocess.CalledProcessError):
        pr_plan._changed_paths(repo, "no-such-ref...HEAD")
    with pytest.raises(subprocess.CalledProcessError):
        pr_plan.added_paths(repo, "no-such-ref...HEAD")


# ---------------------------------------------------------------------------
# wrapup_freshness tests for verified-base behavior
# ---------------------------------------------------------------------------


def test_wrapup_freshness_stale_when_verified_base_differs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recorded ``verified-base:`` differing from the PR's baseRefName => fresh False.

    SCENARIO: GitHub retargeted a stacked child after its parent merged.
    MOCK SETUP: gh returns baseRefName 'new-base' and a wrap-up comment
    stamped ``verified-base: old-base``.
    EXPECTED: fresh=False; reason names both bases; verified_base and
    current_base fields are set.
    """
    stdout = json.dumps(
        {
            "headRefOid": "abcdef123456",
            "baseRefName": "new-base",
            "comments": [
                {"body": "verified-at: abcdef12\nverified-base: old-base\nwrap-up"}
            ],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is False
    assert "old-base" in result.reason
    assert "new-base" in result.reason
    assert result.verified_base == "old-base"
    assert result.current_base == "new-base"


def test_wrapup_freshness_fresh_when_base_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """verified-base equal to baseRefName and verified-at prefixing head => fresh True.

    SCENARIO: Nothing moved: same base, same head.
    MOCK SETUP: gh returns baseRefName 'main' and a wrap-up comment stamped
    with both headers.
    EXPECTED: fresh=True.
    """
    stdout = json.dumps(
        {
            "headRefOid": "abcdef123456",
            "baseRefName": "main",
            "comments": [
                {"body": "verified-at: abcdef12\nverified-base: main\nwrap-up"}
            ],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert result.verified_base == "main"
    assert result.current_base == "main"


def test_wrapup_freshness_back_compat_skips_base_comparison_when_no_verified_base_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A wrap-up without a verified-base header skips the base check (old wrap-ups).

    SCENARIO: Old wrap-up comment carrying only verified-at.
    MOCK SETUP: gh returns baseRefName 'main' and a comment with no
    verified-base line.
    EXPECTED: fresh=True on the head prefix; verified_base is None.
    """
    stdout = json.dumps(
        {
            "headRefOid": "abcdef123456",
            "baseRefName": "main",
            "comments": [{"body": "verified-at: abcdef12 wrap-up"}],
        }
    )
    monkeypatch.setattr(pr_plan.subprocess, "run", make_fake_run(stdout=stdout))

    result = pr_plan.wrapup_freshness(7)

    assert result.fresh is True
    assert result.verified_base is None
