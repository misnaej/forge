"""Git plumbing for smart-test change detection.

A thin layer over :func:`forge.git_utils.run_git`: resolve the ref a
changeset should be measured against, and enumerate the Python files it
touched (the committed delta vs that base plus staged and unstaged
working-tree edits). Kept separate from the import-graph walk so the
"what changed?" question has a single home, and so the dependency layer
stays a pure function of a file set.
"""

from __future__ import annotations

import fnmatch
import logging
from subprocess import CalledProcessError
from typing import TYPE_CHECKING

from forge.config import load_config
from forge.git_utils import (
    diff_names_z,
    git_z_names,
    ref_exists,
    resolve_base_branch_ref,
    run_git,
)


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)


def visible_paths(repo_root: Path) -> set[str] | None:
    """Return the repo-relative paths git can see, or None when unknown.

    "Visible" means tracked or untracked-but-not-ignored: the files a
    contributor would consider part of the repo. Ignored files are the
    ones to leave out of a test selection — scratch copies, a stray
    ``test_tmp.py``, anything under an ignored build directory.

    Untracked-but-not-ignored files stay visible on purpose, so a test
    written but not yet ``git add``-ed still runs.

    None is returned when git cannot answer, and means "no filter" to
    every caller rather than "nothing is visible". That asymmetry is the
    whole point: a filter that failed closed here would silently drop
    every test and report a green run. Unlike
    :func:`forge.git_utils.get_tracked_files`, which turns a git failure
    into an empty set, this passes ``check=True`` so the failure is
    distinguishable from an empty repo.

    Args:
        repo_root: Git repo root.

    Returns:
        Repo-relative visible paths, or None when git failed or listed
        nothing.
    """
    try:
        names = git_z_names(
            repo_root,
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            check=True,
        )
    except (CalledProcessError, OSError) as exc:
        # `OSError` covers a missing git binary, which reaches here as
        # `FileNotFoundError`: still a question git did not answer, so
        # still no filter rather than an empty one.
        logger.debug("smart-test: ls-files failed (%s); no visibility filter", exc)
        return None
    return set(names) or None


def _ref_exists(repo_root: Path, ref: str) -> bool:
    """Return whether *ref* resolves to a commit in the repo.

    Thin alias over the shared :func:`forge.git_utils.ref_exists` probe;
    kept so this module's call sites stay stable.

    Args:
        repo_root: Git repo root.
        ref: Any ref or revision expression.

    Returns:
        ``True`` when ``git rev-parse --verify`` resolves *ref*.
    """
    return ref_exists(repo_root, ref)


def file_at_ref(repo_root: Path, ref: str, relpath: str) -> str | None:
    """Return *relpath*'s content at *ref*, or ``None`` when git cannot answer.

    ``None`` covers a path that did not exist at *ref* (a new file) and a
    git failure alike: both mean "no old version to diff against", which
    callers treat as unknown — never as "unchanged".

    Args:
        repo_root: Git repo root.
        ref: Any ref or revision expression.
        relpath: Repo-relative POSIX path.

    Returns:
        The file content at *ref*, or ``None``.
    """
    try:
        return run_git("show", f"{ref}:{relpath}", cwd=repo_root, check=False)
    except (CalledProcessError, OSError) as exc:
        logger.debug("smart-test: git show %s:%s failed (%s)", ref, relpath, exc)
        return None


def resolve_base_ref(repo_root: Path, override: str | None = None) -> str:
    """Resolve the ref to diff ``HEAD`` against for change detection.

    A feature branch's change set is its delta from where it diverged —
    the configured ``base_branch``, resolved origin-first (then local
    fallback) by the canonical
    :func:`forge.git_utils.resolve_base_branch_ref`. A plain ``HEAD`` is
    the last resort (yields only working-tree edits when nothing else
    resolves, e.g. a fresh clone with no remote).

    Args:
        repo_root: Git repo root.
        override: Explicit base ref from the caller (``--base``); used
            verbatim when it resolves, bypassing auto-detection. A
            ``-``-prefixed value is ignored (git would parse it as a
            flag, not a ref — same option-injection guard as
            :func:`forge.git_utils.resolve_base_branch_ref`; ``--base``
            may come from a CI wrapper, not only a human).

    Returns:
        A resolvable ref name.
    """
    if override and not override.startswith("-") and _ref_exists(repo_root, override):
        return override
    cfg = load_config(repo_root)
    ref = resolve_base_branch_ref(repo_root, cfg.base_branch)
    if ref is not None:
        return ref
    return "HEAD"


def effective_base_ref(
    repo_root: Path, base_ref: str, *, explicit: bool
) -> tuple[str | None, str]:
    """Return the ref to diff against once ``HEAD`` itself is accounted for.

    On the base branch the resolved base *is* ``HEAD``'s commit, so the
    diff is empty and every run passes having tested nothing — a CI job
    after each merge stays green forever. With a clean tree the change
    that matters is the last commit, so compare against ``HEAD^1``. A
    caller-supplied ``--base`` is never second-guessed, and local edits
    on the base branch keep the usual meaning (test those edits).

    Args:
        repo_root: Git repo root.
        base_ref: The ref :func:`resolve_base_ref` chose.
        explicit: Whether *base_ref* came from the caller's ``--base``.

    Returns:
        ``(ref, reason)``: *base_ref* with an empty reason when it stands;
        ``"HEAD^1"`` with the reason when it was replaced; ``None`` with
        the reason when ``HEAD`` is a root commit and there is no previous
        commit to compare against (the caller runs the full suite).
    """
    if explicit or base_ref.startswith("-"):
        return base_ref, ""
    head = run_git("rev-parse", "HEAD", cwd=repo_root, check=False)
    base = run_git("rev-parse", f"{base_ref}^{{commit}}", cwd=repo_root, check=False)
    if not head or head != base:
        return base_ref, ""
    if run_git("status", "--porcelain", cwd=repo_root, check=False):
        return base_ref, ""
    if not ref_exists(repo_root, "HEAD^1"):
        return None, (
            f"{base_ref} is HEAD and HEAD is a root commit — no previous "
            "commit to compare against"
        )
    return "HEAD^1", (
        f"{base_ref} is HEAD with a clean tree — comparing against the "
        "previous commit (HEAD^1)"
    )


def head_commit_message(repo_root: Path) -> str:
    """Return ``HEAD``'s full commit message (subject + body).

    Returns an empty string when there is no commit yet.

    Args:
        repo_root: Git repo root.

    Returns:
        The commit message, or ``""`` when unavailable.
    """
    return run_git("log", "-1", "--format=%B", cwd=repo_root, check=False)


def commit_messages_in_range(repo_root: Path, base_ref: str) -> list[str]:
    """Return the commit messages in ``base_ref..HEAD``, newest first.

    The walk behind ``--from-commit-message``: a branch that syncs its
    base by merging leaves a merge commit at ``HEAD`` whose body is
    empty, so reading only ``HEAD``'s message misses a directive left in
    an earlier commit of the branch. Scanning the whole range newest
    first keeps a tip directive winning while a buried one still lands.
    Merge-commit messages are scanned like any other. ``base_ref`` comes
    from :func:`resolve_base_ref`, which never returns a flag-shaped
    value, so the range argument cannot be option-injected.

    Args:
        repo_root: Git repo root.
        base_ref: Ref the branch diverged from; the range is
            ``base_ref..HEAD``.

    Returns:
        Full commit messages (subject + body), newest first; empty when
        the range is empty or git cannot answer.
    """
    out = run_git(
        "log", "--format=%x1e%B", f"{base_ref}..HEAD", cwd=repo_root, check=False
    )
    if not out:
        return []
    return [part.strip("\n") for part in out.split("\x1e") if part.strip("\n")]


def _changed_files_all_sources(repo_root: Path, base_ref: str) -> set[str]:
    """Union every changed path across the four change sources.

    The shared plumbing behind :func:`changed_python_files` and
    :func:`changed_non_python_files`: committed delta vs the merge-base
    (three-dot semantics), unstaged edits, staged edits, and untracked
    files. Callers filter the result; this helper takes no position.

    Args:
        repo_root: Git repo root.
        base_ref: Ref to diff against (see :func:`resolve_base_ref`).

    Returns:
        Repo-relative changed paths of every type.
    """
    merge_base = run_git("merge-base", base_ref, "HEAD", cwd=repo_root, check=False)
    diff_base = merge_base or base_ref
    files: set[str] = set()
    for diff_args in ((diff_base, "HEAD"), (), ("--cached",)):
        files.update(diff_names_z(repo_root, *diff_args))
    files.update(
        git_z_names(repo_root, "ls-files", "-z", "--others", "--exclude-standard")
    )
    return files


def changed_python_files(repo_root: Path, base_ref: str) -> set[str]:
    """Return repo-relative ``.py`` files changed vs *base_ref*.

    Unions four sources so every file the changeset could affect is
    covered regardless of commit state: the committed delta since the
    merge-base with *base_ref* (the three-dot ``base...HEAD`` semantics,
    so unrelated base-branch commits don't inflate the set), unstaged and
    staged working-tree edits, and **untracked** files (a brand-new test
    or module should still be selected). Conservative by design.

    Args:
        repo_root: Git repo root.
        base_ref: Ref to diff against (see :func:`resolve_base_ref`).

    Returns:
        Repo-relative paths ending in ``.py``; empty when nothing changed.
    """
    return {
        rel
        for rel in _changed_files_all_sources(repo_root, base_ref)
        if rel.endswith(".py")
    }


def changed_non_python_files(
    repo_root: Path, base_ref: str, *, ignore_globs: tuple[str, ...] = ()
) -> set[str]:
    """Return changed non-``.py`` files the selector cannot map to tests.

    The safe-fallback guarantee (FOUNDATION §17 / forge-docs/smart-test.md)
    rests on this: any change the import graph cannot reason about must
    escalate the run to ``full``. Same four change sources as
    :func:`changed_python_files`; paths matching *ignore_globs* (doc-only
    and metadata files that cannot affect test outcomes) are excluded.

    Args:
        repo_root: Git repo root.
        base_ref: Ref to diff against (see :func:`resolve_base_ref`).
        ignore_globs: ``fnmatch`` patterns for unmappable-but-harmless
            paths (e.g. ``*.md``).

    Returns:
        Repo-relative non-Python changed paths after ignores; a non-empty
        result means the caller must run the full suite.
    """
    return {
        rel
        for rel in _changed_files_all_sources(repo_root, base_ref)
        if not rel.endswith(".py")
        and not any(fnmatch.fnmatch(rel, pat) for pat in ignore_globs)
    }
