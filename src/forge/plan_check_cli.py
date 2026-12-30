"""forge-plan-check — the command line over the plan checks.

A thin dispatcher, separate so the dependency direction stays one way:
the single-plan checks (:mod:`forge.plan_staleness`) and the set checks
(:mod:`forge.plan_tracks`) both import the shared helpers, and only this
module imports both. What each subcommand checks, and the exit codes,
are documented in those two modules.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final

from forge.config import load_config, read_tool_forge_section
from forge.gh_comments import (
    ValidationError,
    post_issue_comment,
    validate_no_ai_attribution,
)
from forge.git_utils import (
    configure_cli_logging,
    emit,
    fetch_quietly,
    own_login,
    repo_root,
    resolve_base_branch_ref,
)
from forge.plan_staleness import (
    EXIT_CLEAN,
    TAKEN_UP_MARKER,
    Report,
    check_claim,
    check_drift,
    check_eligibility,
    check_overlap,
    check_prerequisites,
    git_merge_log,
    parse_timestamp,
)
from forge.plan_staleness_gh import WRITE_PERMISSIONS, GhSource
from forge.plan_tracks import (
    TrackOrderCfg,
    check_current,
    check_merge_order,
    check_track_members,
    check_track_order,
    check_tracks,
    check_tracks_from_pr,
    collect_claims,
    fetch_pr_heads,
    git_merge_probe,
    track_order_cfg_from_table,
)
from forge.pr_delta import path_classifier


if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from forge.plan_staleness import GitHubSource
    from forge.pr_delta import PathClass


configure_cli_logging()
logger = logging.getLogger(__name__)

#: A representative source path: a configured shared-file glob matching it
#: would hide drift on real code, so such a glob is refused.
_SOURCE_PROBE: Final[str] = "src/pkg/module.py"


def _classifier(root: Path) -> Callable[[str], PathClass]:
    """Return the path classifier: built-in hub globs plus configured ones.

    Args:
        root: Repository root holding ``pyproject.toml``.

    Returns:
        The classifier; a malformed ``[tool.forge.plan_check].hub_paths``
        is ignored with a warning, leaving the built-in globs.
    """
    extra = read_tool_forge_section(root, "plan_check").get("hub_paths", [])
    if not (isinstance(extra, list) and all(isinstance(g, str) for g in extra)):
        logger.warning(
            "warning: [tool.forge.plan_check].hub_paths is not a list of "
            "strings; using the built-in shared-file globs only"
        )
        extra = []
    # A shared file is listed, never counted: a glob catching source code
    # would silence every real drift, so it is refused, not honoured.
    broad = [g for g in extra if path_classifier([g])(_SOURCE_PROBE) == "hub"]
    for glob in broad:
        logger.warning(
            "warning: [tool.forge.plan_check].hub_paths glob %r matches source "
            "files and is ignored — it would hide every real drift",
            glob,
        )
    return path_classifier([g for g in extra if g not in broad])


def _overlap_classifier() -> Callable[[str], PathClass]:
    """Return the classifier for ``overlap``, which needs no checkout.

    ``overlap`` reads only GitHub; outside a checkout there is no
    ``pyproject.toml`` to add shared-file globs from, so the built-in
    ones apply, said in a warning.

    Returns:
        The classifier.
    """
    try:
        return _classifier(repo_root())
    except SystemExit:
        logger.warning(
            "warning: not in a git checkout; using the built-in shared-file globs only"
        )
        return path_classifier()


def _since_arg(value: str) -> datetime:
    """Argparse type for ``--since``: an ISO-8601 timestamp.

    Args:
        value: Command-line text to parse.

    Returns:
        The parsed timestamp.
    """
    try:
        return parse_timestamp(value)
    except ValueError as exc:
        msg = f"not an ISO-8601 timestamp: {value!r}"
        raise argparse.ArgumentTypeError(msg) from exc


def _add_base(parser: argparse.ArgumentParser) -> None:
    """Add the shared ``--base`` option to *parser*.

    Args:
        parser: A subcommand parser.
    """
    parser.add_argument(
        "--base", help="Base branch (default: [tool.forge].base_branch)."
    )


def _build_parser() -> argparse.ArgumentParser:
    """Return the ``forge-plan-check`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="forge-plan-check",
        description="Mechanical premise and prerequisite checks for a plan, or a "
        "set of issues or PRs (exit 0 clean, 1 finding, 2 unknown or refused).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    prereq = sub.add_parser("prerequisites", help="Have all Requires: entries landed?")
    prereq.add_argument("issue", type=int)
    eligible = sub.add_parser(
        "eligible", help="Is the issue plannable (author write access or endorsed)?"
    )
    eligible.add_argument("issue", type=int)
    drift = sub.add_parser("drift", help="Merges touching the plan's files since.")
    drift.add_argument("issue", type=int)
    drift.add_argument(
        "--since",
        type=_since_arg,
        help="ISO-8601 cut-off (default: when the authenticated plan was posted).",
    )
    _add_base(drift)
    overlap = sub.add_parser("overlap", help="Open issues naming a merged PR's files.")
    overlap.add_argument("pr", type=int)
    tracks = sub.add_parser(
        "tracks", help="Open issues sharing files with each other and with open PRs."
    )
    tracks.add_argument(
        "issues", type=int, nargs="*", help="Issues to consider (default: all open)."
    )
    focus = tracks.add_mutually_exclusive_group()
    focus.add_argument(
        "--focus",
        type=int,
        nargs="+",
        default=[],
        metavar="ISSUE",
        help="Report only the overlaps involving these issues (e.g. newly filed).",
    )
    focus.add_argument(
        "--from-pr",
        type=int,
        metavar="N",
        help="Focus on the Follow-ups: line of PR N's newest write-access wrap-up.",
    )
    members = sub.add_parser(
        "track-members",
        help="Open issues whose authenticated plan places them in a track.",
    )
    members.add_argument("name", help="Track name, without the track: prefix.")
    current = sub.add_parser(
        "current", help="Merges touching each issue's files since it was filed."
    )
    current.add_argument("issues", type=int, nargs="+")
    _add_base(current)
    order = sub.add_parser(
        "merge-order", help="Probe open PRs for conflicts and suggest a merge order."
    )
    order.add_argument(
        "prs", type=int, nargs="*", help="PRs to order (default: all open)."
    )
    _add_base(order)
    track_order = sub.add_parser(
        "track-order",
        help="Rank open track: groups by tier, category, size, newest member.",
    )
    track_order.add_argument(
        "names",
        nargs="*",
        help="Restrict to these track names, without the track: prefix.",
    )
    track_order.add_argument(
        "--with-untracked",
        action="store_true",
        help="Rank issues carrying no track: label too, each as a group of "
        "one, so the order covers the whole backlog. Ignored when track "
        "names are given.",
    )
    claim = sub.add_parser(
        "claim",
        help="Collision check over taken-up claims on an issue; "
        "--post claims it after a clean check.",
    )
    claim.add_argument("issue", type=int)
    claim.add_argument(
        "--post",
        action="store_true",
        help="Post the frozen taken-up marker after a clean read check.",
    )
    claim.add_argument("--branch", help="Branch name; required with --post.")
    claimed = sub.add_parser(
        "claimed",
        help="Open issues whose taken-up claim is still in execution; "
        "prints bare issue IDs, one per line, unless --json is given.",
    )
    claimed.add_argument(
        "issues", type=int, nargs="*", help="Issues to check (default: all open)."
    )
    claimed.add_argument(
        "--json",
        action="store_true",
        help="Print the in-execution claims as a JSON array with author, "
        "date and branch per issue.",
    )
    return parser


def _base_ref(base: str | None, root: Path) -> tuple[str, str] | Report:
    """Resolve and refresh the base ref, or return the refusal.

    Args:
        base: ``--base`` value, or None for the configured base branch.
        root: Repository root.

    Returns:
        ``(base_branch, base_ref)``, or a report holding the refusal.
    """
    base_branch = base or load_config(root).base_branch
    base_ref = resolve_base_branch_ref(root, base_branch)
    report = Report()
    if base_ref is None:
        report.unknown(f"refused: base branch {base_branch!r} does not resolve")
        return report
    if base_ref.startswith("origin/") and not fetch_quietly(
        root, "origin", base_branch
    ):
        report.unknown(f"unknown: could not fetch {base_ref}; history may be stale")
        return report
    return base_branch, base_ref


def _local_note(report: Report, base_ref: str) -> Report:
    """Open *report* with a note when history came from an unfetched local ref.

    Args:
        report: The check's report.
        base_ref: The resolved base ref.

    Returns:
        *report*, annotated.
    """
    if not base_ref.startswith("origin/"):
        report.lines.insert(
            0, f"note: history read from local {base_ref}; it was not fetched"
        )
    return report


def _track_order_cfg(root: Path) -> TrackOrderCfg:
    """Return the track-order weights: shipped default plus configured overrides.

    Args:
        root: Repository root holding ``pyproject.toml``.

    Returns:
        The weights; a malformed ``[tool.forge.plan_check].track_order``
        is warned about and replaced by the shipped default.
    """
    raw = read_tool_forge_section(root, "plan_check").get("track_order", {})
    return track_order_cfg_from_table(
        raw, lambda msg: logger.warning("warning: %s", msg)
    )


def _run_drift(args: argparse.Namespace, source: GitHubSource) -> Report:
    """Resolve and refresh the base ref, then run the drift check.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The drift report.
    """
    root = repo_root()
    resolved = _base_ref(args.base, root)
    if isinstance(resolved, Report):
        return resolved
    base_ref = resolved[1]
    report = check_drift(
        source,
        args.issue,
        since=args.since,
        log_merges=git_merge_log(root, base_ref),
        classify=_classifier(root),
    )
    return _local_note(report, base_ref)


def _run_current(args: argparse.Namespace, source: GitHubSource) -> Report:
    """Resolve and refresh the base ref, then run the set currency check.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The report.
    """
    root = repo_root()
    resolved = _base_ref(args.base, root)
    if isinstance(resolved, Report):
        return resolved
    base_ref = resolved[1]
    report = check_current(
        source,
        args.issues,
        log_merges=git_merge_log(root, base_ref),
        classify=_classifier(root),
    )
    return _local_note(report, base_ref)


def _run_merge_order(args: argparse.Namespace, source: GitHubSource) -> Report:
    """List open PRs on the base, fetch their heads, then probe and order them.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The report.
    """
    root = repo_root()
    resolved = _base_ref(args.base, root)
    if isinstance(resolved, Report):
        return resolved
    base_branch, base_ref = resolved
    report = Report()
    listed = source.open_pull_requests()
    if listed is None:
        report.unknown("unknown: could not list open PRs from GitHub")
        return report
    named = set(args.prs)
    for number in sorted(named - {pr.number for pr in listed}):
        report.unknown(f"refused: PR #{number} is not open")
    candidates = []
    for pr in listed:
        if named and pr.number not in named:
            continue
        if pr.base_ref != base_branch:
            report.note(f"note: PR #{pr.number} targets another branch; skipped")
            continue
        candidates.append(pr)
    fetched = fetch_pr_heads(root, candidates, report)
    report.absorb(check_merge_order(fetched, base_ref, git_merge_probe(root)))
    return _local_note(report, base_ref)


def _claim_body(branch: str) -> str:
    """Return the frozen claim marker body for *branch*.

    Args:
        branch: Branch the claim names.

    Returns:
        The ``[sentinel] taken up — branch <name>, <date>`` line.
    """
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    return f"{TAKEN_UP_MARKER} — branch {branch}, {today}"


def _claim_post_refusal(args: argparse.Namespace, source: GitHubSource) -> str | None:
    """Return the refusal reason for a claim post, or None when it may proceed.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The refusal line, or None when the issue is open and the caller
        has write access.
    """
    issue = source.issue(args.issue)
    if issue is None or issue.state != "open":
        return f"refused: issue #{args.issue} is not open"
    me = own_login()
    if me is None:
        return "refused: could not determine the gh login"
    permission = source.permission(me)
    if permission is None or permission not in WRITE_PERMISSIONS:
        return f"refused: {me} lacks write access on this repo"
    return None


def _run_claim(args: argparse.Namespace, source: GitHubSource) -> Report:
    """Run the claim check, posting the frozen marker when ``--post`` is given.

    The read check gates the post: a finding (another session holds the
    issue) or an unknown refuses it. The post itself refuses a closed
    issue, a caller without write access, and a marker the attribution
    check rejects.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The report; ``posted: <url>`` on a successful claim.
    """
    report = check_claim(source, args.issue)
    if not args.post:
        return report
    if report.exit_code != EXIT_CLEAN:
        report.note("refused: not posting over the finding or unknown above")
        return report
    refusal = _claim_post_refusal(args, source)
    if refusal is not None:
        report.unknown(refusal)
        return report
    body = _claim_body(args.branch)
    try:
        validate_no_ai_attribution(body)
    except ValidationError as exc:
        report.unknown(f"refused: the marker trips the attribution check: {exc}")
        return report
    url = post_issue_comment(args.issue, body)
    if url is None:
        report.unknown(f"unknown: could not post the claim on #{args.issue}")
        return report
    report.note(f"posted: {url}")
    return report


def _run_claimed(args: argparse.Namespace, source: GitHubSource) -> Report:
    """List the in-execution claims as bare IDs, or as JSON with ``--json``.

    Stdout carries only the machine-readable listing (one bare issue ID
    per line, or a JSON array), so the output stays pipeable; the report's
    unknowns go to the log and its exit code is the subcommand's.

    Args:
        args: Parsed command-line arguments.
        source: GitHub reader to query.

    Returns:
        The report behind the listing.
    """
    claimed, report = collect_claims(source, args.issues or None)
    if args.json:
        payload = [
            {
                "number": c.number,
                "author": c.author,
                "claimed_at": c.claimed_at,
                "branch": c.branch,
            }
            for c in claimed
        ]
        emit(json.dumps(payload, indent=2))
    else:
        for claim in claimed:
            emit(str(claim.number))
    for line in report.lines:
        if line.startswith("unknown:"):
            logger.warning("%s", line)
    return report


def main(argv: list[str] | None = None, source: GitHubSource | None = None) -> int:
    """Run one ``forge-plan-check`` subcommand and print its report.

    Args:
        argv: Argument vector (defaults to ``sys.argv``).
        source: GitHub reads; defaults to :class:`GhSource`.

    Returns:
        0 clean, 1 finding, 2 unknown or refused.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "claim" and args.post and not args.branch:
        parser.error("--branch is required with --post")
    gh: GitHubSource = source if source is not None else GhSource()
    runners = {
        "prerequisites": lambda: check_prerequisites(gh, args.issue),
        "eligible": lambda: check_eligibility(gh, args.issue),
        "claim": lambda: _run_claim(args, gh),
        "claimed": lambda: _run_claimed(args, gh),
        "drift": lambda: _run_drift(args, gh),
        "overlap": lambda: check_overlap(gh, args.pr, classify=_overlap_classifier()),
        "tracks": lambda: (
            check_tracks(gh, args.issues, focus=args.focus)
            if args.from_pr is None
            else check_tracks_from_pr(gh, args.from_pr, args.issues)
        ),
        "track-members": lambda: check_track_members(gh, args.name),
        "current": lambda: _run_current(args, gh),
        "merge-order": lambda: _run_merge_order(args, gh),
        "track-order": lambda: check_track_order(
            gh,
            cfg=_track_order_cfg(repo_root()),
            only=args.names,
            with_untracked=args.with_untracked,
        ),
    }
    report = runners[args.command]()
    # ``claimed`` emits its own machine-readable listing; rendering the
    # report on top would break the bare-ID pipe.
    if args.command != "claimed":
        emit(report.render())
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
