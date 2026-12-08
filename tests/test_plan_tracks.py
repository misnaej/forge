"""Behaviour tests for ``forge.plan_tracks`` — the set checks of ``forge-plan-check``.

# MOCKING STRATEGY:
# GitHub reads come from ``FakeGitHub`` (the Fake shared in
# ``tests/_plan_fakes.py``); base-branch history from its
# ``LogRecorder``; git's merge verdicts from ``ProbeStub``, a Fake over the
# ``(left, right) -> bool | None`` probe seam. ``merge_tree_clean`` itself
# is tested against a real repository in ``tests/test_git_utils.py``.
# Assertions read finding kinds and counts, not full prose.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from forge import plan_staleness as ps
from forge import plan_tracks as pt
from forge.plan_staleness_gh import Comment, Issue, OpenPR
from tests._plan_fakes import (
    PLAN_PERMISSIONS,
    FakeGitHub,
    LogRecorder,
    ProbeStub,
    make_open_issue,
    make_open_pr,
    pr_head,
    pr_opened_comment,
    report_lines,
    taken_up_comment,
)


BASE = "origin/main"

# --------------------------------------------------------------------------
# tracks
# --------------------------------------------------------------------------


def test_tracks_reports_shared_files_pairs_and_labels_but_nothing_for_a_loner() -> None:
    """Behavior: two issues naming one file are paired and listed with their label.

    The disjoint third issue produces no finding and is not named in any
    shared-file line.
    """
    gh = FakeGitHub(
        open_listing=[
            make_open_issue(1, "src/x/a.py", labels=("track:alpha",)),
            make_open_issue(2, "src/x/a.py", "src/x/b.py"),
            make_open_issue(3, "src/y/c.py"),
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_tracks(gh)

    assert report.exit_code == ps.EXIT_FINDING
    assert report.findings == 1
    assert report_lines(report, "overlap:")[0].startswith("overlap: #1 and #2")
    shared = report_lines(report, "shared:")
    assert len(shared) == 1
    assert "src/x/a.py" in shared[0]
    assert "track:alpha" in shared[0]
    assert "#3" not in shared[0]


def test_tracks_open_pr_on_an_issues_file_is_a_collision_unless_it_delivers_it() -> (
    None
):
    """Behavior: an open PR touching an issue's file collides unless it delivers it."""
    gh = FakeGitHub(
        open_listing=[
            make_open_issue(1, "src/x/a.py"),
            make_open_issue(2, "src/x/b.py"),
        ],
        open_prs=[make_open_pr(50, "src/x/a.py", "src/x/b.py", closes=(2,))],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_tracks(gh)

    assert report.findings == 1
    assert "PR #50" in report_lines(report, "pr-overlap:")[0]
    assert "#1" in report_lines(report, "pr-overlap:")[0]
    assert any("PR #50 delivers #2" in line for line in report.lines)


def test_tracks_unreadable_listing_is_unknown() -> None:
    """Behavior: a failed GitHub listing is unknown, never an empty (clean) backlog."""
    report = pt.check_tracks(FakeGitHub(open_listing=[], open_prs=None))
    assert report.exit_code == ps.EXIT_UNKNOWN


def _chain_listing() -> FakeGitHub:
    """Build a backlog where #1/#2 share one file and #2/#3 share another.

    Returns:
        The GitHub fake, with one open PR touching both shared files.
    """
    return FakeGitHub(
        open_listing=[
            make_open_issue(1, "src/x/a.py"),
            make_open_issue(2, "src/x/a.py", "src/x/b.py"),
            make_open_issue(3, "src/x/b.py"),
        ],
        open_prs=[make_open_pr(50, "src/x/a.py", "src/x/b.py")],
        permissions=PLAN_PERMISSIONS,
    )


def test_tracks_focus_reports_only_lines_involving_the_focused_issue() -> None:
    """Behavior: focus on #1 keeps its overlap, shared file and PR line, drops #2/#3."""
    report = pt.check_tracks(_chain_listing(), focus=[1])

    overlaps = report_lines(report, "overlap:")
    assert len(overlaps) == 1
    assert overlaps[0].startswith("overlap: #1 and #2")
    shared = report_lines(report, "shared:")
    assert len(shared) == 1
    assert "src/x/a.py" in shared[0]
    pr_lines = report_lines(report, "pr-overlap:")
    assert len(pr_lines) == 1
    assert "named by #1" in pr_lines[0]
    assert report.exit_code == ps.EXIT_FINDING


def test_tracks_focus_notes_only_the_focus_issue_but_never_quiets_an_unknown() -> None:
    """Behavior: note/track lines are the focus issue's alone; unknowns stay loud.

    The other open issues name no file, take their paths from the body, or
    carry track labels, each of which would add a note in an unfocused
    run. Overlap and shared lines involving the focus issue still print,
    and an unresolvable plan author on a non-focus issue still surfaces.
    """
    body_only = Issue(5, "Touch `src/q/e.py`", (), "2026-09-10T07:00:00Z", ())
    unresolvable_plan = Comment(
        6, f"{ps.PLAN_MARKER}\n\nEdit `src/r/f.py`.", "2026-09-14T20:00:00Z", "ghost"
    )
    unresolvable = Issue(
        6, "Requires: nothing", (), "2026-09-10T07:00:00Z", (unresolvable_plan,)
    )
    gh = FakeGitHub(
        open_listing=[
            make_open_issue(1, "src/x/a.py", labels=("track:alpha",)),
            make_open_issue(2, "src/x/a.py", labels=("track:beta",)),
            make_open_issue(3),
            body_only,
            unresolvable,
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_tracks(gh, focus=[1])

    assert report_lines(report, "track:") == ["track: #1 carries track:alpha"]
    assert [line for line in report_lines(report, "note:") if "#1" not in line] == []
    assert not any(
        f"#{n} names no file" in line for n in (3, 5) for line in report.lines
    )
    assert report_lines(report, "overlap:")[0].startswith("overlap: #1 and #2")
    assert "src/x/a.py" in report_lines(report, "shared:")[0]
    assert report.exit_code == ps.EXIT_UNKNOWN
    assert any(line.startswith("unknown:") and "#6" in line for line in report.lines)


def test_tracks_focus_on_an_issue_that_is_not_open_is_refused() -> None:
    """Behavior: a focus number outside the open listing is unknown, never clean."""
    report = pt.check_tracks(_chain_listing(), focus=[99])

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert "refused: #99 is not an open issue" in report.lines
    assert report_lines(report, "overlap:") == []


def test_tracks_focus_with_nothing_in_common_says_placement_none() -> None:
    """Behavior: a focus issue sharing no file with anything ends `placement: none`."""
    gh = _chain_listing()
    assert gh.open_listing is not None
    gh.open_listing.append(make_open_issue(4, "src/z/d.py"))

    report = pt.check_tracks(gh, focus=[4])

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "placement:") == ["placement: none"]


def test_tracks_focus_placement_none_is_withheld_when_not_established() -> None:
    """Behavior: an overlap, or a focus issue naming no file, prints no verdict."""
    overlapping = pt.check_tracks(_chain_listing(), focus=[1])
    gh = _chain_listing()
    assert gh.open_listing is not None
    gh.open_listing.append(make_open_issue(4))

    fileless = pt.check_tracks(gh, focus=[4])

    assert report_lines(overlapping, "placement:") == []
    assert report_lines(fileless, "placement:") == []
    assert any("#4 names no file" in line for line in fileless.lines)


# --------------------------------------------------------------------------
# tracks --from-pr
# --------------------------------------------------------------------------

_HEAD = "verified-at: 7ab3e4e"


def _wrapup(follow_ups: str, *, author: str = "maintainer") -> Comment:
    """Build a PR wrap-up comment whose Issue Management names *follow_ups*.

    Args:
        follow_ups: The `Follow-ups:` line's tail; empty for no line.
        author: Comment author.

    Returns:
        The comment.
    """
    line = f"Follow-ups: {follow_ups}\n" if follow_ups else ""
    body = (
        f"{_HEAD}\n\n## Design Check\nFollow-ups: #77\n\n"
        f"## Issue Management\n\nCloses #1\n{line}"
        "```\nFollow-ups: #88\n```\n\n## Code Quality\nPASS\n"
    )
    return Comment(900, body, "2026-10-01T00:00:00Z", author)


def test_from_pr_focuses_on_the_issue_management_follow_ups_only() -> None:
    """Behavior: only the Issue Management line counts; fenced and other text don't."""
    gh = _chain_listing()
    gh.comment_lists[60] = [_wrapup("#1, #99")]

    report = pt.check_tracks_from_pr(gh, 60)

    assert "follow-ups: #1 #99" in report.lines
    assert "note: #99 is not an open issue; skipped" in report.lines
    assert report_lines(report, "overlap:")[0].startswith("overlap: #1 and #2")
    assert report.exit_code == ps.EXIT_FINDING


def test_from_pr_without_follow_ups_is_placement_none_and_clean() -> None:
    """Behavior: a trusted wrap-up naming no follow-up exits 0 with the verdict."""
    gh = _chain_listing()
    gh.comment_lists[60] = [_wrapup("")]

    report = pt.check_tracks_from_pr(gh, 60)

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "placement:") == ["placement: none"]


def test_from_pr_report_without_issue_management_is_unknown_not_placement_none() -> (
    None
):
    """Behavior: a lone reporter report is not a wrap-up, so it is unknown (2)."""
    gh = _chain_listing()
    report_only = Comment(
        902,
        f"{_HEAD}\n\n## Design Check\nFollow-ups: #77\n",
        "2026-10-01T00:00:00Z",
        "maintainer",
    )
    gh.comment_lists[60] = [report_only]

    report = pt.check_tracks_from_pr(gh, 60)

    assert report.exit_code == ps.EXIT_UNKNOWN
    unknown = report_lines(report, "unknown:")
    assert len(unknown) == 1
    assert "not a wrap-up" in unknown[0]
    assert report_lines(report, "placement:") == []


def test_from_pr_ignores_a_strangers_newer_wrap_up() -> None:
    """Behavior: a non-writer's wrap-up is skipped; the writer's older one is read."""
    gh = _chain_listing()
    gh.permissions = {**PLAN_PERMISSIONS, "stranger": "read"}
    newer = Comment(
        901,
        f"{_HEAD}\n\n## Issue Management\n\nFollow-ups: #3\n",
        "2026-10-02T00:00:00Z",
        "stranger",
    )
    gh.comment_lists[60] = [_wrapup("#1"), newer]

    report = pt.check_tracks_from_pr(gh, 60)

    assert "follow-ups: #1" in report.lines
    assert any("ignored wrap-up comment 901" in line for line in report.lines)


@pytest.mark.parametrize(
    "comments",
    [None, [], [_wrapup("#1", author="ghost-login")]],
    ids=["unreadable", "no-wrap-up", "author-unknown"],
)
def test_from_pr_unreadable_or_untrusted_wrap_up_is_unknown(
    comments: list[Comment] | None,
) -> None:
    """Behavior: no readable write-access wrap-up is unknown (2), never placement.

    Args:
        comments: The PR's comments (None: the read failed).
    """
    gh = _chain_listing()
    if comments is not None:
        gh.comment_lists[60] = comments

    report = pt.check_tracks_from_pr(gh, 60)

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "placement:") == []


# --------------------------------------------------------------------------
# track-members
# --------------------------------------------------------------------------

_LABEL = "track:alpha"
_LINE = "track: alpha"


def _members(*issues: Issue) -> FakeGitHub:
    """Build a GitHub fake listing *issues*, `maintainer` and `alice` writers.

    Args:
        *issues: Open issues.

    Returns:
        The fake.
    """
    return FakeGitHub(
        open_listing=list(issues),
        permissions={**PLAN_PERMISSIONS, "alice": "write", "outsider": "read"},
    )


def test_track_members_member_needs_the_plan_line_and_a_writer_author() -> None:
    """Behavior: each failing labelled candidate is excluded with its reason."""
    gh = _members(
        make_open_issue(1, "a.py", labels=(_LABEL,), plan_extra=_LINE),
        make_open_issue(2, "a.py", labels=(_LABEL,)),
        make_open_issue(3, "a.py", labels=(_LABEL,), plan_extra="track: beta"),
        make_open_issue(
            4, "a.py", labels=(_LABEL,), plan_extra=_LINE, author="outsider"
        ),
    )

    report = pt.check_track_members(gh, "alpha")

    assert report_lines(report, "member:") == ["member: #1"]
    excluded = report_lines(report, "excluded:")
    assert excluded[0] == "excluded: #2 — its plan names no track"
    assert excluded[1] == "excluded: #3 — its plan names another track"
    assert "endorsement not checked" in excluded[2]
    assert report.exit_code == ps.EXIT_FINDING


def test_track_members_all_members_is_clean_and_fenced_lines_do_not_count() -> None:
    """Behavior: every candidate a member exits 0; a fenced track line is not one."""
    fenced = make_open_issue(
        2, "a.py", labels=(_LABEL,), plan_extra=f"```\n{_LINE}\n```"
    )
    clean = pt.check_track_members(
        _members(make_open_issue(1, "a.py", labels=(_LABEL,), plan_extra=_LINE)),
        "alpha",
    )
    with_fence = pt.check_track_members(_members(fenced), "alpha")

    assert clean.exit_code == ps.EXIT_CLEAN
    assert report_lines(clean, "track-members:") == [
        "track-members: alpha — 1 member(s), 0 excluded"
    ]
    assert report_lines(with_fence, "excluded:") == [
        "excluded: #2 — its plan names no track"
    ]


def test_track_members_reports_a_plan_naming_the_track_on_an_unlabelled_issue() -> None:
    """Behavior: the label is a hint only; a plan-named member lacking it is flagged."""
    gh = _members(make_open_issue(5, "a.py", plan_extra=_LINE))

    report = pt.check_track_members(gh, "alpha")

    assert report_lines(report, "member:") == ["member: #5"]
    assert report_lines(report, "unlabelled:")[0].startswith("unlabelled: #5")
    assert report.exit_code == ps.EXIT_FINDING


def test_track_members_accepts_a_legacy_marker_payload() -> None:
    """Behavior: a track planned before the marker rename still resolves."""
    legacy = Comment(
        1,
        f"{ps.LEGACY_PLAN_MARKER}\n{_LINE}\n",
        "2026-10-01T00:00:00Z",
        "maintainer",
    )
    issue = Issue(6, "", (), "2026-09-10T07:00:00Z", (legacy,), author="alice")

    report = pt.check_track_members(_members(issue), "alpha")

    assert report_lines(report, "member:") == ["member: #6"]


def test_track_members_a_strangers_plan_comment_makes_no_member() -> None:
    """Behavior: a track line a non-writer typed on an unlabelled issue is ignored."""
    forged = Comment(
        1, f"{ps.PLAN_MARKER}\n{_LINE}\n", "2026-10-01T00:00:00Z", "outsider"
    )
    issue = Issue(6, "", (), "2026-09-10T07:00:00Z", (forged,), author="alice")

    report = pt.check_track_members(_members(issue), "alpha")

    assert report_lines(report, "member:") == []
    assert report.exit_code == ps.EXIT_UNKNOWN


@pytest.mark.parametrize(
    ("name", "listing"),
    [("Alpha", True), ("-x", True), ("alpha", False), ("alpha", True)],
    ids=["uppercase", "dash-first", "unreadable", "no-candidate"],
)
def test_track_members_refuses_bad_names_unreadable_listings_and_empty_tracks(
    name: str, *, listing: bool
) -> None:
    """Behavior: a malformed name, failed read or empty track exits 2.

    Args:
        name: Track name asked about.
        listing: Whether the open-issue listing is readable.
    """
    gh = _members(make_open_issue(1, "a.py"))
    if not listing:
        gh.open_listing = None

    report = pt.check_track_members(gh, name)

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "member:") == []


def test_track_members_unknown_author_access_is_unknown() -> None:
    """Behavior: an author whose access lookup fails is unknown, never excluded."""
    gh = _members(
        make_open_issue(1, "a.py", labels=(_LABEL,), plan_extra=_LINE, author="bob")
    )

    report = pt.check_track_members(gh, "alpha")

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "excluded:") == []


def test_track_labels_must_be_lowercase_to_be_echoed() -> None:
    """Behavior: a `track:` label outside the documented name rule is never shown."""
    gh = FakeGitHub(
        open_listing=[
            make_open_issue(1, "a.py", labels=("track:Alpha",)),
            make_open_issue(2, "a.py", labels=("track:alpha",)),
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_tracks(gh)

    assert report_lines(report, "track: #1") == []
    assert report_lines(report, "track: #2") == ["track: #2 carries track:alpha"]
    assert any("#1 carries 1 track label(s)" in line for line in report.lines)


# --------------------------------------------------------------------------
# current
# --------------------------------------------------------------------------


def test_current_lists_history_once_and_flags_only_the_drifted_issue() -> None:
    """Behavior: one batched history read; a merge on one issue's file flags only it."""
    gh = FakeGitHub(
        issues={
            10: make_open_issue(10, "src/x/a.py"),
            11: make_open_issue(11, "src/y/b.py"),
        },
        comment_lists={
            10: list(make_open_issue(10, "src/x/a.py").comments),
            11: list(make_open_issue(11, "src/y/b.py").comments),
        },
        permissions=PLAN_PERMISSIONS,
    )
    landed = ps.Merge(
        "a" * 40, datetime(2026, 9, 12, 12, tzinfo=UTC), 5, ("src/x/a.py",)
    )
    history = LogRecorder([landed])

    report = pt.check_current(gh, [10, 11], log_merges=history)

    assert len(history.seen) == 1
    assert sorted(history.seen[0]) == ["src/x/a.py", "src/y/b.py"]
    assert report.findings == 1
    assert report.exit_code == ps.EXIT_FINDING
    assert report_lines(report, "current: #10")[0].endswith("re-check it")
    assert "no merge touched" in report_lines(report, "current: #11")[0]


@pytest.mark.parametrize("path", ["docs/api-digest.md", "pyproject.toml"])
def test_current_verdict_for_only_generated_or_shared_changes(path: str) -> None:
    """Behavior: weak/regenerated-only changes get their own clean verdict.

    Args:
        path: The only file changed since filing; generated or shared.
    """
    issue = make_open_issue(10, path)
    gh = FakeGitHub(
        issues={10: issue},
        comment_lists={10: list(issue.comments)},
        permissions=PLAN_PERMISSIONS,
    )
    landed = ps.Merge("a" * 40, datetime(2026, 9, 12, 12, tzinfo=UTC), 5, (path,))

    report = pt.check_current(gh, [10], log_merges=LogRecorder([landed]))

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "current: #10") == [
        "current: #10 only generated or shared files changed since filing"
    ]


# --------------------------------------------------------------------------
# claimed
# --------------------------------------------------------------------------


def _claimed_issue(number: int, *comments: Comment) -> Issue:
    """Build an open plan-ready issue carrying *comments* after its plan.

    Args:
        number: Issue number.
        *comments: Extra comments (claim markers) on the issue.

    Returns:
        The issue.
    """
    issue = make_open_issue(number, "src/x/a.py", labels=(ps.PLAN_READY,))
    return replace(issue, comments=(*issue.comments, *comments))


def test_claimed_lists_active_stale_stranger_and_unclaimed_across_issues() -> None:
    """Behavior: each open issue's claim state under its own ``issue:`` line."""
    active = _claimed_issue(1, taken_up_comment(cid=11, branch="feat/a"))
    stale = _claimed_issue(
        2,
        taken_up_comment(cid=21),
        pr_opened_comment(cid=22, when="2026-12-03T10:00:00Z"),
    )
    stranger = _claimed_issue(3, taken_up_comment(cid=31, author="stranger"))
    free = _claimed_issue(4)
    gh = FakeGitHub(
        open_listing=[active, stale, stranger, free],
        permissions={**PLAN_PERMISSIONS, "stranger": "read"},
    )

    claimed, report = pt.collect_claims(gh)

    assert claimed == [pt.ClaimedIssue(1, "maintainer", "2026-12-01", "feat/a")]
    assert report.exit_code == ps.EXIT_FINDING
    assert report_lines(report, "claimed: #1") == [
        "claimed: #1 taken up by maintainer on 2026-12-01 — in execution"
    ]
    assert any("stale claim: comment 21" in line for line in report.lines)
    assert any("ignored marker comment 31" in line for line in report.lines)
    assert report_lines(report, "claim: #4") == ["claim: #4 is unclaimed"]

    full = pt.check_claimed(gh)
    assert report_lines(full, "claimed:")[-1] == "claimed: 1 issue(s) in execution"


def test_claimed_with_explicit_numbers_reads_each_issue() -> None:
    """Behavior: named issues are checked via issue()/comments(), not the listing."""
    issue = _claimed_issue(5, taken_up_comment(cid=51))
    gh = FakeGitHub(
        open_listing=[],
        issues={5: issue},
        comment_lists={5: list(issue.comments)},
        permissions=PLAN_PERMISSIONS,
    )

    claimed, report = pt.collect_claims(gh, [5])

    assert [c.number for c in claimed] == [5]
    assert report.exit_code == ps.EXIT_FINDING


def test_claimed_unknown_when_the_listing_or_an_issue_cannot_be_read() -> None:
    """Behavior: an unreadable open listing or named issue exits 2, never free."""
    gh = FakeGitHub(permissions=PLAN_PERMISSIONS)

    _, report = pt.collect_claims(gh)
    assert report.exit_code == ps.EXIT_UNKNOWN
    _, report_named = pt.collect_claims(gh, [9])
    assert report_named.exit_code == ps.EXIT_UNKNOWN


def test_claimed_unknown_when_a_marker_authors_access_is_unreadable() -> None:
    """Behavior: a marker by an unlookupable author is unknown, not a claim."""
    gh = FakeGitHub(
        open_listing=[_claimed_issue(7, taken_up_comment(cid=71, author="ghost"))],
        permissions=PLAN_PERMISSIONS,
    )

    claimed, report = pt.collect_claims(gh)

    assert claimed == []
    assert report.exit_code == ps.EXIT_UNKNOWN


# --------------------------------------------------------------------------
# merge-order
# --------------------------------------------------------------------------


def test_merge_order_conflicting_pair_is_a_finding_and_the_later_pr_refreshes() -> None:
    """Behavior: a conflict between two PRs is a finding; the later refreshes after."""
    probe = ProbeStub({(pr_head(1), pr_head(2)): False})

    report = pt.check_merge_order(
        [make_open_pr(1, "a.py"), make_open_pr(2, "b.py")], BASE, probe
    )

    assert report.findings == 1
    assert report.exit_code == ps.EXIT_FINDING
    first, second = report_lines(report, "order:")
    assert "refresh after" not in first
    assert "PR #2" in second
    assert "refresh after PR #1 (conflict)" in second


def test_merge_order_unprobeable_pair_is_unknown_never_clean() -> None:
    """Behavior: a probe answering None makes the run unknown, never clean."""
    probe = ProbeStub({(pr_head(1), pr_head(2)): None})

    report = pt.check_merge_order(
        [make_open_pr(1, "a.py"), make_open_pr(2, "b.py")], BASE, probe
    )

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report.findings == 0
    assert "refresh after PR #1 (unknown)" in report_lines(report, "order:")[1]


def test_merge_order_clean_merge_over_shared_files_still_entangles() -> None:
    """Behavior: shared files order PRs without a finding; disjoint PRs do not."""
    sharing = pt.check_merge_order(
        [make_open_pr(1, "a.py"), make_open_pr(2, "a.py")], BASE, ProbeStub()
    )
    disjoint = pt.check_merge_order(
        [make_open_pr(1, "a.py"), make_open_pr(2, "b.py")], BASE, ProbeStub()
    )

    assert sharing.exit_code == ps.EXIT_CLEAN
    assert "refresh after PR #1 (shared files)" in report_lines(sharing, "order:")[1]
    assert disjoint.exit_code == ps.EXIT_CLEAN
    assert not any("refresh after" in line for line in disjoint.lines)


def test_merge_order_shared_generated_artifacts_do_not_entangle() -> None:
    """Behavior: two PRs sharing only a regenerated file are independent.

    A conflict there still counts: the verdict is git's, not the file list's.
    """
    generated = "docs/api-digest.md"
    clean = pt.check_merge_order(
        [make_open_pr(1, generated), make_open_pr(2, generated)], BASE, ProbeStub()
    )
    conflicting = pt.check_merge_order(
        [make_open_pr(1, generated), make_open_pr(2, generated)],
        BASE,
        ProbeStub({(pr_head(1), pr_head(2)): False}),
    )

    assert not any("refresh after" in line for line in clean.lines)
    assert report_lines(clean, "shared:") == []
    assert conflicting.exit_code == ps.EXIT_FINDING


def test_merge_order_conflict_with_base_is_a_finding_naming_the_remedy() -> None:
    """Behavior: a base conflict is a finding whose remedy is a base merge."""
    probe = ProbeStub({(BASE, pr_head(1)): False})

    report = pt.check_merge_order([make_open_pr(1, "a.py")], BASE, probe)

    assert report.findings == 1
    assert f"git merge {BASE}" in report_lines(report, "conflict:")[0]


def test_merge_order_cap_probes_only_the_lowest_numbered_prs_and_says_so() -> None:
    """Behavior: past the cap a finding names the cut; no probe touches a skipped PR."""
    probe = ProbeStub()
    prs = [make_open_pr(3, "c.py"), make_open_pr(1, "a.py"), make_open_pr(2, "b.py")]

    report = pt.check_merge_order(prs, BASE, probe, cap=2)

    cap_line = report_lines(report, "cap:")[0]
    assert "3 PRs" in cap_line
    assert "cap of 2" in cap_line
    assert report.exit_code == ps.EXIT_FINDING
    assert all(pr_head(3) not in call for call in probe.calls)


def test_merge_order_malformed_head_is_unknown_and_not_probed() -> None:
    """Behavior: a PR without a full commit SHA is reported and never reaches git."""
    probe = ProbeStub()

    report = pt.check_merge_order(
        [make_open_pr(1, "a.py", head="--output=x")], BASE, probe
    )

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert probe.calls == []


# --------------------------------------------------------------------------
# track-order
# --------------------------------------------------------------------------


def _track_issue(
    number: int,
    track: str,
    labels: tuple[str, ...] = (),
    created: str = "2026-11-01T00:00:00Z",
) -> Issue:
    """Build an open issue carrying a track label plus *labels*, filed at *created*.

    Args:
        number: Issue number.
        track: Track name, without the ``track:`` prefix.
        labels: Extra label names (tier, type, blocked, plan-ready).
        created: ISO-8601 creation time.

    Returns:
        The issue.
    """
    return replace(
        make_open_issue(number, "src/x/a.py", labels=(f"track:{track}", *labels)),
        created_at=created,
    )


def test_track_order_ranks_by_tier_category_count_and_newest() -> None:
    """Behavior: default weights rank by tier, then top-tier category, count, newest.

    track:alpha's category is judged among its top-tier members only: its
    tier-2 member is docs, so the class is docs even though a tier-3 member
    is a bug.
    """
    gh = FakeGitHub(
        open_listing=[
            _track_issue(1, "alpha", ("tier-2-high", "docs"), "2026-11-01T00:00:00Z"),
            _track_issue(
                2, "alpha", ("tier-3-standard", "bug"), "2026-11-20T00:00:00Z"
            ),
            _track_issue(
                3, "beta", ("tier-1-critical", "docs"), "2026-11-05T00:00:00Z"
            ),
            _track_issue(
                4,
                "gamma",
                ("tier-2-high", "tech-debt", "security"),
                "2026-11-10T00:00:00Z",
            ),
            _track_issue(5, "delta", ("tier-2-high", "bug"), "2026-11-25T00:00:00Z"),
            _track_issue(6, "delta", ("tier-2-high", "bug"), "2026-11-02T00:00:00Z"),
            _track_issue(7, "zeta", ("tier-2-high", "bug"), "2026-11-03T00:00:00Z"),
            _track_issue(8, "zeta", ("tier-2-high", "bug"), "2026-11-04T00:00:00Z"),
            _track_issue(9, "eta", ("tier-2-high", "bug"), "2026-11-28T00:00:00Z"),
            _track_issue(10, "theta", ("tier-2-high", "bug"), "2026-11-01T00:00:00Z"),
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_track_order(gh)

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "order:") == [
        "order: 1 track:beta — tier tier-1-critical, class docs, 1 member(s) (#3)",
        "order: 2 track:gamma — tier tier-2-high, class security, 1 member(s) (#4)",
        "order: 3 track:delta — tier tier-2-high, class bug, 2 member(s) (#5 #6)",
        "order: 4 track:zeta — tier tier-2-high, class bug, 2 member(s) (#7 #8)",
        "order: 5 track:eta — tier tier-2-high, class bug, 1 member(s) (#9)",
        "order: 6 track:theta — tier tier-2-high, class bug, 1 member(s) (#10)",
        "order: 7 track:alpha — tier tier-2-high, class docs, 2 member(s) (#1 #2)",
    ]


def test_track_order_blocked_member_or_closing_pr_is_in_flight_never_ranked() -> None:
    """Behavior: blocked member or closing PR gates the track to in-flight.

    Plan-ready members are still surfaced on the in-flight line; the track
    is not ranked.
    """
    gh = FakeGitHub(
        open_listing=[
            _track_issue(20, "locked", ("tier-1-critical", "bug", "blocked")),
            _track_issue(21, "busy", ("tier-2-high", "bug")),
            _track_issue(22, "ready", ("tier-3-standard", ps.PLAN_READY, "blocked")),
            _track_issue(23, "open", ("tier-3-standard", "bug")),
        ],
        open_prs=[make_open_pr(100, "a.py", closes=(21,))],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_track_order(gh)

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "order:") == [
        "order: 1 track:open — tier tier-3-standard, class bug, 1 member(s) (#23)"
    ]
    in_flight = report_lines(report, "in-flight:")
    assert in_flight[0].startswith(
        "in-flight: track:busy — open PR(s) #100 close member(s) #21"
    )
    assert in_flight[1].startswith("in-flight: track:locked — blocked member(s): #20")
    assert in_flight[2].startswith("in-flight: track:ready — blocked member(s): #22")
    assert "plan-ready: #22" in in_flight[2]


def test_track_order_plan_ready_is_noted_on_the_order_line() -> None:
    """Behavior: a plan-ready member is surfaced on the ranked track's line."""
    gh = FakeGitHub(
        open_listing=[
            _track_issue(30, "solo", ("tier-2-high", "bug", ps.PLAN_READY)),
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_track_order(gh)

    assert report_lines(report, "order:")[0].endswith("; plan-ready: #30")


def test_track_order_configured_precedence_reorders_within_a_tier() -> None:
    """Behavior: a custom category_precedence (docs first) reorders same-tier tracks.

    The shipped default ranks bug before docs.
    """
    issues = [
        _track_issue(40, "docs-track", ("tier-2-high", "docs"), "2026-11-01T00:00:00Z"),
        _track_issue(41, "bug-track", ("tier-2-high", "bug"), "2026-11-02T00:00:00Z"),
        _track_issue(42, "bug-track", ("tier-2-high", "bug"), "2026-11-03T00:00:00Z"),
    ]
    gh = FakeGitHub(open_listing=issues, open_prs=[], permissions=PLAN_PERMISSIONS)
    cfg = pt.TrackOrderCfg(
        category_precedence=("docs", "bug"), count="asc", newest="asc"
    )

    report = pt.check_track_order(gh, cfg)

    assert [line.split(" ")[2] for line in report_lines(report, "order:")] == [
        "track:docs-track",
        "track:bug-track",
    ]
    default = pt.check_track_order(gh)
    assert [line.split(" ")[2] for line in report_lines(default, "order:")] == [
        "track:bug-track",
        "track:docs-track",
    ]


def test_track_order_cfg_from_table_validates_and_warns() -> None:
    """Behavior: the config table parser falls back per setting with a warning.

    A non-table value falls back wholesale.
    """
    warnings: list[str] = []

    assert pt.track_order_cfg_from_table({}, warnings.append) == pt.TrackOrderCfg()
    assert not warnings

    cfg = pt.track_order_cfg_from_table(
        {"category_precedence": ["docs", "bug"], "count": "asc", "newest": "asc"},
        warnings.append,
    )
    assert cfg == pt.TrackOrderCfg(("docs", "bug"), "asc", "asc")
    assert not warnings

    cfg = pt.track_order_cfg_from_table(
        {"category_precedence": ["nope"], "count": "sideways", "newest": 5},
        warnings.append,
    )
    assert cfg == pt.TrackOrderCfg()
    # The all-unknown precedence warns twice: names ignored, then empty fallback.
    assert len(warnings) == 4

    warnings.clear()
    assert pt.track_order_cfg_from_table("nope", warnings.append) == pt.TrackOrderCfg()
    assert len(warnings) == 1


def test_track_order_unknown_listing_is_unknown() -> None:
    """Behavior: an unreadable open-issue or PR listing exits unknown, never clean."""
    gh = FakeGitHub(open_listing=None, open_prs=[])

    report = pt.check_track_order(gh)

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "unknown:")


def test_track_order_only_filters_and_refuses_bad_names() -> None:
    """Behavior: `only` restricts the ranking to named tracks.

    A malformed name is refused (unknown); an absent well-formed name is noted.
    """
    gh = FakeGitHub(
        open_listing=[
            _track_issue(50, "alpha", ("tier-2-high", "bug")),
            _track_issue(51, "beta", ("tier-3-standard", "bug")),
        ],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_track_order(gh, only=["alpha"])
    assert [line.split(" ")[2] for line in report_lines(report, "order:")] == [
        "track:alpha"
    ]
    assert report.exit_code == ps.EXIT_CLEAN

    report = pt.check_track_order(gh, only=["beta", "ghost"])
    assert any("track:ghost" in line for line in report_lines(report, "note:"))

    report = pt.check_track_order(gh, only=["Bad_Name"])
    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "refused:")


def test_track_order_only_refuses_a_name_shaped_like_an_issue_reference() -> None:
    """Behavior: `#7` is no track name, so `only` refuses it rather than ranking it."""
    gh = FakeGitHub(
        open_listing=[_track_issue(50, "alpha", ("tier-2-high", "bug"))],
        open_prs=[],
        permissions=PLAN_PERMISSIONS,
    )

    report = pt.check_track_order(gh, only=["#7"], with_untracked=True)

    assert report.exit_code == ps.EXIT_UNKNOWN
    assert report_lines(report, "refused:")


@pytest.fixture
def mixed_listing() -> FakeGitHub:
    """Listing with one track, five real untracked issues and the Backlog Index.

    Returns:
        A fake: track:alpha (#1, tier-2 bug); untracked #60 (tier-1 bug),
        #61 (blocked), #62 (closed by open PR #100), #63 (tier-3 docs,
        plan-ready), #64 (blocked and plan-ready); #70 titled as the Index.
    """
    index = replace(
        make_open_issue(70, "src/x/a.py", labels=("tier-1-critical",)),
        title=ps.INDEX_TITLE,
    )
    return FakeGitHub(
        open_listing=[
            _track_issue(1, "alpha", ("tier-2-high", "bug")),
            make_open_issue(60, "src/x/a.py", labels=("tier-1-critical", "bug")),
            make_open_issue(61, "src/x/a.py", labels=("tier-2-high", "blocked")),
            make_open_issue(62, "src/x/a.py", labels=("tier-2-high", "bug")),
            make_open_issue(
                63, "src/x/a.py", labels=("tier-3-standard", "docs", ps.PLAN_READY)
            ),
            make_open_issue(
                64, "src/x/a.py", labels=("tier-2-high", "blocked", ps.PLAN_READY)
            ),
            index,
        ],
        open_prs=[make_open_pr(100, "a.py", closes=(62,))],
        permissions=PLAN_PERMISSIONS,
    )


def test_track_order_with_untracked_ranks_a_lone_issue_among_tracks(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: with the flag an untracked issue ranks beside the tracks."""
    report = pt.check_track_order(mixed_listing, with_untracked=True)

    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "order:") == [
        "order: 1 #60 — tier tier-1-critical, class bug, untracked",
        "order: 2 track:alpha — tier tier-2-high, class bug, 1 member(s) (#1)",
        "order: 3 #63 — tier tier-3-standard, class docs, untracked; plan-ready",
    ]


def test_track_order_with_untracked_gates_blocked_and_pr_closed_issues(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: an untracked issue that is blocked or has a closing PR is in-flight."""
    report = pt.check_track_order(mixed_listing, with_untracked=True)

    in_flight = report_lines(report, "in-flight:")
    assert "in-flight: #61 — blocked" in in_flight
    assert "in-flight: #62 — open PR(s) #100 close it" in in_flight
    ranked = " ".join(report_lines(report, "order:"))
    assert "#61" not in ranked
    assert "#62" not in ranked


def test_track_order_with_untracked_skips_the_backlog_index(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: the Backlog Index is neither ranked nor in-flight."""
    report = pt.check_track_order(mixed_listing, with_untracked=True)

    listed = report_lines(report, "order:") + report_lines(report, "in-flight:")
    assert not any("#70" in line for line in listed)
    assert not report_lines(report, "note:")


def test_track_order_with_untracked_note_counts_covered_issues(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: the note says how many untracked issues the ranking covered.

    Six issues carry no track label; the Index is skipped, so five are covered.
    """
    report = pt.check_track_order(mixed_listing, with_untracked=True)

    (note,) = report_lines(report, "track-order:")
    assert note.endswith("6 untracked (5 covered)")


def test_track_order_with_untracked_plan_ready_is_bare_in_both_forms(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: a lone plan-ready issue says `plan-ready` with no repeated number."""
    report = pt.check_track_order(mixed_listing, with_untracked=True)

    assert "in-flight: #64 — blocked; plan-ready" in report_lines(report, "in-flight:")
    assert report_lines(report, "order:")[2].endswith("untracked; plan-ready")
    assert not any("plan-ready:" in ln for ln in report.lines)


def test_track_order_default_leaves_untracked_issues_unranked(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: without the flag no untracked issue lists; note stays unsuffixed."""
    report = pt.check_track_order(mixed_listing)

    assert report_lines(report, "order:") == [
        "order: 1 track:alpha — tier tier-2-high, class bug, 1 member(s) (#1)"
    ]
    assert report_lines(report, "in-flight:") == []
    (note,) = report_lines(report, "track-order:")
    assert note.endswith("6 untracked")


def test_track_order_with_untracked_is_ignored_alongside_only(
    mixed_listing: FakeGitHub,
) -> None:
    """Behavior: `only` names tracks, so the flag adds nothing when both are given."""
    plain = pt.check_track_order(mixed_listing, only=["alpha"])
    flagged = pt.check_track_order(mixed_listing, only=["alpha"], with_untracked=True)

    assert flagged.lines == plain.lines


def _ranked_listing(*issues: Issue, prs: list[OpenPR] | None = None) -> FakeGitHub:
    """Build a small fake listing of open issues and optional open PRs.

    Args:
        *issues: Open issues to list, in order.
        prs: Open pull requests to list. Defaults to none.

    Returns:
        A `FakeGitHub` holding the issues, the PRs and the plan permissions.
    """
    return FakeGitHub(
        open_listing=list(issues),
        open_prs=prs or [],
        permissions=PLAN_PERMISSIONS,
    )


@pytest.mark.parametrize(
    ("label", "labels"),
    # Listed, never derived from GATED_LABELS: a label dropped from that
    # frozenset must fail a case here, not silently delete it.
    [
        (ps.NEEDS_ENDORSEMENT, (ps.NEEDS_ENDORSEMENT,)),
        (ps.WAITING_UPSTREAM, (ps.WAITING_UPSTREAM,)),
        (ps.NEEDS_DISCUSSION, (ps.NEEDS_DISCUSSION,)),
        (ps.NEEDS_DISCUSSION, (ps.WAITING_UPSTREAM, ps.NEEDS_DISCUSSION)),
    ],
)
def test_track_order_with_untracked_gates_a_lone_issue_on_a_gated_label(
    label: str, labels: tuple[str, ...]
) -> None:
    """Behavior: a lone issue with a gated label is in-flight, never ranked.

    With two gated labels exactly one is named, the alphabetically first.

    Args:
        label: The gated label the in-flight line must name.
        labels: Gated labels put on the lone issue.
    """
    gh = _ranked_listing(
        make_open_issue(40, "src/x/a.py", labels=("tier-2-high", "bug", *labels)),
        make_open_issue(41, "src/x/a.py", labels=("tier-2-high", "bug")),
    )

    report = pt.check_track_order(gh, with_untracked=True)

    assert f"in-flight: #40 — waiting on {label}" in report_lines(report, "in-flight:")
    assert "#41" in " ".join(report_lines(report, "order:"))
    assert "#40" not in " ".join(report_lines(report, "order:"))


def test_track_order_default_gates_a_track_on_a_member_gated_label() -> None:
    """Behavior: with no flag, a gated-label member still gates its track."""
    gh = _ranked_listing(
        _track_issue(1, "alpha", ("tier-2-high", "bug", ps.NEEDS_DISCUSSION)),
        _track_issue(2, "beta", ("tier-2-high", "bug")),
    )

    report = pt.check_track_order(gh)

    assert "in-flight: track:alpha — waiting on needs-discussion: #1" in report_lines(
        report, "in-flight:"
    )
    ranked = report_lines(report, "order:")
    assert not any("track:alpha" in line for line in ranked)
    assert any("track:beta" in line for line in ranked)


def test_track_order_blocked_and_closing_pr_outrank_a_gated_label() -> None:
    """Behavior: blocked, then a gated label, then an open PR decide the reason."""
    gh = _ranked_listing(
        make_open_issue(
            50, "src/x/a.py", labels=("tier-2-high", "blocked", ps.NEEDS_DISCUSSION)
        ),
        make_open_issue(51, "src/x/a.py", labels=("tier-2-high", ps.NEEDS_DISCUSSION)),
        prs=[make_open_pr(100, "a.py", closes=(51,))],
    )

    report = pt.check_track_order(gh, with_untracked=True)

    in_flight = report_lines(report, "in-flight:")
    blocked = next(line for line in in_flight if line.startswith("in-flight: #50"))
    assert blocked == "in-flight: #50 — blocked"
    assert "waiting on" not in blocked
    gated = next(line for line in in_flight if line.startswith("in-flight: #51"))
    assert gated == "in-flight: #51 — waiting on needs-discussion"
    assert "open PR" not in gated


def test_track_order_with_untracked_notes_duplicate_backlog_index_titles() -> None:
    """Behavior: several Index-titled issues are all skipped, and the note says so."""
    gh = _ranked_listing(
        replace(
            make_open_issue(80, "src/x/a.py", labels=("tier-1-critical",)),
            title=ps.INDEX_TITLE,
        ),
        replace(
            make_open_issue(81, "src/x/a.py", labels=("tier-1-critical",)),
            title=ps.INDEX_TITLE,
        ),
        make_open_issue(82, "src/x/a.py", labels=("tier-2-high", "bug")),
    )

    report = pt.check_track_order(gh, with_untracked=True)

    assert report_lines(report, "note:") == [
        (
            "note: skipped #80 #81 — each titled like the Backlog Index, "
            "which only one issue should be"
        )
    ]
    listed = " ".join(
        report_lines(report, "order:") + report_lines(report, "in-flight:")
    )
    assert "#80" not in listed
    assert "#81" not in listed
