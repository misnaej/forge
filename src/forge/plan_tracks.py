"""plan_tracks — ``forge-plan-check``'s checks across a set of issues or PRs.

:mod:`forge.plan_staleness` asks whether *one* plan still holds. Clearing
a backlog asks the same questions of a set, plus two only a set has:
which issues touch the same files and so belong in one track, and in
which order open PRs should merge so one does not invalidate another.

``tracks [issue ...] [--focus ISSUE ... | --from-pr N]``
    For the open issues (all, or the ones named): each issue's files by
    the shared rule (:func:`~forge.plan_staleness.plan_paths`), every pair
    of issues naming a common file, every open PR changing a file an
    issue names, the ``track:<name>`` labels already applied, and each
    file more than one issue names with its issues — the evidence a
    track proposal is judged from. ``--focus`` reports only the lines
    involving the named issues; ``--from-pr`` takes them from the
    ``Follow-ups:`` line of PR *N*'s newest wrap-up by a write-access
    author. Either prints ``placement: none`` when no line involves them.
``track-members <name>``
    Who belongs to track *name*: an open issue whose authenticated plan
    carries the line ``track: <name>`` and whose author has write access.
    The ``track:<name>`` label only nominates candidates; every labelled
    issue failing either test is reported excluded with its reason, and
    a plan naming the track on an unlabelled issue is reported too.
``current <issue> [issue ...]``
    The drift check of each issue since it was *filed*: merges on the base
    branch that touched its files, so a fix that already landed shows up
    before anyone plans it. The base history is listed once for the union
    of every issue's files. Generated and shared files are classified as
    in ``drift``: they never make the verdict say re-check.
``claimed [issue ...]``
    Which open issues are currently picked up: each issue whose newest
    write-access ``[sentinel] taken up`` marker no later write-access
    ``[sentinel] PR #N opened`` retires. The same trust rule as the
    single-issue ``claim`` check (:func:`~forge.plan_staleness.scan_claims`),
    applied as a set. The CLI prints the bare IDs of the in-execution
    issues, one per line (pipeable); ``--json`` adds author, date and
    branch per claim.
``merge-order [pr ...]``
    Probes every open PR against the base and against each other with
    ``git merge-tree`` (nothing is checked out or written to a ref) and
    suggests an order: PRs entangled with nothing first, the most
    entangled last, each naming the earlier PRs it must refresh after.
    At most :data:`MERGE_ORDER_CAP` PRs are probed, the probes growing with
    the square of the count; past it is a finding.
``track-order [name ...]``
    Ranks the open ``track:<name>`` groups so a backlog review or a
    sentinel pickup starts at the top: highest member tier first (the
    canonical tier order), then the category of the top-tier members
    (security, bug, docs, feature, housekeeping), then member count,
    then the newest member's creation time. A track with a ``blocked``
    member or an open PR closing one is in-flight, listed separately and
    never ranked. The weights are a shipped default a repo overrides via
    ``[tool.forge.plan_check].track_order``; this module only receives
    them as a :class:`TrackOrderCfg`. With ``--with-untracked`` every
    open issue carrying no track label is ranked too, as a group of one,
    so the order covers a whole backlog instead of its tracked part.

Output and exit codes follow :mod:`forge.plan_staleness`: plain lines,
GitHub-derived text limited to numbers and validated paths, 0 clean,
1 finding, 2 unknown or refused.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import combinations
from typing import TYPE_CHECKING, Final

from forge.git_utils import fetch_quietly, merge_tree_clean
from forge.plan_staleness import (
    GATED_LABELS,
    INDEX_TITLE,
    PLAN_MARKERS,
    PLAN_READY,
    REGENERATED_WORD,
    TIER_LABELS,
    WEAK_PREFIX,
    Report,
    WriterCheck,
    authenticated_comment,
    authenticated_plan,
    claim_detail,
    drift_from,
    issue_and_plan,
    parse_timestamp,
    plan_paths,
    record_lookup,
    scan_claims,
)
from forge.pr_delta import (
    FOLLOW_UPS_LABEL,
    GENERATED_PATHS,
    ISSUE_REF_RE,
    fenced_line_indexes,
    path_classifier,
    strip_fences,
)


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from forge.plan_staleness import GitHubSource, Merge
    from forge.plan_staleness_gh import Comment, Issue, OpenPR
    from forge.pr_delta import PathClass


logger = logging.getLogger(__name__)

TRACK_PREFIX: Final[str] = "track:"
# The one shape a track name takes — in a ``track:<name>`` label and in
# a plan's ``track: <name>`` line. Anything else is never echoed.
TRACK_NAME_PATTERN: Final[str] = r"[a-z0-9][a-z0-9._-]{0,49}"
# A wrap-up comment opens with its reporter-contract header.
WRAPUP_HEADER: Final[str] = "verified-at:"
# Pairwise probes grow with the square of the PR count: 20 PRs is 190
# pair probes plus 20 against the base.
MERGE_ORDER_CAP: Final[int] = 20

_TRACK_NAME_RE: Final[re.Pattern[str]] = re.compile(TRACK_NAME_PATTERN)
_TRACK_LABEL_RE: Final[re.Pattern[str]] = re.compile(
    re.escape(TRACK_PREFIX) + TRACK_NAME_PATTERN
)
# A plan's track line, read before the name is validated.
_PLAN_TRACK_LINE_RE: Final[re.Pattern[str]] = re.compile(r"track: (?P<name>\S+)")
_SHA_RE: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{40}")
# The lines that place an issue next to another issue or an open PR.
_PLACEMENT_PREFIXES: Final[tuple[str, ...]] = ("overlap:", "pr-overlap:", "shared:")


@dataclass(frozen=True)
class IssueFiles:
    """One open issue reduced to what grouping needs."""

    number: int
    paths: frozenset[str]
    tracks: tuple[str, ...]
    plan_ready: bool


# --------------------------------------------------------------------------
# tracks
# --------------------------------------------------------------------------


def _track_labels(issue: Issue, report: Report) -> tuple[str, ...]:
    """Return *issue*'s well-formed ``track:`` labels, noting any malformed one.

    Args:
        issue: The issue.
        report: Report that receives the note.

    Returns:
        The labels that may be echoed, in label order.
    """
    labels = [label for label in issue.labels if label.startswith(TRACK_PREFIX)]
    shown = tuple(label for label in labels if _TRACK_LABEL_RE.fullmatch(label))
    if len(shown) < len(labels):
        report.note(
            f"note: #{issue.number} carries {len(labels) - len(shown)} track "
            "label(s) with an unexpected name; not shown"
        )
    return shown


def _issue_files(
    issue: Issue, is_writer: WriterCheck, report: Report, *, quiet: bool = False
) -> IssueFiles | None:
    """Reduce *issue* to its files and track labels, recording notes.

    *quiet* drops the per-issue notes but never an unknown: a focused
    run compares the focus issues against every open issue, and notes
    about the others would bury the few lines placement reads.

    Args:
        issue: Open issue from the listing (comments included).
        is_writer: Plan-author access check.
        report: Report to write into.
        quiet: Whether to leave out this issue's notes.

    Returns:
        The reduced issue, or None when its plan is unknown.
    """
    lookup = authenticated_plan(issue.comments, is_writer)
    if not record_lookup(lookup, issue.number, report):
        return None
    notes = Report() if quiet else report
    paths, from_body = plan_paths(lookup.plan, issue.body)
    tracks = _track_labels(issue, notes)
    if not paths:
        notes.note(f"note: #{issue.number} names no file; place it by judgment")
    elif from_body:
        notes.note(
            f"note: #{issue.number} paths come from the issue body, "
            "not an authenticated plan"
        )
    if tracks:
        notes.note(f"track: #{issue.number} carries {', '.join(tracks)}")
    return IssueFiles(
        issue.number, frozenset(paths), tracks, plan_ready=PLAN_READY in issue.labels
    )


def _select(
    issues: Sequence[Issue], numbers: Sequence[int], report: Report
) -> list[Issue]:
    """Return the listed issues the caller named (all when none), refusing others.

    Args:
        issues: Every open issue.
        numbers: Issue numbers the caller named; empty for all.
        report: Report that receives a refusal per number not open.

    Returns:
        The selected issues in listing order.
    """
    if not numbers:
        return list(issues)
    listed = {issue.number for issue in issues}
    for number in numbers:
        if number not in listed:
            report.unknown(f"refused: #{number} is not an open issue")
    return [issue for issue in issues if issue.number in numbers]


def _report_pairs(
    files: Sequence[IssueFiles], report: Report, focus: frozenset[int]
) -> None:
    """Record every pair of issues naming a common file.

    Args:
        files: The reduced issues.
        report: Report to write into.
        focus: When non-empty, only pairs with a member in it are reported.
    """
    for left, right in combinations(files, 2):
        if focus and left.number not in focus and right.number not in focus:
            continue
        shared = sorted(left.paths & right.paths)
        if shared:
            report.finding(
                f"overlap: #{left.number} and #{right.number} both name "
                f"{', '.join(shared)}"
            )


def _report_prs(
    files: Sequence[IssueFiles],
    prs: Sequence[OpenPR],
    report: Report,
    focus: frozenset[int],
) -> None:
    """Record every open PR changing a file an issue names.

    A PR that closes the issue is its delivery, not a collision: noted.

    Args:
        files: The reduced issues.
        prs: Open PRs.
        report: Report to write into.
        focus: When non-empty, only these issues are matched against PRs.
    """
    for pr in prs:
        changed = set(pr.files)
        for issue in files:
            if focus and issue.number not in focus:
                continue
            hits = sorted(issue.paths & changed)
            if not hits:
                continue
            if issue.number in pr.closes:
                report.note(f"pr: PR #{pr.number} delivers #{issue.number}")
                continue
            report.finding(
                f"pr-overlap: PR #{pr.number} changes {', '.join(hits)}, "
                f"named by #{issue.number}"
            )


def _report_shared_files(
    files: Sequence[IssueFiles], report: Report, focus: frozenset[int]
) -> None:
    """Record each file more than one issue names, most-named first.

    Deliberately not a transitive grouping: files every change touches (a
    manifest, a generated reference, the rule documents) would chain a
    whole backlog into one "track". Per file, the reader sees which files
    are hubs and which bind a real cluster, and judges the tracks.

    Args:
        files: The reduced issues.
        report: Report to write into.
        focus: When non-empty, only files a focus issue names are reported.
    """
    naming: dict[str, list[IssueFiles]] = {}
    for issue in files:
        for path in issue.paths:
            naming.setdefault(path, []).append(issue)
    shared = sorted(
        ((path, issues) for path, issues in naming.items() if len(issues) > 1),
        key=lambda item: (-len(item[1]), item[0]),
    )
    for path, issues in shared:
        if focus and not any(issue.number in focus for issue in issues):
            continue
        members = " ".join(f"#{issue.number}" for issue in issues)
        tracks = sorted({track for issue in issues for track in issue.tracks})
        ready = [f"#{issue.number}" for issue in issues if issue.plan_ready]
        line = f"shared: {path} — {len(issues)} issues: {members}"
        line += f"; tracks: {', '.join(tracks) or 'none'}"
        if ready:
            line += f"; plan-ready: {' '.join(ready)}"
        report.note(line)


def _open_focus(
    issues: Sequence[Issue], focus: Sequence[int], report: Report
) -> list[int]:
    """Return the focus issues still open, noting each one that is not.

    Args:
        issues: Every open issue.
        focus: Issue numbers to keep.
        report: Report that receives a note per issue skipped.

    Returns:
        The open focus issues, in *focus* order.
    """
    listed = {issue.number for issue in issues}
    for number in focus:
        if number not in listed:
            report.note(f"note: #{number} is not an open issue; skipped")
    return [number for number in focus if number in listed]


def _report_placement_none(
    files: Sequence[IssueFiles], report: Report, focus: frozenset[int]
) -> None:
    """Say ``placement: none`` when nothing places the focus issues.

    Only when the answer is established: no unknown in the run, every
    focus issue reduced, and each naming at least one file — an issue
    naming none was already handed to judgment by its own note.

    Args:
        files: The reduced issues.
        report: Report to write into, placement lines already recorded.
        focus: The focus issues.
    """
    if report.unknowns:
        return
    reduced = {issue.number: issue for issue in files if issue.number in focus}
    if set(reduced) != focus or not all(issue.paths for issue in reduced.values()):
        return
    if not any(line.startswith(_PLACEMENT_PREFIXES) for line in report.lines):
        report.note("placement: none")


def check_tracks(
    source: GitHubSource,
    numbers: Sequence[int] = (),
    *,
    focus: Sequence[int] = (),
    skip_closed_focus: bool = False,
) -> Report:
    """Report which open issues share files with each other and with open PRs.

    *focus* answers the per-PR placement question — where do these newly
    filed issues fit? — by comparing them against every considered issue
    while reporting only the lines that involve them, and ends in
    ``placement: none`` when no line does.

    Args:
        source: GitHub reads.
        numbers: Issues to consider; empty for every open issue.
        focus: Issues whose overlaps alone are reported; empty for all.
        skip_closed_focus: Skip a focus issue that is not open with a
            note (a follow-up closed since it was filed) instead of
            refusing it.

    Returns:
        The report; a finding per overlapping pair and per PR collision.
    """
    report = Report()
    issues = source.open_issues()
    prs = source.open_pull_requests()
    if issues is None or prs is None:
        report.unknown("unknown: could not list open issues and PRs from GitHub")
        return report
    if skip_closed_focus and focus:
        focus = _open_focus(issues, focus, report)
        if not focus:
            report.note("placement: none")
            return report
    selected = _select(issues, numbers, report)
    focused = frozenset(issue.number for issue in _select(issues, focus, report))
    if focus and not focused:
        return report
    if focused:
        # A focus issue is compared against the others, so it is
        # considered even when *numbers* leaves it out.
        selected += [i for i in issues if i.number in focused and i not in selected]
    is_writer = WriterCheck(source)
    files = [
        reduced
        for issue in selected
        if (
            reduced := _issue_files(
                issue,
                is_writer,
                report,
                quiet=bool(focused) and issue.number not in focused,
            )
        )
        is not None
    ]
    report.note(f"issues: {len(files)} checked; open PRs: {len(prs)}")
    _report_pairs(files, report, focused)
    _report_prs(files, prs, report, focused)
    _report_shared_files(files, report, focused)
    if focused:
        _report_placement_none(files, report, focused)
    return report


def _follow_ups(text: str) -> list[int] | None:
    """Return the issues the wrap-up's ``Follow-ups:`` line names.

    Only the Issue Management section counts, outside fences: that is
    where ``forge-pr-wrapup`` writes the line, and nothing quoted
    elsewhere in the wrap-up can add an issue to placement. A comment
    without that section is not a wrap-up (a lone reporter report also
    opens with ``verified-at:``), so it says nothing about follow-ups.

    Args:
        text: The wrap-up comment body.

    Returns:
        Issue numbers in first-appearance order, without duplicates, or
        None when the comment has no Issue Management section.
    """
    lines = text.split("\n")
    fenced = fenced_line_indexes(lines)
    refs: list[int] = []
    inside = False
    seen = False
    for i, line in enumerate(lines):
        if i in fenced:
            continue
        if line.startswith("## "):
            inside = line.strip() == "## Issue Management"
            seen = seen or inside
            continue
        if inside and line.startswith(FOLLOW_UPS_LABEL):
            for number in ISSUE_REF_RE.findall(line[len(FOLLOW_UPS_LABEL) :]):
                if int(number) not in refs:
                    refs.append(int(number))
    return refs if seen else None


def wrapup_follow_ups(
    source: GitHubSource, pr_number: int, report: Report
) -> list[int] | None:
    """Return the follow-ups PR *pr_number*'s newest trusted wrap-up names.

    The wrap-up is the newest comment opening with :data:`WRAPUP_HEADER`
    whose author has write access — the same trust rule a plan comment
    meets, since what it names is handed to placement.

    Args:
        source: GitHub reads.
        pr_number: The PR whose wrap-up to read.
        report: Report that receives the notes and any unknown line.

    Returns:
        The follow-up issue numbers (possibly none), or None when the
        wrap-up could not be read or authenticated.
    """
    comments = source.comments(pr_number)
    if comments is None:
        report.unknown(f"unknown: could not read PR #{pr_number}'s comments")
        return None
    lookup = authenticated_comment(comments, WriterCheck(source), WRAPUP_HEADER)
    for comment_id in lookup.ignored:
        report.note(
            f"note: ignored wrap-up comment {comment_id} on PR #{pr_number}; "
            "its author lacks write access"
        )
    if lookup.unresolved is not None:
        report.unknown(
            f"unknown: could not check the access of wrap-up comment "
            f"{lookup.unresolved}'s author on PR #{pr_number}"
        )
        return None
    if lookup.plan is None:
        report.unknown(
            f"unknown: PR #{pr_number} has no wrap-up by a write-access author"
        )
        return None
    refs = _follow_ups(lookup.plan.body)
    if refs is None:
        report.unknown(
            f"unknown: PR #{pr_number}'s newest trusted verified-at: comment "
            f"({lookup.plan.id}) has no Issue Management section, so it is not "
            "a wrap-up"
        )
        return None
    named = " ".join(f"#{ref}" for ref in refs) or "none"
    report.note(f"wrap-up: comment {lookup.plan.id} on PR #{pr_number}")
    report.note(f"follow-ups: {named}")
    return refs


def check_tracks_from_pr(
    source: GitHubSource, pr_number: int, numbers: Sequence[int] = ()
) -> Report:
    """Run :func:`check_tracks` focused on the follow-ups PR *pr_number* names.

    Args:
        source: GitHub reads.
        pr_number: The PR whose wrap-up names the follow-ups.
        numbers: Issues to consider; empty for every open issue.

    Returns:
        The report: ``placement: none`` when the wrap-up names no
        follow-up, unknown when it cannot be read.
    """
    report = Report()
    refs = wrapup_follow_ups(source, pr_number, report)
    if refs is None:
        return report
    if not refs:
        report.note("placement: none")
        return report
    report.absorb(check_tracks(source, numbers, focus=refs, skip_closed_focus=True))
    return report


# --------------------------------------------------------------------------
# track-members
# --------------------------------------------------------------------------


def plan_track_names(plan_body: str) -> set[str]:
    """Return every name a plan's ``track: <name>`` lines give, outside fences.

    Names are returned raw so a malformed one still counts as "another
    track" rather than none; callers never echo them.

    Args:
        plan_body: The plan-validated comment body.

    Returns:
        The names, possibly empty.
    """
    return {
        match.group("name")
        for line in strip_fences(plan_body.splitlines())
        if (match := _PLAN_TRACK_LINE_RE.fullmatch(line.strip())) is not None
    }


def _plan_reason(names: set[str], track: str) -> str | None:
    """Return why a plan naming *names* does not place its issue in *track*.

    Args:
        names: The track names the plan gives.
        track: The track asked about.

    Returns:
        The reason, or None when the plan names exactly *track*.
    """
    if names == {track}:
        return None
    if not names:
        return "its plan names no track"
    if track in names:
        return "its plan names more than one track"
    return "its plan names another track"


def _exclusions(
    issue: Issue, track: str, is_writer: WriterCheck, report: Report
) -> list[str] | None:
    """Return every reason *issue* is not a member of *track*.

    Args:
        issue: Candidate issue (comments included).
        track: Validated track name.
        is_writer: Write-access check, shared across candidates.
        report: Report that receives notes and unknown lines.

    Returns:
        The reasons (empty for a member), or None when membership is unknown.
    """
    lookup = authenticated_plan(issue.comments, is_writer)
    if not record_lookup(lookup, issue.number, report):
        return None
    reasons: list[str] = []
    if lookup.plan is None:
        reasons.append("no authenticated plan")
    elif (why := _plan_reason(plan_track_names(lookup.plan.body), track)) is not None:
        reasons.append(why)
    author = is_writer(issue.author)
    if author is None:
        report.unknown(
            f"unknown: could not check the access of #{issue.number}'s author"
        )
        return None
    if not author:
        reasons.append(
            "its author lacks write access (eligibility: endorsement not checked)"
        )
    return reasons


def _names_track_in_text(issue: Issue, track: str) -> bool:
    """Return whether any plan-marker comment on *issue* has *track*'s line.

    A cheap text filter before authentication, so an unlabelled issue
    costs no permission lookup unless some plan comment names the track.

    Args:
        issue: The issue.
        track: Validated track name.

    Returns:
        Whether a candidate comment carries the line.
    """
    return any(
        comment.body.lstrip().startswith(PLAN_MARKERS)
        and track in plan_track_names(comment.body)
        for comment in issue.comments
    )


def check_track_members(source: GitHubSource, track: str) -> Report:
    """Report which open issues belong to track *track*, and why others do not.

    Args:
        source: GitHub reads.
        track: Track name, without the ``track:`` prefix.

    Returns:
        The report: a ``member:`` note per member, a finding per labelled
        issue excluded and per member missing the label, unknown when a
        read or access check fails or the name is malformed.
    """
    report = Report()
    if _TRACK_NAME_RE.fullmatch(track) is None:
        report.unknown(f"refused: a track name must match {TRACK_NAME_PATTERN}")
        return report
    issues = source.open_issues()
    if issues is None:
        report.unknown("unknown: could not list open issues from GitHub")
        return report
    label = f"{TRACK_PREFIX}{track}"
    is_writer = WriterCheck(source)
    members = excluded = 0
    for issue in issues:
        labelled = label in issue.labels
        if not labelled and not _names_track_in_text(issue, track):
            continue
        reasons = _exclusions(issue, track, is_writer, report)
        if reasons is None:
            continue
        if reasons and labelled:
            excluded += 1
            report.finding(f"excluded: #{issue.number} — {'; '.join(reasons)}")
        elif not reasons:
            members += 1
            report.note(f"member: #{issue.number}")
            if not labelled:
                report.finding(
                    f"unlabelled: #{issue.number} — its plan names the track "
                    f"but it lacks the {label} label"
                )
    if not members and not excluded and not report.unknowns:
        report.unknown(f"refused: no open issue carries {label} or names it in a plan")
        return report
    report.note(f"track-members: {track} — {members} member(s), {excluded} excluded")
    return report


# --------------------------------------------------------------------------
# current
# --------------------------------------------------------------------------


def _restricted(
    merges: list[Merge] | None,
) -> Callable[[list[str]], list[Merge] | None]:
    """Return a ``log_merges`` callable answering from one listing.

    Args:
        merges: The base history for the union of every issue's files, or
            None when git failed.

    Returns:
        A callable keeping the merges that touched the given paths, each
        narrowed to those paths, or returning None when *merges* is None.
    """

    def log_merges(paths: list[str]) -> list[Merge] | None:
        """Return the listed merges that touched *paths*.

        Args:
            paths: The issue's files.

        Returns:
            The narrowed merges, or None when the listing failed.
        """
        if merges is None:
            return None
        wanted = set(paths)
        narrowed = [
            replace(m, paths=tuple(p for p in m.paths if p in wanted)) for m in merges
        ]
        return [m for m in narrowed if m.paths]

    return log_merges


def _verdict_line(number: int, part: Report) -> str:
    """Return the one-line per-issue verdict of the ``current`` check.

    Args:
        number: Issue number.
        part: That issue's report.

    Returns:
        The verdict line.
    """
    if part.unknowns:
        return f"current: #{number} unknown"
    if part.findings:
        return f"current: #{number} files changed since filing; re-check it"
    if any(_is_weak_line(line) for line in part.lines):
        return f"current: #{number} only generated or shared files changed since filing"
    return f"current: #{number} no merge touched its files since filing"


def _is_weak_line(line: str) -> bool:
    """Return whether *line* records a merge of only generated or shared files.

    Args:
        line: One drift report line.

    Returns:
        ``True`` for a ``weak:`` line or a regenerated-only note.
    """
    return line.startswith(WEAK_PREFIX) or (
        line.startswith("note:") and REGENERATED_WORD in line
    )


def check_current(
    source: GitHubSource,
    numbers: Sequence[int],
    *,
    log_merges: Callable[[list[str]], list[Merge] | None],
    classify: Callable[[str], PathClass] | None = None,
) -> Report:
    """Run the drift check of each issue since it was filed, listing history once.

    Args:
        source: GitHub reads.
        numbers: Issues to check.
        log_merges: Base-branch history reader (see
            :func:`~forge.plan_staleness.check_drift`); called once.
        classify: Path classifier; ``None`` uses the default
            :func:`~forge.pr_delta.path_classifier`.

    Returns:
        The report: each issue's lines under an ``issue:`` line, closed by
        a ``current:`` verdict line.
    """
    classifier = classify or path_classifier()
    fetched: list[tuple[int, Report, tuple[Issue, Comment | None] | None]] = []
    union: list[str] = []
    for number in numbers:
        part = Report()
        pair = issue_and_plan(source, number, part)
        if pair is not None:
            paths = plan_paths(pair[1], pair[0].body)[0]
            union += [p for p in paths if p not in union]
        fetched.append((number, part, pair))
    reader = _restricted(log_merges(union) if union else [])
    report = Report()
    for number, part, pair in fetched:
        if pair is not None:
            try:
                filed = parse_timestamp(pair[0].created_at)
            except ValueError:
                part.unknown(f"unknown: #{number} has an unreadable creation time")
            else:
                part.absorb(
                    drift_from(
                        source,
                        pair,
                        since=filed,
                        log_merges=reader,
                        classify=classifier,
                    )
                )
        report.note(f"issue: #{number}")
        report.absorb(part)
        report.note(_verdict_line(number, part))
    return report


# --------------------------------------------------------------------------
# claimed
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ClaimedIssue:
    """One open issue whose pickup claim is in execution."""

    number: int
    author: str
    claimed_at: str
    branch: str


def _scan_issue_claims(
    number: int,
    comments: Sequence,
    is_writer: WriterCheck,
    report: Report,
) -> list[ClaimedIssue]:
    """Scan one issue's comments for in-execution claims, noting the report.

    Args:
        number: Issue number being scanned.
        comments: Its comments.
        is_writer: Write-access check over comment authors.
        report: Report to carry the per-issue lines.

    Returns:
        The in-execution claims found on this issue.
    """
    report.note(f"issue: #{number}")
    scan = scan_claims(comments, is_writer)
    if scan.unresolved is not None:
        report.unknown(
            f"unknown: could not check the access of comment "
            f"{scan.unresolved} on #{number}"
        )
        return []
    for comment_id in scan.ignored:
        report.note(
            f"note: ignored marker comment {comment_id} on #{number}; "
            "its author lacks write access"
        )
    active_ids = scan.active_ids
    claimed: list[ClaimedIssue] = []
    for claim in scan.claims:
        if claim.id in active_ids:
            branch, date = claim_detail(claim)
            claimed.append(
                ClaimedIssue(
                    number, claim.author, date or claim.created_at[:10], branch
                )
            )
            report.finding(
                f"claimed: #{number} taken up by {claim.author} "
                f"on {claim.created_at[:10]} — in execution"
            )
        else:
            report.note(
                f"stale claim: comment {claim.id} by {claim.author} is "
                "retired by a later PR-opened marker; reported, "
                "never auto-cleared"
            )
    if not scan.claims:
        report.note(f"claim: #{number} is unclaimed")
    return claimed


def collect_claims(
    source: GitHubSource, numbers: Sequence[int] | None = None
) -> tuple[list[ClaimedIssue], Report]:
    """List the issues whose claim marker is in execution, under the trust rule.

    Args:
        source: GitHub reads.
        numbers: Issues to check; None checks every open issue, comments
            read from the open listing.

    Returns:
        The in-execution claims and the report carrying the per-issue
        lines, under an ``issue:`` line each, plus any unknown.
    """
    report = Report()
    if numbers is None:
        issues = source.open_issues()
        if issues is None:
            report.unknown("unknown: could not list open issues from GitHub")
            return [], report
        pairs = [(issue.number, list(issue.comments)) for issue in issues]
    else:
        pairs = []
        for number in numbers:
            issue = source.issue(number)
            comments = source.comments(number) if issue is not None else None
            if issue is None or comments is None:
                report.unknown(f"unknown: could not read issue #{number} from GitHub")
                continue
            pairs.append((number, comments))
    is_writer = WriterCheck(source)
    claimed: list[ClaimedIssue] = []
    for number, comments in pairs:
        claimed.extend(_scan_issue_claims(number, comments, is_writer, report))
    return claimed, report


def check_claimed(source: GitHubSource, numbers: Sequence[int] | None = None) -> Report:
    """Which issues are currently picked up, as a set check over open issues.

    Args:
        source: GitHub reads.
        numbers: Issues to check; None checks every open issue.

    Returns:
        The report: each issue's lines under an ``issue:`` line, closed by
        a ``claimed:`` summary line.
    """
    claimed, report = collect_claims(source, numbers)
    report.note(f"claimed: {len(claimed)} issue(s) in execution")
    return report


# --------------------------------------------------------------------------
# merge-order
# --------------------------------------------------------------------------


@dataclass
class _Entanglement:
    """What the probes found about one PR: partner PR number to the reason."""

    pr: OpenPR
    base_clean: bool | None = None
    partners: dict[int, str] = field(default_factory=dict)

    def weight(self) -> tuple[int, int, int]:
        """Order PRs entangled with nothing first and the most entangled last.

        Returns:
            Partner count, then 1 when the base probe was not clean, then
            the PR number.
        """
        trouble = int(self.base_clean is not True)
        return len(self.partners), trouble, self.pr.number


def _probe_base(
    pr: OpenPR, base_ref: str, probe: Callable[[str, str], bool | None], report: Report
) -> bool | None:
    """Probe *pr* against the base, recording the outcome.

    Args:
        pr: The PR.
        base_ref: Resolved base ref.
        probe: Merge probe (:func:`~forge.git_utils.merge_tree_clean` bound
            to a repo root).
        report: Report to write into.

    Returns:
        The probe's verdict.
    """
    clean = probe(base_ref, pr.head_sha)
    if clean is None:
        report.unknown(
            f"unknown: git could not probe PR #{pr.number} against {base_ref}"
        )
    elif clean:
        report.note(f"base: PR #{pr.number} merges cleanly into {base_ref}")
    else:
        report.finding(
            f"conflict: PR #{pr.number} conflicts with {base_ref}; "
            f"it needs `git merge {base_ref}` first"
        )
    return clean


def _probe_pairs(
    found: Sequence[_Entanglement],
    probe: Callable[[str, str], bool | None],
    report: Report,
) -> None:
    """Probe every pair of PRs, recording each entanglement on both sides.

    A pair that merges cleanly but changes common files still entangles:
    whichever merges second was verified against a base without the other.
    Generated artifacts (:data:`~forge.pr_delta.GENERATED_PATHS`) do not
    count towards that: their merged content is regenerated, never
    reconciled. A conflict still counts wherever it arises.

    Args:
        found: One entry per PR.
        probe: Merge probe.
        report: Report to write into.
    """
    for left, right in combinations(found, 2):
        a, b = left.pr, right.pr
        clean = probe(a.head_sha, b.head_sha)
        shared = len((set(a.files) & set(b.files)) - GENERATED_PATHS)
        if clean is None:
            report.unknown(
                f"unknown: git could not probe PR #{a.number} with PR #{b.number}"
            )
            why = "unknown"
        elif not clean:
            report.finding(f"conflict: PR #{a.number} and PR #{b.number} conflict")
            why = "conflict"
        elif shared:
            report.note(
                f"shared: PR #{a.number} and PR #{b.number} merge cleanly but "
                f"change {shared} common file(s)"
            )
            why = "shared files"
        else:
            continue
        left.partners[b.number] = why
        right.partners[a.number] = why


def _report_order(found: Sequence[_Entanglement], report: Report) -> None:
    """Record the suggested merge order with its refresh-after notes.

    Args:
        found: One entry per PR, probes done.
        report: Report to write into.
    """
    done: list[int] = []
    for position, entry in enumerate(sorted(found, key=_Entanglement.weight), 1):
        partners = entry.partners
        after = [f"PR #{n} ({partners[n]})" for n in done if n in partners]
        line = f"order: {position} PR #{entry.pr.number}"
        if entry.pr.draft:
            line += " (draft)"
        if after:
            line += f" — refresh after {', '.join(after)}"
        report.note(line)
        done.append(entry.pr.number)


def _usable(prs: Sequence[OpenPR], report: Report, *, cap: int) -> list[OpenPR]:
    """Return the PRs to probe: well-formed heads, at most *cap* of them.

    Args:
        prs: Candidate PRs, already restricted to the base branch.
        report: Report that receives a refusal per malformed head and a
            finding when the cap cuts the set.
        cap: Most PRs to probe.

    Returns:
        The lowest-numbered *cap* PRs with a full commit SHA head.
    """
    usable = []
    for pr in sorted(prs, key=lambda p: p.number):
        if _SHA_RE.fullmatch(pr.head_sha):
            usable.append(pr)
        else:
            report.unknown(f"unknown: PR #{pr.number} has no readable head commit")
    if len(usable) > cap:
        report.finding(
            f"cap: {len(usable)} PRs exceed the merge-order cap of {cap}; probed "
            f"the {cap} lowest-numbered — name PRs to choose others"
        )
        usable = usable[:cap]
    return usable


def check_merge_order(
    prs: Sequence[OpenPR],
    base_ref: str,
    probe: Callable[[str, str], bool | None],
    *,
    cap: int = MERGE_ORDER_CAP,
) -> Report:
    """Probe *prs* against the base and each other, then suggest a merge order.

    Args:
        prs: Open PRs targeting the base branch, heads fetched.
        base_ref: Resolved base ref (e.g. ``origin/main``).
        probe: Merge probe returning True clean, False conflicts, None
            unknown.
        cap: Most PRs to probe.

    Returns:
        The report; a finding per conflict and when the cap cuts the set.
    """
    report = Report()
    usable = _usable(prs, report, cap=cap)
    if not usable:
        report.note(f"merge-order: no open PR to order against {base_ref}")
        return report
    found = [_Entanglement(pr) for pr in usable]
    for entry in found:
        entry.base_clean = _probe_base(entry.pr, base_ref, probe, report)
    _probe_pairs(found, probe, report)
    _report_order(found, report)
    return report


def git_merge_probe(root: Path) -> Callable[[str, str], bool | None]:
    """Return a merge probe over *root*'s object store.

    Args:
        root: Repository root.

    Returns:
        :func:`~forge.git_utils.merge_tree_clean` bound to *root*.
    """
    return partial(merge_tree_clean, root)


def fetch_pr_heads(root: Path, prs: Sequence[OpenPR], report: Report) -> list[OpenPR]:
    """Fetch each PR's head commit so it can be probed; drop the failures.

    Only the objects arrive: ``pull/<N>/head`` is fetched without a
    destination, so no local ref is created or moved.

    Args:
        root: Repository root.
        prs: PRs to fetch.
        report: Report that receives an unknown line per failed fetch.

    Returns:
        The PRs whose heads were fetched.
    """
    fetched = []
    for pr in prs:
        if fetch_quietly(root, "origin", f"pull/{pr.number}/head"):
            fetched.append(pr)
        else:
            report.unknown(f"unknown: could not fetch PR #{pr.number}'s head")
    return fetched


# --------------------------------------------------------------------------
# track-order
# --------------------------------------------------------------------------

#: The labels that classify an issue's category.
CATEGORY_LABELS: Final[tuple[str, ...]] = ("security", "bug", "docs", "feature")
#: The fallback category: tech-debt, refactor, or no classifying label.
HOUSEKEEPING: Final[str] = "housekeeping"
#: The shipped default category precedence; ``track_order`` config overrides it.
DEFAULT_CATEGORY_PRECEDENCE: Final[tuple[str, ...]] = (
    "security",
    "bug",
    "docs",
    "feature",
    HOUSEKEEPING,
)
#: Marks a member whose prerequisites have not landed — the track is in-flight.
BLOCKED_LABEL: Final[str] = "blocked"
#: Valid values of the ``count`` weight.
COUNT_DIRECTIONS: Final[frozenset[str]] = frozenset({"desc", "asc", "ignore"})
#: Valid values of the ``newest`` weight.
NEWEST_DIRECTIONS: Final[frozenset[str]] = frozenset({"desc", "asc"})


@dataclass(frozen=True)
class TrackOrderCfg:
    """Ordering weights for ``track-order``; fields mirror the config table.

    Attributes:
        category_precedence: Category names, best first; unlisted categories
            rank after all listed ones.
        count: Member-count direction: ``"desc"``, ``"asc"`` or ``"ignore"``.
        newest: Newest-member tie-break direction: ``"desc"`` or ``"asc"``.
    """

    category_precedence: tuple[str, ...] = DEFAULT_CATEGORY_PRECEDENCE
    count: str = "desc"
    newest: str = "desc"

    def category_rank(self, category: str) -> int:
        """Return *category*'s position in the precedence, unlisted last.

        Args:
            category: A category name.

        Returns:
            The zero-based rank, or ``len(category_precedence)`` when unlisted.
        """
        try:
            return self.category_precedence.index(category)
        except ValueError:
            return len(self.category_precedence)


def _category_precedence(
    raw_value: object, fallback: tuple[str, ...], warn: Callable[[str], None]
) -> tuple[str, ...]:
    """Return the configured category precedence, falling back per problem.

    Args:
        raw_value: The configured ``category_precedence`` value.
        fallback: The shipped default precedence.
        warn: Called once per ignored setting, with the message.

    Returns:
        The precedence tuple.
    """
    if not (isinstance(raw_value, list) and all(isinstance(c, str) for c in raw_value)):
        warn(
            "track_order.category_precedence is not a list of strings; "
            "using the shipped default"
        )
        return fallback
    unknown = [c for c in raw_value if c not in DEFAULT_CATEGORY_PRECEDENCE]
    if unknown:
        warn(
            f"track_order.category_precedence names unknown categories "
            f"{unknown}; they are ignored"
        )
    known = [c for c in raw_value if c in DEFAULT_CATEGORY_PRECEDENCE]
    if not known:
        warn(
            "track_order.category_precedence lists no known category; "
            "using the shipped default"
        )
        return fallback
    return tuple(known)


def _direction(
    raw_value: object,
    allowed: frozenset[str],
    fallback: str,
    name: str,
    warn: Callable[[str], None],
) -> str:
    """Return the configured direction *name*, or *fallback* with a warning.

    Args:
        raw_value: The configured value.
        allowed: The valid direction strings.
        fallback: The default when *raw_value* is missing or invalid.
        name: The setting name, for the warning.
        warn: Called with the warning message.

    Returns:
        The direction string.
    """
    if not isinstance(raw_value, str) or raw_value not in allowed:
        warn(f"track_order.{name} must be one of {sorted(allowed)}; using {fallback!r}")
        return fallback
    return raw_value


def track_order_cfg_from_table(
    raw: object, warn: Callable[[str], None]
) -> TrackOrderCfg:
    """Build weights from a raw ``[tool.forge.plan_check].track_order`` value.

    Args:
        raw: The configured value; anything but a table falls back to the
            shipped default.
        warn: Called once per ignored setting, with the message.

    Returns:
        The weights.
    """
    cfg = TrackOrderCfg()
    table: dict[str, object] | None = raw if isinstance(raw, dict) else None
    if table is None:
        warn(
            "[tool.forge.plan_check].track_order is not a table; "
            "using the shipped default"
        )
        return cfg
    precedence = _category_precedence(
        table.get("category_precedence", list(cfg.category_precedence)),
        cfg.category_precedence,
        warn,
    )
    count = _direction(
        table.get("count", cfg.count), COUNT_DIRECTIONS, cfg.count, "count", warn
    )
    newest = _direction(
        table.get("newest", cfg.newest), NEWEST_DIRECTIONS, cfg.newest, "newest", warn
    )
    return TrackOrderCfg(precedence, count, newest)


@dataclass(frozen=True)
class TrackEntry:
    """One ranking subject reduced to what ordering needs.

    A subject is an open track, or — when untracked issues are ranked
    too — a single issue standing alone. The ordering keys are identical
    either way, which is why one entry type carries both; ``tracked``
    only decides how the subject is named in the report.
    """

    name: str
    members: tuple[int, ...]
    tier_rank: int
    category: str
    newest: str
    plan_ready: tuple[int, ...]
    tracked: bool = True


def _tier_rank(labels: tuple[str, ...]) -> int:
    """Return the best tier rank among *labels*; untriaged sorts last.

    Args:
        labels: An issue's label names.

    Returns:
        The zero-based index into :data:`TIER_LABELS`, or its length.
    """
    for rank, label in enumerate(TIER_LABELS):
        if label in labels:
            return rank
    return len(TIER_LABELS)


def _issue_category(labels: tuple[str, ...], cfg: TrackOrderCfg) -> str:
    """Return the issue's category: its best classifying label, else housekeeping.

    Args:
        labels: An issue's label names.
        cfg: The weights, for the precedence.

    Returns:
        The category name.
    """
    present = [c for c in CATEGORY_LABELS if c in labels]
    if not present:
        return HOUSEKEEPING
    return min(present, key=cfg.category_rank)


def _track_entry(
    name: str, members: Sequence[Issue], cfg: TrackOrderCfg, *, tracked: bool = True
) -> TrackEntry:
    """Reduce one track's members to an orderable entry.

    The category is judged among the top-tier members only: lower tiers
    are already ordered behind by the tier rank.

    Args:
        name: Track name, without the ``track:`` prefix; for an untracked
            single issue, ``#<number>`` — a form no track name can take,
            so the two never collide on the final tie-break.
        members: The track's open issues, or the one untracked issue.
        cfg: The weights.
        tracked: False for a single untracked issue.

    Returns:
        The entry.
    """
    tier_rank = min(_tier_rank(m.labels) for m in members)
    top = [m for m in members if _tier_rank(m.labels) == tier_rank]
    category = min((_issue_category(m.labels, cfg) for m in top), key=cfg.category_rank)
    return TrackEntry(
        name,
        tuple(sorted(m.number for m in members)),
        tier_rank,
        category,
        max(m.created_at for m in members),
        tuple(sorted(m.number for m in members if PLAN_READY in m.labels)),
        tracked=tracked,
    )


def _rank_untracked(
    untracked: Sequence[Issue],
    prs: Sequence[OpenPR],
    cfg: TrackOrderCfg,
    report: Report,
) -> tuple[list[TrackEntry], list[tuple[TrackEntry, str]]]:
    """Classify each untracked issue as rankable or in-flight.

    An issue carrying no ``track:`` label is ranked as a group of one:
    every key the ranking reads — tier, category, creation time — is a
    property of the issue, so nothing about the keys changes. The
    in-flight gate is the same one tracks pass, or an untracked issue
    that is blocked or already has a PR would rank as plannable.

    An issue titled like the Backlog Index is skipped: the Index is a
    generated artifact, not work, and offering it would put a chore at
    the top of a ranking meant to name the next real task. The match is
    on the title, which anyone can set, so more than one match is
    reported rather than passed over quietly — the skip would otherwise
    be a way to drop an issue out of the ranking invisibly.

    Args:
        untracked: The open issues carrying no well-formed track label.
        prs: Open PRs.
        cfg: The weights.
        report: Report that receives the duplicate-title note.

    Returns:
        The rankable entries, and the gated ones each with its reason.
    """
    rankable: list[TrackEntry] = []
    gated: list[tuple[TrackEntry, str]] = []
    titled = sorted(i.number for i in untracked if i.title == INDEX_TITLE)
    if len(titled) > 1:
        report.note(
            "note: skipped "
            f"{' '.join(f'#{n}' for n in titled)} — each titled like the "
            "Backlog Index, which only one issue should be"
        )
    for issue in untracked:
        if issue.title == INDEX_TITLE:
            continue
        entry = _track_entry(f"#{issue.number}", [issue], cfg, tracked=False)
        reason = _in_flight_reason([issue], prs, single=True)
        if reason is None:
            rankable.append(entry)
        else:
            gated.append((entry, reason))
    return rankable, gated


def sort_track_entries(
    entries: Sequence[TrackEntry], cfg: TrackOrderCfg
) -> list[TrackEntry]:
    """Return *entries* in priority order: tier, category, count, newest, name.

    Successive stable sorts apply the lowest-priority key first, so each
    field's own direction holds; the name is the final deterministic
    tie-break.

    Args:
        entries: The ranked entries (in-flight tracks excluded).
        cfg: The weights.

    Returns:
        The entries, best track first.
    """
    ordered = sorted(entries, key=lambda e: e.name)
    ordered.sort(key=lambda e: e.newest, reverse=cfg.newest == "desc")
    if cfg.count != "ignore":
        ordered.sort(key=lambda e: len(e.members), reverse=cfg.count == "desc")
    ordered.sort(key=lambda e: cfg.category_rank(e.category))
    ordered.sort(key=lambda e: e.tier_rank)
    return ordered


def _group_tracks(
    issues: Sequence[Issue], report: Report
) -> tuple[dict[str, list[Issue]], list[Issue]]:
    """Group open issues by well-formed ``track:`` label.

    Args:
        issues: Every open issue.
        report: Report that receives the malformed-label notes.

    Returns:
        The groups keyed by track name, and the untracked issues — the
        issues themselves, not a count, because ranking covers them too.
    """
    groups: dict[str, list[Issue]] = {}
    untracked: list[Issue] = []
    for issue in issues:
        labels = _track_labels(issue, report)
        if not labels:
            untracked.append(issue)
            continue
        for label in labels:
            groups.setdefault(label[len(TRACK_PREFIX) :], []).append(issue)
    return groups, untracked


def _in_flight_reason(
    members: Sequence[Issue], prs: Sequence[OpenPR], *, single: bool = False
) -> str | None:
    """Return why the subject is in-flight, or None when it is plannable.

    A ``blocked`` member, a member carrying one of
    :data:`~forge.plan_staleness.GATED_LABELS`, or an open PR closing a
    member means execution is gated or underway; ranking it would
    mislead. The gate is the same for a track and for a lone issue —
    only the wording differs, since naming the member of a one-issue
    subject repeats its own line. Only the first gated label is named
    (alphabetical, then lowest member number): the line says why the
    subject is not rankable, not every reason.

    Args:
        members: The track's open issues, or the one untracked issue.
        prs: Open PRs.
        single: True when *members* is one untracked issue.

    Returns:
        The reason, or None.
    """
    blocked = sorted(m.number for m in members if BLOCKED_LABEL in m.labels)
    if blocked:
        if single:
            return "blocked"
        return f"blocked member(s): {' '.join(f'#{n}' for n in blocked)}"
    gated = sorted(
        (label, m.number)
        for m in members
        for label in sorted(GATED_LABELS & set(m.labels))
    )
    if gated:
        label, number = gated[0]
        if single:
            return f"waiting on {label}"
        return f"waiting on {label}: #{number}"
    return _open_pr_reason(members, prs, single=single)


def _open_pr_reason(
    members: Sequence[Issue], prs: Sequence[OpenPR], *, single: bool
) -> str | None:
    """Return why an open PR makes the subject in-flight, or None.

    Args:
        members: The track's open issues, or the one untracked issue.
        prs: Open PRs.
        single: True when *members* is one untracked issue.

    Returns:
        The reason, or None when no open PR closes a member.
    """
    numbers = {m.number for m in members}
    closing = sorted(pr.number for pr in prs if numbers & set(pr.closes))
    if not closing:
        return None
    closed = sorted(numbers & {n for pr in prs for n in pr.closes})
    if single:
        return f"open PR(s) {' '.join(f'#{n}' for n in closing)} close it"
    return (
        f"open PR(s) {' '.join(f'#{n}' for n in closing)} close member(s) "
        f"{' '.join(f'#{n}' for n in closed)}"
    )


def _restrict_groups(
    groups: dict[str, list[Issue]], only: Sequence[str], report: Report
) -> dict[str, list[Issue]]:
    """Restrict *groups* to the *only* track names, refusing malformed ones.

    Args:
        groups: Every open track group, keyed by track name.
        only: The requested track names, without the ``track:`` prefix.
        report: Report that receives a refusal per malformed name and a
            note per well-formed name no open issue carries.

    Returns:
        The groups whose name is in *only*.
    """
    wanted = set()
    for name in only:
        if _TRACK_NAME_RE.fullmatch(name) is None:
            report.unknown(f"refused: a track name must match {TRACK_NAME_PATTERN}")
        elif name not in groups:
            report.note(f"note: no open issue carries {TRACK_PREFIX}{name}")
        else:
            wanted.add(name)
    return {name: members for name, members in groups.items() if name in wanted}


def _tier_name(tier_rank: int) -> str:
    """Return the tier label for *tier_rank*, or ``untriaged`` past the end.

    Args:
        tier_rank: The rank into :data:`TIER_LABELS`.

    Returns:
        The label or ``untriaged``.
    """
    if tier_rank < len(TIER_LABELS):
        return TIER_LABELS[tier_rank]
    return "untriaged"


def _subject(entry: TrackEntry) -> tuple[str, str]:
    """Return how *entry* is named in a report line, and its extent.

    Args:
        entry: A ranked or in-flight entry.

    Returns:
        The subject (``track:<name>`` or ``#<number>``) and the extent
        clause: the member list for a track, ``untracked`` for an issue
        that stands alone, whose own number is already the subject.
    """
    if not entry.tracked:
        return f"#{entry.members[0]}", "untracked"
    members = " ".join(f"#{n}" for n in entry.members)
    return (
        f"{TRACK_PREFIX}{entry.name}",
        f"{len(entry.members)} member(s) ({members})",
    )


def _plan_ready_suffix(entry: TrackEntry) -> str:
    """Return the ``plan-ready`` clause for *entry*, empty when none is.

    Args:
        entry: A ranked or in-flight entry.

    Returns:
        The clause. A lone issue gets the bare word: listing the number
        would only repeat the subject.
    """
    if not entry.plan_ready:
        return ""
    if not entry.tracked:
        return "; plan-ready"
    return f"; plan-ready: {' '.join(f'#{n}' for n in entry.plan_ready)}"


def _order_line(position: int, entry: TrackEntry) -> str:
    """Return the ``order:`` report line for *entry* at *position*.

    Args:
        position: The one-based rank.
        entry: The ranked track, or untracked issue.

    Returns:
        The report line, with plan-ready members appended when present.
    """
    subject, extent = _subject(entry)
    return (
        f"order: {position} {subject} — tier {_tier_name(entry.tier_rank)}, "
        f"class {entry.category}, {extent}{_plan_ready_suffix(entry)}"
    )


def check_track_order(
    source: GitHubSource,
    cfg: TrackOrderCfg | None = None,
    only: Sequence[str] = (),
    *,
    with_untracked: bool = False,
) -> Report:
    """Rank open ``track:`` groups, and optionally lone issues, by priority keys.

    *only* restricts the ranking to the named tracks (without the
    ``track:`` prefix); a malformed name is refused. Tracks that are
    in-flight (a ``blocked`` member, or an open PR closing a member) are
    listed separately and never ranked. Ordering is informational: the
    report is clean unless a read failed.

    With *with_untracked*, every open issue carrying no ``track:`` label
    is ranked too, as a group of one, so the order covers the whole
    backlog rather than its tracked part. It is opt-in because it
    changes what a numbered line stands for, and it is ignored
    alongside *only*, which names tracks.

    Args:
        source: GitHub reads.
        cfg: The weights; None uses the shipped default.
        only: Track names to rank; empty for every open track.
        with_untracked: Rank untracked issues alongside the tracks.

    Returns:
        The report: one ``order:`` note per ranked subject, one
        ``in-flight:`` note per gated one, unknown when a listing fails.
    """
    report = Report()
    weights = cfg or TrackOrderCfg()
    issues = source.open_issues()
    prs = source.open_pull_requests()
    if issues is None or prs is None:
        report.unknown("unknown: could not list open issues and PRs from GitHub")
        return report
    groups, untracked = _group_tracks(issues, report)
    if only:
        groups = _restrict_groups(groups, only, report)
    ranked: list[TrackEntry] = []
    in_flight: list[tuple[TrackEntry, str]] = []
    for name, members in sorted(groups.items()):
        entry = _track_entry(name, members, weights)
        reason = _in_flight_reason(members, prs)
        if reason is None:
            ranked.append(entry)
        else:
            in_flight.append((entry, reason))
    covered = ""
    if with_untracked and not only:
        singles, gated_singles = _rank_untracked(untracked, prs, weights, report)
        ranked.extend(singles)
        in_flight.extend(gated_singles)
        # Says how many of the untracked issues the ranking actually
        # covers, which is not their count: the Index is skipped.
        covered = f" ({len(singles) + len(gated_singles)} covered)"
    report.note(
        f"track-order: {len(ranked)} ranked, {len(in_flight)} in-flight; "
        f"{len(issues)} open issues, {len(untracked)} untracked{covered}"
    )
    for position, entry in enumerate(sort_track_entries(ranked, weights), 1):
        report.note(_order_line(position, entry))
    for entry, reason in in_flight:
        subject, _ = _subject(entry)
        report.note(f"in-flight: {subject} — {reason}{_plan_ready_suffix(entry)}")
    return report
