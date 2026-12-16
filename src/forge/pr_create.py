"""forge-pr-create — publish a pull request from the branch being published.

The verification gate has to answer one question before a pull request
exists: does a wrap-up verify the tree about to be published? Answering it
used to mean a guard reading the ``gh pr create`` command an agent typed
and inferring the branch from its text. That inference cannot be made
reliable. The text carries free-form ``--title`` and ``--body`` prose that
can contain anything a flag looks like, a repeated flag resolves the
opposite way in a linear scan than it does in a real parser, and the guard
runs in the session's checkout, which is not necessarily the one holding
the branch. Two working steering proofs came out of review: both allowed
publishing a branch with no wrap-up at all.

This command removes the inference instead of improving it. It runs in the
checkout it publishes, so the branch is not a guess — it is where the
process is standing. It verifies that checkout's own wrap-up against that
checkout's own HEAD, earns the light and emergency escapes
in the same place, refuses a branch with no CVE scan since it left its
base (in every mode, emergency included) or one behind or conflicting with
that base, and only then creates the pull request. The guard's
job shrinks to refusing the raw command, which is a question about the
command's *name* and needs no understanding of its arguments.

That shape is not new here: ``forge-pr-wrapup post`` and
``block_raw_wrapup_post`` already moved wrap-up posting behind a command
for the same reason. A hook sees what an agent types, never what a forge
command does inside itself.

Usage:

- ``forge-pr-create --base main --title "…" --body-file body.md``
- ``forge-pr-create --draft --base main --title "…" --body-file body.md``
- extra ``gh`` flags after ``--`` are passed through untouched.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Final, cast

from forge import emergency, pip_audit_json
from forge.changelog_fragments import branch_added_fragments
from forge.config import load_config
from forge.git_utils import (
    behind_ahead,
    code_health_dir,
    configure_cli_logging,
    fetch_quietly,
    fork_point_time,
    merge_tree_clean,
    repo_root,
    resolve_base_branch_ref,
    resolve_current_branch,
    run_git,
)
from forge.pr_delta import ISSUE_REF_RE, find_loose_closing_refs, unlisted_closing_refs
from forge.pr_plan import classify
from forge.pr_wrapup import WRAPUP_NAME, base_sync_verdict, wrapup_names_head
from forge.precommit import install_refresh_hint, resolve_steps
from forge.text_budget import BUDGET_RULE, length_verdict, refusal_threshold


configure_cli_logging()
logger = logging.getLogger(__name__)


SHORT_FLAG_LENGTH: Final[int] = 2

# Each wrap-up mode that skips reporters on the author's classification,
# mapped to the classifier verdict that must be reproduced at publish
# time. Declaring the mode is a claim; re-running the classifier is the
# proof. A mode absent here (light-docs, delta) writes no marker line, so
# it has nothing to re-earn.
EARNED_WRAPUP_MODES: Final[dict[str, str]] = {
    "light": "light-code",
}

# Passthrough is an ALLOWLIST, not a denylist. It forwards to a
# third-party tool whose flag set grows, so a list of refusals silently
# stops covering the surface the day that tool adds a flag doing the same
# job under another name. An allowlist fails the other way: something
# unrecognised is refused until someone deliberately permits it.
#
# Everything this command sets itself is absent by construction — base,
# head, title, body, body-file, draft, repo. So are the fill flags, which
# derive title and body from commits and would therefore overwrite values
# this command owns; a denylist would have forwarded those, because it
# never occurred to me to name them.
ALLOWED_PASSTHROUGH: Final[frozenset[str]] = frozenset(
    {
        "--assignee",
        "-a",
        "--label",
        "-l",
        "--milestone",
        "-m",
        "--project",
        "-p",
        "--reviewer",
        "-r",
        "--no-maintainer-edit",
    }
)


def _disallowed_passthrough(extra: list[str]) -> str | None:
    """Return the first passthrough flag that is not on the allowlist.

    Walks tokens rather than filtering them: a token that does not begin
    with ``-`` is a value belonging to the flag before it, not a flag to
    judge. Both the ``=``-joined and attached short forms are normalised
    first, because all three reach the same parser.

    Args:
        extra: Passthrough tokens.

    Returns:
        The offending token, or ``None`` when every flag is allowed.
    """
    for tok in extra:
        if not tok.startswith("-"):
            continue
        bare = tok.split("=", 1)[0]
        if bare in ALLOWED_PASSTHROUGH:
            continue
        if (
            len(bare) > SHORT_FLAG_LENGTH
            and not bare.startswith("--")
            and bare[:SHORT_FLAG_LENGTH] in ALLOWED_PASSTHROUGH
        ):
            continue
        return tok
    return None


def _earn_escape(root: Path, base: str, declared: str) -> str | None:
    """Re-run the classifier so a reporter-skipping wrap-up is earned, not asserted.

    A ``light`` wrap-up skips reporters, so the escape is proved at
    publish time rather than taken on the author's word. The classifier
    is called as a function, not shelled out to and re-parsed: one
    implementation, and its verdict cannot drift from the CLI's. Fails
    CLOSED — any error or any verdict but the one
    :data:`EARNED_WRAPUP_MODES` names for *declared* refuses.

    Args:
        root: Checkout holding the branch.
        base: Base branch the diff is classified against.
        declared: The wrap-up's ``wrapup-mode:`` value, a key of
            :data:`EARNED_WRAPUP_MODES`.

    Returns:
        A refusal reason, or ``None``.
    """
    required = EARNED_WRAPUP_MODES[declared]
    claim = f"the wrap-up declares wrapup-mode: {declared}"
    configured = (load_config(root).base_branch or "").strip()
    if not configured:
        return (
            f"{claim} but no [tool.forge] base_branch resolves the base to "
            "classify against — author the full wrap-up."
        )
    if configured != base:
        return (
            f"{claim} but this publishes against '{base}' while [tool.forge] "
            f"base_branch is '{configured}'. The {declared} escape is judged "
            "against the configured base, so the two must agree."
        )
    try:
        mode = classify(root, f"origin/{configured}", None).mode
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        logger.warning(
            "classifier failed; refusing the %s escape", declared, exc_info=True
        )
        mode = ""
    if mode != required:
        return (
            f"{claim} but the classifier reads this diff as "
            f"'{mode or 'unclassifiable'}' against origin/{configured} — the "
            f"{declared} escape is not earned. Author the full wrap-up."
        )
    return None


def _claim_emergency(root: Path, branch: str) -> str | None:
    """Claim the armed emergency bypass for this publish, or refuse.

    Exactly one publication per ``forge-emergency start``, which filed a
    public ledger issue first. The claim reserves the bypass without
    spending it: it is spent only once the PR exists (see
    :func:`_publish_emergency`), so a publish that fails hands it back
    instead of burning it. Fails CLOSED.

    Args:
        root: Checkout holding the branch.
        branch: Branch being published, recorded with the claim.

    Returns:
        A refusal reason, or ``None`` when the bypass is claimed.
    """
    try:
        claimed = emergency.claim(root, branch)
    except OSError as exc:
        return f"the emergency sentinel could not be read ({exc})."
    if claimed != 0:
        return (
            "wrapup-mode: emergency but no armed bypass (not started, expired, "
            "already spent, or claimed by another publish). A human arms one "
            "with `forge-emergency start --reason ...` — agents only on "
            "explicit user instruction."
        )
    return None


def _pr_number_from_url(stdout: str) -> int | None:
    """Return the PR number from the URL ``gh pr create`` prints, if any.

    Args:
        stdout: ``gh pr create`` standard output.

    Returns:
        The number, or ``None`` when no PR URL is present.
    """
    match = re.search(r"/pull/(\d+)\s*$", stdout.strip())
    return int(match.group(1)) if match else None


def _existing_pr(branch: str) -> list[int] | None:
    """List open PRs whose head is *branch*.

    Open only: a closed or merged PR from an earlier use of the same
    branch name is not one this publish created, and naming it would
    invite recording the wrong PR.

    Args:
        branch: Branch that was being published.

    Returns:
        The PR numbers — empty means definitely none — or ``None`` when
        ``gh`` cannot answer, which is not the same as "none".
    """
    try:
        proc = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--head",
                branch,
                "--state",
                "open",
                "--json",
                "number",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    try:
        rows = json.loads(proc.stdout)
        return [int(row["number"]) for row in rows]
    except (ValueError, TypeError, KeyError):
        return None


def _publish_emergency(root: Path, branch: str, cmd: list[str]) -> int:
    """Run ``gh pr create`` under a claimed bypass, then commit or release it.

    Success with a PR URL spends the bypass with that PR number. A
    definite failure — gh never ran, or it failed and no open PR exists
    for the branch — releases the claim so the bypass survives for a
    retry. Any
    other outcome is unclear (a PR may exist), so the claim is held and
    the recovery is named: guessing either way could burn a bypass or
    orphan a published PR's verification debt.

    Args:
        root: Checkout holding the branch.
        branch: Branch being published.
        cmd: The full ``gh pr create`` argv.

    Returns:
        ``0`` when the PR was created, ``2`` otherwise.
    """
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, check=False)
    except OSError:
        emergency.release(root)
        logger.exception(
            "REFUSED: could not run gh — the emergency bypass was released and "
            "is still armed. Install the GitHub CLI and retry."
        )
        return 2
    sys.stdout.write(proc.stdout)
    number = _pr_number_from_url(proc.stdout) if proc.returncode == 0 else None
    if number is not None:
        if emergency.commit(root, number) != 0:
            logger.error(
                "PR #%d was created, but the emergency spend could not be "
                "recorded, so the ledger does not name it. Check "
                "`forge-emergency status` and comment the PR on the ledger.",
                number,
            )
            return 0
        logger.warning(
            "EMERGENCY bypass consumed by PR #%d — it publishes without "
            "verification; retro-verification is owed on the ledger issue.",
            number,
        )
        return 0
    existing = _existing_pr(branch)
    # Only a failed create may release: after a reported success an empty
    # listing more likely lags than proves no PR exists.
    if existing == [] and proc.returncode != 0:
        emergency.release(root)
        logger.error(
            "gh pr create failed and no PR exists for '%s' — the emergency "
            "bypass was released and is still armed; retry forge-pr-create.",
            branch,
        )
        return 2
    if existing:
        found = "open PR(s) on this branch: " + ", ".join(f"#{n}" for n in existing)
    else:
        found = "whether a PR was created cannot be determined"
    logger.error(
        "emergency publish outcome unclear (%s). The bypass stays claimed. %s",
        found,
        emergency.RECOVERY_HINT,
    )
    return 0 if proc.returncode == 0 else 2


def _read_verified_wrapup(root: Path, branch: str) -> tuple[str | None, str | None]:
    """Read the wrap-up and confirm it verifies this checkout's HEAD.

    Args:
        root: Checkout holding the branch.
        branch: Branch being published, for the messages.

    Returns:
        ``(text, None)`` once the wrap-up is confirmed to verify HEAD, or
        ``(None, reason)`` naming why it does not.
    """
    wrapup = code_health_dir(root) / WRAPUP_NAME
    if not wrapup.is_file():
        return None, (
            f"no authored wrap-up at {wrapup} for branch '{branch}'. "
            "Author it (`/forge-pr` Step 3.92) before publishing."
        )
    try:
        text = wrapup.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, f"{wrapup} cannot be read ({exc}), so nothing can be verified."
    head = run_git("rev-parse", "HEAD", cwd=root, check=False).strip()
    if not head:
        return None, f"{root} is not a git checkout, so nothing can be verified."
    if not wrapup_names_head(text, head):
        return None, (
            f"{wrapup} does not name {head[:7]} in a verified-at: line — "
            "it was authored for a different tree. Re-run /forge-pr Step 3.92."
        )
    return text, None


def _cve_scan_refusal(root: Path, base: str) -> str | None:
    """Refuse a branch with no trustworthy CVE scan since it left *base*.

    The scan runs once per branch at commit time, so "scan before
    publishing" held only while every author remembered to force one.
    This checks freshness only — whether the ``pip_audit`` sidecar records
    a scan after the fork point, by the same test the step's branch
    cadence uses (:func:`forge.pip_audit_json.scan_postdates_fork`). What
    the scan found stays the step's business: ``[tool.forge.pip_audit]
    .blocking`` decides whether findings stop anything.

    Exempt only when the repo's step selection does not run ``pip_audit``
    at all — a repo that disabled the scan has no scan to demand. A
    selection that cannot be read (a step-name typo) refuses with that
    error rather than exempting: a typo must not switch the gate off.

    Args:
        root: Checkout holding the branch.
        base: Base branch the PR targets (``--base``).

    Returns:
        A refusal reason, or ``None``.
    """
    try:
        steps = resolve_steps(root, skip=(), only=())
    except ValueError as exc:
        return (
            f"the pre-commit step selection cannot be read ({exc}), so whether "
            "this repo runs the CVE scan is unknown. Fix [tool.forge.precommit]."
        )
    if all(step.name != "pip_audit" for step in steps):
        return None
    forked_at = fork_point_time(root, base)
    if forked_at is None:
        return (
            f"the point where this branch left '{base}' cannot be found, so "
            "whether a CVE scan ran since then is unknown. Fetch the base "
            f"(`git fetch origin {base}`) and retry."
        )
    scanned_at = pip_audit_json.sidecar_scanned_at(root)
    if pip_audit_json.scan_postdates_fork(scanned_at, forked_at):
        return None
    sidecar = code_health_dir(root) / pip_audit_json.SIDECAR_NAME
    state = (
        "records no usable scan time"
        if scanned_at is None
        else f"holds a scan from before this branch left '{base}'"
    )
    return (
        f"{sidecar} {state}, so no CVE scan is known to have run on this "
        "branch. Scan now with `FORGE_PIP_AUDIT_FORCE=1 forge-precommit "
        "--only pip_audit`; if it reports pip-audit missing or unparseable, "
        f"refresh the install ({install_refresh_hint(root)}) and scan again."
    )


def _base_sync_refusal(root: Path, base: str, *, emergency: bool) -> str | None:
    """Refuse a branch that is behind or conflicting with ``origin/<base>``.

    ``forge-pr-wrapup post`` refuses the same branch minutes later, after
    the pull request is public and reviewers are notified; refusing here,
    before it exists, costs nothing to retry. The base can move during
    verification, so the ``/forge-pr`` base-sync gate that ran earlier does not
    cover this. The rule itself is :func:`forge.pr_wrapup.base_sync_verdict`,
    shared with the post; an unreadable base or an untestable merge is a
    warning, not a refusal.

    Args:
        root: Checkout holding the branch.
        base: Base branch name.
        emergency: Whether the wrap-up declares an emergency publication.

    Returns:
        A refusal reason, or ``None``.
    """
    if not fetch_quietly(root, "origin", base):
        logger.warning(
            "could not fetch origin/%s; publishing without the base-sync check",
            base,
        )
        return None
    clean = merge_tree_clean(root, f"origin/{base}", "HEAD")
    if clean is None:
        logger.warning(
            "could not test a merge with origin/%s; conflict check skipped", base
        )
    counts = behind_ahead(root, f"origin/{base}")
    refusals, notes = base_sync_verdict(
        conflicting=clean is False,
        behind=counts[0] if counts is not None else None,
        emergency=emergency,
        base=base,
        rerun="/forge-pr",
    )
    if refusals:
        return refusals[0]
    for note in notes:
        logger.warning("%s", note)
    return None


def _gate(root: Path, branch: str, base: str) -> tuple[str | None, bool]:
    """Return why publication is refused, and whether it is an emergency.

    Every check runs against *root*, which is the checkout holding the
    branch being published. That is the whole point of the command: the
    tree judged and the tree published are the same tree by construction,
    not by inference from command text. An emergency wrap-up is only
    recognised here; the bypass is claimed later, as the last step before
    publishing, so no refusal can follow a claim. Every mode, emergency
    included, also needs a CVE scan since the branch left its base
    (:func:`_cve_scan_refusal`) and a branch current with that base
    (:func:`_base_sync_refusal`).

    Args:
        root: Checkout holding the branch.
        branch: Branch being published, for the messages.
        base: Base branch the diff is classified against.

    Returns:
        ``(reason, emergency)`` — a refusal reason or ``None``, and whether
        the wrap-up declares ``wrapup-mode: emergency``.
    """
    text, reason = _read_verified_wrapup(root, branch)
    if reason is not None:
        return reason, False
    # Invariant: if reason is None, text is a valid string (per _read_verified_wrapup).
    text = cast("str", text)
    # Traceability is never deferred, only verification: the HEAD match
    # above applies to an emergency publication too. So does the CVE scan's
    # freshness — an emergency defers the review ceremony, not whether the
    # dependencies were scanned.
    scan_refusal = _cve_scan_refusal(root, base)
    if scan_refusal is not None:
        return scan_refusal, False
    is_emergency = bool(
        re.search(r"^wrapup-mode:[ \t]*emergency[ \t]*$", text, re.MULTILINE)
    )
    sync_refusal = _base_sync_refusal(root, base, emergency=is_emergency)
    if sync_refusal is not None:
        return sync_refusal, False
    if is_emergency:
        return None, True
    for declared in EARNED_WRAPUP_MODES:
        marker = rf"^wrapup-mode:[ \t]*{re.escape(declared)}[ \t]*$"
        if re.search(marker, text, re.MULTILINE):
            return _earn_escape(root, base, declared), False
    return None, False


#: Ceiling for a PR description — FOUNDATION §6 "PR descriptions".
#:
#: Stated in §6 and in `agents/pr-manager.md`, and until now read by no
#: code: the description was the people-facing text with a number nobody
#: enforced. It is checked here, where the body is already in hand, and
#: is a ceiling, never a length to write toward: over it warns, far
#: past it refuses (:mod:`forge.text_budget`).
PR_BODY_WORD_CEILING: Final[int] = 300

#: ``--body-file`` values that mean stdin. ``gh`` reads ``-`` from stdin
#: on every harness, but ``/dev/stdin`` is read empty by ``gh`` under some
#: harnesses (Vibe), so every alias is normalised to ``-`` before it
#: reaches ``gh`` — and read here so the local checks below still run.
STDIN_BODY_ALIASES: Final[frozenset[str]] = frozenset({"-", "/dev/stdin", "/dev/fd/0"})


def _is_stdin_body(body_file: str) -> bool:
    """Return whether *body_file* is a stdin alias.

    Args:
        body_file: The ``--body-file`` value.

    Returns:
        ``True`` when the value names stdin in any accepted spelling.
    """
    return body_file in STDIN_BODY_ALIASES


def _read_body(body_file: str) -> str | None:
    """Return the PR body's text, or ``None`` when it cannot be read here.

    Stdin aliases (``-``, ``/dev/stdin``, ``/dev/fd/0``) are read from
    ``sys.stdin`` so the length and close-keyword checks below apply to
    heredoc bodies too — under some harnesses ``gh`` itself reads an empty
    stdin, which is exactly the 0-char-body bug this read prevents. An
    unreadable file is left for ``gh`` to report, so it changes nothing
    here. One read serves every body advisory below.

    Args:
        body_file: The ``--body-file`` value, as ``gh`` will read it.

    Returns:
        The body text, or ``None``.
    """
    if _is_stdin_body(body_file):
        try:
            return sys.stdin.read()
        except OSError:
            return None
    try:
        return Path(body_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _body_length_refusal(body: str) -> str | None:
    """Return the refusal for a description far past its ceiling, or ``None``.

    Over the ceiling warns and publishes; past
    :func:`~forge.text_budget.refusal_threshold` it refuses, because a
    description that long is carrying the bookkeeping §6 keeps out of it.

    Args:
        body: The PR body text.

    Returns:
        The refusal message, or ``None`` when the body may publish.
    """
    words = len(body.split())
    verdict = length_verdict(words, PR_BODY_WORD_CEILING)
    if verdict == "refuse":
        return (
            f"PR description is {words} words, past the "
            f"{refusal_threshold(PR_BODY_WORD_CEILING)} allowed for a "
            f"{PR_BODY_WORD_CEILING}-word ceiling (FOUNDATION §6). "
            f"{BUDGET_RULE} Summary and Changes carry the change; release "
            "bookkeeping, check status and word counts for this repo's own "
            "documents belong nowhere in it."
        )
    if verdict == "warn":
        logger.warning(
            "PR description is %d words, over the %d-word ceiling "
            "(FOUNDATION §6) — publishing anyway. %s",
            words,
            PR_BODY_WORD_CEILING,
            BUDGET_RULE,
        )
    return None


#: A bare number token inside a branch name — `fix/foo-1154` names #1154
#: without the `#` a commit message would need. Branch names carry no
#: spaces, so any digit run delimited by non-digits is a candidate.
_BRANCH_NUMBER_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:^|[^0-9])(\d{1,7})(?=$|[^0-9])"
)


def _branch_issue_refs(root: Path, base: str, branch: str) -> set[int]:
    """Return the issue numbers this branch itself names.

    The ownership evidence for a body's close keywords: the branch
    name, every commit message since the base, and the branch's changelog
    fragment(s) — the three places a PR's own text names its issue.

    Args:
        root: Checkout holding the branch.
        base: Base branch name the PR targets (``--base``).
        branch: Branch being published.

    Returns:
        Every issue number any of those three mention.
    """
    refs: set[int] = {int(m.group(1)) for m in ISSUE_REF_RE.finditer(branch)}
    refs.update(int(m.group(1)) for m in _BRANCH_NUMBER_RE.finditer(branch))
    base_ref = resolve_base_branch_ref(root, base)
    log_range = f"{base_ref}..HEAD" if base_ref else "HEAD"
    messages = run_git("log", "--format=%B", log_range, cwd=root, check=False)
    refs.update(int(m.group(1)) for m in ISSUE_REF_RE.finditer(messages))
    for fragment in branch_added_fragments(root, base_ref=base_ref):
        refs.update(int(m.group(1)) for m in ISSUE_REF_RE.finditer(fragment))
        try:
            text = (root / fragment).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        refs.update(int(m.group(1)) for m in ISSUE_REF_RE.finditer(text))
    return refs


def _unconnected_close_refusal(
    body: str, root: Path, base: str, branch: str
) -> str | None:
    """Refuse close keywords naming an issue the branch has no connection to.

    A stale ``--body-file`` publishes another PR's description verbatim,
    close keywords included, and a close keyword closes the whole issue
    on merge however little the PR delivers (FOUNDATION §6). A body whose
    close keywords name an issue no commit message, changelog fragment or
    the branch name mentions is almost certainly that stale, so it is
    refused, not warned about.

    Args:
        body: The PR body text.
        root: Checkout holding the branch.
        base: Base branch name the PR targets (``--base``).
        branch: Branch being published.

    Returns:
        The refusal message naming the unconnected issues, or ``None``
        when every closing ref is connected (or there are none).
    """
    refs = find_loose_closing_refs(body)
    if not refs:
        return None
    connected = _branch_issue_refs(root, base, branch)
    unconnected = [ref for ref in refs if ref not in connected]
    if not unconnected:
        return None
    names = ", ".join(f"#{ref}" for ref in unconnected)
    plural = "s" if len(unconnected) > 1 else ""
    return (
        f"the PR body's close keywords name {names}, but branch '{branch}' "
        f"has no connection to issue{plural} {names} — no commit message, "
        "changelog fragment or the branch name mentions "
        f"{'them' if len(unconnected) > 1 else 'it'}. A stale --body-file "
        "publishes another PR's description, and merging would close an "
        "issue this branch never touched. Rewrite the body for this branch."
    )


def _warn_unlisted_closes(body: str) -> None:
    """Warn when the body would close an issue forge's summary does not list.

    Advisory only, like every check here: it never changes whether
    publication proceeds.

    Args:
        body: The PR body text.
    """
    unlisted = unlisted_closing_refs(body)
    if not unlisted:
        return
    refs = ", ".join(f"#{ref}" for ref in unlisted)
    logger.warning(
        "GitHub would close %s if this merges into the default branch, although "
        "forge's closing-keyword check does not list %s (a close keyword closes "
        "the whole issue wherever it appears in the description; write "
        '"Part of #N" for partial delivery).',
        refs,
        "it" if len(unlisted) == 1 else "them",
    )


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="forge-pr-create",
        description=(
            "Verify the branch being published, then create its pull request."
        ),
    )
    parser.add_argument("--base", required=True, help="Base branch for the PR.")
    parser.add_argument("--title", required=True, help="PR title.")
    parser.add_argument("--body-file", required=True, help="File holding the PR body.")
    parser.add_argument("--draft", action="store_true", help="Open it as a draft.")
    parser.add_argument(
        "passthrough",
        nargs=argparse.REMAINDER,
        help="Extra gh flags after `--`, passed through untouched.",
    )
    return parser


def main() -> int:
    """Entry point for ``forge-pr-create``.

    Returns:
        ``0`` when the pull request was created, ``2`` when publication is
        refused or the underlying command failed. Refusing is the default
        for anything unclear: a pull request cannot be un-published.
    """
    args = _build_parser().parse_args()
    root = repo_root()
    resolved = resolve_current_branch(root)
    if resolved is None:
        logger.error(
            "REFUSED: no branch resolves here, so nothing identifies what "
            "would be published."
        )
        return 2
    branch, _source = resolved

    refusal, is_emergency = _gate(root, branch, args.base)
    if refusal is not None:
        logger.error("REFUSED: %s", refusal)
        return 2

    extra = [a for a in args.passthrough if a != "--"]
    offending = _disallowed_passthrough(extra)
    if offending is not None:
        logger.error(
            "REFUSED: passthrough carries '%s', which is not on the allowlist. "
            "Anything this command sets itself would be applied after the verified "
            "value and win, publishing something other than what was checked, so "
            "unrecognised flags are refused rather than forwarded.",
            offending,
        )
        return 2
    # Normalise every stdin alias to `-` so gh reads stdin directly on
    # every harness; /dev/stdin reaches gh unread under Vibe.
    gh_body_file = "-" if _is_stdin_body(args.body_file) else args.body_file
    cmd = [
        "gh",
        "pr",
        "create",
        "--base",
        args.base,
        "--head",
        branch,
        "--title",
        args.title,
        "--body-file",
        gh_body_file,
        *(["--draft"] if args.draft else []),
        *extra,
    ]
    body_refusal = _body_refusal(args.body_file, root, branch, args.base)
    if body_refusal is not None:
        logger.error("REFUSED: %s", body_refusal)
        return 2
    logger.info(
        "publishing '%s' — verified against %s",
        branch,
        code_health_dir(root) / WRAPUP_NAME,
    )
    return _publish(root, branch, cmd, is_emergency=is_emergency)


def _body_refusal(body_file: str, root: Path, branch: str, base: str) -> str | None:
    """Return why the PR body is refused, warning about unlisted closes when it passes.

    Args:
        body_file: Path to the PR body file.
        root: Checkout holding the branch being published.
        branch: Branch being published.
        base: Base branch name the PR targets (``--base``).

    Returns:
        The refusal message, or ``None`` when the body is absent or passes
        the length and close-keyword checks.
    """
    body = _read_body(body_file)
    if body is None:
        return None
    if not body.strip():
        source = "stdin" if _is_stdin_body(body_file) else f"'{body_file}'"
        return (
            f"the PR body read from {source} is empty — under some harnesses "
            "`gh` reads an empty stdin and would create a 0-char description. "
            "Pipe or write a real body and retry."
        )
    refusal = _body_length_refusal(body)
    if refusal is not None:
        return refusal
    refusal = _unconnected_close_refusal(body, root, base, branch)
    if refusal is not None:
        return refusal
    _warn_unlisted_closes(body)
    return None


def _publish(root: Path, branch: str, cmd: list[str], *, is_emergency: bool) -> int:
    """Publish through the emergency path or the normal ``gh pr create`` path.

    Args:
        root: Repository root.
        branch: Branch being published.
        cmd: The fully assembled ``gh pr create`` argv.
        is_emergency: Whether the publication runs under an armed emergency.

    Returns:
        ``0`` on success, ``2`` when refused or the underlying command failed.
    """
    if not is_emergency:
        return _run_create(cmd)
    claim_refusal = _claim_emergency(root, branch)
    if claim_refusal is not None:
        logger.error("REFUSED: %s", claim_refusal)
        return 2
    return _publish_emergency(root, branch, cmd)


def _run_create(cmd: list[str]) -> int:
    """Run the ``gh pr create`` command and map its outcome to an exit code.

    Args:
        cmd: The fully assembled ``gh pr create`` argv.

    Returns:
        ``0`` when gh exited cleanly; ``2`` when gh could not run or failed.
    """
    try:
        proc = subprocess.run(cmd, check=False)
    except OSError:
        # Most often gh missing from PATH. FOUNDATION §2: a forge tool
        # depending on a CLI fails loudly and points at the remedy, never
        # crashes with a traceback that reads like a forge bug — and this
        # function's own contract promises 2, not an exception.
        logger.exception(
            "REFUSED: could not run gh. Install the GitHub CLI, or "
            "publish by hand now that the wrap-up verifies."
        )
        return 2
    return 0 if proc.returncode == 0 else 2


if __name__ == "__main__":  # pragma: no cover - entry point
    sys.exit(main())
