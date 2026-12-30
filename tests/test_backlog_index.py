"""Behaviour tests for ``forge-backlog-index`` (``forge.backlog_index``).

# MOCKING STRATEGY:
# The render and run paths read GitHub only through ``BacklogSource``, so
# ``FakeBacklog`` stands in for it from in-memory records (``None`` is a
# failed read). The Index writer is the ``write`` callable ``run`` takes;
# ``Writes`` records its calls instead of shelling out to ``gh``. Output is
# read with ``capsys`` because ``emit`` writes to stdout. The ``--stale-scan``
# print test monkeypatches ``stale_candidates`` to isolate CLI wiring; the
# candidate logic itself is tested directly below. No ``Mock`` is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final

import pytest

from forge import backlog_index as bi
from forge import plan_staleness as ps
from forge.plan_staleness_gh import Comment, Issue


if TYPE_CHECKING:
    from collections.abc import Sequence


TODAY = "2026-10-14"
PLAN_TIME = "2026-09-14T20:00:00Z"
LONG_TITLE = "x" * 200


@dataclass
class FakeBacklog:
    """In-memory ``BacklogSource``; a ``None`` record is a failed read."""

    issues: list[Issue] | None = field(default_factory=list)
    count: int | None = None
    slug: str | None = None
    permissions: dict[str, str] = field(default_factory=dict)

    def open_issues(self) -> list[Issue] | None:
        """Return the recorded listing.

        Returns:
            The recorded issues, or None for a failed read.
        """
        return self.issues

    def open_issue_count(self) -> int | None:
        """Return the recorded total, defaulting to the listing length.

        Returns:
            The total, or None for a failed read.
        """
        if self.count is None and self.issues is not None:
            return len(self.issues)
        return self.count

    def repo_slug(self) -> str | None:
        """Return the recorded slug.

        Returns:
            The slug, or None when unrecorded.
        """
        return self.slug

    def permission(self, login: str) -> str | None:
        """Return the recorded permission.

        Args:
            login: GitHub login.

        Returns:
            The permission, or None when unrecorded.
        """
        return self.permissions.get(login)


@dataclass
class Writes:
    """A recording Index writer returning a fixed exit code."""

    rc: int = 0
    calls: list[tuple[int, str]] = field(default_factory=list)

    def __call__(self, number: int, body: str) -> int:
        """Record the write.

        Args:
            number: Issue number written to.
            body: Body written.

        Returns:
            The configured exit code.
        """
        self.calls.append((number, body))
        return self.rc


#: Last-activity stamp every built issue carries. Only the Index's own
#: freshness gate reads it, now that tier sections order and render the
#: filing date, so the few tests that vary it do so with
#: :func:`dataclasses.replace` rather than through a parameter.
_UPDATED: Final[str] = "2026-10-01T00:00:00Z"


def _issue(
    number: int,
    title: str = "t",
    *labels: str,
    created: str = "2026-09-10T07:00:00Z",
    body: str = "",
    comments: Sequence[Comment] = (),
) -> Issue:
    """Build a listed issue.

    Args:
        number: Issue number.
        title: Issue title.
        *labels: Label names.
        created: Creation timestamp — the axis tier sections order by.
        body: Issue body.
        comments: Issue comments.

    Returns:
        The issue.
    """
    return Issue(
        number,
        body,
        labels,
        created,
        tuple(comments),
        title,
        _UPDATED,
    )


def _index(number: int = 1) -> Issue:
    """Build the Index issue itself.

    Args:
        number: Issue number.

    Returns:
        An issue titled :data:`bi.INDEX_TITLE`.
    """
    return _issue(number, bi.INDEX_TITLE)


def _inputs(**kwargs: object) -> bi.IndexInputs:
    """Build render inputs dated :data:`TODAY`.

    Args:
        **kwargs: ``IndexInputs`` overrides.

    Returns:
        The inputs.
    """
    return bi.IndexInputs(today=TODAY, **kwargs)  # type: ignore[arg-type]


def _run(source: FakeBacklog, write: Writes, **opts: object) -> int:
    """Run the Index against *source*.

    Args:
        source: The fake backlog.
        write: Recording writer.
        **opts: ``RunOptions`` overrides; ``inputs`` defaults to :func:`_inputs`.

    Returns:
        The exit code.
    """
    opts.setdefault("inputs", _inputs())
    return bi.run(source, bi.RunOptions(**opts), write)  # type: ignore[arg-type]


def _body(issues: Sequence[Issue], **kwargs: object) -> str:
    """Render *issues* and return the body.

    Args:
        issues: Issues to list.
        **kwargs: ``IndexInputs`` overrides.

    Returns:
        The rendered body.
    """
    rendered = bi.render(issues, _inputs(**kwargs))
    assert rendered is not None
    return rendered.body


def _line_of(body: str, number: int) -> str:
    """Return the first body line starting with issue *number*'s head.

    Args:
        body: Rendered body.
        number: Issue number.

    Returns:
        The line.
    """
    return next(ln for ln in body.splitlines() if ln.startswith(f"- #{number} "))


def test_tier_line_omits_stated_labels_keeps_type_and_filed_date() -> None:
    """Behavior: a tier line omits labels the page already states."""
    body = _body(
        [
            _issue(2, "a", "tier-2-high", "bug", created="2026-10-03T09:00:00Z"),
            _issue(3, "b", "tier-2-high"),
            _issue(4, "c", "tier-2-high", created=""),
        ]
    )
    line = _line_of(body, 2)
    assert "`bug`" in line
    assert "tier-2-high" not in line
    assert line.endswith("_filed: 2026-10-03_")
    assert "_activity" not in line
    assert _line_of(body, 4).endswith("_filed: unknown_")


def test_tier_section_lists_newest_filed_first_whatever_the_activity() -> None:
    """Behavior: a tier lists the newest-filed issue first, not the latest-active."""
    body = _body(
        [
            replace(
                _issue(n, "t", "tier-2-high", created=f"2026-09-0{n - 4}T00:00:00Z"),
                updated_at=f"2026-10-0{12 - n}T00:00:00Z",
            )
            for n in (5, 6, 7)
        ]
    )
    heads = [ln for ln in body.splitlines() if ln.startswith("- #")]
    assert [ln.split()[1] for ln in heads] == ["#7", "#6", "#5"]


def test_equal_filing_time_lists_in_issue_number_order_regardless_of_input() -> None:
    """Behavior: issues filed at the same instant list in input-independent order."""
    issues = [_issue(n, "t", "tier-2-high") for n in (8, 9)]

    def numbers(listing: list[Issue]) -> list[str]:
        body = _body(listing)
        return [ln.split()[1] for ln in body.splitlines() if ln.startswith("- #")]

    assert numbers(issues) == numbers(issues[::-1])
    assert numbers(issues) == ["#8", "#9"]


def test_tiers_follow_the_canonical_tier_labels() -> None:
    """Behavior: the Index sections cover the tiers in the canonical order."""
    assert [label for label, _ in bi.TIERS] == list(ps.TIER_LABELS)


def test_exclusive_lane_issue_listed_only_in_its_lane() -> None:
    """Behavior: a laned issue leaves the tier sections and the tier count."""
    lane = bi.Lane("research", "🔬 Research")
    body = _body(
        [
            _issue(2, "laned", "tier-3-standard", "research"),
            _issue(3, "plain", "tier-3-standard"),
        ],
        lanes=(lane,),
    )
    tier, _, rest = body.partition("## 🔬 Research")
    assert "## 📋 Tier 3 — Standard (1)" in tier
    assert "- #2 " not in tier
    assert "- #3 " in tier
    assert "- #2 " in rest


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        (_issue(2, "p", "tier-1-critical", "plan-ready"), "validated: unknown"),
        (
            _issue(3, "b", "tier-1-critical", "blocked", body="Requires: #7"),
            "blocker: #7",
        ),
        (_issue(4, "w", "tier-1-critical", "waiting-upstream"), "blocker: external"),
        (
            _issue(5, "e", "tier-1-critical", "needs-endorsement"),
            "## 🤝 Needs Endorsement (1)",
        ),
        (_issue(6, "u"), "## 🆕 Needs Triage (1)"),
    ],
    ids=["plan-ready", "blocked", "waiting-upstream", "endorsement", "untiered"],
)
def test_status_lanes_and_untiered(issue: Issue, expected: str) -> None:
    """Behavior: each status label lands in its lane with the lane's detail.

    Args:
        issue: Issue carrying the status label under test.
        expected: Text the rendered body must contain.
    """
    assert expected in _body([issue])


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("@octocat hi", "@\u200boctocat hi"),
        ("fixes #12", "fixes #\u200b12"),
        ("[x](http://e)", "[x]\u200b(http:\u200b//e)"),
        ("see https://evil.example", "see https:\u200b//evil.example"),
        ("see www.evil.example", "see www\u200b.evil.example"),
        ('<img src="x"> pixel', '&lt;img src="x"> pixel'),
        ("fixes GH-12", "fixes GH\u200b-12"),
        ("a\nb  c", "a b c"),
    ],
)
def test_titles_are_neutralised(raw: str, expected: str) -> None:
    """Behavior: hostile titles cannot ping, reference, link or break lines.

    Args:
        raw: Title as an issue author wrote it.
        expected: The neutralised title.
    """
    assert bi.safe_title(raw) == expected
    assert f"- #2 — {expected}" in _body([_issue(2, raw, "tier-1-critical")])


@pytest.mark.parametrize(
    ("author", "permissions", "expected"),
    [
        ("maintainer", {"maintainer": "write"}, "_validated: 2026-09-14_"),
        ("stranger", {"stranger": "read"}, "_validated: unknown_"),
        ("ghost", {}, "_validated: unknown_"),
    ],
    ids=["writer", "non-writer", "unresolved"],
)
def test_plan_ready_date_from_authenticated_plan(
    author: str,
    permissions: dict[str, str],
    expected: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: only a write-access author's plan dates the validation.

    Args:
        author: Login that wrote the plan comment.
        permissions: Login-to-permission map the fake source answers from.
        expected: Validation text the rendered body must contain.
    """
    plan = Comment(1, f"{ps.PLAN_MARKER}\n\nplan", PLAN_TIME, author)
    source = FakeBacklog(
        issues=[
            _index(),
            _issue(2, "p", "tier-1-critical", "plan-ready", comments=[plan]),
        ],
        permissions=permissions,
    )
    writes = Writes()
    assert _run(source, writes, dry_run=True) == bi.EXIT_OK
    assert expected in capsys.readouterr().out
    assert writes.calls == []


def test_recheck_from_label_only() -> None:
    """Behavior: a needs-recheck issue is listed in its lane, with its tier, only."""
    body = _body([_issue(6, "labelled", "tier-2-high", "needs-recheck")])
    recheck_section = body.partition("## 🔁 Needs Recheck")[2].partition("## 🤝")[0]
    assert "- #6 — labelled — `tier-2-high`" in recheck_section
    assert body.count("- #6 ") == 1


def test_plan_ready_and_needs_recheck_is_listed_only_under_recheck() -> None:
    """Behavior: an issue with both labels leaves the Plan-Ready lane."""
    body = _body([_issue(6, "both", "tier-2-high", "plan-ready", "needs-recheck")])
    assert body.count("- #6 ") == 1
    assert "validated:" not in body
    assert "- #6 " in body.partition("## 🔁 Needs Recheck")[2]


def test_status_issue_leaves_tier_section_and_lane_shows_tier() -> None:
    """Behavior: a plan-ready issue leaves its tier section; its lane names the tier."""
    body = _body(
        [
            _issue(1, "ready", "tier-1-critical", "plan-ready"),
            _issue(2, "plain", "tier-1-critical"),
        ]
    )
    assert body.count("## 🔥 Tier 1 — Critical (1)") == 1
    assert body.count("- #1 ") == 1
    plan_ready = body.partition("## ✅ Plan-Ready")[2].partition("## 🔁")[0]
    assert "- #1 " in plan_ready
    assert "`tier-1-critical`" in _line_of(body, 1)
    assert "- #2 " not in plan_ready


@pytest.mark.parametrize(
    ("source", "code", "expected"),
    [
        (FakeBacklog(issues=None), bi.EXIT_UNREADABLE, "unknown: could not read"),
        (
            FakeBacklog(issues=[_index(), _issue(2)], count=3),
            bi.EXIT_REFUSED,
            "refused: the listing returned 2 of 3",
        ),
    ],
    ids=["issues-unreadable", "short-listing"],
)
def test_run_refuses_short_listing_and_never_writes(
    source: FakeBacklog, code: int, expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Behavior: an unreadable or short listing never reaches the writer.

    Args:
        source: Fake backlog whose listing is unreadable or short.
        code: Exit code the run must return.
        expected: Text the run must print.
    """
    writes = Writes()
    assert _run(source, writes, dry_run=True) == code
    assert expected in capsys.readouterr().out
    assert writes.calls == []


def test_run_unreadable_count_is_exit_two(capsys: pytest.CaptureFixture[str]) -> None:
    """Behavior: a total that cannot be read is GitHub-unreadable, not a refusal."""

    class NoCount(FakeBacklog):
        """Stand-in whose total cannot be read."""

        def open_issue_count(self) -> int | None:
            """Return None, as if the count query failed."""
            return None

    writes = Writes()
    assert _run(NoCount(issues=[_index()]), writes) == bi.EXIT_UNREADABLE
    assert "unknown" in capsys.readouterr().out
    assert writes.calls == []


@pytest.mark.parametrize(
    ("issues", "named"),
    [
        ([_issue(2)], "none"),
        ([_index(1), _index(4), _issue(2)], "#1, #4"),
    ],
    ids=["zero", "two"],
)
def test_run_requires_exactly_one_index(
    issues: list[Issue], named: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Behavior: zero or several Index issues refuse and name what was found.

    Args:
        issues: Open issues the fake source lists.
        named: Description of the found Index issues the refusal must print.
    """
    writes = Writes()
    assert _run(FakeBacklog(issues=issues), writes) == bi.EXIT_REFUSED
    assert named in capsys.readouterr().out
    assert writes.calls == []


def test_run_writes_to_the_index_and_excludes_it_from_its_own_body(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: the body goes to the Index issue and never lists it."""
    source = FakeBacklog(
        issues=[_index(), _issue(2, "a", "tier-1-critical"), _issue(3, "b")]
    )
    writes = Writes()
    assert _run(source, writes) == bi.EXIT_OK
    assert len(writes.calls) == 1
    number, body = writes.calls[0]
    assert number == 1
    assert "#1 —" not in body
    assert capsys.readouterr().out.startswith("wrote: Index #1")


def test_dry_run_prints_body_and_size_without_writing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: --dry-run shows the page and its size, and writes nothing."""
    source = FakeBacklog(issues=[_index(), _issue(2, "a", "tier-1-critical")])
    writes = Writes()
    assert _run(source, writes, dry_run=True) == bi.EXIT_OK
    out = capsys.readouterr().out
    assert "- #2 — a" in out
    assert f"/{bi.BODY_LIMIT}" in out.rsplit("chars: ", 1)[1]
    assert "trimmed:" not in out
    assert writes.calls == []


def test_run_refuses_when_write_fails(capsys: pytest.CaptureFixture[str]) -> None:
    """Behavior: a failed write is a refusal that names the Index."""
    writes = Writes(rc=1)
    assert _run(FakeBacklog(issues=[_index()]), writes) == bi.EXIT_REFUSED
    assert "writing Index" in capsys.readouterr().out


def test_empty_body_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Behavior: a blank rendered body is never written over the old Index."""
    monkeypatch.setattr(
        bi, "render", lambda *_a, **_k: bi.Rendered(body="  ", trimmed={})
    )
    writes = Writes()
    assert _run(FakeBacklog(issues=[_index()]), writes) == bi.EXIT_REFUSED
    assert writes.calls == []


def _trim_fixture() -> list[Issue]:
    """Return three tier-4 and two tier-3 issues with long titles.

    Returns:
        The issues; filing time rises with the issue number, activity is constant.
    """
    return [
        *(
            _issue(n, LONG_TITLE, "tier-4-low", created=f"2026-09-0{n - 9}T00:00:00Z")
            for n in (10, 11, 12)
        ),
        *(
            _issue(
                n, LONG_TITLE, "tier-3-standard", created=f"2026-09-0{n - 19}T00:00:00Z"
            )
            for n in (20, 21)
        ),
        _issue(1, "keep", "tier-1-critical"),
    ]


def test_trimming_drops_tier4_then_tier3_oldest_first() -> None:
    """Behavior: an oversized body sheds tier 4 then tier 3, oldest activity first."""
    issues = _trim_fixture()
    full = len(_body(issues))

    partial_max = full - len(LONG_TITLE) // 2
    partial = bi.render(issues, _inputs(), max_chars=partial_max)
    assert partial is not None
    assert partial.trimmed == {"tier-4-low": 1}
    assert len(partial.body) <= partial_max
    assert "- #10 " not in partial.body
    assert "- #12 " in partial.body
    assert "## 🌱 Tier 4 — Low Priority (3)" in partial.body
    assert "…and 1 more trimmed" in partial.body
    assert "- #20 " in partial.body
    assert "- #21 " in partial.body

    tight_max = full - 5 * len(LONG_TITLE)
    tight = bi.render(issues, _inputs(), max_chars=tight_max)
    assert tight is not None
    assert set(tight.trimmed) == {"tier-4-low", "tier-3-standard"}
    assert len(tight.body) <= tight_max
    assert "gh issue list --label tier-4-low" in tight.body

    linked = bi.render(issues, _inputs(slug="o/r"), max_chars=partial_max)
    assert linked is not None
    assert "[full list](https://github.com/o/r/issues?q=" in linked.body


def test_trimming_keeps_newest_filed_even_when_older_issues_are_more_active() -> None:
    """Behavior: trimming sheds the oldest-filed issue, whatever its activity."""
    issues = [
        replace(
            _issue(n, LONG_TITLE, "tier-4-low", created=f"2026-09-0{n - 9}T00:00:00Z"),
            updated_at=f"2026-10-0{13 - n}T00:00:00Z",
        )
        for n in (10, 11, 12)
    ]
    full = len(_body(issues))

    partial = bi.render(issues, _inputs(), max_chars=full - len(LONG_TITLE) // 2)

    assert partial is not None
    assert partial.trimmed == {"tier-4-low": 1}
    assert "- #10 " not in partial.body
    assert "- #11 " in partial.body
    assert "- #12 " in partial.body


def test_trimming_reports_in_run_output(capsys: pytest.CaptureFixture[str]) -> None:
    """Behavior: the run output tells the caller which tiers were shortened."""
    issues = _trim_fixture()
    full = len(_body(issues))
    source = FakeBacklog(issues=[_index(), *issues])
    writes = Writes()
    assert (
        _run(source, writes, dry_run=True, max_chars=full - len(LONG_TITLE) // 2)
        == bi.EXIT_OK
    )
    assert "trimmed: tier-4-low 1" in capsys.readouterr().out


def test_refuses_when_tiers_one_and_two_alone_exceed_limit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: tiers 1-2 are never trimmed; an impossible fit leaves the old Index."""
    issues = [_issue(2, LONG_TITLE, "tier-1-critical")]
    assert bi.render(issues, _inputs(), max_chars=50) is None
    writes = Writes()
    assert (
        _run(FakeBacklog(issues=[_index(), *issues]), writes, max_chars=50)
        == bi.EXIT_REFUSED
    )
    assert "tiers 1\N{EN DASH}2 alone" in capsys.readouterr().out
    assert writes.calls == []


def test_cli_accepts_lane_form(capsys: pytest.CaptureFixture[str]) -> None:
    """Behavior: the documented --lane form parses and shapes the page."""
    source = FakeBacklog(issues=[_index(), _issue(5, "t", "tier-2-high", "a")])
    writes = Writes()
    argv = ["--lane", "a=B c", "--dry-run"]
    assert bi.main(argv, source=source, write=writes) == bi.EXIT_OK
    assert "## B c (1)" in capsys.readouterr().out
    assert writes.calls == []


def test_cli_rejects_malformed_pairs() -> None:
    """Behavior: a malformed --lane pair is a usage error, not a silent default."""
    with pytest.raises(SystemExit) as excinfo:
        bi.main(
            ["--lane", "noequals", "--dry-run"], source=FakeBacklog(), write=Writes()
        )
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------------
# stale scan
# ---------------------------------------------------------------------------

_STALE_NOW = datetime(2026, 10, 14, tzinfo=UTC)
_STALE_DAYS = 30
_STALE_OLD = "2026-01-01T00:00:00Z"
_STALE_RECENT = "2026-10-01T00:00:00Z"


def _iso(moment: datetime) -> str:
    """Return *moment* as a GitHub-style UTC timestamp.

    Args:
        moment: Timezone-aware datetime to format.

    Returns:
        The ISO-8601 timestamp with a ``Z`` suffix.
    """
    return moment.isoformat().replace("+00:00", "Z")


def _stale_comment(body: str, at: str, cid: int) -> Comment:
    """Build a comment for the stale-scan activity table.

    Args:
        body: Comment body; the triage prefix determines its class.
        at: Comment creation timestamp.
        cid: Comment id.

    Returns:
        The comment record.
    """
    return Comment(cid, body, at, "author")


def _stale_listing(scenario: str) -> list[Issue] | None:
    """Arrange one stale-scan scenario.

    Args:
        scenario: Scenario id from the parametrized table.

    Returns:
        The open-issue listing, or None for an unreadable listing.
    """
    old_human = _stale_comment("human update", _STALE_OLD, 1)
    old_triage = _stale_comment(f"{bi.TRIAGE_PREFIX} old action", _STALE_OLD, 2)
    recent_human = _stale_comment("human update", _STALE_RECENT, 3)
    recent_triage = _stale_comment(
        f"{bi.TRIAGE_PREFIX} recent action", _STALE_RECENT, 4
    )
    cutoff = _STALE_NOW - timedelta(days=_STALE_DAYS)
    scenarios: dict[str, list[Issue] | None] = {
        "old-creation-no-comments": [_issue(1, created=_STALE_OLD)],
        "listing-order": [
            _issue(2, created=_STALE_OLD),
            _issue(1, created=_STALE_OLD),
        ],
        "recent-human-comment": [
            _issue(1, created=_STALE_OLD, comments=[recent_human])
        ],
        "old-human-recent-triage": [
            _issue(1, created=_STALE_OLD, comments=[old_human, recent_triage])
        ],
        "986-regression-old-human-old-triage": [
            _issue(1, created=_STALE_OLD, comments=[old_human, old_triage])
        ],
        "waiting-upstream": [_issue(1, "t", ps.WAITING_UPSTREAM, created=_STALE_OLD)],
        "exactly-at-cutoff": [_issue(1, created=_iso(cutoff))],
        "triage-exactly-at-cutoff": [
            _issue(
                1,
                created=_STALE_OLD,
                comments=[
                    old_human,
                    _stale_comment(
                        f"{bi.TRIAGE_PREFIX} cutoff action", _iso(cutoff), 7
                    ),
                ],
            )
        ],
        "listing-unreadable": None,
        "malformed-creation": [_issue(1, created="not-a-timestamp")],
        "malformed-human-comment": [
            _issue(
                1,
                created=_STALE_OLD,
                comments=[_stale_comment("human", "not-a-timestamp", 5)],
            )
        ],
        "malformed-triage-comment": [
            _issue(
                1,
                created=_STALE_OLD,
                comments=[
                    _stale_comment(f"{bi.TRIAGE_PREFIX} action", "not-a-timestamp", 6)
                ],
            )
        ],
    }
    if scenario not in scenarios:
        msg = f"unknown stale-scan scenario: {scenario}"
        raise AssertionError(msg)
    return scenarios[scenario]


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("old-creation-no-comments", [1]),
        ("listing-order", [2, 1]),
        ("recent-human-comment", []),
        ("old-human-recent-triage", []),
        ("986-regression-old-human-old-triage", [1]),
        ("waiting-upstream", []),
        ("exactly-at-cutoff", []),
        ("triage-exactly-at-cutoff", []),
        ("listing-unreadable", None),
        ("malformed-creation", None),
        ("malformed-human-comment", None),
        ("malformed-triage-comment", None),
    ],
)
def test_stale_candidates_activity_window(
    scenario: str, expected: list[int] | None
) -> None:
    """Behavior: staleness uses human activity and triage actions, failing closed.

    The #986 case is an incident regression and is never retired: an old
    human comment plus an old triage action remains a candidate. The cutoff
    comparison is strict, and candidates retain listing order.

    Args:
        scenario: Listing arrangement under test.
        expected: Candidate numbers, or None when the scan is unknown.
    """
    source = FakeBacklog(issues=_stale_listing(scenario))

    assert bi.stale_candidates(source, days=_STALE_DAYS, now=_STALE_NOW) == expected


@pytest.mark.parametrize(
    ("candidates", "expected_code", "expected_lines"),
    [([3, 1], 1, ["3", "1"]), ([], 0, [])],
    ids=["candidates", "none"],
)
def test_stale_scan_listing_exit_codes_without_writes(
    candidates: list[int],
    expected_code: int,
    expected_lines: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: `--stale-scan` is print-only: 1 with candidates, 0 with none.

    Args:
        candidates: Candidate numbers returned by the injected scan fake.
        expected_code: Expected CLI exit code.
        expected_lines: Expected stdout lines.
    """
    source = FakeBacklog(issues=[])
    writes = Writes()
    calls: list[FakeBacklog] = []

    def _candidates(gh: FakeBacklog) -> list[int]:
        calls.append(gh)
        return candidates

    monkeypatch.setattr(bi, "stale_candidates", _candidates)

    assert bi.main(["--stale-scan"], source=source, write=writes) == expected_code
    assert capsys.readouterr().out.splitlines() == expected_lines
    assert calls == [source]
    assert writes.calls == []


@pytest.mark.parametrize(
    "issues",
    [None, [_issue(1, created="not-a-timestamp")]],
    ids=["unreadable-listing", "unparseable-timestamp"],
)
def test_stale_scan_read_failures_are_unknown(
    issues: list[Issue] | None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Behavior: an unreadable listing or timestamp prints unknown and exits 2.

    Args:
        issues: Open-issue listing, or None when unreadable.
    """
    writes = Writes()

    assert (
        bi.main(["--stale-scan"], source=FakeBacklog(issues=issues), write=writes)
        == bi.EXIT_UNREADABLE
    )
    assert capsys.readouterr().out.splitlines() == [
        (
            "unknown: the open-issue listing could not be read or a "
            "timestamp was unparseable"
        )
    ]
    assert writes.calls == []


def _stamp(hours_ago: float, suffix: str = "Z") -> str:
    """Build an ISO timestamp *hours_ago* before now.

    Args:
        hours_ago: Age of the timestamp in hours.
        suffix: UTC marker; ``Z`` is what GitHub emits, ``+00:00`` the offset form.

    Returns:
        The timestamp string.
    """
    moment = datetime.now(UTC) - timedelta(hours=hours_ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + suffix


def _index_updated(updated: str, number: int = 7) -> Issue:
    """Build the Index issue last updated at *updated*.

    Args:
        updated: Last-activity timestamp.
        number: Issue number.

    Returns:
        An issue titled :data:`bi.INDEX_TITLE`.
    """
    return replace(_issue(number, bi.INDEX_TITLE), updated_at=updated)


@pytest.mark.parametrize("suffix", ["Z", "+00:00"])
@pytest.mark.parametrize(
    ("hours_ago", "expected"), [(1, True), (23, True), (25, False)]
)
def test_is_fresh_compares_age_to_window(
    hours_ago: float, expected: object, suffix: str
) -> None:
    """Behavior: only an Index younger than the window is fresh.

    Args:
        hours_ago: Age of the Index timestamp, in hours.
        expected: Whether the Index counts as fresh at that age.
        suffix: UTC designator appended to the timestamp (``Z`` or ``+00:00``).
    """
    index = _index_updated(_stamp(hours_ago, suffix))
    assert bi._is_fresh(index, 24) is expected


@pytest.mark.parametrize(
    "updated",
    [
        "",
        "garbage",
        "2026-11-18T10:00:00",
        _stamp(-5, "Z"),
    ],
    ids=["empty", "garbage", "naive", "future"],
)
def test_is_fresh_unusable_timestamp_is_stale(updated: str) -> None:
    """Behavior: an unusable timestamp regenerates rather than skips or crashes.

    Unreadable, timezone-naive (the subtraction would raise ``TypeError``)
    and future-dated stamps all return False. Each failure mode points at
    regenerating the Index, the safe direction.

    Args:
        updated: Unparseable, naive or future last-activity timestamp.
    """
    assert bi._is_fresh(_index_updated(updated), 24) is False


def test_fresh_index_with_gate_writes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: a fresh Index under --if-stale-hours is skipped, never written."""
    source = FakeBacklog(issues=[_index_updated(_stamp(1)), _issue(2, "a")])
    writes = Writes()
    argv = ["--if-stale-hours", "24"]
    assert bi.main(argv, source=source, write=writes) == bi.EXIT_OK
    out = capsys.readouterr().out
    assert writes.calls == []
    assert "skipped:" in out
    assert "was updated less than 24h ago" in out
    assert "#7" in out
    assert "wrote:" not in out


def test_stale_index_with_gate_writes(capsys: pytest.CaptureFixture[str]) -> None:
    """Behavior: a stale Index under --if-stale-hours is written as ungated."""
    source = FakeBacklog(issues=[_index_updated(_stamp(25)), _issue(2, "a")])
    writes = Writes()
    argv = ["--if-stale-hours", "24"]
    assert bi.main(argv, source=source, write=writes) == bi.EXIT_OK
    assert [number for number, _ in writes.calls] == [7]
    assert capsys.readouterr().out.startswith("wrote: Index #7")


def test_no_gate_writes_even_when_index_is_fresh(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: the gate is opt-in; without it a fresh Index is still written."""
    source = FakeBacklog(issues=[_index_updated(_stamp(0.1)), _issue(2, "a")])
    writes = Writes()
    assert bi.main([], source=source, write=writes) == bi.EXIT_OK
    assert [number for number, _ in writes.calls] == [7]
    assert "skipped:" not in capsys.readouterr().out
