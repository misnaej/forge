"""forge-pr-plan — deterministic finalization-path decision for the ``/forge-pr`` skill.

The ``/forge-pr`` skill used to carry the finalization-path decision (docs-only
light path vs regen-verified light path vs release-assembly light path vs
delta mode vs full round) as a
prose decision tree the agent re-derived every run. This CLI makes that
decision executable: it composes the :mod:`forge.pr_delta` primitives —
which own every threshold, glob, and classifier — over the actual diff and
emits one JSON object the skill consumes directly.

Composition only, by design: ``pr_delta`` stays the single source of the
classification rules; this module adds exactly the two I/O seams
``pr_delta`` deliberately does not own (``git`` for the diff, ``gh`` for
prior wrap-up comments on the delta path) and the mode→plan mapping.

Output contract (single JSON object on stdout; diagnostics go to stderr)::

    {
        "mode": "full" | "light-docs" | "light-regen" | "light-code" | "delta",
        "reporters": [...],
        "precommit_scope": [...],
        "reasons": [...],
        "classified_at": "<sha>",
        "rule_surface": true | false,
    }

``reporters`` names the verification agents the skill must run.
``precommit_scope`` lists step names for ``forge-precommit --only``; empty
means the full strict battery for "full" and "light-code", and no
pre-commit run at all for "delta". ``reasons`` is the human-readable
classification trail.
``classified_at`` is HEAD at classification time; ``pr-manager`` warns when
posting at a different HEAD. ``rule_surface`` is ``true`` when any changed
path is on the rule surface (``CLAUDE.md``, ``FOUNDATION.md``, skills or
agents), in every mode — the ``/forge-pr`` skill then offers a memory audit.

A second, read-only mode — ``--freshness --pr N`` — answers the
post-publication question the classifier's ``verified-at:`` baseline makes
answerable: does the PR's newest posted wrap-up still describe its current
head? It is the FOUNDATION §6 monitor's wrap-up-staleness signal and emits
its own JSON object::

    {
        "fresh": true | false | null,
        "head_oid": "<full sha or empty>",
        "latest_verified_at": "<short sha or null>",
        "reason": "...",
    }

``fresh`` is ``true`` when the newest comment's *header* ``verified-at:``
SHA (first match per comment — a wrap-up quotes older reporter stamps
below its own header; newest comment in posting order wins) prefixes
``head_oid``, ``false`` when it does not, and ``null`` when the question
cannot be answered — ``gh`` failed or no wrap-up carries a ``verified-at:``
line. ``null`` is a *skip this poll*, never an alert: the mode degrades
exactly as the delta path does.

``--evidence`` additionally writes the review evidence pack
(:mod:`forge.pr_evidence`) to ``code_health/pr_evidence.log`` after the
plan JSON is emitted. The pack never changes the JSON or the exit code:
the publish hook parses both fail-closed and never passes the flag, and a
pack failure is only logged. ``--freshness`` ignores ``--evidence``.

``light-regen`` is *eligibility only*: the skill still earns the escape by
running the provenance gates (``precommit_scope`` lists them); any gate
failure falls back to the full round. ``light-code`` (small, no added
files bar changelog fragments and intake records, no ``src/`` or high-blast-radius path)
skips the reporters and authorizes the short-form ``wrapup-mode: light``
wrap-up — enforced fail-closed by ``forge-pr-create``, which re-runs
this classifier before it publishes; the strict pre-commit
battery still runs in full. The delta path degrades, never crashes: no
``--pr``, a missing/unauthenticated ``gh``, or no ``verified-at:``
comment each add a reason and classification continues to ``full``.

Exit codes:
    0  plan (or freshness verdict) emitted
    1  not inside a git repository (``repo_root``'s own ``SystemExit``)
    2  usage error — the base ref is invalid (dash-prefixed) or unresolvable
       by git, ``--base`` missing outside ``--freshness``, or ``--freshness``
       without ``--pr``
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING

from forge.git_utils import (
    GH_TIMEOUT_S,
    behind_ahead,
    configure_cli_logging,
    diff_names_z,
    emit,
    git_z_names,
    repo_root,
    resolve_current_branch,
    run_git,
)
from forge.intake import intake_relative_dir
from forge.pr_delta import (
    PROVENANCE_GATE_STEPS,
    configured_docs_only_globs,
    delta_decision,
    docs_only_diff,
    extract_verified_bases,
    extract_verified_shas,
    light_wrapup_decision,
    regen_only_diff,
    touches_high_blast_radius,
    touches_rule_surface,
)
from forge.pr_evidence import PackInputs, write_pack


if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


configure_cli_logging()
logger = logging.getLogger(__name__)

# The verification agents each mode requires — the skill runs exactly these.
FULL_REPORTERS = ("design-checker", "security-checker", "docs-types-checker")
DOCS_ONLY_REPORTERS = ("docs-types-checker",)

# Pre-commit steps for the docs-only light path (`forge-precommit --only ...`).
# Mirrors the /forge-pr skill's docs-only narrowing: path-relevant gates only.
DOCS_ONLY_PRECOMMIT_STEPS = (
    "changelog_version",
    "changelog_updated",
    "doc_consistency",
)

# Minimum number of parts in a numstat line (insertions and deletions counts).
_NUMSTAT_MIN_PARTS = 2


@dataclass(frozen=True)
class PrPlan:
    """The finalization plan for one classification run.

    Attributes:
        mode: One of ``full`` / ``light-docs`` / ``light-regen`` /
            ``light-code`` / ``delta``.
        reporters: Verification agents the skill must invoke for this mode.
        precommit_scope: Step names for ``forge-precommit --only``; empty
            means the full strict battery in ``full`` and ``light-code``
            modes and no pre-commit run at all in ``delta`` mode.
        reasons: Human-readable classification trail, one entry per
            decision taken (including why higher-priority modes were
            rejected).
        classified_at: Short ``HEAD`` SHA at classification time.
        rule_surface: Whether the diff touches the rule surface
            (:data:`forge.pr_delta.RULE_SURFACE_PATHS`) — the ``/forge-pr``
            skill's cue to offer a memory audit. Independent of ``mode``.
        base_sync: The Step 0.5 base-sync verdict as data (proposal M5):
            ``behind_by`` (commits the base has that HEAD lacks, null
            when unreadable) and ``mergeable`` (the PR's state,
            ``UNKNOWN`` when no PR exists or the read failed). Populated
            by :func:`main`, not :func:`classify`.
    """

    mode: str
    reporters: list[str] = field(default_factory=list)
    precommit_scope: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    classified_at: str = ""
    rule_surface: bool = False
    base_sync: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class WrapupFreshness:
    """Whether a PR's newest posted wrap-up still describes its head.

    Attributes:
        fresh: ``True`` when the latest ``verified-at:`` SHA prefixes the
            PR head, ``False`` when it does not, ``None`` when the
            question cannot be answered (``gh`` failure, no wrap-up) —
            a skip, never an alert.
        head_oid: The PR's current head commit, empty when unknown.
        latest_verified_at: The last ``verified-at:`` SHA across the PR's
            comments in posting order, ``None`` when no comment carries
            one.
        reason: Human-readable one-line explanation of the verdict.
        cause: Machine-readable degrade cause when ``fresh`` is ``None``
            (``no-gh`` | ``no-auth`` | ``no-repo`` | ``no-pr-view`` |
            ``no-head`` | ``no-verified-at`` | ``ok``); ``ok`` whenever
            ``fresh`` is not ``None``. Lets a blind watch be told apart
            from a quiet one.
        verified_base: The ``verified-base:`` branch recorded in the
            newest wrap-up comment, ``None`` when it carries none (older
            wrap-ups predate the header).
        current_base: The PR's current ``baseRefName``, empty when
            unknown.
    """

    fresh: bool | None
    head_oid: str = ""
    latest_verified_at: str | None = None
    reason: str = ""
    cause: str = "ok"
    verified_base: str | None = None
    current_base: str = ""


def _changed_paths(
    root: Path, diff_range: str, pathspec: list[str] | None = None
) -> list[str]:
    """Return the repo-relative paths changed across *diff_range*.

    Args:
        root: Repository root directory.
        diff_range: A git range spec (e.g. ``origin/main...HEAD`` or
            ``<sha>..HEAD``).
        pathspec: Optional non-empty path list limiting the diff to those
            paths. ``None`` (the default) diffs the whole tree; an empty
            list is treated as ``None`` by git, so callers with nothing
            to scope to must short-circuit instead of passing ``[]``.

    Returns:
        One path per changed file, empty for an empty diff.
    """
    args = ["diff", "--name-only", "-z", diff_range]
    if pathspec:
        # `--literal-pathspecs`: these are known filenames, not
        # patterns. A real name carrying glob magic (`a[b].py`) is read
        # as a wildcard by default and drags unrelated paths (`ab.py`)
        # into a scope that must mean exactly the paths given.
        args = ["--literal-pathspecs", *args, "--", *pathspec]
    return git_z_names(root, *args, check=True)


def added_paths(root: Path, diff_range: str) -> list[str]:
    """Return the new paths across *diff_range* (``--diff-filter=ACR``).

    The light-code class excludes file-adding diffs outright — the
    prior-art gate is an independent refusal the light path must never
    bypass. Copies and renames count too: a rename-plus-heavy-edit is a
    new module in a new place exactly as an add is, and ``A`` alone
    would let it slip the gate.

    Args:
        root: Repository root directory.
        diff_range: A git range spec (e.g. ``origin/main...HEAD``).

    Returns:
        One path per added file, empty when nothing was added.
    """
    return diff_names_z(
        root, "--diff-filter=ACR", "--find-renames", diff_range, check=True
    )


def _line_count(root: Path, diff_range: str, pathspec: list[str] | None = None) -> int:
    """Return insertions + deletions across *diff_range*.

    Args:
        root: Repository root directory.
        diff_range: A git range spec (e.g. ``<sha>..HEAD``).
        pathspec: Optional non-empty path list limiting the count to
            those paths, with the same empty-list caveat as
            :func:`_changed_paths`.

    Returns:
        The summed line count ``pr_delta.delta_decision`` expects; ``0``
        for an empty diff.
    """
    args = ["diff", "--numstat", diff_range]
    if pathspec:
        # Literal pathspecs, same rationale as :func:`_changed_paths`.
        args = ["--literal-pathspecs", *args, "--", *pathspec]
    out = run_git(*args, cwd=root)
    total = 0
    for line in out.splitlines():
        parts = line.split("\t")
        # Binary files report "-" counts; they contribute no line total.
        if (
            len(parts) >= _NUMSTAT_MIN_PARTS
            and parts[0].isdigit()
            and parts[1].isdigit()
        ):
            total += int(parts[0]) + int(parts[1])
    return total


def gh_pr_view(
    pr_number: int, json_fields: str, *, repo: str | None = None
) -> dict[str, object] | None:
    """Return ``gh pr view N --json <fields>`` decoded, or ``None``.

    The one ``gh`` seam this module owns. Every failure — missing binary,
    no auth, unknown PR, a call that outlasts its timeout (each after a
    warning), or output that is not a JSON object — collapses to ``None`` so
    callers degrade (full mode, ``fresh: null``) instead of crashing.

    Args:
        pr_number: The existing PR to read.
        json_fields: Comma-separated ``--json`` field list.
        repo: Optional ``owner/repo`` slug passed as ``--repo``; inside a
            checkout gh resolves the repo from the remote, but outside one
            (or against a different repo) this makes the call explicit.

    Returns:
        The decoded object, or ``None`` on any failure.
    """
    cmd = ["gh", "pr", "view", str(pr_number), "--json", json_fields]
    if repo:
        cmd.extend(["--repo", repo])
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, check=True, timeout=GH_TIMEOUT_S
        )
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        FileNotFoundError,
    ) as exc:
        logger.warning("pr-plan: could not read PR #%s (%s)", pr_number, exc)
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _newest_header(
    comments: list[dict[str, object]], extractor: Callable[[str], list[str]]
) -> str | None:
    """Return the first header value of the newest comment carrying one.

    Two rules, both from the reporter-header contract: within one comment
    only the *first* header value counts — a wrap-up embeds the reporter
    sub-reports it summarises, each stamped at its own (older) value, and
    reading the last match in the text would mistake a quoted stamp for
    the header; across comments the newest in posting order wins.

    Args:
        comments: ``gh pr view --json comments`` entries, posting order.
        extractor: Header extractor, e.g. ``extract_verified_shas`` for
            ``verified-at:`` or ``extract_verified_bases`` for
            ``verified-base:``.

    Returns:
        The winning header value, or ``None`` when no comment carries one.
    """
    latest: str | None = None
    for comment in comments:
        values = extractor(str(comment.get("body", "")))
        if values:
            latest = values[0]
    return latest


def _newest_header_sha(comments: list[dict[str, object]]) -> str | None:
    """Return the header ``verified-at:`` SHA of the newest comment carrying one.

    Args:
        comments: ``gh pr view --json comments`` entries, posting order.

    Returns:
        The winning short SHA, or ``None`` when no comment carries one.
    """
    return _newest_header(comments, extract_verified_shas)


def _newest_header_base(comments: list[dict[str, object]]) -> str | None:
    """Return the header ``verified-base:`` branch of the newest comment carrying one.

    Args:
        comments: ``gh pr view --json comments`` entries, posting order.

    Returns:
        The winning base branch name, or ``None`` when no comment
        carries a ``verified-base:`` line (wrap-ups posted before the
        header existed).
    """
    return _newest_header(comments, extract_verified_bases)


def _latest_verified_sha(pr_number: int) -> str | None:
    """Return the newest ``verified-at:`` SHA among the PR's comments.

    The delta path's baseline: prior wrap-up / reporter comments carry the
    reporter-header contract's ``verified-at:`` line. ``gh`` failures and
    unparseable output return ``None`` — the caller degrades to full mode
    rather than crashing.

    Args:
        pr_number: The existing PR to read comments from.

    Returns:
        The newest comment's header SHA per :func:`_newest_header_sha`, or
        ``None`` when unavailable.
    """
    data = gh_pr_view(pr_number, "comments")
    if data is None:
        return None
    comments = data.get("comments")
    return _newest_header_sha(comments if isinstance(comments, list) else [])


def _unpushed_count(head_ref: str) -> int:
    """Return how many commits HEAD has beyond the PR branch's upstream.

    ``0`` when there is no local checkout, the checkout is not on the
    PR's branch, the branch has no upstream, or the count is unreadable.

    Args:
        head_ref: The PR's ``headRefName`` from ``gh pr view``.

    Returns:
        The unpushed commit count, never negative.
    """
    try:
        root = repo_root()
    except SystemExit:
        # Not inside a checkout: there is no local branch to compare.
        return 0
    resolved = resolve_current_branch(root)
    if resolved is None or resolved[0] != head_ref:
        return 0
    upstream = run_git(
        "rev-parse",
        "--verify",
        "--quiet",
        f"{head_ref}@{{upstream}}",
        cwd=root,
        check=False,
        log_errors=False,
    ).strip()
    if not upstream:
        return 0
    out = run_git(
        "rev-list",
        "--count",
        f"{upstream}..HEAD",
        cwd=root,
        check=False,
        log_errors=False,
    ).strip()
    try:
        return max(0, int(out))
    except ValueError:
        return 0


def _local_rework_note(head_ref: str) -> str:
    """Return the unpushed-rework clause when the PR branch has unpushed commits.

    Freshness compares the wrap-up's ``verified-at:`` against the PUSHED
    head only, so while rework sits unpushed the verdict agrees with the
    pushed head by construction and reads fresh — yet the PR is not
    verified at what the author is about to push. When the local checkout
    is on the PR's head branch and holds commits its upstream does not,
    the verdict says so. Report only, never a block: what reviewers see is
    still the pushed state.

    Args:
        head_ref: The PR's ``headRefName`` from ``gh pr view``, empty when
            unknown.

    Returns:
        The clause to append to the verdict's reason, or ``""`` when
        there is no local rework — or no local checkout on the PR's
        branch at all (watching a PR from another branch is not rework).
    """
    if not head_ref:
        return ""
    count = _unpushed_count(head_ref)
    if count <= 0:
        return ""
    return (
        f"; local branch '{head_ref}' has {count} unpushed commit(s) — local "
        "rework exists; the PR is not verified at what the author is "
        "about to push"
    )


def wrapup_freshness(pr_number: int, *, repo: str | None = None) -> WrapupFreshness:
    """Compare the PR's newest ``verified-at:`` SHA and base against its current state.

    One ``gh pr view`` call reads head, comments and ``baseRefName``
    together so they cannot drift between reads. Prefix matching mirrors
    the ``verified-at:`` contract (short SHAs). A wrap-up whose recorded
    ``verified-base:`` differs from the PR's current ``baseRefName`` is
    stale — a stacked child retargeted after its parent merged no
    longer shows the diff the wrap-up describes. The verdict is
    read-only by design: the §6 monitor surfaces a ``False``, and only
    a fresh ``/forge-pr`` run (delta mode) clears it by posting a newer
    ``verified-at:``. The comment bodies are untrusted — anyone can
    comment on a public PR — so the verdict is advisory only and never
    authorizes anything.

    Args:
        pr_number: The existing PR to check.
        repo: Optional ``owner/repo`` slug threaded to ``gh --repo``; inside
            a checkout gh resolves from the remote, outside one this makes
            the target explicit.

    Returns:
        The verdict; ``fresh`` is ``None`` (skip, never alert) when ``gh``
        failed, returned unparseable JSON or no head, or no comment
        carries a ``verified-at:`` line — an unknown head can never be
        reported stale, since a false alert costs a needless refresh.
        The ``cause`` field names which degrade path produced the ``None``
        so a blind watch is distinguishable from a quiet one. When the
        local checkout sits on the PR's branch with unpushed commits, the
        ``reason`` says so (:func:`_local_rework_note`) — reported, never
        blocked.
    """
    data = gh_pr_view(
        pr_number, "headRefOid,headRefName,comments,baseRefName", repo=repo
    )
    if data is None:
        cause = "no-repo" if repo is None else "no-pr-view"
        return WrapupFreshness(
            fresh=None,
            reason=f"gh pr view failed or returned no JSON object ({cause}); skip",
            cause=cause,
        )
    head = str(data.get("headRefOid", ""))
    head_ref = str(data.get("headRefName", ""))
    current_base = str(data.get("baseRefName", ""))
    if not head:
        return WrapupFreshness(
            fresh=None,
            reason="gh pr view returned no headRefOid; skip",
            cause="no-head",
        )
    rework_note = _local_rework_note(head_ref)
    comments = data.get("comments")
    comment_list = comments if isinstance(comments, list) else []
    latest = _newest_header_sha(comment_list)
    if latest is None:
        return WrapupFreshness(
            fresh=None,
            head_oid=head,
            current_base=current_base,
            reason="no verified-at: comment on the PR; skip",
            cause="no-verified-at",
        )
    verified_base = _newest_header_base(comment_list)
    # A base retarget (GitHub moves a stacked child onto the merged
    # parent's base) is exactly the drift this signal exists to catch:
    # the posted wrap-up then describes a diff that no longer exists.
    # Checked before the head-prefix test, so a retarget is stale even
    # when the head has not moved. Wrap-ups without a verified-base
    # header (posted before it existed) skip this comparison.
    if verified_base is not None and current_base and verified_base != current_base:
        return WrapupFreshness(
            fresh=False,
            head_oid=head,
            latest_verified_at=latest,
            verified_base=verified_base,
            current_base=current_base,
            reason=(
                f"wrap-up verified against base {verified_base} but the PR "
                f"now targets {current_base} (retargeted); "
                "re-run /forge-pr <N> to post a refreshed wrap-up"
            )
            + rework_note,
            cause="ok",
        )
    if head.startswith(latest):
        return WrapupFreshness(
            fresh=True,
            head_oid=head,
            latest_verified_at=latest,
            verified_base=verified_base,
            current_base=current_base,
            reason=f"latest verified-at {latest} prefixes head {head}" + rework_note,
            cause="ok",
        )
    return WrapupFreshness(
        fresh=False,
        head_oid=head,
        latest_verified_at=latest,
        verified_base=verified_base,
        current_base=current_base,
        reason=(
            f"wrap-up verified at {latest} but PR head is {head}; "
            "re-run /forge-pr <N> to post a refreshed wrap-up"
        )
        + rework_note,
        cause="ok",
    )


#: A base merge wider than this is named in the delta reason — not a
#: disqualifier, just something a reviewer should know went by.
_LARGE_MERGE_PATHS = 20


def _try_delta(
    root: Path,
    pr_number: int | None,
    reasons: list[str],
    branch_paths: list[str],
) -> bool:
    """Evaluate delta-mode eligibility, appending the trail to *reasons*.

    Scoped to the branch's OWN files, never the raw ``<sha>..HEAD``
    range. That range also contains everything a base merge brought in
    from main, so an unscoped reading measures other people's work: a
    branch whose reviewed files are byte-identical to the verified tree
    would be pushed into a full re-review by a merge it did not author,
    and any high-blast-radius path that merge touched would force it
    outright. Nothing under review changed, so nothing needs
    re-reviewing.

    Args:
        root: Repository root directory.
        pr_number: The existing PR, or ``None`` when no PR exists yet.
        reasons: Classification trail, mutated with each decision taken.
        branch_paths: The branch's own changed paths (``<base>...HEAD``),
            the universe the since-verified diff is measured over.

    Returns:
        ``True`` when the branch's own contribution since the last
        verified SHA qualifies for delta mode.
    """
    if pr_number is None:
        reasons.append("delta: no --pr given (no existing PR); ineligible")
        return False
    sha = _latest_verified_sha(pr_number)
    if sha is None:
        reasons.append(
            f"delta: no verified-at: SHA found on PR #{pr_number} "
            "(or gh unavailable); falling back to full"
        )
        return False
    resolved = run_git(
        "rev-parse",
        "--verify",
        f"{sha}^{{commit}}",
        cwd=root,
        check=False,
        log_errors=False,
    )
    if not resolved:
        reasons.append(
            f"delta: verified-at SHA {sha} does not resolve; falling back to full"
        )
        return False
    own_changed = (
        _changed_paths(root, f"{sha}..HEAD", pathspec=branch_paths)
        if branch_paths
        else []
    )
    if not own_changed:
        # Delta holds, but say what the merge carried. The branch's own
        # code is unreviewed-unchanged, not unaffected: a base merge can
        # change what that code *means* without touching a file it edits.
        # Nothing downstream re-checks that, so name it here — the reason
        # reaches the wrap-up, and a reader can judge what went unlooked-at.
        merged = _changed_paths(root, f"{sha}..HEAD")
        note = ""
        if touches_high_blast_radius(merged):
            note = "; the merge touched high-blast-radius paths"
        elif len(merged) > _LARGE_MERGE_PATHS:
            note = f"; the merge brought {len(merged)} paths"
        reasons.append(
            f"delta vs {sha}: the branch's own changed paths are identical "
            f"to the verified tree (the range differs only by a base merge){note}"
        )
        return True
    use_delta, reason = delta_decision(
        line_count=_line_count(root, f"{sha}..HEAD", pathspec=own_changed),
        changed_paths=own_changed,
    )
    reasons.append(f"delta vs {sha}: {reason}")
    return use_delta


# A regular, non-executable file — the only kind a release assembly writes.
# `--raw` metadata: old mode, new mode, old sha, new sha, status.
_RAW_FIELDS = 5


def classify(root: Path, base: str, pr_number: int | None) -> PrPlan:
    """Classify the current branch's finalization path.

    Reproduces the ``/forge-pr`` skill's decision order exactly: docs-only
    first, then regen-only eligibility, then release assembly, then delta
    (only with an existing PR — the cheapest path for an already-verified
    PR's follow-up), then light-code, else the full round. Release
    assembly precedes delta so a follow-up commit on a release PR is
    re-judged on content rather than waved through on size.

    Args:
        root: Repository root directory.
        base: Base ref the PR targets (e.g. ``origin/main``).
        pr_number: Existing PR number for the delta path, or ``None``.

    Returns:
        The complete plan, ``classified_at`` stamped with the current
        short ``HEAD`` SHA and ``rule_surface`` computed from the whole
        ``<base>...HEAD`` diff whichever mode wins.
    """
    head = run_git("rev-parse", "--short", "HEAD", cwd=root)
    reasons: list[str] = []
    paths = _changed_paths(root, f"{base}...HEAD")
    rule_surface = touches_rule_surface(paths)

    if docs_only_diff(paths, configured_docs_only_globs(root)):
        reasons.append(
            f"every changed path vs {base} is doc-shaped and none is high-blast-radius"
        )
        return PrPlan(
            mode="light-docs",
            reporters=list(DOCS_ONLY_REPORTERS),
            precommit_scope=list(DOCS_ONLY_PRECOMMIT_STEPS),
            reasons=reasons,
            classified_at=head,
            rule_surface=rule_surface,
        )
    reasons.append(f"not docs-only: diff vs {base} has non-doc or high-blast paths")

    if regen_only_diff(paths):
        reasons.append(
            "every changed path is a managed regen artifact; ELIGIBILITY "
            "ONLY: earn the escape by passing the provenance gates in "
            "precommit_scope; any gate failure falls back to the full round"
        )
        return PrPlan(
            mode="light-regen",
            reporters=[],
            precommit_scope=list(PROVENANCE_GATE_STEPS),
            reasons=reasons,
            classified_at=head,
            rule_surface=rule_surface,
        )
    reasons.append("not regen-only: diff touches non-managed paths")

    if _try_delta(root, pr_number, reasons, paths):
        return PrPlan(
            mode="delta",
            reporters=[],
            precommit_scope=[],
            reasons=reasons,
            classified_at=head,
            rule_surface=rule_surface,
        )

    added = added_paths(root, f"{base}...HEAD")
    use_light, why = light_wrapup_decision(
        line_count=_line_count(root, f"{base}...HEAD"),
        changed_paths=paths,
        added_paths=added,
        intake_dir=intake_relative_dir(root),
    )
    if use_light:
        reasons.append(
            f"light-code: {why}; reporters skipped, wrap-up is short-form "
            "(wrapup-mode: light) — the publish hook re-runs this "
            "classifier fail-closed; strict pre-commit still runs in full"
        )
        return PrPlan(
            mode="light-code",
            reporters=[],
            precommit_scope=[],
            reasons=reasons,
            classified_at=head,
            rule_surface=rule_surface,
        )
    reasons.append(f"not light-code: {why}")

    reasons.append("full round: strict whole-tree pre-commit + all reporters")
    return PrPlan(
        mode="full",
        reporters=list(FULL_REPORTERS),
        precommit_scope=[],
        reasons=reasons,
        classified_at=head,
        rule_surface=rule_surface,
    )


def _base_sync(root: Path, base: str, pr_number: int | None) -> dict[str, object]:
    """Return the Step 0.5 base-sync verdict as data (proposal M5).

    The skill's prose gate — behind-count and mergeable — becomes one
    JSON field so a caller reads a verdict instead of re-deriving it.
    The behind count reuses :func:`forge.git_utils.behind_ahead`; a
    failed read degrades to null / ``"UNKNOWN"`` rather than raising.

    Args:
        root: Repository root.
        base: The classified base ref.
        pr_number: Existing PR whose mergeable state is read; None means
            no PR exists yet, so mergeable stays UNKNOWN.

    Returns:
        ``{"behind_by": int | None, "mergeable": str}``.
    """
    counts = behind_ahead(root, base)
    mergeable = "UNKNOWN"
    if pr_number is not None:
        view = gh_pr_view(pr_number, "mergeable")
        if view is not None:
            mergeable = str(view.get("mergeable") or "UNKNOWN")
    return {
        "behind_by": counts[0] if counts is not None else None,
        "mergeable": mergeable,
    }


def _write_evidence(root: Path, base: str, plan: PrPlan, pr_number: int | None) -> None:
    """Write the review evidence pack; a failure is logged, never raised.

    The plan JSON is already on stdout and the exit code is the publish
    hook's contract, so nothing the pack does may change either.

    Args:
        root: Repository root directory.
        base: The classified base ref.
        plan: The plan just emitted.
        pr_number: Existing PR whose body joins the closing-keyword search.
    """
    try:
        view = gh_pr_view(pr_number, "body") if pr_number is not None else None
        branch = resolve_current_branch(root)
        verified_at = (
            f"verified-at: {plan.classified_at}   "
            f"(PR #{pr_number if pr_number is not None else '?'}, "
            f"branch {branch[0] if branch else '?'})"
        )
        path = write_pack(
            root,
            PackInputs(
                base=base,
                plan=asdict(plan),
                added=added_paths(root, f"{base}...HEAD"),
                pr_body=str(view.get("body") or "") if view is not None else None,
                pr_named=pr_number is not None,
                verified_at=verified_at,
            ),
        )
    except Exception:
        logger.exception("pr-plan: the evidence pack was not written")
        return
    logger.info("pr-plan: wrote %s", path)


def _resolve_repo(repo_arg: str | None) -> str | None:
    """Resolve ``owner/repo`` from *repo_arg* or the checkout's origin remote.

    Args:
        repo_arg: Explicit ``--repo`` value, or ``None``.

    Returns:
        The slug, or ``None`` when unresolvable (outside a checkout with no
        ``--repo``). The caller's gh call then degrades with ``cause=no-repo``.
    """
    if repo_arg:
        return repo_arg
    try:
        url = run_git(
            "remote", "get-url", "origin", cwd=repo_root(), check=False
        ).strip()
    except (SystemExit, subprocess.CalledProcessError):
        return None
    if not url:
        return None
    slug = url.rsplit(":", 1)[-1].rsplit("/", 1)[-1].removesuffix(".git")
    return slug if "/" in slug else None


def main(argv: list[str] | None = None) -> int:
    """Run the finalization-path classifier (or the freshness check) and emit JSON.

    Args:
        argv: Optional argument vector (defaults to ``sys.argv``).

    Returns:
        Process exit code: ``0`` with the plan or freshness verdict on
        stdout; ``2`` on a usage error — invalid or unresolvable base ref,
        or a missing required flag (``1`` if run outside a git repository
        — raised by ``repo_root`` before this returns).
    """
    parser = argparse.ArgumentParser(prog="forge-pr-plan")
    parser.add_argument(
        "--base",
        metavar="REF",
        help="Base ref the PR targets (e.g. origin/main); the classified "
        "diff is BASE...HEAD. Required unless --freshness.",
    )
    parser.add_argument(
        "--pr",
        type=int,
        metavar="N",
        help="Existing PR number — enables the delta path (reads the PR's "
        "verified-at: comments via gh). Omit when no PR exists yet.",
    )
    parser.add_argument(
        "--freshness",
        action="store_true",
        help="Read-only mode: report whether PR --pr's newest posted "
        "wrap-up (verified-at:) still names its current head; emits "
        "{fresh, head_oid, latest_verified_at, reason, cause}. Needs --pr; "
        "ignores --base.",
    )
    parser.add_argument(
        "--repo",
        metavar="OWNER/REPO",
        help="Explicit repo slug for gh calls (default: resolved from the "
        "checkout's origin remote). Makes --freshness work outside a checkout.",
    )
    parser.add_argument(
        "--evidence",
        action="store_true",
        help="Also write the review evidence pack to code_health/pr_evidence.log "
        "after the plan; the plan JSON and exit code do not change, and a pack "
        "failure is only logged. Ignored with --freshness.",
    )
    args = parser.parse_args(argv)
    if args.freshness:
        if args.pr is None:
            parser.error("--freshness requires --pr N")
        emit(
            json.dumps(
                asdict(wrapup_freshness(args.pr, repo=_resolve_repo(args.repo))),
                indent=2,
            )
        )
        return 0
    if args.base is None:
        parser.error("--base is required unless --freshness")
    # A ref never starts with a dash; a dash-prefixed value would reach git
    # as an option. Reject it before any subprocess sees it.
    if args.base.startswith("-"):
        logger.error("pr-plan: %r is not a valid base ref.", args.base)
        return 2
    root = repo_root()
    try:
        plan = classify(root, args.base, args.pr)
    except subprocess.CalledProcessError:
        # An unresolvable base ref (or no shared history with HEAD) fails the
        # underlying git diff; surface the documented exit code, not a
        # traceback. run_git already logged git's own stderr.
        logger.exception("pr-plan: cannot diff against base ref %r.", args.base)
        return 2
    plan = replace(plan, base_sync=_base_sync(root, args.base, args.pr))
    emit(json.dumps(asdict(plan), indent=2))
    if args.evidence:
        _write_evidence(root, args.base, plan, args.pr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
