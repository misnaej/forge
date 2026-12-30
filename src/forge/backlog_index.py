"""forge-backlog-index — render and write the ``📋 Backlog Index`` issue.

The Backlog Index is one pinned issue listing every open issue by tier
(FOUNDATION §14). Its body is a pure function of GitHub state, so it is
rendered here rather than by an agent (FOUNDATION §7 "Mechanical
first"): the same backlog always produces the same page, and the guards
that protect the write live in code instead of prose an agent may skip.

The body is rebuilt from scratch on every run and never read back. Tier
lines omit the labels the page already states — the tier, which the
section heading names, and the labels each lane exists to show — and
an issue a status lane lists (plan-ready, needs recheck, needs
endorsement, blocked or waiting) leaves its tier section, its tier shown
on the lane line instead, so the page grows as slowly as it can with the
backlog. Every section is read off labels alone, so the same backlog
always measures the same size.

Nothing is written unless the listing is provably complete, exactly one
open issue carries the Index title, and the body is non-empty and within
GitHub's limit. A body over the limit first sheds its lowest-tier lines,
oldest-filed first, each tier's dropped lines replaced by one
"trimmed" count;
when tiers 1 and 2 alone do not fit, the run refuses and the old Index
stands. Issue titles are world-writable, so they are neutralised before
they reach the posted body: no mention pings, no planted references.

The Index is found by its exact title alone. Anyone can open a second
issue with that title, and every run then refuses until it is closed —
a nuisance, never a write: the body is always generated here.

Exit codes:
    0  written (or rendered, with ``--dry-run``)
    1  refused — incomplete listing, no or several Index issues, empty or
       oversized body, or a failed write; the old Index is left standing
    2  GitHub could not be read
"""

from __future__ import annotations

import argparse
import logging
import re
import subprocess
import sys
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final, Protocol
from urllib.parse import quote_plus

from forge.gh_comments import GH_LIST_TIMEOUT
from forge.git_utils import configure_cli_logging, emit, require_cli
from forge.plan_staleness import (
    BLOCKED,
    INDEX_TITLE,
    NEEDS_ENDORSEMENT,
    PLAN_READY,
    TIER_LABELS,
    WAITING_UPSTREAM,
    PermissionSource,
    WriterCheck,
    authenticated_plan,
    parse_requires,
    parse_timestamp,
)
from forge.plan_staleness_gh import GhSource


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from forge.plan_staleness_gh import Issue


configure_cli_logging()
logger = logging.getLogger(__name__)

BODY_LIMIT: Final[int] = 65_536

EXIT_OK: Final[int] = 0
EXIT_REFUSED: Final[int] = 1
EXIT_UNREADABLE: Final[int] = 2

NEEDS_RECHECK: Final[str] = "needs-recheck"
NEEDS_TRIAGE: Final[str] = "needs-triage"

# The heading each canonical tier gets. The section ORDER is not restated
# here: it comes from TIER_LABELS, so a tier added to the schema fails at
# import until it is given a heading, instead of silently rendering last.
_TIER_HEADINGS: Final[dict[str, str]] = {
    "tier-1-critical": "🔥 Tier 1 — Critical",
    "tier-2-high": "⚡ Tier 2 — High Priority",
    "tier-3-standard": "📋 Tier 3 — Standard",
    "tier-4-low": "🌱 Tier 4 — Low Priority",
}
TIERS: Final[tuple[tuple[str, str], ...]] = tuple(
    (label, _TIER_HEADINGS[label]) for label in TIER_LABELS
)
# Trimmed first to last; tiers 1 and 2 are never trimmed.
TRIMMABLE_TIERS: Final[tuple[str, ...]] = ("tier-4-low", "tier-3-standard")

# Labels whose status lane lists an issue in place of its tier section.
_STATUS_LABELS: Final[frozenset[str]] = frozenset(
    {PLAN_READY, NEEDS_RECHECK, NEEDS_ENDORSEMENT, BLOCKED, WAITING_UPSTREAM}
)

# Labels a tier line never repeats: its section heading states the tier, and
# an issue carrying a status or lane label is listed in that lane instead.
_STATED_LABELS: Final[frozenset[str]] = frozenset(
    {*(label for label, _ in TIERS), NEEDS_TRIAGE}
)

_ZWSP: Final[str] = "\u200b"
_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")
# Each pattern GitHub would act on in a title, and the inert form it becomes.
# A zero-width space changes nothing a reader sees; ``&lt;`` renders as ``<``.
_NEUTRALISE: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"<"), "&lt;"),
    (re.compile(r"@(?=\w)"), "@" + _ZWSP),
    (re.compile(r"#(?=\d)"), "#" + _ZWSP),
    (re.compile(r"\b(GH)-(?=\d)", re.IGNORECASE), r"\1" + _ZWSP + "-"),
    (re.compile(r"\]\("), "]" + _ZWSP + "("),
    (re.compile(r":(?=//)"), ":" + _ZWSP),
    (re.compile(r"\b(www)\.", re.IGNORECASE), r"\1" + _ZWSP + "."),
)
_PAIR_RE: Final[re.Pattern[str]] = re.compile(r"^([^=]+)=(.+)$")


class BacklogSource(PermissionSource, Protocol):
    """The GitHub reads the Index needs; every method returns None on failure."""

    def open_issues(self) -> list[Issue] | None:
        """Return every open issue, comments included.

        Returns:
            The issues, or None when the listing could not be read completely.
        """

    def open_issue_count(self) -> int | None:
        """Return how many issues GitHub counts as open.

        Returns:
            The total, or None when it could not be read.
        """

    def repo_slug(self) -> str | None:
        """Return the repository's ``owner/name``.

        Returns:
            The slug, or None when it could not be read.
        """


@dataclass(frozen=True)
class Lane:
    """A caller-declared extra section whose issues leave the tier sections."""

    label: str
    heading: str


@dataclass(frozen=True)
class IndexInputs:
    """Everything the render reads besides the issues themselves."""

    today: str
    lanes: tuple[Lane, ...] = ()
    plan_dates: Mapping[int, str] = field(default_factory=dict)
    slug: str | None = None


@dataclass(frozen=True)
class Rendered:
    """A rendered body and how many lines each tier shed to fit."""

    body: str
    trimmed: dict[str, int]


def safe_title(title: str) -> str:
    """Return *title* as inert single-line markdown.

    Titles are written by anyone who can open an issue, and the Index is
    posted under the caller's account: a raw ``@name`` would ping, a raw
    ``#N`` or ``GH-N`` would plant a cross-reference on another issue,
    and a markdown link, a bare URL or ``www.`` address, or raw HTML
    would render as live markup. Each is broken without changing what a
    reader sees, and newlines are collapsed so a title cannot open a
    heading or list item.

    Args:
        title: Issue title as GitHub reports it.

    Returns:
        The neutralised title.
    """
    text = _WHITESPACE_RE.sub(" ", title).strip()
    for pattern, inert in _NEUTRALISE:
        text = pattern.sub(inert, text)
    return text


def _tier_of(issue: Issue) -> str | None:
    """Return the highest tier label *issue* carries, if any.

    Args:
        issue: Issue whose labels are inspected.

    Returns:
        The tier label, or None when the issue carries none.
    """
    return next((label for label, _ in TIERS if label in issue.labels), None)


def _head(issue: Issue) -> str:
    """Return the ``- #N — Title`` start every Index line shares.

    Args:
        issue: Issue to introduce.

    Returns:
        The markdown list-item prefix with a neutralised title.
    """
    return f"- #{issue.number} — {safe_title(issue.title)}"


def _status_head(issue: Issue) -> str:
    """Return a status-lane line start naming *issue*'s tier, if it has one.

    A status-lane issue is left out of its tier section, so the lane line
    is the only place its priority shows.

    Args:
        issue: Issue listed in a status lane.

    Returns:
        :func:`_head`, followed by the tier label in backticks when present.
    """
    tier = _tier_of(issue)
    return f"{_head(issue)} — `{tier}`" if tier else _head(issue)


def _tier_line(issue: Issue, hidden: frozenset[str]) -> str:
    """Return *issue*'s tier-section line, without labels the page already states.

    Args:
        issue: Issue to render.
        hidden: Labels omitted from the line because the page already states them.

    Returns:
        The line: head, remaining labels and filing date.
    """
    shown = [f"`{label}`" for label in issue.labels if label not in hidden]
    parts = [_head(issue)]
    if shown:
        parts.append(", ".join(shown))
    # The date names the key the section is ordered by, so the order is
    # legible from the line itself.
    parts.append(f"_filed: {issue.created_at[:10] or 'unknown'}_")
    return " — ".join(parts)


def _more_line(tier: str, count: int, slug: str | None) -> str:
    """Return the line standing in for *count* trimmed entries of *tier*.

    Args:
        tier: Tier label whose entries were trimmed.
        count: Number of trimmed entries.
        slug: Repository ``owner/name`` for a link, or None for a ``gh`` hint.

    Returns:
        The replacement line.
    """
    query = f"is:issue is:open label:{tier}"
    if slug:
        where = f"[full list](https://github.com/{slug}/issues?q={quote_plus(query)})"
    else:
        where = f"`gh issue list --label {tier}`"
    return f"- _…and {count} more trimmed — {where}_"


def _blocker(issue: Issue) -> str:
    """Return what *issue* waits on, read from its ``Requires:`` line.

    Args:
        issue: Blocked or waiting issue.

    Returns:
        Comma-separated issue references, ``external`` or ``see issue``.
    """
    refs = parse_requires([issue.body]).refs
    if refs:
        return ", ".join(f"#{n}" for n in refs)
    if WAITING_UPSTREAM in issue.labels:
        return "external"
    return "see issue"


def _section(heading: str, lines: Sequence[str], count: int | None = None) -> str:
    """Return one ``## heading (N)`` section.

    Args:
        heading: Section title.
        lines: Entry lines under the heading.
        count: Count shown in the heading; defaults to ``len(lines)``.

    Returns:
        The section text.
    """
    total = len(lines) if count is None else count
    return "\n".join([f"## {heading} ({total})", *lines])


def _lane_sections(issues: Sequence[Issue], inputs: IndexInputs) -> list[str]:
    """Return the status lanes that follow the tier sections.

    An issue labelled both plan-ready and needs-recheck is listed only
    under Needs Recheck: its plan waits on a read of what changed since.

    Args:
        issues: Every listed issue.
        inputs: Render inputs supplying plan dates.

    Returns:
        One section per status lane.
    """

    def having(label: str) -> list[Issue]:
        """Return the issues carrying a label.

        Args:
            label: Label name an issue must carry to be selected.

        Returns:
            The issues whose labels include ``label``, in listed order.
        """
        return [i for i in issues if label in i.labels]

    return [
        _section(
            "✅ Plan-Ready",
            [
                f"{_status_head(i)} — _validated: "
                f"{inputs.plan_dates.get(i.number, 'unknown')}_"
                for i in having(PLAN_READY)
                if NEEDS_RECHECK not in i.labels
            ],
        ),
        _section("🔁 Needs Recheck", [_status_head(i) for i in having(NEEDS_RECHECK)]),
        _section(
            "🤝 Needs Endorsement",
            [_status_head(i) for i in having(NEEDS_ENDORSEMENT)],
        ),
        _section(
            "🚫 Blocked / Waiting",
            [
                f"{_status_head(i)} — _blocker: {_blocker(i)}_"
                for i in issues
                if BLOCKED in i.labels or WAITING_UPSTREAM in i.labels
            ],
        ),
        _section("🆕 Needs Triage", [_head(i) for i in issues if _tier_of(i) is None]),
    ]


def _compose(
    issues: Sequence[Issue],
    tiers: Mapping[str, list[Issue]],
    keep: Mapping[str, int],
    inputs: IndexInputs,
) -> str:
    """Return the body with each tier cut to its first ``keep[tier]`` lines.

    Args:
        issues: Every listed issue, in number order.
        tiers: Issues per tier label, newest-filed first.
        keep: Number of lines each tier keeps.
        inputs: Render inputs (date, lanes, slug, plan dates).

    Returns:
        The full Index body.
    """
    parts = [
        (
            "> **Auto-generated by `forge-backlog-index`. Do not edit by hand.**\n"
            f"> Last triage: {inputs.today}. "
            "To re-triage: invoke the `forge-issue-triage` agent in `triage` mode."
        ),
    ]
    for label, heading in TIERS:
        members = tiers[label]
        shown = members[: keep[label]]
        lines = [_tier_line(i, _STATED_LABELS) for i in shown]
        if len(shown) < len(members):
            lines.append(_more_line(label, len(members) - len(shown), inputs.slug))
        parts.append(_section(heading, lines, count=len(members)))
    parts.extend(
        _section(lane.heading, [_head(i) for i in issues if lane.label in i.labels])
        for lane in inputs.lanes
    )
    parts.extend(_lane_sections(issues, inputs))
    return "\n\n".join(parts) + "\n"


def render(
    issues: Iterable[Issue], inputs: IndexInputs, *, max_chars: int = BODY_LIMIT
) -> Rendered | None:
    """Render the Index body, trimming the lowest tiers until it fits.

    Args:
        issues: Open issues to list (the Index issue itself excluded).
        inputs: Date, extra lanes, plan dates and slug.
        max_chars: Body limit in characters.

    Returns:
        The body and per-tier trimmed counts, or None when tiers 1 and 2
        alone exceed *max_chars*.
    """
    ordered = sorted(issues, key=lambda i: i.number)
    exclusive = _STATUS_LABELS | {lane.label for lane in inputs.lanes}
    tiers: dict[str, list[Issue]] = {label: [] for label, _ in TIERS}
    for issue in ordered:
        tier = _tier_of(issue)
        if tier is not None and not exclusive.intersection(issue.labels):
            tiers[tier].append(issue)
    for members in tiers.values():
        # Newest-filed first (FOUNDATION §14): a recently filed issue has a
        # premise that still matches the code and an author who still holds
        # the context. Never last activity — every label and comment this
        # agent writes bumps that, so ordering by it ranks issues by how
        # recently they were triaged and flattens after one full pass.
        members.sort(key=lambda i: i.created_at, reverse=True)

    keep = {label: len(members) for label, members in tiers.items()}
    body = _compose(ordered, tiers, keep, inputs)
    for tier in TRIMMABLE_TIERS:
        while len(body) > max_chars and keep[tier] > 0:
            # Drop at least enough lines to cover the excess, then re-measure:
            # the count line's own length shifts by a few characters.
            excess = len(body) - max_chars
            dropped = 0
            while keep[tier] > 0 and dropped < excess:
                keep[tier] -= 1
                dropped += len(_tier_line(tiers[tier][keep[tier]], frozenset())) + 1
            body = _compose(ordered, tiers, keep, inputs)
    if len(body) > max_chars:
        return None
    trimmed = {
        t: len(tiers[t]) - keep[t] for t in TRIMMABLE_TIERS if keep[t] < len(tiers[t])
    }
    return Rendered(body=body, trimmed=trimmed)


def _plan_dates(issues: Iterable[Issue], source: PermissionSource) -> dict[int, str]:
    """Return each plan-ready issue's validated date from its authenticated plan.

    A plan whose author's access cannot be looked up stays unknown and is
    left out, which renders as ``validated: unknown``.

    Args:
        issues: Issues to scan; only plan-ready ones not awaiting a
            recheck (the only ones the Plan-Ready lane lists) are read.
        source: Permission lookups used to authenticate each plan's author.

    Returns:
        Issue number mapped to its plan's ``YYYY-MM-DD`` creation date.
    """
    is_writer = WriterCheck(source)
    dates: dict[int, str] = {}
    for issue in issues:
        if PLAN_READY not in issue.labels or NEEDS_RECHECK in issue.labels:
            continue
        plan = authenticated_plan(issue.comments, is_writer).plan
        if plan is not None:
            dates[issue.number] = plan.created_at[:10]
    return dates


def gh_issue_edit(number: int, body: str) -> int:
    """Overwrite issue *number*'s body with *body* via ``gh issue edit``.

    Args:
        number: Issue number.
        body: New body, passed on stdin.

    Returns:
        ``gh``'s exit code; 1 when it timed out.
    """
    try:
        proc = subprocess.run(
            ["gh", "issue", "edit", str(number), "--body-file", "-"],
            input=body,
            text=True,
            capture_output=True,
            timeout=GH_LIST_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.exception(
            "gh issue edit #%d timed out after %ds", number, GH_LIST_TIMEOUT
        )
        return 1
    if proc.returncode != 0:
        logger.error("gh issue edit #%d failed: %s", number, proc.stderr.strip())
    return proc.returncode


@dataclass(frozen=True)
class RunOptions:
    """What the caller asked for on the command line."""

    inputs: IndexInputs
    dry_run: bool = False
    max_chars: int = BODY_LIMIT
    # None runs unconditionally. A number makes the run self-skip when the
    # Index is younger than that, so a caller fired on a frequent event —
    # every PR merge — refreshes it at most that often without deciding
    # anything itself.
    fresh_within_hours: int | None = None


class _RefusedError(Exception):
    """A guard stopped the run; carries the exit code and the line to print."""

    def __init__(self, code: int, message: str) -> None:
        """Record why the run stopped.

        Args:
            code: Exit code to return.
            message: Line to print.
        """
        super().__init__(message)
        self.code = code
        self.message = message


def _is_fresh(index: Issue, within_hours: int) -> bool:
    """Return whether the Index was rewritten inside *within_hours*.

    Read from the Index issue's own ``updated_at``, which the open-issue
    listing already carries — so the check costs no extra API call. An
    unparseable or missing timestamp reads as stale: rewriting the Index
    when it did not need it wastes a little work, while skipping one that
    did leaves a wrong Index standing.

    Args:
        index: The Index issue.
        within_hours: Hours under which the Index counts as fresh.

    Returns:
        True when the Index was updated less than *within_hours* ago.
    """
    try:
        updated = datetime.fromisoformat(index.updated_at)
    except ValueError:
        return False
    if updated.tzinfo is None:
        # A naive timestamp would raise TypeError on the subtraction below
        # and crash the run instead of failing toward stale.
        return False
    age_hours = (datetime.now(UTC) - updated).total_seconds() / 3600
    # A timestamp in the future would otherwise read as fresh forever.
    return 0 <= age_hours < within_hours


#: Comment opener marking a triage action (#986: staleness keys on the
#: last such action, not on any historical comment).
TRIAGE_PREFIX: Final[str] = "[forge-issue-triage]"

#: The stale-scan window, matching the prose selector it replaces.
STALE_DAYS: Final[int] = 180


def stale_candidates(
    source: BacklogSource, *, days: int = STALE_DAYS, now: datetime | None = None
) -> list[int] | None:
    """Return open issues due for the stale label, in listing order.

    #986: the prose selector (``updated:<cutoff``) let any triage comment
    reset the clock, so a genuinely stale issue could never re-acquire
    the label. Keying on the last triage *action* instead means a triage
    comment neither hides the issue nor re-fires it early: an issue is a
    candidate when its last human activity (creation or a non-triage
    comment) and its last triage action are both older than *days*.
    ``waiting-upstream`` issues are skipped, as the prose selector did.

    Body edits and label changes bump ``updatedAt`` invisibly to this
    listing — the same blind spot the prose selector had, in reverse;
    the listing is advisory and the triage agent keeps the judgment.
    One unparseable timestamp fails the whole scan closed (None), never
    a partial listing.

    Args:
        source: GitHub reads.
        days: Staleness window.
        now: Reference time (tests inject it).

    Returns:
        Candidate issue numbers, or None when the listing could not be
        read completely or a timestamp was unparseable.
    """
    issues = source.open_issues()
    if issues is None:
        return None
    reference = now or datetime.now(UTC)
    cutoff = reference - timedelta(days=days)
    candidates: list[int] = []
    try:
        for issue in issues:
            if WAITING_UPSTREAM in issue.labels:
                continue
            human = [
                parse_timestamp(c.created_at)
                for c in issue.comments
                if not c.body.lstrip().startswith(TRIAGE_PREFIX)
            ]
            triage = [
                parse_timestamp(c.created_at)
                for c in issue.comments
                if c.body.lstrip().startswith(TRIAGE_PREFIX)
            ]
            last_human = max([parse_timestamp(issue.created_at), *human])
            last_triage = max(triage) if triage else None
            if last_human < cutoff and (last_triage is None or last_triage < cutoff):
                candidates.append(issue.number)
    except ValueError:
        return None
    return candidates


def _locate_index(source: BacklogSource) -> tuple[Issue, list[Issue]]:
    """Return the Index issue and every other open issue.

    Args:
        source: GitHub reads.

    Returns:
        The Index issue itself (its ``updated_at`` feeds the staleness
        gate) and the remaining open issues.

    Raises:
        _RefusedError: When the listing is unreadable or short, or there is
            not exactly one open Index issue.
    """
    issues = source.open_issues()
    total = source.open_issue_count()
    if issues is None or total is None:
        raise _RefusedError(
            EXIT_UNREADABLE,
            "unknown: could not read the open issues from GitHub; "
            "the Index was not written",
        )
    if len(issues) != total:
        raise _RefusedError(
            EXIT_REFUSED,
            f"refused: the listing returned {len(issues)} of {total} open issues; "
            "the old Index is left standing — retry",
        )
    index = [i for i in issues if i.title == INDEX_TITLE]
    if len(index) != 1:
        found = ", ".join(f"#{i.number}" for i in index) or "none"
        raise _RefusedError(
            EXIT_REFUSED,
            f"refused: expected exactly one open issue titled {INDEX_TITLE!r}, "
            f"found {found} "
            "— create one with the forge-issue-triage `bootstrap` mode, "
            "or close the extras",
        )
    return index[0], [i for i in issues if i.number != index[0].number]


def _checked_render(
    listed: list[Issue], inputs: IndexInputs, max_chars: int
) -> Rendered:
    """Render the body, refusing one that is oversized or empty.

    Args:
        listed: Open issues to list, the Index issue excluded.
        inputs: Render inputs.
        max_chars: Body limit in characters.

    Returns:
        The rendered body and trimmed counts.

    Raises:
        _RefusedError: When tiers 1 and 2 alone exceed *max_chars*, or the
            body is empty.
    """
    rendered = render(listed, inputs, max_chars=max_chars)
    if rendered is None:
        raise _RefusedError(
            EXIT_REFUSED,
            f"refused: tiers 1\N{EN DASH}2 alone exceed {max_chars} characters; "
            "the old Index is left standing",
        )
    if not rendered.body.strip():
        raise _RefusedError(
            EXIT_REFUSED,
            "refused: the rendered body is empty; the old Index is left standing",
        )
    return rendered


def run(
    source: BacklogSource,
    options: RunOptions,
    write: Callable[[int, str], int] = gh_issue_edit,
) -> int:
    """Read the backlog, render the Index and write it when every guard passes.

    Args:
        source: GitHub reads.
        options: Render inputs, dry-run flag and size limit.
        write: Writes a body to an issue number; returns an exit code.

    Returns:
        0 written, 1 refused, 2 GitHub unreadable.
    """
    try:
        index, listed = _locate_index(source)
        if options.fresh_within_hours is not None and _is_fresh(
            index, options.fresh_within_hours
        ):
            emit(
                f"skipped: Index #{index.number} was updated less than "
                f"{options.fresh_within_hours}h ago"
            )
            return EXIT_OK
        inputs = replace(
            options.inputs,
            plan_dates={**_plan_dates(listed, source), **options.inputs.plan_dates},
            slug=options.inputs.slug or source.repo_slug(),
        )
        rendered = _checked_render(listed, inputs, options.max_chars)
    except _RefusedError as refusal:
        emit(refusal.message)
        return refusal.code
    size = f"{len(rendered.body)}/{options.max_chars}"
    trimmed = [f"trimmed: {tier} {n}" for tier, n in rendered.trimmed.items()]
    if options.dry_run:
        emit(rendered.body)
        emit("\n".join([f"chars: {size}", *trimmed]))
        return EXIT_OK
    if write(index.number, rendered.body) != 0:
        emit(f"refused: writing Index #{index.number} failed; see the error above")
        return EXIT_REFUSED
    emit(
        "\n".join(
            [
                f"wrote: Index #{index.number} — {len(listed)} issues, {size} chars",
                *trimmed,
            ]
        )
    )
    return EXIT_OK


def _lane_arg(value: str) -> Lane:
    """Argparse type for ``--lane LABEL=HEADING``.

    Args:
        value: Command-line text to parse.

    Returns:
        The parsed lane.
    """
    match = _PAIR_RE.match(value)
    if match is None:
        msg = f"expected LABEL=HEADING, got {value!r}"
        raise argparse.ArgumentTypeError(msg)
    return Lane(label=match[1].strip(), heading=match[2].strip())


def _build_parser() -> argparse.ArgumentParser:
    """Return the ``forge-backlog-index`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="forge-backlog-index",
        description="Render the 📋 Backlog Index from live GitHub data and write it "
        "(exit 0 written, 1 refused, 2 GitHub unreadable).",
    )
    parser.add_argument(
        "--lane",
        type=_lane_arg,
        action="append",
        default=[],
        metavar="LABEL=HEADING",
        help="Extra section for issues carrying LABEL; they leave the tier sections.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the body and its size; write nothing.",
    )
    parser.add_argument(
        "--if-stale-hours",
        type=int,
        metavar="H",
        help="Self-skip (exit 0) when the Index was updated less than H "
        "hours ago, so a caller on a frequent event refreshes it at most "
        "that often.",
    )
    parser.add_argument(
        "--stale-scan",
        action="store_true",
        help="Print stale-scan candidate issue numbers, one per line "
        "(print-only; writes nothing); exit 0 none, 1 candidates listed, "
        "2 unreadable listing or unparseable timestamp.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    source: BacklogSource | None = None,
    write: Callable[[int, str], int] = gh_issue_edit,
) -> int:
    """Run ``forge-backlog-index``.

    Args:
        argv: Argument vector (defaults to ``sys.argv``).
        source: GitHub reads; defaults to :class:`GhSource`.
        write: Index writer; defaults to :func:`gh_issue_edit`.

    Returns:
        0 written (or 0/1 with the ``--stale-scan`` listing: 0 no
        candidates, 1 candidates listed), 1 refused, 2 GitHub unreadable.
    """
    args = _build_parser().parse_args(argv)
    if source is None:
        require_cli("gh", caller="forge-backlog-index")
        source = GhSource()
    if args.stale_scan:
        candidates = stale_candidates(source)
        if candidates is None:
            emit(
                "unknown: the open-issue listing could not be read or a "
                "timestamp was unparseable"
            )
            return 2
        for number in candidates:
            emit(str(number))
        # 1 on candidates, matching the gate script and the plan-check
        # 0/1/2 convention (design review): candidates are findings.
        return 1 if candidates else 0
    options = RunOptions(
        inputs=IndexInputs(
            today=datetime.now(UTC).date().isoformat(),
            lanes=tuple(args.lane),
        ),
        dry_run=args.dry_run,
        fresh_within_hours=args.if_stale_hours,
    )
    return run(source, options, write)


if __name__ == "__main__":
    sys.exit(main())
