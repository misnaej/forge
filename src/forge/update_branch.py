"""forge-update-branch — bring a feature branch up to date with its base.

A base sync is not an edit: it is mostly work already reviewed on the
base, plus whatever conflicts the merge raises. This command owns the
whole sync so no agent carries the procedure and no merge needs a human
keystroke (FOUNDATION §2, §6):

1. Refuse on a protected or detached branch; fetch the base.
2. A branch holding no commits of its own is fast-forwarded and the run
   ends: there is nothing to merge, and a merge commit there records no
   decision while making the branch look like it carries work.
3. A dirty tree is secured first as a ``wip-sync:`` checkpoint commit.
   That checkpoint is a commit of the branch's own, so the sync after it
   is a real merge, not a fast-forward.
4. Merge the base without committing, so this command owns the commit.
5. Resolve the conflicts whose answer is mechanical:

   - **already seen** — the base's version of the file already appears
     in this branch's own history, so the base brings nothing new there
     and the branch side is right. A stacked branch meets this after
     every parent squash-merge: the squash commit shares no ancestry with
     the parent branch, so git cannot tell the child already holds it;
   - **added by one side** — no common ancestor and only one side has
     the file, so that side's content is staged;
   - **generated artifacts** — regenerated from the merged tree, once
     nothing else conflicts (:func:`forge.resync.regenerate_artifact`);
     while a source conflict remains they are deferred, not listed;

6. Anything left stops the run: the paths are listed, an intake lesson
   records the stop, and the next step is named — ``forge-merge-resolver``
   edits the files, then ``forge-update-branch --continue``.
7. Commit the merge. A merge only this command resolved commits
   without the local gate, like a merge git completes itself; CI and the
   next ordinary commit check it. A merge with hand-edited files runs the
   pre-commit gate, because those edits are new code. The branch is not
   pushed: publication goes through the gated push path
   (``forge-commit``), so nothing reaches the remote unchecked.

``--continue`` needs no saved state: the conflicted set and both sides
are recomputed from ``HEAD`` and ``MERGE_HEAD``. It refuses unless the
merge in progress is of the base, nothing is unresolved, no conflicted
path is staged with conflict markers, and the staged result differs from
git's own automatic merge only at conflicted paths.

Exit codes:
    0  merged and committed locally, fast-forwarded, or already up to date
    1  refused — nothing changed, or the merge left in progress
    3  stopped on conflicts that need judgment; the merge stays in progress
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from forge.commit import (
    EXIT_OK,
    EXIT_REFUSED,
    CommitRefusedError,
    checkpoint,
    current_branch,
)
from forge.config import load_config
from forge.gh_comments import ValidationError, validate_no_ai_attribution
from forge.git_utils import (
    GH_TIMEOUT_S,
    configure_cli_logging,
    create_commit,
    fetch_quietly,
    git_env_overrides_removed,
    has_conflict_markers,
    is_ancestor,
    merge_in_progress,
    repo_root,
    run_git,
    unmerged_paths,
)
from forge.intake import configured_dir, new_entry
from forge.pr_delta import regen_commands
from forge.pr_plan import wrapup_freshness
from forge.resync import regenerate_artifact


if TYPE_CHECKING:
    from pathlib import Path


configure_cli_logging()
logger = logging.getLogger(__name__)

EXIT_STOPPED: Final = 3
#: Read by ``forge-precommit``: the merge commit runs no steps. Set only by
#: this command, and honoured only while a merge is in progress.
MERGE_SYNC_ENV: Final = "FORGE_MERGE_SYNC"
_MAX_LISTED: Final = 20
_LS_FILES_U_RE: Final = re.compile(r"^(\d+) ([0-9a-f]+) ([123])\t(.+)$")
#: Leading fields of a raw-diff line: ``:<mode> <mode> <old blob> <new blob>``.
_RAW_FIELDS: Final = 4
_TREE_RE: Final = re.compile(r"^[0-9a-f]{40,64}$")
#: Index stages of an unmerged path.
_BASE: Final = 1
_OURS: Final = 2
_THEIRS: Final = 3
#: Characters an intake record never takes from a file name.
_UNSAFE_NAME_RE: Final = re.compile(r"[`\x00-\x1f\x7f]")


class UpdateRefusedError(Exception):
    """A guard refused; the message names the remedy possible in this state."""


@dataclass
class Resolution:
    """What one resolve pass did, and what it left."""

    seen: list[str] = field(default_factory=list)
    #: Paths only one side had, taken from that side. Kept apart from
    #: *seen* because the merge message says why each path was resolved,
    #: and "already in the branch's history" is false of these: the content
    #: can be the base side's, and often is — git reports one when the
    #: other side's directory rename relocated it.
    added: list[str] = field(default_factory=list)
    generated: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)
    #: Generated artifacts left unmerged because a source conflict remains.
    #: Not judgment: a later pass regenerates them from the settled tree, so
    #: reporting them beside the sources would invite someone to merge, as
    #: text, a file whose only correct content the generator decides.
    deferred: list[str] = field(default_factory=list)

    @property
    def automatic(self) -> list[str]:
        """Every path this pass resolved, in report order."""
        return [*self.seen, *self.added, *self.generated]


def _stage_blobs(root: Path, path: str) -> dict[int, str]:
    """Return the index stage blobs of an unmerged *path* (1 base, 2 ours, 3 theirs).

    Args:
        root: Repo root.
        path: An unmerged path.

    Returns:
        Stage number to blob id; a side that deleted the file is absent.
    """
    out = run_git("ls-files", "-u", "--", path, cwd=root, check=False)
    blobs: dict[int, str] = {}
    for line in out.splitlines():
        match = _LS_FILES_U_RE.match(line)
        if match:
            blobs[int(match[3])] = match[2]
    return blobs


def _branch_blobs(root: Path, path: str) -> set[str]:
    """Return the versions of *path* this branch wrote and the base never had.

    Only non-merge commits in ``MERGE_HEAD..HEAD`` count, and only the
    blob each one produced: a version the branch held before it forked,
    or received by merging the base, is base history, so the base going
    back to it is a real change (a revert), never "already seen". A
    stacked branch's parent commits are in the range — the base holds
    only their squash — so the parent's final version counts.

    Args:
        root: Repo root, mid-merge.
        path: Repo-relative path.

    Returns:
        Blob ids the branch's own commits produced for *path*.
    """
    out = run_git(
        "log",
        "--no-merges",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--format=",
        "MERGE_HEAD..HEAD",
        "--",
        path,
        cwd=root,
        check=False,
    )
    blobs: set[str] = set()
    for line in out.splitlines():
        parts = line.split("\t", 1)[0].split()
        if len(parts) >= _RAW_FIELDS and line.startswith(":"):
            blobs.add(parts[3])
    return blobs


def _take_ours(root: Path, path: str) -> None:
    """Resolve *path* to the branch side and stage it.

    Args:
        root: Repo root.
        path: An unmerged path both sides still hold.
    """
    run_git("checkout", "--ours", "--", path, cwd=root)
    run_git("add", "--", path, cwd=root)


#: A conflict's opening marker, at least as long as git's default seven so
#: a path whose ``conflict-marker-size`` attribute raises it is still seen.
#: Only the opener: a lone ``=======`` is a setext heading far more often
#: than a leftover, which is why ``diff --check`` is too broad here.
_OPEN_MARKER_RE: Final = r"^<{7,}( |$)"


def _staged_with_markers(root: Path, paths: set[str]) -> list[str]:
    """Return which of *paths* are staged with conflict markers still in them.

    Matched by git over the staged bytes rather than by reading the content
    here, which got three things wrong: a marker longer than seven went
    unseen, a latin-1 file failed to decode and was treated as having
    nothing to scan, and a path named ``0:x`` read as an index-stage lookup
    and quietly returned nothing. A pathspec takes paths literally and git
    greps bytes, so none of the three arises.

    The index, not the working tree, because the index is what a merge
    commit records: a path can be staged resolved while the file on disk
    still differs.

    Args:
        root: Repo root.
        paths: Repo-relative paths to ask about.

    Returns:
        The subset holding markers, sorted. Empty when *paths* is empty.
    """
    if not paths:
        return []
    out = run_git(
        "grep",
        "--cached",
        "-l",
        "-E",
        _OPEN_MARKER_RE,
        "--",
        *sorted(paths),
        cwd=root,
        check=False,
        log_errors=False,
    )
    return sorted({line for line in out.splitlines() if line})


def _added_by_one_side(blobs: dict[int, str]) -> bool:
    """Return whether only one side added the path, with no common ancestor.

    Stage shape only, so it stays a pure predicate. It is necessary but not
    sufficient: see :func:`_is_df_artifact`, which rules out the one case
    with this same shape that must not be resolved.

    Args:
        blobs: Index stage blobs, as :func:`_stage_blobs` returns them.

    Returns:
        ``True`` when there is no base stage and exactly one side has
        content.
    """
    sides = [stage for stage in (_OURS, _THEIRS) if stage in blobs]
    return _BASE not in blobs and len(sides) == 1


def _is_df_artifact(root: Path, path: str) -> bool:
    """Return whether *path* is the name git invents for a file/dir clash.

    A directory/file conflict — one side adds the file ``x``, the other a
    directory ``x/y`` — leaves a single side and no base, the same stage
    shape as a clean add, under a synthetic name (``x~HEAD``, ``x~main``).
    Staging that would record the artifact as the resolution and lose the
    real path, so it stays judgment.

    Tree membership cannot tell the two apart: a genuine one-side add is
    often git relocating a file across the *other* side's directory rename
    (ours renames ``a/`` to ``b/``, theirs adds ``a/n``, and ``b/n``
    conflicts), and no tree holds that name either. What is left is the
    suffix — and requiring the stripped name to exist, so a file genuinely
    called ``foo~bar`` is not mistaken for one.

    Args:
        root: Repo root, mid-merge.
        path: Repo-relative file path.

    Returns:
        ``True`` when *path* ends in ``~<label>`` and the name without that
        suffix exists on either side.
    """
    stripped, sep, label = path.rpartition("~")
    if not sep or not stripped or not label:
        return False
    return any(
        _blob(root, side, stripped) is not None for side in ("HEAD", "MERGE_HEAD")
    )


def _take_added_side(root: Path, path: str, blobs: dict[int, str]) -> None:
    """Stage the one side that added *path*.

    Taken from the index stage rather than the working tree, so the result
    is that side's content whatever a previous pass left on disk.

    Args:
        root: Repo root, mid-merge.
        path: Repo-relative file path.
        blobs: Index stage blobs for *path*.
    """
    side = "--ours" if _OURS in blobs else "--theirs"
    run_git("checkout", side, "--", path, cwd=root)
    run_git("add", "--", path, cwd=root)


def _has_markers(path: Path) -> bool:
    """Return whether *path* still holds a git conflict marker line.

    Wraps :func:`forge.git_utils.has_conflict_markers` to keep one marker
    rule in the repo, and adds the fail-closed read this caller needs: a
    file it cannot read is treated as unresolved rather than as clean.

    Args:
        path: Working-tree file.

    Returns:
        ``True`` when a line opens with a marker, or the file is unreadable.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return True
    return has_conflict_markers(text)


def stage_hand_resolved(root: Path) -> list[str]:
    """Stage conflicted files whose markers are gone, so a resolver only edits.

    Only paths both sides still hold: a modify/delete conflict leaves a
    marker-free file whether or not anyone decided it, so those wait for
    an explicit ``git add`` or ``git rm``.

    Args:
        root: Repo root, mid-merge.

    Returns:
        The paths staged.
    """
    staged = []
    for path in unmerged_paths(root):
        blobs = _stage_blobs(root, path)
        if _OURS in blobs and _THEIRS in blobs and not _has_markers(root / path):
            run_git("add", "--", path, cwd=root)
            staged.append(path)
    return staged


def resolve(root: Path) -> Resolution:
    """Resolve every conflicted path whose answer is mechanical, and stage it.

    Order matters: already-seen paths first; generated artifacts only once
    no source conflicts remain, since they are regenerated from the
    merged tree rather than merged textually. While sources remain they
    are *deferred* rather than reported as needing judgment — nobody
    should merge a generated file as text, and regenerating it from a tree
    whose sources still hold markers would feed the generator those
    markers. ``--continue`` resolves them once the sources are settled.

    Args:
        root: Repo root, mid-merge.

    Returns:
        What was resolved, what needs judgment, and what is deferred to a
        later pass.

    Raises:
        UpdateRefusedError: When a generator fails.
    """
    done = Resolution()
    for path in unmerged_paths(root):
        blobs = _stage_blobs(root, path)
        theirs, ours = blobs.get(_THEIRS), blobs.get(_OURS)
        if theirs and ours and theirs in _branch_blobs(root, path):
            _take_ours(root, path)
            done.seen.append(path)
        elif _added_by_one_side(blobs) and not _is_df_artifact(root, path):
            # Reported as unmerged because `--diff-filter=U` includes it, yet
            # there is nothing to merge: no common ancestor and only one side
            # has the file, so that side's content is the whole answer. With
            # a base blob it would be modify/delete or a rename, which is
            # judgment and stays in the list.
            _take_added_side(root, path, blobs)
            done.added.append(path)
    commands = regen_commands(root)
    left = unmerged_paths(root)
    sources = [p for p in left if p not in commands]
    if sources:
        done.remaining = sources
        done.deferred = [p for p in left if p in commands]
        return done
    for path in [p for p in left if p in commands]:
        if not regenerate_artifact(root, path, commands[path]):
            msg = (
                f"regenerating {path} failed (see above); fix the generator "
                "error, then run `forge-update-branch --continue`."
            )
            raise UpdateRefusedError(msg)
        run_git("add", "--", path, cwd=root)
        done.generated.append(path)
    done.remaining = unmerged_paths(root)
    return done


def _base_ref(root: Path, base: str | None) -> tuple[str, str]:
    """Return the base branch name and its remote-tracking ref.

    Args:
        root: Repo root.
        base: ``--base`` value, or ``None`` for ``[tool.forge].base_branch``.

    Returns:
        ``(name, "origin/<name>")``.

    Raises:
        UpdateRefusedError: On a dash-prefixed name (never passed to git).
    """
    name = base or load_config(root).base_branch
    if name.startswith("-"):
        msg = f"base {name!r} is not a branch name."
        raise UpdateRefusedError(msg)
    return name, f"origin/{name}"


def _dirty(root: Path) -> bool:
    """Return whether the tree has any change, untracked files included.

    Args:
        root: Repo root.

    Returns:
        ``True`` when ``git status`` lists anything.
    """
    return bool(run_git("status", "--porcelain", "-z", cwd=root).strip("\0"))


def _record_stop(root: Path, base_ref: str, done: Resolution) -> Path | None:
    """Write an intake lesson for a stop, so the escape's use is measured.

    The command knows the git state; the main agent adds why the
    conflict needed judgment. A class that recurs is filed as an issue.

    Args:
        root: Repo root.
        base_ref: The merged base ref.
        done: The resolve pass that stopped.

    Returns:
        The lesson's path, or ``None`` when it could not be written.
    """
    try:
        path = new_entry(
            configured_dir(root),
            "lesson",
            "update-branch-stop",
            f"forge-update-branch stopped on {len(done.remaining)} conflict(s)",
            "forge-update-branch",
        )
    except (OSError, ValueError) as exc:
        logger.warning(
            "forge-update-branch: could not write the intake record: %s", exc
        )
        return None

    # Paths come from the base, which anyone with push access there wrote:
    # strip what could close the code span or start a new line.
    def inert(name: str) -> str:
        return _UNSAFE_NAME_RE.sub("?", name)

    happened = [
        f"Merging {base_ref} stopped on paths that need judgment:",
        *(f"- `{inert(p)}`" for p in done.remaining),
    ]
    if done.automatic:
        resolved = ", ".join(f"`{inert(p)}`" for p in done.automatic)
        happened.append(f"Resolved automatically: {resolved}.")
    happened.append("Why they needed judgment: (main agent fills this in.)")
    text = path.read_text(encoding="utf-8").replace(
        "## What happened\n", "## What happened\n\n" + "\n".join(happened) + "\n", 1
    )
    path.write_text(text, encoding="utf-8")
    return path


def _listed(paths: list[str]) -> str:
    """Return *paths* comma-joined, capped for a commit message.

    Args:
        paths: Paths to list.

    Returns:
        At most :data:`_MAX_LISTED` paths, then a count of the rest.
    """
    shown = ", ".join(paths[:_MAX_LISTED])
    rest = len(paths) - _MAX_LISTED
    return f"{shown} and {rest} more" if rest > 0 else shown


def _message(base_ref: str, branch: str, done: Resolution) -> str:
    """Return the merge commit message, naming every automatic resolution.

    Args:
        base_ref: The merged base ref.
        branch: The branch being updated.
        done: Every resolve pass's result, combined.

    Returns:
        The message; its generated body is checked for AI attribution, not
        its machine-written subject (the entry check validates the refs).

    Raises:
        UpdateRefusedError: When the message would carry AI attribution.
    """
    lines = [f"Merge {base_ref} into {branch}"]
    body = [
        f"Kept the branch side (already in its history): {_listed(done.seen)}"
        if done.seen
        else "",
        f"Taken from the only side that had it: {_listed(done.added)}"
        if done.added
        else "",
        f"Regenerated: {_listed(done.generated)}" if done.generated else "",
    ]
    body = [line for line in body if line]
    if body:
        lines.extend(["", *body])
    # Only the authored body is attribution-checked. The subject line is
    # machine-written and interpolates the ref names, which the entry-point
    # check already validated on their own — judging it again here would
    # re-refuse a branch name after the merge is already staged.
    message = "\n".join(lines)
    try:
        validate_no_ai_attribution("\n".join(body))
    except ValidationError as exc:
        raise UpdateRefusedError(str(exc)) from exc
    return message


def _blob(root: Path, rev: str, path: str) -> str | None:
    """Return the blob *path* holds at *rev*, or ``None`` when absent.

    Args:
        root: Repo root.
        rev: A commit, or ``""`` for the index.
        path: Repo-relative file path.

    Returns:
        The blob id.
    """
    out = run_git(
        "rev-parse",
        "--verify",
        "--quiet",
        f"{rev}:{path}",
        cwd=root,
        check=False,
        log_errors=False,
    ).strip()
    return out or None


def _conflicted_and_automerge(root: Path) -> tuple[set[str], str]:
    """Return the paths the merge conflicts on and git's automatic merge tree.

    Args:
        root: Repo root, mid-merge.

    Returns:
        The conflicted paths and the tree ``git merge-tree`` writes (its
        conflicted paths hold conflict markers).

    Raises:
        UpdateRefusedError: When git cannot compute the merge.
    """
    out = run_git(
        "merge-tree",
        "--write-tree",
        "--name-only",
        "-z",
        "HEAD",
        "MERGE_HEAD",
        cwd=root,
        check=False,
        log_errors=False,
    )
    # Exit 1 (conflicts) still prints the tree, then the conflicted names,
    # then an empty field before git's informational messages.
    sections = out.split("\0\0", 1)[0].split("\0")
    if not _TREE_RE.match(sections[0]):
        msg = "git could not recompute the merge (git 2.38+ needed); finish by hand."
        raise UpdateRefusedError(msg)
    return {p for p in sections[1:] if p}, sections[0]


def _check_resolution(root: Path, done: Resolution) -> list[str]:
    """Check the staged result and return the paths edited by hand.

    A run that stopped already resolved some paths, which ``--continue``
    no longer sees as unmerged; those taken as already seen are added to
    *done* again so the merge commit message lists every one.

    Args:
        root: Repo root, mid-merge, nothing unmerged.
        done: This run's automatic resolutions; extended in place.

    Returns:
        Conflicted paths whose staged content matches neither side.

    Raises:
        UpdateRefusedError: When a conflicted path is staged with conflict
            markers still in it, or when a path outside the conflicted set
            differs from git's automatic merge.
    """
    conflicted, automerge = _conflicted_and_automerge(root)
    if unresolved := _staged_with_markers(root, conflicted):
        # Markers in the staged content mean nothing resolved this path. A
        # generator can reach here reporting success: forge's own
        # FOUNDATION.md is built from a packaged copy that links back to it,
        # so regenerating it mid-merge rewrites the conflicted file with
        # itself and exits 0.
        #
        # Comparing the staged blob against `merge-tree`'s instead cannot
        # work, and fails in both directions: it labels markers
        # `HEAD`/`MERGE_HEAD` while a real merge writes the base ref's name,
        # so the blobs never match and nothing is ever caught — and for
        # modify/delete it writes no markers at all, so a deliberate keep
        # that has none would be refused.
        msg = (
            f"still unresolved, with conflict markers staged: {unresolved}. "
            "Resolve each one and stage it, then rerun `--continue`. A "
            "generated artifact here means its generator reads the file it "
            "writes, so it cannot settle a conflict in that file."
        )
        raise UpdateRefusedError(msg)
    for path in sorted(conflicted - set(done.automatic)):
        theirs = _blob(root, "MERGE_HEAD", path)
        if _blob(root, "", path) == _blob(
            root, "HEAD", path
        ) and theirs in _branch_blobs(root, path):
            done.seen.append(path)
    automatic = set(done.automatic)
    staged = run_git("write-tree", cwd=root).strip()
    differing = {
        p
        for p in run_git(
            "diff-tree",
            "-r",
            "--name-only",
            "-z",
            "--no-renames",
            automerge,
            staged,
            cwd=root,
        ).split("\0")
        if p
    }
    outside = sorted(differing - conflicted - automatic)
    if outside:
        msg = (
            f"staged changes outside the conflicted files: {outside}. A merge "
            "commit holds only the merge; restore those paths "
            "(`git restore --staged --worktree --source=MERGE_HEAD -- <path>` "
            "or `--source=HEAD`), then rerun `--continue`; commit the edits "
            "afterwards with forge-commit."
        )
        raise UpdateRefusedError(msg)
    return sorted(
        p
        for p in conflicted - automatic
        if _blob(root, "", p)
        not in {_blob(root, "HEAD", p), _blob(root, "MERGE_HEAD", p)}
    )


def _commit(root: Path, message: str, *, gated: bool) -> None:
    """Commit the merge, with or without the pre-commit gate.

    Args:
        root: Repo root, mid-merge.
        message: The merge commit message.
        gated: Run the pre-commit steps (hand edits present).

    Raises:
        UpdateRefusedError: When the commit fails; the merge stays in progress.
    """
    # Gated: pin the deferral off, so an inherited value cannot skip the gate.
    env = {MERGE_SYNC_ENV: "0" if gated else "1"}
    try:
        create_commit(root, message, env=env)
    except subprocess.CalledProcessError as exc:
        msg = (
            "the merge commit was blocked by the pre-commit gate; the merge "
            "stays in progress. Run forge-precommit-fixer, then "
            "`forge-update-branch --continue`."
            if gated
            else f"git refused the merge commit; the merge stays in progress. {exc}"
        )
        raise UpdateRefusedError(msg) from exc


def _open_pr_number(root: Path, branch: str) -> int | None:
    """Return the open PR whose head branch is *branch*, or ``None``.

    Best-effort: any ``gh`` failure collapses to ``None``. "Could not ask"
    is not "no PR", but the staleness report is informational and must
    never fail the merge, so an unreadable listing just skips the report.

    Args:
        root: Repository root (working directory for the ``gh`` call).
        branch: Head branch name to match.

    Returns:
        The PR number, or ``None`` when none is open or ``gh`` failed.
    """
    try:
        proc = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                f"--head={branch}",
                "--state",
                "open",
                "--json",
                "number",
                "--limit",
                "1",
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=root,
            timeout=GH_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        rows = json.loads(proc.stdout or "[]")
        return int(rows[0]["number"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _report_wrapup_staleness(root: Path, branch: str) -> None:
    """Log when the branch's open PR has a posted wrap-up that no longer names its head.

    A base merge moves HEAD by construction, so a posted wrap-up is stale
    the moment the merge commits; say so here instead of leaving the author
    to meet the refusal at the next gate. Informational only — never changes
    the exit code; no open PR or an unreadable ``gh`` means no report.

    Args:
        root: Repository root.
        branch: The branch that was just merged into.
    """
    pr = _open_pr_number(root, branch)
    if pr is None:
        return
    verdict = wrapup_freshness(pr)
    if verdict.fresh is False:
        logger.warning(
            "forge-update-branch: PR #%d's posted wrap-up is stale after this "
            "merge: %s",
            pr,
            verdict.reason,
        )


def _finish(root: Path, base_ref: str, done: Resolution) -> int:
    """Check and commit a fully resolved merge.

    Args:
        root: Repo root, mid-merge.
        base_ref: The merged base ref.
        done: Every automatic resolution made.

    Returns:
        An exit code.
    """
    branch = current_branch(root)
    hand = _check_resolution(root, done)
    if hand:
        logger.info(
            "forge-update-branch: hand-edited %s — running the pre-commit gate.",
            ", ".join(hand),
        )
    _commit(root, _message(base_ref, branch, done), gated=bool(hand))
    sha = run_git("rev-parse", "--short", "HEAD", cwd=root).strip()
    logger.info(
        "forge-update-branch: merged %s into %s (%s); not pushed — publish via "
        "forge-commit, which gates the push on the pre-commit verdict.",
        base_ref,
        branch,
        sha,
    )
    _report_wrapup_staleness(root, branch)
    return EXIT_OK


def _stop(root: Path, base_ref: str, done: Resolution) -> int:
    """Report the conflicts that need judgment and leave the merge in progress.

    Args:
        root: Repo root, mid-merge.
        base_ref: The merged base ref.
        done: The resolve pass.

    Returns:
        :data:`EXIT_STOPPED`.
    """
    if done.automatic:
        logger.info("forge-update-branch: resolved %s", ", ".join(done.automatic))
    if done.deferred:
        # Named so nobody hand-merges one: its content is the generator's to
        # decide, and `--continue` regenerates it from the settled tree.
        logger.info(
            "forge-update-branch: deferred %s — regenerated by `--continue`, "
            "do not edit",
            ", ".join(done.deferred),
        )
    record = _record_stop(root, base_ref, done)
    logger.warning(
        "forge-update-branch: stopped — these conflicts need judgment: %s.\n"
        "Next: spawn forge-merge-resolver to resolve them (or resolve and "
        "`git add` them yourself), then run `forge-update-branch --continue`."
        "%s",
        ", ".join(done.remaining),
        f"\nIntake record: {record.relative_to(root)} — add why it needed judgment."
        if record
        else "",
    )
    return EXIT_STOPPED


def _fast_forwardable(root: Path, base_ref: str) -> bool:
    """Return whether the sync is a fast-forward rather than a merge.

    True when the branch holds no commit the base lacks, so the base's
    tip already contains this branch's whole history. Merging there
    records no decision: ``--no-ff`` would mint an empty merge commit,
    leaving the branch reading "ahead 1" with nothing of its own in it,
    and every later reader — a wrap-up's commit list, a reviewer counting
    commits — has to open that commit to learn it is empty.

    A dirty tree disqualifies it. The checkpoint taken for one is a
    commit of the branch's own, which makes the sync a genuine merge, and
    taking it first keeps that work safe instead of handing uncommitted
    changes to a ref update.

    Args:
        root: Repo root.
        base_ref: The base ref being synced from.

    Returns:
        True when the branch can simply be fast-forwarded.
    """
    return not _dirty(root) and is_ancestor(root, "HEAD", base_ref)


def _fast_forward(root: Path, branch: str, base_ref: str) -> int:
    """Advance *branch* to *base_ref* without a merge commit, and report it.

    Args:
        root: Repo root.
        branch: The current branch's name.
        base_ref: The base ref being synced from.

    Returns:
        :data:`EXIT_OK`.

    Raises:
        UpdateRefusedError: When git declines to advance the branch.
    """
    try:
        run_git("merge", "--ff-only", "--end-of-options", base_ref, cwd=root)
    except subprocess.CalledProcessError as exc:
        msg = (
            f"git declined to advance {branch} to {base_ref} without a merge; "
            f"see `git status`, then rerun. {exc}"
        )
        raise UpdateRefusedError(msg) from exc
    sha = run_git("rev-parse", "--short", "HEAD", cwd=root).strip()
    logger.info(
        "forge-update-branch: fast-forwarded %s to %s (%s) — the branch held "
        "no commits of its own, so there was nothing to merge.",
        branch,
        base_ref,
        sha,
    )
    # Same report the merge path owes, in the same position: a fast-forward
    # moves HEAD just as a merge does, so a posted wrap-up is just as stale.
    # Skipping it here dropped the signal on exactly the branch least likely
    # to notice — one carrying no commits of its own.
    _report_wrapup_staleness(root, branch)
    return EXIT_OK


def start(root: Path, base: str | None) -> int:
    """Merge the base into the current branch and resolve what is mechanical.

    Args:
        root: Repo root.
        base: ``--base`` value.

    Returns:
        An exit code.

    Raises:
        UpdateRefusedError: When a guard refuses.
    """
    branch = current_branch(root)
    if merge_in_progress(root):
        msg = (
            "a merge is already in progress; "
            "finish it with `forge-update-branch --continue`."
        )
        raise UpdateRefusedError(msg)
    # The branch name is known here and needs no merge to inspect, so the
    # attribution check runs before anything touches the tree: a refusal
    # must leave no merge staged, or the loop this guards against closes
    # on itself (--continue would refuse on the same string).
    try:
        validate_no_ai_attribution(branch)
    except ValidationError as exc:
        raise UpdateRefusedError(str(exc)) from exc
    name, base_ref = _base_ref(root, base)
    if not fetch_quietly(root, "origin", name):
        msg = f"could not fetch {base_ref}; check the network and remote, then rerun."
        raise UpdateRefusedError(msg)
    if is_ancestor(root, base_ref, "HEAD"):
        logger.info("forge-update-branch: already up to date with %s.", base_ref)
        return EXIT_OK
    if _fast_forwardable(root, base_ref):
        return _fast_forward(root, branch, base_ref)
    if _dirty(root):
        checkpoint(root, f"wip-sync: before updating from {base_ref}")
    # Exit 1 on conflicts is expected; whether the merge started is read
    # from MERGE_HEAD, not from the exit status. Logged rather than
    # discarded, because a merge that will not start has many causes — a
    # missing committer identity, a hook, permissions — and git names the
    # one that applies. Guessing printed a single cause and sent the reader
    # to a status output that was empty.
    reason = ""
    try:
        run_git(
            "merge",
            "--no-commit",
            "--no-ff",
            "--no-edit",
            "--end-of-options",
            base_ref,
            cwd=root,
            log_errors=False,
        )
    except subprocess.CalledProcessError as exc:
        reason = (exc.stderr or "").strip()
    if not merge_in_progress(root):
        detail = f"\n{reason}" if reason else ""
        msg = f"git merge of {base_ref} did not start.{detail}"
        raise UpdateRefusedError(msg)
    done = resolve(root)
    if done.remaining:
        return _stop(root, base_ref, done)
    return _finish(root, base_ref, done)


def resume(root: Path, base: str | None) -> int:
    """Finish a merge in progress once its judgment conflicts are resolved.

    Args:
        root: Repo root.
        base: ``--base`` value.

    Returns:
        An exit code.

    Raises:
        UpdateRefusedError: When a guard refuses.
    """
    current_branch(root)
    if not merge_in_progress(root):
        msg = "no merge in progress; run `forge-update-branch` to start one."
        raise UpdateRefusedError(msg)
    _, base_ref = _base_ref(root, base)
    # The base may have moved since the merge started; its old tip is fine.
    if not is_ancestor(root, "MERGE_HEAD", base_ref):
        msg = (
            f"the merge in progress is not of {base_ref}; finish it by hand, "
            "or pass the branch it merges with --base."
        )
        raise UpdateRefusedError(msg)
    hand = stage_hand_resolved(root)
    if hand:
        logger.info("forge-update-branch: staged hand-resolved %s", ", ".join(hand))
    done = resolve(root)
    if done.remaining:
        return _stop(root, base_ref, done)
    return _finish(root, base_ref, done)


def _build_parser() -> argparse.ArgumentParser:
    """The CLI surface."""
    parser = argparse.ArgumentParser(
        prog="forge-update-branch",
        description=(
            "Merge the base into the current branch, resolve the predictable "
            "conflicts, and commit the merge (exit 0 done, 1 refused, "
            "3 stopped on conflicts that need judgment). The branch is not "
            "pushed; publish via forge-commit."
        ),
    )
    parser.add_argument(
        "--continue",
        dest="resume",
        action="store_true",
        help="Finish a merge in progress after resolving its remaining conflicts.",
    )
    parser.add_argument(
        "--base",
        help="Branch to merge from (default: [tool.forge].base_branch); a "
        "stacked branch passes its parent.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``forge-update-branch``.

    Args:
        argv: Argument list; ``None`` reads :data:`sys.argv`.

    Returns:
        The exit code (see the module docstring).
    """
    args = _build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    try:
        with git_env_overrides_removed():
            root = repo_root()
            if args.resume:
                return resume(root, args.base)
            return start(root, args.base)
    except (UpdateRefusedError, CommitRefusedError) as exc:
        logger.warning("forge-update-branch: refused — %s", exc)
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
