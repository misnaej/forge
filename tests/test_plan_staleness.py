"""Behaviour tests for ``forge-plan-check`` (``forge.plan_staleness``).

# MOCKING STRATEGY:
# The checks run against ``FakeGitHub``, a Fake implementing the
# ``GitHubSource`` Protocol from in-memory records; a method returning
# ``None`` is a failed call. The production adapter ``GhSource`` is
# exercised through its injected ``run`` seam with ``RecordedGh``, which
# replays canned ``gh api`` stdout (or ``None`` for a failed call). The
# git half runs against a real throwaway repository built in ``tmp_path``
# with fixed commit dates; ``main``'s base-ref plumbing is monkeypatched.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from forge import plan_check_cli as cli
from forge import plan_staleness as ps
from forge.plan_staleness_gh import (
    Comment,
    GhSource,
    Issue,
    MergedPR,
    OpenPR,
    RefStatus,
)
from tests._plan_fakes import FakeGitHub, LogRecorder, report_lines
from tests.conftest import GIT_ENV, init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


PLAN_TIME = "2026-09-14T20:00:00Z"


@dataclass
class RecordedGh:
    """A ``gh api`` runner replaying canned stdout keyed by an argv substring."""

    replies: dict[str, str | None]
    calls: list[str] = field(default_factory=list)
    timeouts: list[int] = field(default_factory=list)

    def __call__(self, *args: str, timeout: int = 10) -> str | None:
        """Return the reply whose key occurs in the joined argv.

        The keyword matches ``gh_api``'s own, so a call site passing the
        wrong name fails here exactly as it would in production.

        Args:
            *args: ``gh api`` arguments.
            timeout: Recorded, never enforced.

        Returns:
            The canned stdout, or None when no key matches.
        """
        joined = " ".join(args)
        self.calls.append(joined)
        self.timeouts.append(timeout)
        for key, reply in self.replies.items():
            if key in joined:
                return reply
        return None


def _issue(number: int, body: str, *labels: str) -> Issue:
    """Build an issue record.

    Args:
        number: Issue number.
        body: Issue body text.
        *labels: Label names on the issue.

    Returns:
        The issue, created at a fixed time.
    """
    return Issue(number, body, labels, "2026-09-10T07:00:00Z")


def _plan(
    body: str, *, author: str = "maintainer", at: str = PLAN_TIME, cid: int = 1
) -> Comment:
    """Build a plan-validated comment.

    Args:
        body: Plan text following the marker.
        author: Comment author login.
        at: Comment creation timestamp.
        cid: Comment id.

    Returns:
        The comment.
    """
    return Comment(cid, f"{ps.PLAN_MARKER}\n\n{body}", at, author)


def _source(body: str, comments: list[Comment], *labels: str) -> FakeGitHub:
    """Build a fake holding issue 10 with *comments* and a writing maintainer.

    Args:
        body: Issue body text.
        comments: Comments on issue 10.
        *labels: Label names on the issue.

    Returns:
        The configured fake.
    """
    return FakeGitHub(
        issues={10: _issue(10, body, *labels)},
        comment_lists={10: comments},
        permissions={"maintainer": "write", "stranger": "read"},
    )


def _merge(day: str, *paths: str, pr: int | None = 1) -> ps.Merge:
    """Build a merge record on 2026-09-<day>.

    Args:
        day: Two-digit day of the month.
        *paths: Paths the merge touched.
        pr: Pull-request number of the merge.

    Returns:
        The merge record.
    """
    return ps.Merge(
        "a" * 40, datetime.fromisoformat(f"2026-09-{day}T12:00:00+00:00"), pr, paths
    )


def _merged_pr(number: int, *, landed_by: tuple[int, ...] = ()) -> RefStatus:
    """Build a merged-PR status.

    Args:
        number: PR number.
        landed_by: Merged PRs that delivered it.

    Returns:
        The status.
    """
    return RefStatus(
        number,
        is_pr=True,
        state="MERGED",
        state_reason=None,
        merged=True,
        landed_by=landed_by,
    )


def _closed_issue(
    number: int,
    *,
    state_reason: str = "COMPLETED",
    merged: bool = False,
    landed_by: tuple[int, ...] = (),
) -> RefStatus:
    """Build a closed-issue status.

    Args:
        number: Issue number.
        state_reason: GitHub state reason.
        merged: Whether the issue was closed by a merged PR.
        landed_by: PRs that closed the issue.

    Returns:
        The status.
    """
    return RefStatus(
        number,
        is_pr=False,
        state="CLOSED",
        state_reason=state_reason,
        merged=merged,
        landed_by=landed_by,
    )


def _status(
    number: int,
    *,
    is_pr: bool = False,
    state: str = "OPEN",
    merged: bool = False,
    landed_by: tuple[int, ...] = (),
) -> RefStatus:
    """Build a status; defaults describe an open issue.

    Args:
        number: Issue or PR number.
        is_pr: Whether the reference is a PR.
        state: GitHub state.
        merged: Whether the work merged.
        landed_by: Merged PRs that delivered it.

    Returns:
        The status.
    """
    return RefStatus(
        number,
        is_pr=is_pr,
        state=state,
        state_reason=None,
        merged=merged,
        landed_by=landed_by,
    )


# --------------------------------------------------------------------------
# prerequisites
# --------------------------------------------------------------------------


def test_merged_pr_prerequisite_is_satisfied() -> None:
    """A `Requires: PR #N` whose PR merged leaves the issue clean."""
    gh = _source("Requires: PR #5\n\nbody", [])
    gh.statuses[5] = _status(5, is_pr=True, state="MERGED", merged=True)
    report = ps.check_prerequisites(gh, 10)
    assert report.exit_code == ps.EXIT_CLEAN


@pytest.mark.parametrize(
    "status",
    [
        _closed_issue(5, state_reason="NOT_PLANNED"),
        _closed_issue(5, state_reason="COMPLETED"),
    ],
    ids=["closed-not-planned", "closed-by-hand"],
)
def test_closed_issue_without_landed_work_still_blocks(status: RefStatus) -> None:
    """A closed prerequisite blocks unless a merged PR closed it.

    Args:
        status: Closed-issue status with no merged PR behind it.
    """
    gh = _source("Requires: #5", [])
    gh.statuses[5] = status
    report = ps.check_prerequisites(gh, 10)
    assert report.exit_code == ps.EXIT_FINDING
    assert report_lines(report, "blocked: #5")


@pytest.mark.parametrize(
    ("entry", "refs"),
    [("#5", (5,)), ("PR #5", (5,)), ("#12345678", ())],
    ids=["issue", "pr", "eight-digits-unparsed"],
)
def test_requires_reference_shapes(entry: str, refs: tuple[int, ...]) -> None:
    """Behavior: `#N` and `PR #N` parse; a number past seven digits is not a reference.

    Args:
        entry: Text after `Requires:`.
        refs: References the parser must extract.
    """
    parsed = ps.parse_requires([f"Requires: {entry}"])
    assert parsed.refs == refs
    assert bool(parsed.unparsed) is (not refs)


def test_requires_nothing_is_satisfied() -> None:
    """`Requires: nothing` needs no GitHub lookup and is clean."""
    report = ps.check_prerequisites(_source("Requires: nothing", []), 10)
    assert report.exit_code == ps.EXIT_CLEAN


def test_requires_soft_wrapped_line_parses_whole() -> None:
    r"""Behavior: a soft-wrapped `Requires:` line parses its continuation (#983).

    Markdown renders `Requires: PR #5\\nand #7` as one paragraph, so both
    references must land in refs — before the fix, #7 was silently dropped.
    """
    parsed = ps.parse_requires(["Requires: PR #5\nand #7"])
    assert parsed.refs == (5, 7)
    assert parsed.unparsed == ()


def test_requires_multiple_continuation_lines_join() -> None:
    """Several continuation lines all join the same Requires: paragraph."""
    parsed = ps.parse_requires(["Requires: #5,\n#6 and\nPR #7"])
    assert parsed.refs == (5, 6, 7)
    assert parsed.unparsed == ()


def test_requires_continuation_stops_at_new_block_or_new_requires() -> None:
    """A blank line, a heading, a list item or a second Requires: ends the wrap."""
    body = (
        "Requires: #5\nand #6\n\n## Next\nRequires: #9\n- item stops the wrap\n"
        "\nRequires: #11\nand #12\n"
    )
    parsed = ps.parse_requires([body])
    assert parsed.refs == (5, 6, 9, 11, 12)
    assert parsed.unparsed == ()


def test_requires_wrapped_residue_still_fails_closed() -> None:
    """A wrapped line whose residue is unparseable lands in unparsed whole."""
    parsed = ps.parse_requires(["Requires: #5\nand something uncheckable"])
    assert parsed.refs == ()
    assert parsed.unparsed == ("#5 and something uncheckable",)


def test_requires_stops_at_recorder_field_labels() -> None:
    r"""The plan payload's `Bump:`/`track:` lines are fields, not continuations.

    Regression: the recorder writes `Requires: nothing\\nBump: patch` on
    adjacent lines; the wrap-join must not swallow the Bump line into the
    Requires entry (that failed every plan-validated comment's prereq).
    """
    parsed = ps.parse_requires(["Requires: nothing\nBump: patch"])
    assert parsed.found is True
    assert parsed.refs == ()
    assert parsed.unparsed == ()
    parsed = ps.parse_requires(["Requires: PR #5\nand #7\nBump: minor\ntrack: foo"])
    assert parsed.refs == (5, 7)
    assert parsed.unparsed == ()


def test_prerequisites_notes_but_does_not_refuse_both_labels() -> None:
    """Both labels are drift's refusal; prerequisites notes it and still answers."""
    gh = _source("Requires: nothing", [], "blocked", "plan-ready")
    report = ps.check_prerequisites(gh, 10)
    assert report.exit_code == ps.EXIT_CLEAN
    assert report_lines(report, "note: #10 carries both blocked and plan-ready")


def test_plan_requires_line_is_checked_too() -> None:
    """A prerequisite only the authenticated plan names still blocks.

    The bold mid-line form is how recorded plans write it.
    """
    gh = _source(
        "Requires: nothing", [_plan("Covers it. **Requires: PR #7** (merge first).")]
    )
    gh.statuses[7] = _status(7, is_pr=True)
    assert ps.check_prerequisites(gh, 10).exit_code == ps.EXIT_FINDING


def test_unparseable_requires_is_unknown_and_echo_is_capped() -> None:
    """An entry the CLI cannot check is unknown; its echo is fenced and capped."""
    report = ps.check_prerequisites(
        _source("Requires: the guard PR merged " + "x" * 300, []), 10
    )
    assert report.exit_code == ps.EXIT_UNKNOWN
    echo = next(line for line in report.lines if line.startswith("````"))
    assert "…[truncated]" in echo
    assert len(echo) < ps.ECHO_CAP + 40


def test_missing_requires_line_points_at_adding_one() -> None:
    """No `Requires:` line is unknown, and the output says to add one."""
    report = ps.check_prerequisites(_source("no prerequisite line at all", []), 10)
    assert report.exit_code == ps.EXIT_UNKNOWN
    assert "add one" in report_lines(report, "unknown:")[0]


def test_github_failure_is_unknown() -> None:
    """A failed GitHub read exits 2, for the issue and for a prerequisite."""
    assert ps.check_prerequisites(FakeGitHub(), 10).exit_code == ps.EXIT_UNKNOWN
    gh = _source("Requires: #5", [])  # no status recorded for #5
    assert ps.check_prerequisites(gh, 10).exit_code == ps.EXIT_UNKNOWN


def test_main_exit_code_follows_report(capsys: pytest.CaptureFixture[str]) -> None:
    """`main` prints the verdict and returns the report's exit code."""
    assert cli.main(["prerequisites", "10"], source=FakeGitHub()) == ps.EXIT_UNKNOWN
    assert capsys.readouterr().out.rstrip().endswith("verdict: unknown")


# --------------------------------------------------------------------------
# eligibility
# --------------------------------------------------------------------------

_ELIGIBILITY_CREATED = "2026-09-10T07:00:00Z"
_ELIGIBILITY_EDITED = "2026-09-20T07:00:00Z"
_ELIGIBILITY_ENDORSED = "2026-09-21T07:00:00Z"


def _endorsement(
    at: str = _ELIGIBILITY_ENDORSED, *, author: str = "maintainer", cid: int = 1
) -> Comment:
    """Build an endorsement comment.

    Args:
        at: Comment creation timestamp.
        author: Comment author login.
        cid: Comment id.

    Returns:
        The endorsement comment.
    """
    return Comment(cid, f"{ps.ENDORSED_MARKER} please plan this", at, author)


def _eligibility_source(
    *,
    author: str = "stranger",
    permissions: dict[str, str] | None = None,
    comments: list[Comment] | None = None,
    last_edited: str | None = _ELIGIBILITY_EDITED,
    created_at: str = _ELIGIBILITY_CREATED,
) -> FakeGitHub:
    """Build an eligibility fake with independent read-failure seams.

    Args:
        author: Issue author login.
        permissions: Permission records; None installs the usual writer/reader.
        comments: Recorded comments, or None for an unreadable comment list.
        last_edited: Last-edit timestamp, ``""`` for never edited, or None
            for an unreadable last-edited read.
        created_at: Issue creation timestamp.

    Returns:
        The configured fake.
    """
    issue = Issue(10, "body", (), created_at, author=author)
    return FakeGitHub(
        issues={10: issue},
        comment_lists={} if comments is None else {10: comments},
        permissions=(
            {"stranger": "read", "maintainer": "write"}
            if permissions is None
            else permissions
        ),
        last_edited={} if last_edited is None else {10: last_edited},
    )


def _eligibility_scenario(scenario: str) -> FakeGitHub:
    """Arrange one basic eligibility exit-code scenario.

    Args:
        scenario: Scenario id from the parametrized table.

    Returns:
        The fake source for that scenario.
    """
    scenarios = {
        "issue-unreadable": FakeGitHub(),
        "author-write": _eligibility_source(author="maintainer", last_edited=None),
        "author-permission-unreadable": _eligibility_source(
            permissions={}, last_edited=None
        ),
        "comments-unreadable": _eligibility_source(comments=None),
        "no-endorsement": _eligibility_source(comments=[]),
        "no-endorsement-last-edited-unreadable": _eligibility_source(
            comments=[], last_edited=None
        ),
        "stranger-only-endorsement": _eligibility_source(
            comments=[_endorsement(author="stranger")]
        ),
        "last-edited-unreadable": _eligibility_source(
            comments=[_endorsement()], last_edited=None
        ),
        "endorsement-after-edit": _eligibility_source(comments=[_endorsement()]),
        "endorsement-before-edit": _eligibility_source(
            comments=[_endorsement("2026-09-19T07:00:00Z")]
        ),
    }
    if scenario not in scenarios:
        msg = f"unknown eligibility scenario: {scenario}"
        raise AssertionError(msg)
    return scenarios[scenario]


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("author-write", ps.EXIT_CLEAN),
        ("issue-unreadable", ps.EXIT_UNKNOWN),
        ("author-permission-unreadable", ps.EXIT_UNKNOWN),
        ("comments-unreadable", ps.EXIT_UNKNOWN),
        ("no-endorsement", ps.EXIT_FINDING),
        ("no-endorsement-last-edited-unreadable", ps.EXIT_FINDING),
        ("stranger-only-endorsement", ps.EXIT_FINDING),
        ("last-edited-unreadable", ps.EXIT_UNKNOWN),
        ("endorsement-after-edit", ps.EXIT_CLEAN),
        ("endorsement-before-edit", ps.EXIT_FINDING),
    ],
)
def test_check_eligibility_exit_codes(scenario: str, expected: int) -> None:
    """Behavior: eligibility fails closed and only a current writer endorsement passes.

    With no authenticated endorsement, lastEditedAt is not read: its
    unreadability cannot turn the ineligible finding into an unknown.

    Args:
        scenario: Read/author/endorsement arrangement under test.
        expected: Expected report exit code.
    """
    gh = _eligibility_scenario(scenario)

    report = ps.check_eligibility(gh, 10)

    assert report.exit_code == expected
    if scenario == "author-write":
        # The author fast path needs neither of these reads.
        assert gh.comment_lists == {}
        assert gh.last_edited == {}


@pytest.mark.parametrize(
    ("comment_at", "expected"),
    [
        ("2026-09-11T07:00:00Z", ps.EXIT_CLEAN),
        (_ELIGIBILITY_CREATED, ps.EXIT_FINDING),
    ],
    ids=["after-created-at", "equal-created-at-strictly-greater-required"],
)
def test_check_eligibility_never_edited_falls_back_to_created_at(
    comment_at: str, expected: int
) -> None:
    """Behavior: a never-edited body uses creation time and requires strict `>`.

    Args:
        comment_at: Endorsement timestamp relative to the issue creation time.
        expected: Expected report exit code.
    """
    gh = _eligibility_source(comments=[_endorsement(comment_at)], last_edited="")

    assert ps.check_eligibility(gh, 10).exit_code == expected


def test_check_eligibility_newest_unresolvable_endorsement_wins() -> None:
    """Behavior: an unreadable newest endorsement author makes the result unknown.

    An older confirmed writer endorsement must not hide the newer comment
    whose author could not be checked.
    """
    gh = _eligibility_source(
        comments=[
            _endorsement(cid=1),
            _endorsement("2026-09-22T07:00:00Z", author="ghost", cid=2),
        ]
    )

    assert ps.check_eligibility(gh, 10).exit_code == ps.EXIT_UNKNOWN


@pytest.mark.parametrize("field", ["endorsement", "last-edited"])
def test_check_eligibility_malformed_timestamp_is_unknown(field: str) -> None:
    """Behavior: an unparseable timestamp is unknown, never a crash or a verdict.

    Args:
        field: Which timestamp input is malformed.
    """
    comment_at = "not-a-timestamp" if field == "endorsement" else _ELIGIBILITY_ENDORSED
    edited = "not-a-timestamp" if field == "last-edited" else _ELIGIBILITY_EDITED
    gh = _eligibility_source(comments=[_endorsement(comment_at)], last_edited=edited)

    assert ps.check_eligibility(gh, 10).exit_code == ps.EXIT_UNKNOWN


# --------------------------------------------------------------------------
# plan authenticity and paths
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("login", "permission", "expected"),
    [
        ("alice", None, None),
        ("alice", "read", False),
        ("alice", "triage", False),
        ("alice", "write", True),
        ("alice", "maintain", True),
        ("alice", "admin", True),
        ("bad login!", "admin", False),
        ("alice\n", "admin", False),
    ],
)
def test_writer_check_is_tri_state(
    login: str, permission: str | None, *, expected: bool | None
) -> None:
    """Write-level roles pass, lesser ones fail, a failed lookup is unknown.

    Args:
        login: Login to check.
        permission: What the source reports for it (None: lookup failed).
        expected: The predicate's answer.
    """
    gh = FakeGitHub(permissions={} if permission is None else {login: permission})
    assert ps.WriterCheck(gh)(login) is expected


def test_plan_from_non_writer_is_ignored() -> None:
    """A newer plan comment by an author without write access never counts."""
    real = _plan("touches `src/forge/a.py`", at="2026-09-01T00:00:00Z")
    spoof = _plan("touches `src/forge/b.py`", author="stranger", cid=2)
    gh = _source("", [real, spoof])
    lookup = ps.authenticated_plan(gh.comment_lists[10], ps.WriterCheck(gh))
    assert lookup.plan is real
    assert lookup.ignored == (2,)


@pytest.mark.parametrize(
    "marker",
    [ps.PLAN_MARKER, ps.LEGACY_PLAN_MARKER],
    ids=["canonical", "legacy"],
)
def test_plan_is_found_under_every_accepted_marker(marker: str) -> None:
    """Behavior: a writer's payload opening with either spelling is the plan.

    The legacy spelling is the orphaning case: payloads posted before the
    rename sit on open issues beside a live `plan-ready` label.

    Args:
        marker: Marker spelling the comment opens with.
    """
    comment = Comment(1, f"{marker}\n\nEdit `src/a.py`.", PLAN_TIME, "maintainer")
    gh = _source("", [comment])

    lookup = ps.authenticated_plan(gh.comment_lists[10], ps.WriterCheck(gh))

    assert lookup.plan is comment


@pytest.mark.parametrize(
    "body",
    [
        "[other] plan-validated:\n\nEdit `src/a.py`.",
        f"quoting {ps.PLAN_MARKER}\n\nEdit `src/a.py`.",
        f"x{ps.LEGACY_PLAN_MARKER}\n\nEdit `src/a.py`.",
    ],
    ids=["foreign-prefix", "marker-mid-line", "marker-glued-to-prefix"],
)
def test_plan_comment_must_open_with_a_marker(body: str) -> None:
    """Behavior: a comment merely containing a marker, or a foreign one, is no plan.

    Args:
        body: Comment text that does not open with an accepted marker.
    """
    gh = _source("", [Comment(1, body, PLAN_TIME, "maintainer")])

    lookup = ps.authenticated_plan(gh.comment_lists[10], ps.WriterCheck(gh))

    assert lookup.plan is None


def test_unresolvable_plan_author_is_unknown_everywhere() -> None:
    """A plan whose author's access cannot be looked up makes every check unknown.

    SCENARIO: the permission call fails for the newest plan comment's
    author. That comment may be the real plan, so treating the author as
    a non-writer would silently drop its `Requires:` entries and files.
    """
    plan = _plan("**Requires: PR #7** Edit `src/forge/a.py`.", author="ghost")
    gh = _source("Requires: nothing", [plan])
    assert ps.check_prerequisites(gh, 10).exit_code == ps.EXIT_UNKNOWN
    drift = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder([]))
    assert drift.exit_code == ps.EXIT_UNKNOWN

    gh.prs[50] = MergedPR(
        50, merged=True, merge_sha="c" * 40, closes=(), files=("src/forge/a.py",)
    )
    gh.open_listing = [Issue(10, "no files", (), PLAN_TIME, (plan,))]
    assert ps.check_overlap(gh, 50).exit_code == ps.EXIT_UNKNOWN


@pytest.mark.parametrize(
    "path", ["../etc/passwd", "/etc/passwd", "-rf", "https://x.io/a.md", "a/../b.py"]
)
def test_unsafe_paths_are_rejected(path: str) -> None:
    """Paths from issue text never reach git as options or outside the repo.

    Args:
        path: Hostile candidate.
    """
    assert not ps.is_safe_path(path)
    assert path not in ps.named_paths(f"see {path} here")


def test_named_paths_keeps_real_files_only() -> None:
    """Repo files are kept; placeholders, prose and fenced text are not."""
    text = (
        "Edit `skills/pr/SKILL.md`, src/forge/x.py:12 and pyproject.toml.\n"
        "Not `changelog.d/<slug>.md`, e.g. this, or forge.pr_delta.\n"
        "```\nsrc/forge/quoted.py\n```"
    )
    assert ps.named_paths(text) == [
        "skills/pr/SKILL.md",
        "src/forge/x.py",
        "pyproject.toml",
    ]


# --------------------------------------------------------------------------
# drift
# --------------------------------------------------------------------------


def test_drift_reports_merge_after_plan_time() -> None:
    """Only merges after the plan was posted, on its named files, are drift."""
    gh = _source("", [_plan("Edit `src/forge/a.py`.")])
    log = LogRecorder(
        [
            _merge("20", "src/forge/a.py", pr=9),
            _merge("19", "src/forge/a.py", pr=None),
            _merge("01", "src/forge/a.py"),
        ]
    )
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert log.seen == [["src/forge/a.py"]]
    assert report.exit_code == ps.EXIT_FINDING
    assert report_lines(report, "drift:") == [
        f"drift: {'a' * 12} 2026-09-20T12:00:00+00:00 PR #9 changed src/forge/a.py",
        (
            f"drift: {'a' * 12} 2026-09-19T12:00:00+00:00 no PR number in subject "
            "changed src/forge/a.py"
        ),
    ]


@pytest.mark.parametrize(
    ("path", "prefix", "exit_code", "fragment"),
    [
        ("docs/api-digest.md", "note:", ps.EXIT_CLEAN, "regenerated"),
        ("pyproject.toml", "weak:", ps.EXIT_CLEAN, "shared file(s) pyproject.toml"),
        ("src/forge/a.py", "drift:", ps.EXIT_FINDING, "changed src/forge/a.py"),
    ],
    ids=["generated", "shared", "source"],
)
def test_drift_weighs_merged_files_by_kind(
    path: str, prefix: str, exit_code: int, fragment: str
) -> None:
    """Behavior: only a source-file merge is drift; generated/shared are noted.

    Args:
        path: Merged file, classified generated, shared, or source.
        prefix: Expected line prefix (``note:``, ``weak:``, ``drift:``).
        exit_code: Expected report exit code.
        fragment: Substring the expected report line carries.
    """
    gh = _source("", [_plan(f"Edit `{path}`.")])
    report = ps.check_drift(
        gh, 10, since=None, log_merges=LogRecorder([_merge("20", path)])
    )
    (line,) = [ln for ln in report.lines if fragment in ln]
    assert line.startswith(prefix)
    assert report.exit_code == exit_code
    if prefix == "note:":
        assert "not drift" in line
    assert bool(report_lines(report, "drift:")) == (prefix == "drift:")


def _cleared(at: str, *, author: str = "maintainer", cid: int = 2) -> Comment:
    """Build a write-access recheck-clearance comment.

    Args:
        at: Timestamp the clearance was posted.
        author: Comment author login.
        cid: Comment id.

    Returns:
        The clearance comment.
    """
    return Comment(
        cid, f"{ps.RECHECK_CLEARED_MARKER} read merges, plan intact", at, author
    )


def test_drift_window_moves_to_a_writers_recheck_cleared_comment() -> None:
    """Behavior: merges before a write-access clearance no longer count."""
    gh = _source(
        "",
        [_plan("Edit `src/forge/a.py`."), _cleared("2026-09-18T00:00:00Z")],
    )
    log = LogRecorder([_merge("20", "src/forge/a.py"), _merge("16", "src/forge/a.py")])
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert len(report_lines(report, "drift:")) == 1
    assert "2026-09-20" in report_lines(report, "drift:")[0]
    assert any("recheck cleared by comment 2" in ln for ln in report.lines)


def test_drift_window_ignores_a_strangers_recheck_cleared_comment() -> None:
    """Behavior: a clearance without write access leaves the window at the plan."""
    gh = _source(
        "",
        [
            _plan("Edit `src/forge/a.py`."),
            _cleared("2026-09-18T00:00:00Z", author="stranger"),
        ],
    )
    log = LogRecorder([_merge("16", "src/forge/a.py")])
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert len(report_lines(report, "drift:")) == 1
    assert any("ignored recheck-cleared comment 2" in ln for ln in report.lines)


def test_drift_window_with_unresolvable_clearance_author_is_unknown() -> None:
    """Behavior: an author whose access cannot be read makes the window unknown."""
    gh = _source(
        "",
        [
            _plan("Edit `src/forge/a.py`."),
            _cleared("2026-09-18T00:00:00Z", author="ghost"),
        ],
    )
    log = LogRecorder([_merge("20", "src/forge/a.py")])
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert report.exit_code == ps.EXIT_UNKNOWN
    assert log.seen == []


def test_drift_without_merges_is_clean() -> None:
    """No merge after the plan on its files exits 0."""
    gh = _source("", [_plan("Edit `src/forge/a.py`.")])
    report = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder([]))
    assert report.exit_code == ps.EXIT_CLEAN


def test_body_only_requires_cannot_hide_drift() -> None:
    """A body `Requires:` added after validation does not excuse a merge.

    SCENARIO: a plan exists and names its files; the body later gains
    `Requires: #9`, naming a merged PR that changed a plan file after
    approval. Only the plan's entries excuse merges, so that merge is
    still drift.
    """
    gh = _source("Requires: #9", [_plan("Edit `src/forge/a.py`.")])
    gh.statuses[9] = _status(9, is_pr=True, state="MERGED", merged=True, landed_by=(9,))
    log = LogRecorder([_merge("20", "src/forge/a.py", pr=9)])
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert report.exit_code == ps.EXIT_FINDING
    assert report_lines(report, "drift:")


def test_drift_notes_merges_that_deliver_its_own_prerequisites() -> None:
    """Merges landing the issue's prerequisites are expected, not drift.

    SCENARIO: the plan names a PR it waits on and an issue a merged PR
    closed; both merges touch the plan's files after approval. Counting
    them would hard-skip every plan whose prerequisite shares its files.
    """
    plan = _plan("**Requires: PR #7, #8** Edit `src/forge/a.py`.")
    gh = _source("Requires: nothing", [plan])
    gh.statuses[7] = _merged_pr(7, landed_by=(7,))
    gh.statuses[8] = _closed_issue(
        8, state_reason="COMPLETED", merged=True, landed_by=(30,)
    )
    log = LogRecorder(
        [_merge("20", "src/forge/a.py", pr=7), _merge("21", "src/forge/a.py", pr=30)]
    )
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert report.exit_code == ps.EXIT_CLEAN
    notes = report_lines(report, "note:")
    assert any("PR #7 delivers prerequisite #7" in n for n in notes)
    assert any("PR #30 delivers prerequisite #8" in n for n in notes)


def test_drift_falls_back_to_body_with_a_note_then_refuses() -> None:
    """A plan naming no files uses the body's, saying so; neither naming any refuses."""
    gh = _source("Touches `agents/x.md`.", [_plan("No files here.")])
    log = LogRecorder([])
    report = ps.check_drift(gh, 10, since=None, log_merges=log)
    assert log.seen == [["agents/x.md"]]
    assert report_lines(report, "note: #10 paths come from the issue body")

    gh = _source("Nothing named.", [_plan("No files here.")])
    report = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder([]))
    assert report.exit_code == ps.EXIT_UNKNOWN


def test_drift_ignores_a_stranger_only_plan() -> None:
    """A plan from a non-writer supplies neither files nor a start time."""
    spoof = _plan("Edit `src/forge/spoof.py`.", author="stranger")
    gh = _source("Touches `src/forge/body.py`.", [spoof])
    log = LogRecorder([])
    since = ps.parse_timestamp("2026-09-01T00:00:00Z")
    report = ps.check_drift(gh, 10, since=since, log_merges=log)
    assert log.seen == [["src/forge/body.py"]]
    assert report_lines(report, "note: ignored plan comment 1")
    no_since = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder([]))
    assert no_since.exit_code == ps.EXIT_UNKNOWN


def test_drift_refuses_blocked_and_plan_ready_together() -> None:
    """An issue labelled both `blocked` and `plan-ready` is refused."""
    gh = _source("`a/b.py`", [_plan("`a/b.py`")], "blocked", "plan-ready")
    report = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder([]))
    assert report.exit_code == ps.EXIT_UNKNOWN


def test_drift_git_failure_is_unknown() -> None:
    """A `log_merges` that cannot read history exits 2."""
    gh = _source("", [_plan("Edit `src/forge/a.py`.")])
    report = ps.check_drift(gh, 10, since=None, log_merges=LogRecorder(None))
    assert report.exit_code == ps.EXIT_UNKNOWN


def _commit(repo: Path, path: str, when: str, message: str) -> None:
    """Write *path* and commit it with a fixed committer date.

    Args:
        repo: Repository to commit in.
        path: Repository-relative file to write.
        when: Committer and author date.
        message: Commit message, also written as the file content.
    """
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(message)
    env = {**GIT_ENV, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", message], cwd=repo, env=env, check=True
    )


def test_incident_replay_drift_flags_premise_changed_before_approval(
    tmp_path: Path,
) -> None:
    """Replay: a merge changed the file a plan's premise rested on before approval.

    SCENARIO: an issue claimed an agent only executes what it is handed.
    Hours before its plan was approved, a merge gave that agent real work
    by editing ``agents/git-commit-push.md``; nobody compared the two, and
    the plan ran unattended on a false premise. Checked from the issue's
    filing time (what ``/plan-issue`` shows), drift flags that merge; the
    post-merge overlap sweep lists the issue too.
    """
    init_git_repo(tmp_path)
    _commit(tmp_path, "README.md", "2026-09-09T10:00:00+00:00", "unrelated (#1)")
    _commit(
        tmp_path,
        "agents/git-commit-push.md",
        "2026-09-14T12:00:00+00:00",
        "feat: commit agent stages work (#2)",
    )
    body = "The agent in `agents/git-commit-push.md` only executes what it is handed."
    gh = _source(body, [_plan("Delete `agents/git-commit-push.md`.")])

    report = ps.check_drift(
        gh,
        10,
        since=ps.parse_timestamp("2026-09-10T07:00:00Z"),
        log_merges=ps.git_merge_log(tmp_path, "main"),
    )
    drift = report_lines(report, "drift:")
    assert len(drift) == 1
    assert "PR #2 changed agents/git-commit-push.md" in drift[0]

    gh.prs[2] = MergedPR(
        2,
        merged=True,
        merge_sha="b" * 40,
        closes=(),
        files=("agents/git-commit-push.md",),
    )
    gh.open_listing = [
        Issue(10, body, (), PLAN_TIME, (_plan("Delete `agents/git-commit-push.md`."),))
    ]
    assert ps.check_overlap(gh, 2).exit_code == ps.EXIT_FINDING


def test_git_merge_log_reads_first_parent_history(tmp_path: Path) -> None:
    """The git adapter lists only commits touching the paths, with UTC dates."""
    init_git_repo(tmp_path)
    _commit(tmp_path, "a.md", "2026-09-01T10:00:00+03:00", "x (#3)")
    _commit(tmp_path, "b.md", "2026-09-02T10:00:00+00:00", "y")
    merges = ps.git_merge_log(tmp_path, "main")(["a.md"])
    assert merges == [
        ps.Merge(merges[0].sha, datetime(2026, 9, 1, 7, tzinfo=UTC), 3, ("a.md",))
    ]
    assert ps.git_merge_log(tmp_path, "no-such-ref")(["a.md"]) is None


def test_parse_merge_log_reads_nul_separated_names_with_spaces() -> None:
    """Behavior: `-z` records yield exact names, spaces included, one Merge each."""
    raw = (
        "\x1e"
        + "a" * 40
        + "\x1f2026-09-02T10:00:00+00:00\x1fMerge pull request #7 from x"
        "\0\n" + "a b.md\0src/c.py\0"
        "\x1e" + "b" * 40 + "\x1f2026-09-01T10:00:00+00:00\x1fplain commit"
        "\0\n" + "d.md\0"
    )

    merges = ps.parse_merge_log(raw)

    assert [m.pr for m in merges] == [7, None]
    assert merges[0].paths == ("a b.md", "src/c.py")
    assert merges[1].paths == ("d.md",)


def test_git_merge_log_returns_non_ascii_and_spaced_names_exactly(
    tmp_path: Path,
) -> None:
    """Behavior: a merge touching `café.md` and `a b.md` reports both names unquoted.

    Without `-z` git C-quotes the non-ASCII name, so it would never equal the
    plan's path and the drift would read as none.
    """
    init_git_repo(tmp_path)
    for name in ("café.md", "a b.md"):
        (tmp_path / name).write_text(name)
    git = ["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "add", "-A"], cwd=tmp_path, env=GIT_ENV, check=True)
    subprocess.run(
        [*git, "commit", "-q", "-m", "Merge pull request #5 from x"],
        cwd=tmp_path,
        env=GIT_ENV,
        check=True,
    )

    merges = ps.git_merge_log(tmp_path, "HEAD")(["café.md", "a b.md"])

    assert merges is not None
    assert len(merges) == 1
    assert merges[0].pr == 5
    assert set(merges[0].paths) == {"café.md", "a b.md"}


# --------------------------------------------------------------------------
# main drift / overlap plumbing
# --------------------------------------------------------------------------


@pytest.fixture
def drift_base(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, object]:
    """Stub the repo root, base-ref resolution, fetch and git log for `main`.

    Returns:
        Mutable knobs: ``ref`` (resolved base ref or None) and ``fetch``
        (whether the fetch succeeds).
    """
    knobs: dict[str, object] = {"ref": "origin/main", "fetch": True}
    monkeypatch.setattr(cli, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "resolve_base_branch_ref", lambda *_: knobs["ref"])
    monkeypatch.setattr(cli, "fetch_quietly", lambda *_: knobs["fetch"])
    monkeypatch.setattr(cli, "git_merge_log", lambda *_: LogRecorder([]))
    return knobs


def test_main_drift_exit_codes(
    drift_base: dict[str, object], capsys: pytest.CaptureFixture[str]
) -> None:
    """Clean drift exits 0; an unresolved base or failed fetch refuses with 2."""
    gh = _source("", [_plan("Edit `src/forge/a.py`.")])
    argv = ["drift", "10", "--base", "main"]
    assert cli.main(argv, source=gh) == ps.EXIT_CLEAN

    drift_base["ref"] = "main"
    assert cli.main(argv, source=gh) == ps.EXIT_CLEAN
    assert "note: history read from local main" in capsys.readouterr().out

    drift_base["ref"] = "origin/main"
    drift_base["fetch"] = False
    assert cli.main(argv, source=gh) == ps.EXIT_UNKNOWN

    drift_base["ref"] = None
    assert cli.main(argv, source=gh) == ps.EXIT_UNKNOWN


def test_main_overlap_exit_codes() -> None:
    """Overlap exits 0 with no overlapping issue and 2 when the PR cannot be read."""
    gh = FakeGitHub(
        prs={50: MergedPR(50, merged=True, merge_sha="", closes=(), files=("a.py",))},
        open_listing=[],
    )
    assert cli.main(["overlap", "50"], source=gh) == ps.EXIT_CLEAN
    assert "without a validated plan" not in ps.check_overlap(gh, 50).render()
    assert cli.main(["overlap", "51"], source=gh) == ps.EXIT_UNKNOWN


# --------------------------------------------------------------------------
# overlap
# --------------------------------------------------------------------------


def test_overlap_lists_issues_naming_changed_files() -> None:
    """Open issues naming a changed file are listed; the PR's own are skipped.

    Both-labels issues are still listed and marked plan-ready — overlap
    reports, it does not refuse.
    """
    plan_only = Issue(
        2,
        "no files",
        ("blocked", "plan-ready"),
        PLAN_TIME,
        (_plan("Edit `src/forge/a.py`."),),
    )
    spoofed = Issue(
        5,
        "no files",
        (),
        PLAN_TIME,
        (_plan("Edit `src/forge/a.py`.", author="stranger"),),
    )
    gh = FakeGitHub(
        permissions={"maintainer": "admin", "stranger": "read"},
        prs={
            50: MergedPR(
                50,
                merged=True,
                merge_sha="",
                closes=(1,),
                files=("src/forge/a.py",),
            )
        },
        open_listing=[
            _issue(1, "Fixes `src/forge/a.py`."),  # closed by the PR itself
            plan_only,
            _issue(3, "Mentions `src/forge/other.py`."),
            _issue(4, "Also `src/forge/a.py`."),
            spoofed,
        ],
    )
    report = ps.check_overlap(gh, 50)
    assert report_lines(report, "overlap:") == [
        "overlap: #2 plan-ready names src/forge/a.py",
    ]
    assert report_lines(
        report,
        "note: 1 issue(s) without a validated plan name changed files; not flagged",
    )
    assert report_lines(report, "merge:") == ["merge: PR #50 changed 1 file(s)"]
    assert report.exit_code == ps.EXIT_FINDING


def test_overlap_notes_generated_and_shared_hits_instead_of_flagging() -> None:
    """Behavior: a plan hit only on shared/generated files is one note, no finding.

    An unplanned issue whose body names only a shared file is not counted
    among the unplanned either.
    """
    planned = Issue(
        2,
        "",
        (),
        PLAN_TIME,
        (_plan("Edit `pyproject.toml` and `docs/api-digest.md`."),),
    )
    gh = FakeGitHub(
        permissions={"maintainer": "write"},
        prs={
            50: MergedPR(
                50,
                merged=True,
                merge_sha="",
                closes=(),
                files=("pyproject.toml", "docs/api-digest.md"),
            )
        },
        open_listing=[planned, _issue(3, "Touches `pyproject.toml`.")],
    )
    report = ps.check_overlap(gh, 50)
    assert report_lines(report, "overlap:") == []
    assert report_lines(report, "note: #2 names only generated or shared") == [
        (
            "note: #2 names only generated or shared changed file(s) "
            "docs/api-digest.md, pyproject.toml; not flagged"
        )
    ]
    assert "without a validated plan" not in report.render()
    assert report.exit_code == ps.EXIT_CLEAN


def test_overlap_refuses_unmerged_pr_and_failed_listing() -> None:
    """An unmerged PR is refused; a failed issue listing is unknown."""
    gh = FakeGitHub(
        prs={50: MergedPR(50, merged=False, merge_sha="", closes=(), files=("a/b.py",))}
    )
    assert ps.check_overlap(gh, 50).exit_code == ps.EXIT_UNKNOWN
    gh.prs[50] = MergedPR(
        50, merged=True, merge_sha="d" * 40, closes=(), files=("a/b.py",)
    )
    assert ps.check_overlap(gh, 50).exit_code == ps.EXIT_UNKNOWN


def test_requires_ignores_backticked_mentions() -> None:
    """Prose about the `Requires:` convention is not a prerequisite line."""
    parsed = ps.parse_requires(["Every issue opens with a `Requires:` line."])
    assert not parsed.found


# --------------------------------------------------------------------------
# GhSource adapter (fail closed)
# --------------------------------------------------------------------------


def _page(*items: object) -> str:
    """Return one compact JSON page.

    Args:
        *items: Page entries.

    Returns:
        The page as ``gh --paginate --jq`` prints it.
    """
    return json.dumps(list(items))


def _listed(
    number: int,
    total: int,
    *,
    title: str | None = "Title",
    updated_at: str | None = "2026-10-01T00:00:00Z",
) -> dict[str, object]:
    """Return one open-issue listing entry carrying one comment.

    Args:
        number: Issue number.
        total: The comment total GitHub reports.
        title: The title, or None for a null one.
        updated_at: The last-activity timestamp, or None for a null one.

    Returns:
        The projected entry.
    """
    comment = {"id": 1, "body": "hi", "created_at": PLAN_TIME, "author": "a"}
    return {
        "number": number,
        "title": title,
        "body": "b",
        "created_at": PLAN_TIME,
        "updated_at": updated_at,
        "labels": [],
        "total": total,
        "comments": [comment],
    }


def test_gh_source_failed_call_and_bad_json_are_none() -> None:
    """A failed `gh` call or unparseable output is None, never an empty result."""
    failed = GhSource(run=RecordedGh({}))
    assert failed.issue(1) is None
    assert failed.comments(1) is None
    assert failed.ref_status(1) is None
    assert failed.pull_request(1) is None
    assert failed.open_issues() is None
    assert failed.permission("alice") is None
    assert failed.last_edited_at(1) is None
    assert failed.open_issue_count() is None
    assert failed.repo_slug() is None

    garbled = GhSource(run=RecordedGh({"issues/1": "{not json", "graphql": "[]"}))
    assert garbled.issue(1) is None
    assert garbled.comments(1) is None
    assert garbled.ref_status(1) is None
    assert garbled.last_edited_at(1) is None
    assert GhSource(run=RecordedGh({"graphql": "abc"})).open_issue_count() is None


@pytest.mark.parametrize(
    ("projection", "expected"),
    [
        ({"edited": "2026-09-20T07:00:00Z"}, "2026-09-20T07:00:00Z"),
        ({"edited": None}, ""),
        ({}, None),
        ({"edited": None, "issue_null": True}, None),
        (
            {"edited": "2026-09-20T07:00:00Z", "issue_null": False},
            "2026-09-20T07:00:00Z",
        ),
    ],
    ids=[
        "edited",
        "never-edited",
        "missing-projection-key",
        "null-issue",
        "explicit-issue-not-null",
    ],
)
def test_gh_source_last_edited_at_projects_three_states(
    projection: dict[str, str | bool | None], expected: str | None
) -> None:
    """Behavior: lastEditedAt distinguishes edited, never-edited and unreadable.

    Args:
        projection: Decoded ``--jq`` projection returned by the fake runner.
        expected: Timestamp, empty string for never edited, or None for failure.
    """
    gh = RecordedGh({"graphql": json.dumps(projection)})

    assert GhSource(run=gh).last_edited_at(1) == expected
    assert "lastEditedAt" in gh.calls[0]


@pytest.mark.parametrize(("raw", "expected"), [("42\n", 42), ("abc", None)])
def test_gh_source_open_issue_count(raw: str, expected: int | None) -> None:
    """The open total is parsed from the count query; non-numeric output is unknown.

    Args:
        raw: Raw stdout returned by the recorded `gh` graphql call.
        expected: Open-issue count the parser should return, or None when unknown.
    """
    gh = RecordedGh({"graphql": raw})
    assert GhSource(run=gh).open_issue_count() == expected
    assert "totalCount" in gh.calls[0]


@pytest.mark.parametrize(("raw", "expected"), [("o/r", "o/r"), ("", None)])
def test_gh_source_repo_slug(raw: str, expected: str | None) -> None:
    """The slug is the repo's full name; an empty reply is unknown.

    Args:
        raw: Raw stdout returned by the recorded `gh` repo call.
        expected: Repo slug the parser should return, or None when unknown.
    """
    assert GhSource(run=RecordedGh({"repos/": raw})).repo_slug() == expected


def test_gh_source_open_issues_carry_title_and_activity() -> None:
    """Title and updated_at map through, null becoming empty; the query asks both."""
    gh = RecordedGh(
        {
            "graphql": _page(
                _listed(1, 1),
                _listed(2, 1, title=None, updated_at=None),
            )
        }
    )
    issues = GhSource(run=gh).open_issues()
    assert issues is not None
    assert (issues[0].title, issues[0].updated_at) == ("Title", "2026-10-01T00:00:00Z")
    assert (issues[1].title, issues[1].updated_at) == ("", "")
    assert "title" in gh.calls[0]
    assert "updatedAt" in gh.calls[0]


def test_gh_source_empty_comment_listing_is_an_empty_list() -> None:
    """A successful call with no comments is distinct from a failed call."""
    assert GhSource(run=RecordedGh({"comments": "[]"})).comments(1) == []


def test_gh_source_incomplete_paged_listing_is_none() -> None:
    """One bad page makes the whole open-issue listing unknown."""
    raw = _page(_listed(1, 1)) + "\nnot json"
    assert GhSource(run=RecordedGh({"graphql": raw})).open_issues() is None


def test_gh_source_truncated_comments_refetch() -> None:
    """Comments beyond the listed nodes are refetched; a failed refetch is unknown."""
    listing = _page(_listed(1, 2))
    failing = GhSource(run=RecordedGh({"graphql": listing}))
    assert failing.open_issues() is None

    full = _page(
        {"id": 1, "body": "a", "created_at": PLAN_TIME, "author": "x"},
        {"id": 2, "body": "b", "created_at": PLAN_TIME, "author": "y"},
    )
    working = GhSource(run=RecordedGh({"issues/1/comments": full, "graphql": listing}))
    issues = working.open_issues()
    assert issues is not None
    assert [c.id for c in issues[0].comments] == [1, 2]


@pytest.mark.parametrize(
    ("node", "satisfied", "landed_by"),
    [
        (
            {
                "state": "CLOSED",
                "stateReason": "COMPLETED",
                "closedByPullRequestsReferences": {"nodes": []},
                "timelineItems": {
                    "nodes": [{"closer": {"number": 30, "merged": True}}]
                },
            },
            True,
            (30,),
        ),
        (
            {
                "state": "CLOSED",
                "stateReason": "COMPLETED",
                "closedByPullRequestsReferences": {
                    "nodes": [{"number": 31, "merged": False}]
                },
                "timelineItems": {"nodes": [{"closer": None}]},
            },
            False,
            (),
        ),
        (
            {
                "state": "CLOSED",
                "stateReason": "NOT_PLANNED",
                "closedByPullRequestsReferences": {"nodes": []},
                "timelineItems": {"nodes": [{"closer": None}]},
            },
            False,
            (),
        ),
    ],
    ids=["merged-pr-close", "hand-close", "not-planned"],
)
def test_gh_source_maps_issue_status(
    node: dict[str, object], *, satisfied: bool, landed_by: tuple[int, ...]
) -> None:
    """GraphQL issue nodes map to statuses the verdict reads correctly.

    Args:
        node: The ``issueOrPullRequest`` projection.
        satisfied: Whether the prerequisite counts as landed.
        landed_by: The merged PRs recorded as delivering it.
    """
    reply = json.dumps({"__typename": "Issue", **node})
    status = GhSource(run=RecordedGh({"graphql": reply})).ref_status(8)
    assert status is not None
    assert ps.prerequisite_verdict(status)[0] is satisfied
    assert status.landed_by == landed_by


# --------------------------------------------------------------------------
# GhSource.open_pull_requests
# --------------------------------------------------------------------------


def _open_pr_entry(
    number: int,
    files: list[str],
    *,
    total: int | None = None,
    closes_total: int = 1,
) -> dict[str, object]:
    """Return one projected open-PR listing entry.

    Args:
        number: PR number.
        files: Paths the listing carries.
        total: The file total GitHub reports; defaults to ``len(files)``.
        closes_total: The closing-issue total GitHub reports (one listed).

    Returns:
        The entry as the listing's ``--jq`` projection prints it.
    """
    return {
        "number": number,
        "head_sha": f"{number:040x}",
        "base_ref": "main",
        "draft": False,
        "closes": [number + 100],
        "closes_total": closes_total,
        "total": len(files) if total is None else total,
        "files": files,
    }


def test_gh_source_open_pull_requests_truncated_closing_refs_is_unknown() -> None:
    """Behavior: a PR closing more issues than listed fails the whole listing.

    A delivery hidden past the page would read as a collision in `tracks`.
    """
    listing = _page(_open_pr_entry(7, ["a.py"], closes_total=51))
    gh = RecordedGh({"graphql": listing})
    assert GhSource(run=gh).open_pull_requests() is None
    assert "closingIssuesReferences(first:50){totalCount" in gh.calls[0]


@pytest.mark.parametrize(("total", "readable"), [(1, True), (2, False)])
def test_gh_source_pull_request_truncated_closing_refs_is_unknown(
    total: int, *, readable: bool
) -> None:
    """Behavior: a merged PR closing more issues than fetched is None, not partial.

    Args:
        total: The closing-issue total GitHub reports (one node listed).
        readable: Whether the record is returned.
    """
    reply = json.dumps(
        {
            "merged": True,
            "mergeCommit": {"oid": "a" * 40},
            "closingIssuesReferences": {"totalCount": total, "nodes": [{"number": 5}]},
        }
    )
    gh = RecordedGh({"pulls/3/files": _page("a.py"), "graphql": reply})
    record = GhSource(run=gh).pull_request(3)
    assert (record is not None) is readable


def test_gh_source_issue_author_maps_from_listing_and_rest() -> None:
    """Behavior: the opener's login reaches `Issue.author`; a ghost is empty."""
    entry = {**_listed(1, 1), "author": "alice"}
    ghost = {**_listed(2, 1), "author": None}
    issues = GhSource(run=RecordedGh({"graphql": _page(entry, ghost)})).open_issues()
    assert issues is not None
    assert [i.author for i in issues] == ["alice", ""]
    rest = json.dumps(
        {"number": 3, "body": "", "labels": [], "created_at": PLAN_TIME, "author": "b"}
    )
    issue = GhSource(run=RecordedGh({"issues/3": rest})).issue(3)
    assert issue is not None
    assert issue.author == "b"


def test_gh_source_open_pull_requests_flattens_pages() -> None:
    """Behavior: a PR on page two is listed after page one's, every field mapped."""
    raw = _page(_open_pr_entry(1, ["a.py"])) + "\n" + _page(_open_pr_entry(2, ["b.py"]))
    prs = GhSource(run=RecordedGh({"graphql": raw})).open_pull_requests()
    assert prs is not None
    assert [pr.number for pr in prs] == [1, 2]
    assert prs[1] == OpenPR(
        2,
        head_sha=f"{2:040x}",
        base_ref="main",
        draft=False,
        closes=(102,),
        files=("b.py",),
    )


def test_gh_source_open_pull_requests_refetches_truncated_files() -> None:
    """Behavior: a PR past the listed file cap gets its whole file list from REST."""
    listing = _page(_open_pr_entry(7, ["a.py"], total=3))
    rest = _page("a.py", "b.py", "c.py")
    gh = GhSource(run=RecordedGh({"pulls/7/files": rest, "graphql": listing}))
    prs = gh.open_pull_requests()
    assert prs is not None
    assert prs[0].files == ("a.py", "b.py", "c.py")


def test_gh_source_open_pull_requests_unreadable_refetch_is_unknown() -> None:
    """Behavior: a half-known file list would hide collisions, so listing is None."""
    listing = _page(_open_pr_entry(7, ["a.py"], total=3))
    assert GhSource(run=RecordedGh({"graphql": listing})).open_pull_requests() is None
