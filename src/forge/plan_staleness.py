"""forge-plan-check — mechanical premise and prerequisite checks for validated plans.

A plan validated for unattended execution describes the code as it stood
when it was approved. These checks ask, without judgment, whether that is
still true (FOUNDATION §14 "Plan-readiness pipeline"). The command line
lives in :mod:`forge.plan_check_cli`; the checks across a *set* of issues
or PRs (``tracks``, ``current``, ``merge-order``) in
:mod:`forge.plan_tracks`.

``prerequisites <issue>``
    Every ``Requires:`` entry — in the issue body and in its authenticated
    plan — must have *landed*: a merged PR, or a closed issue a merged PR
    closed. An issue closed as not planned, or closed by hand with no
    merged PR behind it, still blocks; ``Requires: nothing`` is satisfied.
``eligible <issue>``
    Whether the issue is plannable at all (FOUNDATION §14): the author
    has write access, or a write-access author posted a comment opening
    with the literal ``[endorsed]`` after the body's last edit. Exit 1
    means ineligible — a finding triage answers with
    ``needs-endorsement``, not an error.
``drift <issue> [--since ISO]``
    Lists merges on the base branch, since the authenticated plan was
    posted — or a newer write-access ``[sentinel] recheck cleared:``
    comment — (or *--since*), that touched a file the plan names. Merges
    that deliver the issue's own ``Requires:`` entries are expected and
    reported as notes, not drift. Refuses an issue labelled both
    ``blocked`` and ``plan-ready``.
``overlap <merged-pr>``
    Lists open issues with an authenticated plan whose files (the plan's,
    or the issue body's when the plan names none) include one the merged
    PR changed, skipping the issues that PR itself closes, and marks the
    ones carrying ``plan-ready``. Issues without a plan have nothing to
    re-plan: those naming a changed file are only counted, in one
    ``note:`` line.

Both ``drift`` and ``overlap`` take an issue's files from one rule
(:func:`plan_paths`): the authenticated plan's, or the issue body's only
when the plan names none — said in a ``note:`` line when it happens.
Both also classify each changed file (:func:`~forge.pr_delta.path_classifier`):
a generated artifact never counts (a ``note:``), a shared hub file
(:data:`~forge.pr_delta.HUB_PATHS` plus ``[tool.forge.plan_check].hub_paths``)
is listed — a ``weak:`` line in drift, a ``note:`` in overlap — but never
a finding; only other files are drift or overlap.

A plan comment counts only when it opens with one of
:data:`PLAN_MARKERS` and its author has write, maintain or admin access per
the ``collaborators/<login>/permission`` call; the newest such comment
wins. A candidate whose author's access cannot be looked up makes the
answer unknown — it might be the real plan. Every GitHub or JSON failure
is *unknown*, never clean. Output is plain lines a skill can relay:
GitHub-derived text is limited to numbers, dates and validated paths, or
fenced and capped. GitHub reads live in :mod:`forge.plan_staleness_gh`.

Exit codes (every subcommand):
    0  clean
    1  finding — an unmet prerequisite, an ineligible issue, drift, an
       overlapping issue or PR, a conflicting PR, or a PR count past the
       merge-order cap
    2  unknown or refused — a GitHub/JSON failure, an unparseable or
       missing ``Requires:`` line, a plan author whose access cannot be
       checked, no named files, both labels present, an unresolvable or
       unfetchable base ref, a PR that is not merged, or a merge probe
       git could not answer
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Protocol

from forge.git_utils import run_git, wrap_in_code_fence
from forge.plan_staleness_gh import WRITE_PERMISSIONS
from forge.pr_delta import ISSUE_REF_RE, path_classifier, strip_fences
from forge.text_clip import truncate


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

    from forge.plan_staleness_gh import Comment, Issue, MergedPR, OpenPR, RefStatus
    from forge.pr_delta import PathClass


logger = logging.getLogger(__name__)

PLAN_MARKER: Final[str] = "[forge-issue-triage] plan-validated:"
#: The pre-v14 spelling, from before shipped agents gained their prefix.
#: Read but never written: payloads posted under it are sitting on open
#: issues, and dropping it would orphan them — a validated plan would go
#: unfound while its ``plan-ready`` label still invited execution.
#: Transitional by intent. Retire it once no open issue carries one; the
#: check is a search for the literal, not a date.
LEGACY_PLAN_MARKER: Final[str] = "[issue-triage] plan-validated:"
#: Every spelling a reader accepts, newest first. ``str.startswith``
#: takes a tuple, so each matcher stays a single call.
PLAN_MARKERS: Final[tuple[str, ...]] = (PLAN_MARKER, LEGACY_PLAN_MARKER)
# A write-access comment opening with this moves the drift window's start:
# the sentinel read every merge before it and found the planned logic intact.
RECHECK_CLEARED_MARKER: Final[str] = "[sentinel] recheck cleared:"
#: The frozen claim marker: ``[sentinel] taken up — branch <name>, <date>``.
#: A write-access comment opening with this holds the issue for the branch
#: that posted it, until a later PR-opened marker retires it.
TAKEN_UP_MARKER: Final[str] = "[sentinel] taken up"
#: The marker that retires a claim: ``[sentinel] PR #N opened``.
PR_OPENED_MARKER: Final[str] = "[sentinel] PR #"
# Prefix of a drift line naming a merge that changed only shared files.
WEAK_PREFIX: Final[str] = "weak:"
# Word marking a drift note for a merge that changed only generated files.
# Paths never hold spaces, so the spaced form cannot come from a path.
REGENERATED_WORD: Final[str] = " regenerated "
PLAN_READY: Final[str] = "plan-ready"
BLOCKED: Final[str] = "blocked"

#: The literal comment opener that endorses an outside issue for planning
#: (FOUNDATION §14); only a write-access author's counts, and only when
#: posted after the body's last edit.
ENDORSED_MARKER: Final[str] = "[endorsed]"

#: The one pinned issue whose body the triage agent owns (FOUNDATION §14).
#: Shared because readers on both sides need it: the renderer must exclude
#: the Index from its own body, and a ranking must never offer it as work.
INDEX_TITLE: Final[str] = "\U0001f4cb Backlog Index"

NEEDS_ENDORSEMENT: Final[str] = "needs-endorsement"
WAITING_UPSTREAM: Final[str] = "waiting-upstream"
NEEDS_DISCUSSION: Final[str] = "needs-discussion"

#: FOUNDATION §14's blocking state labels other than ``blocked``, which
#: carries its own prerequisite check and its own wording. Each says the
#: work cannot start yet for a reason no ranking can resolve: nobody
#: eligible authored it, an external release is awaited, or the team has
#: still to decide. A ranking that offered one as the next task would send
#: somebody at work that is gated, so these gate it exactly as ``blocked``
#: does.
#:
#: This is a ranking filter, never a trust boundary. ``needs-endorsement``
#: gates an issue only once triage has applied it; the authorship check
#: itself is the ``collaborators/<login>/permission`` call and the
#: ``[endorsed]`` marker that ``/forge-plan-issue`` makes. An unlabelled
#: outside issue still ranks, so nothing may treat this set as the gate on
#: who may have work planned.
GATED_LABELS: Final[frozenset[str]] = frozenset(
    {NEEDS_ENDORSEMENT, WAITING_UPSTREAM, NEEDS_DISCUSSION}
)

#: The canonical tier labels, most urgent first. FOUNDATION §14 fixes this
#: order, so every reader that ranks or groups by tier derives it from here
#: rather than restating it: two copies can disagree, and the one a reader
#: happens to load would silently decide the backlog's order.
TIER_LABELS: Final[tuple[str, ...]] = (
    "tier-1-critical",
    "tier-2-high",
    "tier-3-standard",
    "tier-4-low",
)

EXIT_CLEAN: Final[int] = 0
EXIT_FINDING: Final[int] = 1
EXIT_UNKNOWN: Final[int] = 2

# Longest stretch of issue text echoed back (inside a fence).
ECHO_CAP: Final[int] = 200

# A `Requires:` line at the start of a line (after list/quote/bold markers),
# or opening a bold span mid-line — the form recorded plans use. A
# mention inside backticks ("the `Requires:` line") matches neither.
_REQUIRES_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:^[\s>*\-]*|\*\*)Requires:(?P<rest>.*)$"
)
_PAREN_RE: Final[re.Pattern[str]] = re.compile(r"\([^()]*\)")
# What may sit between references without making the entry unparseable.
_FILLER_RE: Final[re.Pattern[str]] = re.compile(
    r"[,;&.+]|\b(?:and|plus|merged)\b", re.IGNORECASE
)
_NOTHING_RE: Final[re.Pattern[str]] = re.compile(r"^(?:nothing|none)$", re.IGNORECASE)

# Path extraction: split on whitespace and markdown punctuation, then keep
# tokens shaped like a repo-relative file. `<` and `>` stay inside tokens so
# a placeholder path (`changelog.d/<slug>.md`) is discarded whole rather
# than leaving a fragment that looks like a file.
_TOKEN_SPLIT_RE: Final[re.Pattern[str]] = re.compile(r"[\s`()\[\]\"'|,;]+")
_LINE_SUFFIX_RE: Final[re.Pattern[str]] = re.compile(r":\d+(?::\d+)?$")
_FILE_RE: Final[re.Pattern[str]] = re.compile(
    r"[A-Za-z0-9_.][A-Za-z0-9_.\-/]*\.[A-Za-z0-9]{1,10}"
)
# Extensions that make a slash-free token a file (`pyproject.toml`), not
# prose ("e.g.") or a dotted module name.
_BARE_FILE_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {"md", "py", "toml", "yml", "yaml", "json", "sh", "cfg", "txt", "ini", "lock"}
)
_LOGIN_RE: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_PR_SUBJECT_RE: Final[re.Pattern[str]] = re.compile(
    r"\(#(\d{1,7})\)\s*$|^Merge pull request #(\d{1,7})\b"
)


@dataclass(frozen=True)
class Merge:
    """One first-parent commit on the base branch touching named paths."""

    sha: str
    date: datetime
    pr: int | None
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Requires:
    """The ``Requires:`` entries parsed out of one or more texts."""

    found: bool
    refs: tuple[int, ...]
    unparsed: tuple[str, ...]


@dataclass(frozen=True)
class PlanLookup:
    """The outcome of looking for an issue's authenticated plan.

    ``unresolved`` is the id of a plan-marker comment, newer than any
    confirmed plan, whose author's access could not be looked up — while
    it is set the plan is unknown. ``ignored`` lists comments skipped
    because their authors confirmedly lack write access.
    """

    plan: Comment | None
    unresolved: int | None = None
    ignored: tuple[int, ...] = ()


class PermissionSource(Protocol):
    """The one read :class:`WriterCheck` needs."""

    def permission(self, login: str) -> str | None:
        """Return *login*'s permission on the repo (``admin``, ``write``, ...).

        Args:
            login: GitHub login to look up.

        Returns:
            The permission name, or None when it could not be read.
        """


class GitHubSource(Protocol):
    """The GitHub reads the checks perform; every method returns None on failure."""

    def issue(self, number: int) -> Issue | None:
        """Return issue *number* (body, labels, creation time).

        Args:
            number: Issue or pull-request number.

        Returns:
            The issue, or None when it could not be read.
        """

    def comments(self, number: int) -> list[Comment] | None:
        """Return every comment on issue *number*, an empty list when none.

        Args:
            number: Issue or pull-request number.

        Returns:
            The comments, or None when they could not be read.
        """

    def permission(self, login: str) -> str | None:
        """Return *login*'s permission on the repo (``admin``, ``write``, ...).

        Args:
            login: GitHub login to look up.

        Returns:
            The permission name, or None when it could not be read.
        """

    def last_edited_at(self, number: int) -> str | None:
        """Return issue *number*'s last body-edit time.

        Args:
            number: Issue number.

        Returns:
            The ISO-8601 timestamp, ``""`` when the body was never edited,
            or None when the read failed.
        """

    def ref_status(self, number: int) -> RefStatus | None:
        """Return the landing status of issue-or-PR *number*.

        Args:
            number: Issue or pull-request number.

        Returns:
            The status, or None when it could not be read.
        """

    def pull_request(self, number: int) -> MergedPR | None:
        """Return PR *number*'s merge state, changed files and closed issues.

        Args:
            number: Issue or pull-request number.

        Returns:
            The merged-PR record, or None when it could not be read.
        """

    def open_issues(self) -> list[Issue] | None:
        """Return every open issue, comments included.

        Returns:
            Every open issue with its full comment list, or None when the
            listing could not be read completely.
        """

    def open_pull_requests(self) -> list[OpenPR] | None:
        """Return every open PR with its head, base, changed files and closed issues.

        Returns:
            Every open PR, or None when the listing could not be read
            completely.
        """


@dataclass
class Report:
    """Lines to emit plus the counts that decide the exit code."""

    lines: list[str] = field(default_factory=list)
    findings: int = 0
    unknowns: int = 0

    def note(self, line: str) -> None:
        """Record an informational *line*.

        Args:
            line: Text to emit.
        """
        self.lines.append(line)

    def finding(self, line: str) -> None:
        """Record a finding *line*.

        Args:
            line: Text to emit.
        """
        self.findings += 1
        self.lines.append(line)

    def unknown(self, line: str) -> None:
        """Record an unknown-or-refused *line*.

        Args:
            line: Text to emit.
        """
        self.unknowns += 1
        self.lines.append(line)

    def absorb(self, other: Report) -> None:
        """Append *other*'s lines and add its counts to this report's.

        Args:
            other: A report produced for one part of this check.
        """
        self.lines.extend(other.lines)
        self.findings += other.findings
        self.unknowns += other.unknowns

    @property
    def exit_code(self) -> int:
        """Return 2 on any unknown, else 1 on any finding, else 0."""
        if self.unknowns:
            return EXIT_UNKNOWN
        return EXIT_FINDING if self.findings else EXIT_CLEAN

    def render(self) -> str:
        """Return the report lines followed by one verdict line.

        Returns:
            The text to print.
        """
        verdict = {EXIT_CLEAN: "clean", EXIT_FINDING: "finding"}.get(
            self.exit_code, "unknown"
        )
        return "\n".join([*self.lines, f"verdict: {verdict}"])


# --------------------------------------------------------------------------
# Pure parsing and decisions
# --------------------------------------------------------------------------


def _requires_rest(line: str) -> str | None:
    """Return the text after a ``Requires:`` marker on *line*, or None.

    Args:
        line: One line of issue text.

    Returns:
        The text following the marker, or None when there is no marker.
    """
    match = _REQUIRES_RE.search(line)
    if match is None:
        return None
    return match.group("rest").lstrip("*").split("**")[0].replace("`", "")


# A line starting a new markdown block (heading, list, quote, fence,
# comment) ends a soft-wrapped Requires: paragraph — and so does a
# recorder field label (Bump:, track:), which the plan payload writes on
# the line right after Requires:.
_BLOCK_START_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s{0,3}(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>|```|<!--|Bump\s*:|track\s*:)"
)


def _is_requires_continuation(line: str) -> bool:
    """Return whether *line* continues a soft-wrapped ``Requires:`` line.

    Args:
        line: One line of issue text.

    Returns:
        ``True`` when the line is non-blank, starts no new block or
        recorder field, and is not itself a ``Requires:`` line.
    """
    if not line.strip() or _requires_rest(line) is not None:
        return False
    return _BLOCK_START_RE.match(line) is None


def parse_requires(texts: Iterable[str]) -> Requires:
    """Parse every ``Requires:`` line in *texts*, soft-wraps included.

    An entry is understood when, once parentheticals and connecting words
    are removed, only ``#N`` / ``PR #N`` references — or a lone
    ``nothing`` — remain. A ``Requires:`` header soft-wrapped onto
    following paragraph lines is joined first (markdown renders the wrap
    as one paragraph), so a wrapped reference is not silently dropped.
    Anything else is kept verbatim as unparsed, so the caller fails closed
    on a prerequisite it cannot check.

    Args:
        texts: Markdown bodies to scan (issue body, plan payload).

    Returns:
        Whether any line was found, the referenced numbers in order, and
        the entries that could not be parsed.
    """
    found = False
    refs: list[int] = []
    unparsed: list[str] = []
    for text in texts:
        lines = strip_fences(text.splitlines())
        i = 0
        while i < len(lines):
            rest = _requires_rest(lines[i])
            i += 1
            if rest is None:
                continue
            parts = [rest]
            while i < len(lines) and _is_requires_continuation(lines[i]):
                parts.append(lines[i].strip())
                i += 1
            rest = " ".join(parts)
            found = True
            stripped = _PAREN_RE.sub(" ", rest)
            numbers = [int(n) for n in ISSUE_REF_RE.findall(stripped)]
            residue = _FILLER_RE.sub(" ", ISSUE_REF_RE.sub(" ", stripped)).strip()
            if numbers and not residue:
                refs.extend(n for n in numbers if n not in refs)
            elif not numbers and _NOTHING_RE.match(residue):
                continue
            else:
                unparsed.append(rest.strip())
    return Requires(found=found, refs=tuple(refs), unparsed=tuple(unparsed))


def prerequisite_verdict(status: RefStatus) -> tuple[bool, str]:
    """Decide whether one prerequisite has landed.

    The question is whether the work merged, not whether the issue
    closed: an issue closed as not planned, or closed with no merged PR
    behind it, still blocks.

    Args:
        status: GitHub's report on the referenced issue or PR.

    Returns:
        ``(satisfied, reason)``.
    """
    if status.is_pr:
        if status.merged:
            return True, "merged PR"
        return False, f"PR not merged ({status.state.lower()})"
    if status.state == "OPEN":
        return False, "issue still open"
    if status.state_reason == "NOT_PLANNED":
        return False, "issue closed as not planned"
    if status.merged:
        return True, "issue closed by a merged PR"
    return False, "issue closed without a merged PR"


def delivering_prs(statuses: Mapping[int, RefStatus]) -> dict[int, int]:
    """Map each merged PR that delivered a prerequisite to that prerequisite.

    A prerequisite closed as not planned delivered nothing, whatever PR is
    linked to it.

    Args:
        statuses: Prerequisite number to its status.

    Returns:
        Merged PR number to the prerequisite number it delivered.
    """
    delivered: dict[int, int] = {}
    for ref, status in statuses.items():
        if not prerequisite_verdict(status)[0]:
            continue
        for pr in status.landed_by:
            delivered.setdefault(pr, ref)
    return delivered


def capped_echo(text: str) -> str:
    """Return *text* fenced and capped at :data:`ECHO_CAP` characters.

    Args:
        text: Issue-derived text to show.

    Returns:
        A fenced block, ending in ``…[truncated]`` when cut.
    """
    return wrap_in_code_fence(truncate(text, ECHO_CAP, suffix=" …[truncated]"))


def is_safe_path(path: str) -> bool:
    """Return whether *path* may be handed to git as a repo-relative pathspec.

    Paths come from issue text anyone can write, so they are data: an
    absolute path, a ``..`` component, a leading ``-`` (an option to git),
    a URL or a home-relative path is refused outright.

    Args:
        path: Candidate path.

    Returns:
        ``True`` only for a plain repo-relative path.
    """
    if not path or path[0] in "/-~" or "\\" in path or ":" in path:
        return False
    if "\x00" in path:
        return False
    return ".." not in path.split("/")


def named_paths(text: str) -> list[str]:
    """Return the repo-relative file paths *text* names, outside code fences.

    Args:
        text: Markdown body.

    Returns:
        Paths in first-appearance order, without duplicates.
    """
    paths: list[str] = []
    for line in strip_fences(text.splitlines()):
        for raw in _TOKEN_SPLIT_RE.split(line):
            token = _LINE_SUFFIX_RE.sub("", raw.strip("*").rstrip(".:!?"))
            if not (_FILE_RE.fullmatch(token) and is_safe_path(token)):
                continue
            extension = token.rsplit(".", 1)[-1].lower()
            if "/" not in token and extension not in _BARE_FILE_EXTENSIONS:
                continue
            if token not in paths:
                paths.append(token)
    return paths


def authenticated_comment(
    comments: Iterable[Comment],
    is_writer: Callable[[str], bool | None],
    marker: str | tuple[str, ...],
) -> PlanLookup:
    """Find the newest comment opening with *marker* whose author has write access.

    Anyone can type a marker, so a candidate from a confirmed non-writer
    is skipped — never trusted, never a veto. A candidate whose author's
    access cannot be looked up stops the search: it may be the real one,
    so the answer is unknown rather than an older or absent comment.

    Args:
        comments: The issue's or PR's comments.
        is_writer: Tri-state permission predicate for a login (``None``
            when the lookup failed).
        marker: Text the comment body must open with, or a tuple of
            accepted spellings when a marker is mid-rename.

    Returns:
        The lookup outcome; its ``plan`` field holds the comment found.
    """
    candidates = sorted(
        (c for c in comments if c.body.lstrip().startswith(marker)),
        key=lambda c: c.created_at,
        reverse=True,
    )
    ignored: list[int] = []
    for comment in candidates:
        verdict = is_writer(comment.author)
        if verdict is None:
            return PlanLookup(None, unresolved=comment.id, ignored=tuple(ignored))
        if verdict:
            return PlanLookup(comment, ignored=tuple(ignored))
        ignored.append(comment.id)
    return PlanLookup(None, ignored=tuple(ignored))


def authenticated_plan(
    comments: Iterable[Comment], is_writer: Callable[[str], bool | None]
) -> PlanLookup:
    """Find the newest plan comment whose author has write access.

    Accepts every spelling in :data:`PLAN_MARKERS`, so a payload posted
    before the marker was renamed is still found.

    Args:
        comments: The issue's comments.
        is_writer: Tri-state permission predicate for a login (``None``
            when the lookup failed).

    Returns:
        The lookup outcome (see :func:`authenticated_comment`).
    """
    return authenticated_comment(comments, is_writer, PLAN_MARKERS)


def plan_paths(plan: Comment | None, body: str) -> tuple[list[str], bool]:
    """Return the files the plan names, falling back to the issue body's.

    The one path rule ``drift`` and ``overlap`` share.

    Args:
        plan: The authenticated plan comment, if any.
        body: The issue body.

    Returns:
        ``(paths, from_body)``; *paths* is empty when neither text names
        any file, and *from_body* says the body supplied them.
    """
    if plan is not None and (paths := named_paths(plan.body)):
        return paths, False
    body_paths = named_paths(body)
    return body_paths, bool(body_paths)


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, reading a naive one as UTC.

    Args:
        value: Timestamp text (``Z`` suffix accepted).

    Returns:
        A timezone-aware datetime.

    Raises:
        ValueError: When *value* is not ISO-8601.
    """
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_merge_log(raw: str) -> list[Merge]:
    """Parse ``git log --name-only -z --format=%x1e%H%x1f%cI%x1f%s`` output.

    ``-z`` is what makes a name exact: without it git C-quotes a path
    holding non-ASCII bytes or a newline, so it never equals the plan's
    path and a merge that touched it reads as no drift. Each record is
    the header, a NUL, a newline, then NUL-terminated names.

    Args:
        raw: The log output.

    Returns:
        One :class:`Merge` per commit, newest first.
    """
    merges: list[Merge] = []
    for record in raw.split("\x1e"):
        header, _, names = record.partition("\0")
        if not header.strip():
            continue
        sha, date, subject = ([*header.strip().split("\x1f"), "", ""])[:3]
        match = _PR_SUBJECT_RE.search(subject)
        pr = int(match.group(1) or match.group(2)) if match else None
        when = parse_timestamp(date).astimezone(UTC)
        files = tuple(name for name in names.removeprefix("\n").split("\0") if name)
        merges.append(Merge(sha, when, pr, files))
    return merges


# --------------------------------------------------------------------------
# The three checks
# --------------------------------------------------------------------------


class WriterCheck:
    """Tri-state write-access predicate over a :class:`PermissionSource`, cached."""

    def __init__(self, source: PermissionSource) -> None:
        """Bind the predicate to *source*.

        Args:
            source: Where permission lookups go.
        """
        self._source = source
        self._cache: dict[str, bool | None] = {}

    def __call__(self, login: str) -> bool | None:
        """Return whether *login* has write, maintain or admin access.

        A login that is not a plain GitHub username is confirmedly not a
        writer (no lookup is made). A lookup that fails is unknown, never
        "no access": a failure must not quietly demote the real plan.

        Args:
            login: GitHub login.

        Returns:
            ``True`` for write-level access, ``False`` for any lesser
            permission or a malformed login, ``None`` when the lookup failed.
        """
        if login not in self._cache:
            if _LOGIN_RE.fullmatch(login) is None:
                self._cache[login] = False
            else:
                permission = self._source.permission(login)
                self._cache[login] = (
                    None if permission is None else permission in WRITE_PERMISSIONS
                )
        return self._cache[login]


def record_lookup(
    lookup: PlanLookup, number: int, report: Report, *, kind: str = "plan"
) -> bool:
    """Write a comment lookup's notes into *report*; ``False`` when it is unknown.

    Args:
        lookup: The lookup outcome.
        number: Issue number.
        report: Report to write into.
        kind: What the looked-up comment is, as the lines name it.

    Returns:
        Whether the lookup is usable.
    """
    for comment_id in lookup.ignored:
        report.note(
            f"note: ignored {kind} comment {comment_id} on #{number}; "
            "its author lacks write access"
        )
    if lookup.unresolved is not None:
        report.unknown(
            f"unknown: could not check the access of {kind} comment "
            f"{lookup.unresolved}'s author on #{number}"
        )
        return False
    return True


def issue_and_plan(
    source: GitHubSource, number: int, report: Report
) -> tuple[Issue, Comment | None] | None:
    """Fetch issue *number* and its authenticated plan, recording failures.

    Args:
        source: GitHub reader to query.
        number: Issue or pull-request number.
        report: Report that receives an unknown line on failure.

    Returns:
        The issue, carrying its comments, and its authenticated plan
        comment (None when absent), or None when the issue or its plan
        could not be determined.
    """
    issue = source.issue(number)
    comments = source.comments(number) if issue is not None else None
    if issue is None or comments is None:
        report.unknown(f"unknown: could not read issue #{number} from GitHub")
        return None
    lookup = authenticated_plan(comments, WriterCheck(source))
    if not record_lookup(lookup, number, report):
        return None
    if lookup.plan is None:
        report.note(f"plan: no authenticated plan-validated comment on #{number}")
    else:
        report.note(f"plan: comment {lookup.plan.id} posted {lookup.plan.created_at}")
    return replace(issue, comments=tuple(comments)), lookup.plan


def _requires_texts(issue: Issue, plan: Comment | None) -> list[str]:
    """Return the texts whose ``Requires:`` lines count: body, then plan.

    Args:
        issue: The issue.
        plan: Its authenticated plan, if any.

    Returns:
        The texts to parse.
    """
    return [issue.body] + ([plan.body] if plan is not None else [])


def _statuses(
    source: GitHubSource, refs: Iterable[int], report: Report
) -> dict[int, RefStatus]:
    """Look up each prerequisite, recording an unknown line per failure.

    Args:
        source: GitHub reads.
        refs: Prerequisite numbers.
        report: Report that receives the failures.

    Returns:
        The statuses that could be read.
    """
    statuses: dict[int, RefStatus] = {}
    for ref in refs:
        status = source.ref_status(ref)
        if status is None:
            report.unknown(f"unknown: could not read #{ref} from GitHub")
        else:
            statuses[ref] = status
    return statuses


def check_prerequisites(source: GitHubSource, number: int) -> Report:
    """Check that every prerequisite of issue *number* has landed.

    Args:
        source: GitHub reads.
        number: Issue number.

    Returns:
        The report; a finding per unmet prerequisite.
    """
    report = Report()
    fetched = issue_and_plan(source, number, report)
    if fetched is None:
        return report
    issue, plan = fetched
    if BLOCKED in issue.labels and PLAN_READY in issue.labels:
        report.note(
            f"note: #{number} carries both blocked and plan-ready; drift refuses it"
        )
    requires = parse_requires(_requires_texts(issue, plan))
    if not requires.found:
        report.unknown(
            f"unknown: #{number} has no Requires: line; add one "
            "(Requires: nothing, or the PR or issue it waits on)"
        )
    for entry in requires.unparsed:
        report.unknown("unknown: a Requires: entry could not be parsed:")
        report.note(capped_echo(entry))
    if requires.found and not requires.refs and not requires.unparsed:
        report.note("prerequisite: Requires: nothing")
    for ref, status in _statuses(source, requires.refs, report).items():
        satisfied, reason = prerequisite_verdict(status)
        if satisfied:
            report.note(f"prerequisite: #{ref} landed — {reason}")
        else:
            report.finding(f"blocked: #{ref} — {reason}")
    return report


def _eligibility_author(
    source: GitHubSource, number: int, issue: Issue, report: Report
) -> WriterCheck | None:
    """Check the issue author's write access, recording the verdict line.

    A writer author makes the issue eligible outright; an unreadable
    permission makes it unknown. Both conclude the check, so None comes
    back and *report* holds the line — the caller exits without further
    reads.

    Args:
        source: GitHub reads.
        number: Issue number.
        issue: The issue, already read.
        report: Report that receives the verdict line.

    Returns:
        The writer predicate to continue with, or None when the author
        check already concluded the eligibility verdict.
    """
    is_writer = WriterCheck(source)
    author_verdict = is_writer(issue.author)
    if author_verdict is None:
        report.unknown(
            f"unknown: #{number} author @{issue.author} permission unreadable"
        )
        return None
    if author_verdict:
        report.note(f"eligible: #{number} author @{issue.author} has write access")
        return None
    return is_writer


def _endorsement_verdict(
    report: Report,
    number: int,
    comment: Comment | None,
    edited: str,
    created_at: str,
) -> Report:
    """Record the endorsement-versus-last-edit verdict into *report*.

    Args:
        report: Report that receives the verdict line.
        number: Issue number.
        comment: The authenticated endorsement comment, if any.
        edited: Last body-edit timestamp, ``""`` when never edited.
        created_at: Issue creation timestamp, the never-edited fallback.

    Returns:
        The report, for the caller's single exit.
    """
    if comment is None:
        report.finding(f"ineligible: #{number} no write-access [endorsed] comment")
        return report
    effective_edit = edited or created_at
    try:
        endorsed_after = parse_timestamp(comment.created_at) > parse_timestamp(
            effective_edit
        )
    except ValueError:
        report.unknown(f"unknown: #{number} has an unparseable timestamp")
        return report
    if endorsed_after:
        report.note(
            f"eligible: #{number} endorsed by @{comment.author} after last edit"
        )
    else:
        report.finding(
            f"ineligible: #{number} endorsement predates the body's last edit"
        )
    return report


def check_eligibility(source: GitHubSource, number: int) -> Report:
    """Check whether issue *number* is plannable under FOUNDATION §14.

    Eligible when the author has write access, or a write-access author
    posted a comment opening with the literal :data:`ENDORSED_MARKER`
    after the body's last edit. A body never edited falls back to its
    creation time, which every comment postdates. Every read fails
    closed: a failed lookup is unknown, never a verdict — an
    unresolvable endorsement author makes the answer unknown even when
    an older confirmed endorsement exists.

    Args:
        source: GitHub reads.
        number: Issue number.

    Returns:
        The report; exit 0 eligible, 1 ineligible (a finding — triage
        labels such issues ``needs-endorsement``), 2 unknown.
    """
    report = Report()
    issue = source.issue(number)
    if issue is None:
        report.unknown(f"unknown: #{number} could not be read")
        return report
    is_writer = _eligibility_author(source, number, issue, report)
    if is_writer is None:
        return report
    comments = source.comments(number)
    if comments is None:
        report.unknown(f"unknown: #{number} comments could not be read")
        return report
    lookup = authenticated_comment(comments, is_writer, ENDORSED_MARKER)
    if lookup.unresolved is not None:
        report.unknown(
            f"unknown: #{number} endorsement comment {lookup.unresolved} "
            "author unreadable"
        )
        return report
    if lookup.plan is None:
        # No endorsement comment: the verdict cannot depend on lastEditedAt,
        # so do not read it — a failed read here would turn a determinate
        # ineligible into an unknown (design review).
        edited = ""
    else:
        last_edited = source.last_edited_at(number)
        if last_edited is None:
            report.unknown(f"unknown: #{number} lastEditedAt could not be read")
            return report
        edited = last_edited
    return _endorsement_verdict(report, number, lookup.plan, edited, issue.created_at)


@dataclass(frozen=True)
class ClaimScan:
    """The sentinel-marker scan of one issue's comments, trust rule applied.

    ``claims`` and ``opened`` hold the write-access ``[sentinel] taken up``
    and ``[sentinel] PR #N opened`` markers, oldest first. ``ignored`` lists
    stranger marker comments skipped for lack of write access; ``unresolved``
    is the id of a marker whose author's access could not be looked up —
    while it is set the scan is unknown, never free.
    """

    claims: tuple[Comment, ...]
    opened: tuple[Comment, ...]
    ignored: tuple[int, ...]
    unresolved: int | None

    @property
    def active_ids(self) -> frozenset[int]:
        """Return the ids of claims no later PR-opened marker retires."""
        return frozenset(
            c.id
            for c in self.claims
            if not any(o.created_at >= c.created_at for o in self.opened)
        )


def scan_claims(
    comments: Sequence[Comment],
    is_writer: Callable[[str], bool | None],
) -> ClaimScan:
    """Split *comments*' sentinel markers into trusted buckets.

    Only write-access markers count; a marker whose author's access cannot
    be looked up sets ``unresolved`` and stops the scan, so the outcome is
    unknown rather than free.

    Args:
        comments: The issue's comments, in any order.
        is_writer: Tri-state write-access predicate for a login.

    Returns:
        The scan of the trusted markers.
    """
    claims: list[Comment] = []
    opened: list[Comment] = []
    ignored: list[int] = []
    unresolved: int | None = None
    for comment in sorted(comments, key=lambda c: c.created_at):
        body = comment.body.lstrip()
        if body.startswith(TAKEN_UP_MARKER):
            bucket = claims
        elif body.startswith(PR_OPENED_MARKER):
            bucket = opened
        else:
            continue
        verdict = is_writer(comment.author)
        if verdict is None:
            unresolved = comment.id
            break
        if not verdict:
            ignored.append(comment.id)
            continue
        bucket.append(comment)
    return ClaimScan(tuple(claims), tuple(opened), tuple(ignored), unresolved)


#: The frozen taken-up body's tail: ``— branch <name>, <date>``.
_TAKEN_UP_DETAIL_RE: Final[re.Pattern[str]] = re.compile(
    r"branch (?P<branch>\S+), (?P<date>\d{4}-\d{2}-\d{2})"
)


def claim_detail(comment: Comment) -> tuple[str, str]:
    """Return the ``(branch, date)`` parsed out of a taken-up marker's body.

    Args:
        comment: A ``[sentinel] taken up`` comment.

    Returns:
        The branch name and date; empty strings when the body does not
        carry the frozen ``— branch <name>, <date>`` tail.
    """
    match = _TAKEN_UP_DETAIL_RE.search(comment.body)
    if match is None:
        return "", ""
    return match.group("branch"), match.group("date")


def check_claim(source: GitHubSource, number: int) -> Report:
    """Read issue *number*'s claim state: is it free for a session to take?

    A write-access ``[sentinel] taken up`` comment with no later
    write-access ``[sentinel] PR #N opened`` marker means another
    session holds the issue — a finding. A claim retired by a later
    PR-opened marker is reported as stale, never auto-cleared. Stranger
    comments are ignored; one whose author's access cannot be looked up
    makes the state unknown rather than free.

    Args:
        source: GitHub reads.
        number: Issue number.

    Returns:
        The report; a ``claimed:`` finding per active claim.
    """
    report = Report()
    issue = source.issue(number)
    comments = source.comments(number) if issue is not None else None
    if issue is None or comments is None:
        report.unknown(f"unknown: could not read issue #{number} from GitHub")
        return report
    report.note(f"issue: #{number} {issue.state}")
    scan = scan_claims(comments, WriterCheck(source))
    if scan.unresolved is not None:
        report.unknown(
            f"unknown: could not check the access of comment "
            f"{scan.unresolved} on #{number}"
        )
        return report
    for comment_id in scan.ignored:
        report.note(
            f"note: ignored marker comment {comment_id} on #{number}; "
            "its author lacks write access"
        )
    active_ids = scan.active_ids
    for claim in scan.claims:
        if claim.id in active_ids:
            report.finding(
                f"claimed: #{number} taken up by {claim.author} "
                f"on {claim.created_at[:10]} — in execution"
            )
        else:
            report.note(
                f"stale claim: comment {claim.id} by {claim.author} is retired "
                "by a later PR-opened marker; reported, never auto-cleared"
            )
    if not scan.claims:
        report.note(f"claim: #{number} is unclaimed")
    return report


def _recheck_start(
    issue: Issue,
    plan_time: datetime,
    is_writer: Callable[[str], bool | None],
    report: Report,
) -> datetime | None:
    """Return the drift window's start: the plan, or a newer recheck clearance.

    A write-access comment opening with :data:`RECHECK_CLEARED_MARKER`
    records that the sentinel read every merge before it beside the plan,
    so those merges no longer count. Stranger comments are ignored; one
    whose author's access cannot be looked up makes the start unknown.

    Args:
        issue: The issue, carrying its comments.
        plan_time: When the authenticated plan was posted.
        is_writer: Tri-state permission predicate for a login.
        report: Report that receives notes and unknowns.

    Returns:
        The later of *plan_time* and the newest clearance, or None when
        the start is unknown.
    """
    lookup = authenticated_comment(issue.comments, is_writer, RECHECK_CLEARED_MARKER)
    if not record_lookup(lookup, issue.number, report, kind="recheck-cleared"):
        return None
    cleared = lookup.plan
    if cleared is None:
        return plan_time
    try:
        cleared_time = parse_timestamp(cleared.created_at)
    except ValueError:
        report.unknown(
            f"unknown: recheck-cleared comment {cleared.id} on #{issue.number} "
            "has an unreadable time"
        )
        return None
    if cleared_time <= plan_time:
        return plan_time
    report.note(
        f"note: recheck cleared by comment {cleared.id} posted "
        f"{cleared.created_at}; window starts there"
    )
    return cleared_time


def _drift_window(
    issue: Issue,
    plan: Comment | None,
    since: datetime | None,
    report: Report,
    is_writer: Callable[[str], bool | None],
) -> tuple[list[str], datetime] | None:
    """Return the paths and cut-off drift checks, or None after a refusal.

    Args:
        issue: The issue.
        plan: Its authenticated plan, if any.
        since: Caller's cut-off, or None for the plan's post time (moved
            later by a newer recheck clearance).
        report: Report that receives refusals and notes.
        is_writer: Tri-state permission predicate for recheck-clearance
            authors.

    Returns:
        ``(paths, cut-off)``, or None when the check is refused or unknown.
    """
    number = issue.number
    if BLOCKED in issue.labels and PLAN_READY in issue.labels:
        report.unknown(f"refused: #{number} is labelled both blocked and plan-ready")
        return None
    paths, from_body = plan_paths(plan, issue.body)
    if not paths:
        report.unknown(f"refused: neither the plan nor #{number} names any file")
        return None
    if from_body:
        report.note(
            f"note: #{number} paths come from the issue body, not an authenticated plan"
        )
    if since is None:
        if plan is None:
            report.unknown("refused: no authenticated plan to date from; pass --since")
            return None
        start = _recheck_start(
            issue, parse_timestamp(plan.created_at), is_writer, report
        )
        if start is None:
            return None
        since = start
    return paths, since


def _report_classified(
    merge: Merge, head: str, classify: Callable[[str], PathClass], report: Report
) -> None:
    """Record one merge by the kind of files it changed.

    Only generated files → a note (regenerated, never drift); only
    generated or shared files → a ``weak:`` line (listed, never a
    finding); any other file → a ``drift:`` finding naming those files.

    Args:
        merge: The merge, its paths narrowed to the plan's files.
        head: The merge's ``<sha> <date> <PR>`` label.
        classify: Path classifier (:func:`~forge.pr_delta.path_classifier`).
        report: Report to write into.
    """
    kinds = {path: classify(path) for path in merge.paths}
    other = [p for p, k in kinds.items() if k == "other"]
    hub = [p for p, k in kinds.items() if k == "hub"]
    generated = [p for p, k in kinds.items() if k == "generated"]
    if other or not merge.paths:
        weak = hub + generated
        extra = f"; also shared or generated: {', '.join(weak)}" if weak else ""
        report.finding(f"drift: {head} changed {', '.join(other)}{extra}")
    elif hub:
        extra = f"; regenerated {', '.join(generated)}" if generated else ""
        report.note(
            f"{WEAK_PREFIX} {head} changed shared file(s) {', '.join(hub)}{extra}"
        )
    else:
        report.note(f"note: {head}{REGENERATED_WORD}{', '.join(generated)}; not drift")


def _report_merges(
    merges: Iterable[Merge],
    since: datetime,
    delivered: Mapping[int, int],
    report: Report,
    classify: Callable[[str], PathClass],
) -> None:
    """Record each merge after *since*: a note when it delivers a prerequisite.

    Args:
        merges: Base-branch commits touching the plan's files.
        since: Cut-off.
        delivered: Merged PR number to the prerequisite it delivered.
        report: Report to write into.
        classify: Path classifier sorting generated, shared and other files.
    """
    for merge in merges:
        if merge.date <= since:
            continue
        head = f"{merge.sha[:12]} {merge.date.isoformat()}"
        if merge.pr is not None and merge.pr in delivered:
            report.note(
                f"note: {head} PR #{merge.pr} delivers prerequisite "
                f"#{delivered[merge.pr]}; not drift"
            )
            continue
        pr = f"PR #{merge.pr}" if merge.pr else "no PR number in subject"
        _report_classified(merge, f"{head} {pr}", classify, report)


def check_drift(
    source: GitHubSource,
    number: int,
    *,
    since: datetime | None,
    log_merges: Callable[[list[str]], list[Merge] | None],
    classify: Callable[[str], PathClass] | None = None,
) -> Report:
    """List base-branch merges that touched the plan's files since *since*.

    Merges delivering the plan's own prerequisites are expected — the
    plan was written to build on them — so they are noted, not counted.
    Only the authenticated plan's ``Requires:`` entries excuse a merge
    (the body's, when there is no plan).

    Args:
        source: GitHub reads.
        number: Issue number.
        since: Cut-off; ``None`` uses the authenticated plan's post time,
            or a newer write-access ``[sentinel] recheck cleared:`` comment.
        log_merges: Returns the base branch's first-parent commits touching
            the given paths, or ``None`` when git failed.
        classify: Path classifier; ``None`` uses the default
            :func:`~forge.pr_delta.path_classifier`.

    Returns:
        The report; a finding per merge that changed a planned file other
        than a generated or shared one.
    """
    report = Report()
    fetched = issue_and_plan(source, number, report)
    if fetched is None:
        return report
    report.absorb(
        drift_from(
            source, fetched, since=since, log_merges=log_merges, classify=classify
        )
    )
    return report


def drift_from(
    source: GitHubSource,
    fetched: tuple[Issue, Comment | None],
    *,
    since: datetime | None,
    log_merges: Callable[[list[str]], list[Merge] | None],
    classify: Callable[[str], PathClass] | None = None,
) -> Report:
    """Run the drift check on an already-fetched issue and plan.

    The half of :func:`check_drift` after the GitHub reads, so a caller
    checking a set fetches each issue once and lists history once.

    Args:
        source: GitHub reads (prerequisite statuses, comment authors' access).
        fetched: The issue, carrying its comments, and its authenticated plan
            if any, as from ``issue_and_plan``.
        since: Cut-off; ``None`` uses the plan's post time, or a newer
            recheck clearance.
        log_merges: Base-branch history reader, as for :func:`check_drift`.
        classify: Path classifier; ``None`` uses the default
            :func:`~forge.pr_delta.path_classifier`.

    Returns:
        The report; a finding per merge that changed a planned file other
        than a generated or shared one.
    """
    issue, plan = fetched
    report = Report()
    window = _drift_window(issue, plan, since, report, WriterCheck(source))
    if window is None:
        return report
    paths, cutoff = window
    # Exclusions come from the validated plan alone: a body edited after
    # validation could otherwise name a merged PR and hide real drift. The
    # body counts only when there is no plan (the --since path).
    excusing = plan.body if plan is not None else issue.body
    refs = parse_requires([excusing]).refs
    delivered = delivering_prs(_statuses(source, refs, report))
    if report.unknowns:
        return report
    start = cutoff.astimezone(UTC).isoformat()
    report.note(f"since: {start}; files: {', '.join(paths)}")
    merges = log_merges(paths)
    if merges is None:
        report.unknown("unknown: git could not list the base branch history")
        return report
    _report_merges(merges, cutoff, delivered, report, classify or path_classifier())
    return report


def _check_overlap_issue(
    issue: Issue,
    files: set[str],
    is_writer: WriterCheck,
    report: Report,
    classify: Callable[[str], PathClass],
) -> bool:
    """Record whether open *issue*'s planned files intersect *files*.

    An issue without an authenticated plan is never flagged: there is no
    plan to re-check, and flagging it filled the Backlog Index with noise.
    Only changed files classified ``other`` flag a plan; a plan whose only
    changed files are generated or shared gets one note.

    Args:
        issue: Open issue to inspect.
        files: Paths the merged PR changed.
        is_writer: Plan-author access check.
        report: Report to write into.
        classify: Path classifier sorting generated, shared and other files.

    Returns:
        Whether the issue has no plan yet its body names a changed file
        that is neither generated nor shared.
    """
    lookup = authenticated_plan(issue.comments, is_writer)
    if not record_lookup(lookup, issue.number, report):
        return False
    paths, from_body = plan_paths(lookup.plan, issue.body)
    hits = sorted(files.intersection(paths))
    other = [hit for hit in hits if classify(hit) == "other"]
    if not hits:
        return False
    if lookup.plan is None:
        return bool(other)
    if not other:
        report.note(
            f"note: #{issue.number} names only generated or shared changed "
            f"file(s) {', '.join(hits)}; not flagged"
        )
        return False
    marker = " plan-ready" if PLAN_READY in issue.labels else ""
    report.finding(f"overlap: #{issue.number}{marker} names {', '.join(other)}")
    if from_body:
        report.note(
            f"note: #{issue.number} paths come from the issue body, "
            "not an authenticated plan"
        )
    return False


def check_overlap(
    source: GitHubSource,
    pr_number: int,
    *,
    classify: Callable[[str], PathClass] | None = None,
) -> Report:
    """List open issues whose plan names a file merged PR *pr_number* changed.

    Args:
        source: GitHub reads.
        pr_number: The merged PR.
        classify: Path classifier; ``None`` uses the default
            :func:`~forge.pr_delta.path_classifier`. Generated and shared
            files never flag an issue.

    Returns:
        The report; a finding per overlapping issue.
    """
    classifier = classify or path_classifier()
    report = Report()
    pr = source.pull_request(pr_number)
    if pr is None:
        report.unknown(f"unknown: could not read PR #{pr_number} from GitHub")
        return report
    if not pr.merged:
        report.unknown(f"refused: PR #{pr_number} is not merged")
        return report
    issues = source.open_issues()
    if issues is None:
        report.unknown("unknown: could not list open issues from GitHub")
        return report
    sha = f" {pr.merge_sha[:12]}" if pr.merge_sha else ""
    report.note(f"merge: PR #{pr_number}{sha} changed {len(pr.files)} file(s)")
    files = set(pr.files)
    is_writer = WriterCheck(source)
    unplanned = sum(
        _check_overlap_issue(issue, files, is_writer, report, classifier)
        for issue in issues
        if issue.number not in pr.closes
    )
    if unplanned:
        report.note(
            f"note: {unplanned} issue(s) without a validated plan name "
            "changed files; not flagged"
        )
    return report


# --------------------------------------------------------------------------
# Git adapter
# --------------------------------------------------------------------------


def git_merge_log(
    root: Path, base_ref: str
) -> Callable[[list[str]], list[Merge] | None]:
    """Return a ``log_merges`` callable over *base_ref*'s first-parent history.

    Args:
        root: Repository root.
        base_ref: Resolved base ref (e.g. ``origin/main``).

    Returns:
        A callable listing the commits that touched the given paths, or
        returning ``None`` when git fails.
    """

    def log_merges(paths: list[str]) -> list[Merge] | None:
        """List first-parent commits that touched any of *paths*.

        Args:
            paths: Repository-relative paths; unsafe ones are dropped.

        Returns:
            The parsed merges, or None when git fails.
        """
        safe = [p for p in paths if is_safe_path(p)]
        try:
            raw = run_git(
                "log",
                "--first-parent",
                "--name-only",
                "-z",
                "--format=%x1e%H%x1f%cI%x1f%s",
                "--end-of-options",
                base_ref,
                "--",
                *safe,
                cwd=root,
            )
            return parse_merge_log(raw)
        except (subprocess.CalledProcessError, ValueError):
            return None

    return log_merges
