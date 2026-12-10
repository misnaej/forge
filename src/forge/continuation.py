"""forge-continuation — keep ``.plan/CONTINUATION.md``'s status panel current.

The note opens with a fixed-size status panel that forge rewrites from
git and GitHub state, followed by a written section with a line budget
that only the agent and the user edit (FOUNDATION §10). The panel format,
the git-only fields and the rewrite live in :mod:`forge.continuation_state`
so ``forge-precommit`` can record every commit attempt without importing
this module's GitHub readers; this module adds the PR fields and the CLI.

Usage:

- ``forge-continuation state`` — rewrite the panel from local git state
  (offline; PR fields report ``unknown``).
- ``forge-continuation state --with-pr`` — also re-read the open PR's
  mergeability, CI and wrap-up freshness from GitHub.
- ``forge-continuation state --attempt <result>`` — record a commit
  attempt's result: ``passed``, ``blocked:<step>``, ``error`` or
  ``interrupted`` (free-form, sanitized).
- ``forge-continuation check`` — report the written section's line and
  item usage against ``[tool.forge.continuation].judgment_max_lines`` /
  ``judgment_max_items``, dangling ``Detail:`` pointers and orphan detail
  files, plus how many written lines name landed work (closed issue /
  merged PR); exits ``1`` when the panel markers are mismatched or
  duplicated, or — with ``--strict`` — when over either budget, any line
  names landed work, or any pointer/file is orphaned.
- ``forge-continuation clean [--days N] [--yes]`` — delete detail files in
  ``.plan/`` that no ``Detail:`` pointer names and that are older than
  *N* days (default 14). Lists candidates without ``--yes`` and refuses
  when non-interactive; never touches the note itself.
- ``forge-continuation reset`` — replace the written section with a
  skeleton (§10's forward-only headings), regenerate the panel, never
  delete the file. Refuses while the panel shows live work unless
  ``--force``.
- ``forge-continuation handoff`` — the pre-``/clear`` ritual: rewrite the
  panel with fresh PR state, collapse landed-``#N`` lines to
  ``- PR #N merged``, run ``check --strict``, and print
  ``handoff complete — /clear is safe now`` or the exact blockers.

The first write over an old-format note drops the retired activity
ledger, digest and archive pointer and keeps the rest verbatim.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from forge.continuation_state import (
    BEGIN_MARKER,
    CONTINUATION_PATH,
    END_MARKER,
    PrState,
    detail_files,
    judgment_max_items,
    judgment_max_lines,
    marker_problems,
    orphan_details,
    panel_span,
    sanitize,
    short_head,
    write_state,
    written_item_count,
    written_line_count,
    written_section,
)
from forge.git_utils import (
    GH_TIMEOUT_S,
    base_sync,
    behind_ahead,
    configure_cli_logging,
    emit,
    github_slug,
)
from forge.pr_plan import wrapup_freshness
from forge.pr_wrapup_compose import summarize_rollup
from forge.run_context import is_ci, is_non_interactive


configure_cli_logging()
logger = logging.getLogger(__name__)


_PR_FIELDS = "number,state,headRefOid,baseRefName,mergeable,statusCheckRollup,isDraft"
_NO_PR_MARKER = "no pull requests found"
_SHORT_SHA = 7
_FRESHNESS_WORD = {True: "fresh", False: "stale", None: "unknown"}
_REF_RE: Final = re.compile(r"#(\d+)")
_COLLAPSED_LINE_RE: Final = re.compile(r"^- PR #\d+ merged$")
_MAX_STALE_REFS = 10


def _no_pr(root: Path) -> PrState:
    """Return the PR fields for a branch with no open PR.

    Args:
        root: Repo root.

    Returns:
        ``none`` fields labelled with the local HEAD.
    """
    return PrState(
        number="none",
        mergeable="n/a",
        ci="n/a",
        wrapup="n/a",
        as_of=short_head(root),
    )


def read_pr_state(root: Path) -> PrState | None:
    """Read the current branch's open PR from GitHub.

    Behind-base is counted against the local ``origin/<base>`` ref, never
    fetched, so the read costs two ``gh`` calls and no network git.

    Args:
        root: Repo root (``gh`` resolves the branch's PR from it).

    Returns:
        The PR's fields; ``none`` fields when the branch has no open PR;
        ``None`` when GitHub could not be read, so the caller reports
        ``unknown`` rather than carrying a stale answer forward.
    """
    try:
        proc = subprocess.run(
            ["gh", "pr", "view", "--json", _PR_FIELDS],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("forge-continuation: could not read the PR (%s)", exc)
        return None
    if proc.returncode != 0:
        if _NO_PR_MARKER in proc.stderr.lower():
            return _no_pr(root)
        logger.warning(
            "forge-continuation: could not read the PR: %s",
            proc.stderr.strip() or f"gh exited {proc.returncode}",
        )
        return None
    try:
        view = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(view, dict) or str(view.get("state") or "") != "OPEN":
        return _no_pr(root)
    number = int(view.get("number") or 0)
    base = str(view.get("baseRefName") or "main")
    counts = None if base.startswith("-") else behind_ahead(root, f"origin/{base}")
    rollup = view.get("statusCheckRollup")
    return PrState(
        number=str(number),
        mergeable=base_sync(
            str(view.get("mergeable") or ""), counts[0] if counts else None
        ).summary,
        ci=sanitize(
            summarize_rollup(rollup, is_draft=view.get("isDraft") is True)
            if isinstance(rollup, list)
            else "no checks"
        ),
        wrapup=_FRESHNESS_WORD[wrapup_freshness(number).fresh],
        as_of=sanitize(str(view.get("headRefOid") or "")[:_SHORT_SHA]),
    )


def refresh_state(
    root: Path, *, with_pr: bool = False, attempt: str | None = None
) -> int:
    """Rewrite the status panel, optionally re-reading the PR first.

    Args:
        root: Repo root.
        with_pr: Re-read the open PR's fields from GitHub.
        attempt: A commit attempt's result to record, or ``None``.

    Returns:
        ``0`` when written or deliberately skipped; ``1`` when the note's
        markers refused the write.
    """
    if is_ci():
        logger.info("forge-continuation: CI run — status panel not written.")
        return 0
    pr = read_pr_state(root) if with_pr else None
    return 1 if write_state(root, attempt=attempt, pr=pr) == "refused" else 0


def _query_reference_states(root: Path, numbers: list[int]) -> dict | None:
    """Fetch issue/PR states for *numbers* in one batched GraphQL call.

    Per-number ``issue``/``pullRequest`` aliases keep this at a single
    ``gh`` round trip. A number that is only one of the two types makes
    the other alias a NOT_FOUND error, so ``gh`` exits 1 while ``data``
    is still present — stdout is parsed regardless of the exit code, and
    a null alias simply means "not that type". Numbers arrive as ints
    extracted by :data:`_REF_RE`, so note text (an injection sink,
    FOUNDATION §14) never reaches the query string.

    Args:
        root: Repo root — the origin remote names the GitHub repo.
        numbers: Distinct referenced numbers, at most
            :data:`_MAX_STALE_REFS`.

    Returns:
        The GraphQL ``repository`` object with one ``i<N>``/``p<N>``
        alias per number, or ``None`` when gh is unusable.
    """
    slug = github_slug(root)
    if slug is None:
        return None
    owner, _, name = slug.partition("/")
    fields = " ".join(
        f"i{i}: issue(number: {n}) {{ state }} "
        f"p{i}: pullRequest(number: {n}) {{ state }}"
        for i, n in enumerate(numbers)
    )
    query = (
        "query($owner: String!, $name: String!) { "
        f"repository(owner: $owner, name: $name) {{ {fields} }} }}"
    )
    try:
        proc = subprocess.run(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                f"query={query}",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)["data"]["repository"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def _landed_references(root: Path, numbers: list[int]) -> set[int] | None:
    """Return which referenced issue/PR numbers are closed or merged.

    Args:
        root: Repo root — the origin remote names the GitHub repo.
        numbers: Distinct referenced numbers.

    Returns:
        The landed subset; ``None`` when the list exceeds
        :data:`_MAX_STALE_REFS` or gh is unusable, so the caller reports
        staleness as unavailable rather than as a checked zero.
    """
    if not numbers:
        return set()
    if len(numbers) > _MAX_STALE_REFS:
        return None
    repo = _query_reference_states(root, numbers)
    if repo is None:
        return None
    landed: set[int] = set()
    for i, n in enumerate(numbers):
        issue = (repo.get(f"i{i}") or {}).get("state")
        pr = (repo.get(f"p{i}") or {}).get("state")
        if issue == "CLOSED" or pr in ("CLOSED", "MERGED"):
            landed.add(n)
    return landed


def _stale_line_count(root: Path, text: str) -> int | None:
    """Count written-section lines that name landed (closed/merged) work.

    Args:
        root: Repo root.
        text: The note's content, with :func:`marker_problems` empty.

    Returns:
        The line count, or ``None`` when staleness could not be read —
        never zero-on-failure, which would read as "checked, nothing
        landed".
    """
    all_lines = written_section(text).splitlines()
    lines_with_refs = [
        {int(m) for m in _REF_RE.findall(line)}
        for line in all_lines
        if not _COLLAPSED_LINE_RE.match(line)
    ]
    lines_with_refs = [nums for nums in lines_with_refs if nums]
    if not lines_with_refs:
        return 0
    numbers = sorted({n for nums in lines_with_refs for n in nums})
    landed = _landed_references(root, numbers)
    if landed is None:
        return None
    return sum(1 for nums in lines_with_refs if nums & landed)


def check_note(root: Path, *, strict: bool = False) -> int:
    """Report the written section's usage, budgets, orphans and staleness.

    Args:
        root: Repo root.
        strict: Exit ``1`` when over either budget, any written line names
            landed work, or any ``Detail:`` pointer/file is orphaned, so a
            caller can gate on the note.

    Returns:
        ``1`` when the panel markers are mismatched or duplicated, or when
        ``strict`` and a budget/orphan/staleness violation is found; else
        ``0``.
    """
    path = root / CONTINUATION_PATH
    if not path.is_file():
        emit(f"{CONTINUATION_PATH}: absent — nothing to check")
        return 0
    text = path.read_text(encoding="utf-8")
    problems = marker_problems(text)
    if problems:
        for problem in problems:
            emit(f"{CONTINUATION_PATH}: {problem}")
        return 1
    if _is_legacy_note(text):
        emit(
            f"{CONTINUATION_PATH}: legacy format detected — run "
            "`forge-continuation state` once to migrate"
        )
    used, budget = written_line_count(text), judgment_max_lines(root)
    over = used > budget
    verdict = "over budget — trim it" if over else "within budget"
    emit(f"{CONTINUATION_PATH}: written section {used}/{budget} lines ({verdict})")
    items, item_cap = written_item_count(text), judgment_max_items(root)
    over_items = items > item_cap
    item_verdict = "over item cap — trim it" if over_items else "within item cap"
    emit(
        f"{CONTINUATION_PATH}: written section {items}/{item_cap} items "
        f"({item_verdict})"
    )
    dangling, orphans = orphan_details(root, text)
    if dangling:
        emit(
            f"{CONTINUATION_PATH}: {len(dangling)} dangling Detail pointer(s): "
            + ", ".join(dangling)
        )
    if orphans:
        emit(
            f"{CONTINUATION_PATH}: {len(orphans)} orphan detail file(s): "
            + ", ".join(orphans)
        )
    stale = _stale_line_count(root, text)
    if stale is None:
        emit(f"{CONTINUATION_PATH}: staleness unavailable (gh not usable)")
    else:
        emit(f"{CONTINUATION_PATH}: {stale} line(s) name work that has landed")
    if strict and (over or over_items or stale or dangling or orphans):
        return 1
    return 0


def clean_details(root: Path, *, days: int, yes: bool) -> int:
    """Delete old, unreferenced detail files beside the note.

    A candidate is a ``.plan/*.md`` file (never the note itself) that no
    ``Detail:`` pointer names and whose mtime is older than *days* days.
    Without *yes* the candidates are only listed — and the run refuses
    outright when non-interactive, so a piped or CI run never hangs on a
    prompt.

    Args:
        root: Repo root.
        days: Age threshold in days.
        yes: Delete the candidates without asking.

    Returns:
        ``1`` when the panel markers are broken or a non-interactive run
        was asked to delete without ``--yes``; else ``0``.
    """
    path = root / CONTINUATION_PATH
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    problems = marker_problems(text)
    if problems:
        for problem in problems:
            emit(f"{CONTINUATION_PATH}: {problem}")
        return 1
    _dangling, orphans = orphan_details(root, text)
    orphan_names = {Path(name).name for name in orphans}
    cutoff = datetime.now(UTC).timestamp() - days * 86400
    candidates = [
        detail
        for detail in detail_files(root)
        if detail.name in orphan_names and detail.stat().st_mtime < cutoff
    ]
    if not candidates:
        emit(f"{CONTINUATION_PATH}: no old unreferenced detail files to clean")
        return 0
    listed = ", ".join(str(candidate.relative_to(root)) for candidate in candidates)
    if not yes:
        if is_non_interactive():
            emit(
                f"{CONTINUATION_PATH}: {len(candidates)} old unreferenced detail "
                f"file(s) not deleted (non-interactive): {listed} — rerun with --yes"
            )
            return 1
        answer = input(
            f"Delete {len(candidates)} old unreferenced detail file(s)? "
            f"[{listed}] [y/N] "
        )
        if answer.strip().lower() not in ("y", "yes"):
            emit(f"{CONTINUATION_PATH}: clean cancelled — nothing deleted")
            return 0
    for candidate in candidates:
        candidate.unlink()
        emit(f"{CONTINUATION_PATH}: deleted {candidate.relative_to(root)}")
    return 0


#: The four headings of the forward-only written-section skeleton (§10).
_WRITTEN_SKELETON: Final = """\
## Intent

## Follow-ups (parked)

## Constraints

## Next step
"""


def reset_note(root: Path, *, force: bool = False) -> int:
    """Replace the written section with a skeleton and regenerate the panel.

    Refuses while the panel shows live work (unpushed commits, dirty tree,
    open PR, stale wrap-up) unless *force*; never deletes the file.

    Args:
        root: Repo root.
        force: Override the live-work refusal.

    Returns:
        ``0`` on success, ``1`` when refused.
    """
    if is_ci():
        logger.info("forge-continuation: CI run — reset skipped.")
        return 0
    path = root / CONTINUATION_PATH
    if not force and path.is_file():
        text = path.read_text(encoding="utf-8")
        blockers = _live_work_signals(root, text)
        if blockers:
            for b in blockers:
                logger.warning("forge-continuation: reset refused — %s", b)
            logger.warning("forge-continuation: rerun with --force to override.")
            return 1
    # Regenerate the panel first so the note always carries a fresh panel.
    write_state(root)
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"{BEGIN_MARKER}\n{END_MARKER}\n\n{_WRITTEN_SKELETON}", encoding="utf-8"
        )
        logger.info(
            "forge-continuation: reset — created %s with skeleton.", CONTINUATION_PATH
        )
        return 0
    text = path.read_text(encoding="utf-8")
    problems = marker_problems(text)
    if problems:
        for p in problems:
            logger.error("forge-continuation: %s", p)
        return 1
    text.index(BEGIN_MARKER)
    end = text.index(END_MARKER) + len(END_MARKER)
    new_text = text[:end] + "\n\n" + _WRITTEN_SKELETON
    path.write_text(new_text, encoding="utf-8")
    logger.info("forge-continuation: reset — written section replaced with skeleton.")
    return 0


def _live_work_signals(root: Path, text: str) -> list[str]:
    """Return live-work signals visible in the current panel text.

    Args:
        root: Repo root.
        text: The note's current content.

    Returns:
        Blocking signal descriptions; empty when the panel shows no live work.
    """
    signals: list[str] = []
    panel = text
    if BEGIN_MARKER in panel and END_MARKER in panel:
        panel = panel[panel.index(BEGIN_MARKER) : panel.index(END_MARKER)]
    if "unpushed:" in panel and "unpushed: 0" not in panel:
        signals.append("the panel shows unpushed commits")
    try:
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout.strip()
        if dirty:
            signals.append("the working tree is dirty")
    except (OSError, subprocess.SubprocessError):
        pass
    if "pr:" in panel and "pr: none" not in panel and "pr: unknown" not in panel:
        signals.append("the panel shows an open PR")
    return signals


_LEGACY_HEADING_RE: Final = re.compile(
    r"^## (Recent activity \(auto-appended\)|Condensed history \(auto-generated\))\s*$",
    re.MULTILINE,
)


def _is_legacy_note(text: str) -> bool:
    """Return whether *text* still carries a retired ledger heading.

    Args:
        text: The note's content.

    Returns:
        ``True`` when a legacy auto-appended/generated heading is present.
    """
    return bool(_LEGACY_HEADING_RE.search(text))


def _collapse_landed_lines(root: Path, text: str) -> str:
    """Collapse written lines naming landed work to ``- PR #N merged``.

    Args:
        root: Repo root.
        text: The note's content, with :func:`marker_problems` empty.

    Returns:
        The note with landed-reference lines replaced by one collapsed
        line each; unchanged when staleness cannot be read.
    """
    span = panel_span(text)
    if span is None:
        return text
    tail = text[span[1] :]
    lines_with_refs = [
        {int(m) for m in _REF_RE.findall(line)} for line in tail.splitlines()
    ]
    numbers = sorted({n for nums in lines_with_refs if nums for n in nums})
    if not numbers:
        return text
    landed = _landed_references(root, numbers)
    if not landed:
        return text
    new_tail_lines: list[str] = []
    for line in tail.splitlines():
        if _COLLAPSED_LINE_RE.match(line):
            new_tail_lines.append(line)
            continue
        refs = {int(m) for m in _REF_RE.findall(line)}
        if refs & landed:
            new_tail_lines.extend(f"- PR #{n} merged" for n in sorted(refs & landed))
        else:
            new_tail_lines.append(line)
    return text[: span[1]] + "\n".join(new_tail_lines)


def _write_note_atomically(path: Path, text: str) -> bool:
    """Write the note via mkstemp+rename, refusing a symlink at *path*.

    Args:
        path: The note's path.
        text: The full new content.

    Returns:
        ``True`` on success; ``False`` when *path* is a symlink (a planted
        link must never receive the note).
    """
    if path.is_symlink():
        emit(f"handoff: refusing to write through a symlink at {path}")
        return False
    fd, staging_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    staging = Path(staging_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        staging.replace(path)
    except BaseException:
        staging.unlink(missing_ok=True)
        raise
    return True


def handoff(root: Path) -> int:
    """Run the pre-``/clear`` handoff ritual.

    Rewrites the panel with fresh PR state, collapses landed-``#N`` lines
    in the written section to ``- PR #N merged``, then runs
    ``check --strict`` and prints the verdict.

    Args:
        root: Repo root.

    Returns:
        ``0`` when the note is clean enough to clear context; ``1`` when
        blockers remain.
    """
    if is_ci():
        logger.info("forge-continuation: CI run — handoff skipped.")
        return 0
    if refresh_state(root, with_pr=True) != 0:
        emit("handoff: status panel refused the write — fix markers first.")
        return 1
    prep_rc = _prepare_handoff_note(root)
    if prep_rc != 0:
        return prep_rc
    if check_note(root, strict=True) == 0:
        emit("handoff complete — /clear is safe now")
        return 0
    emit("handoff: blockers remain — see check --strict output above.")
    return 1


def _prepare_handoff_note(root: Path) -> int:
    """Collapse landed-PR lines in the note's written section, in place.

    Args:
        root: Repo root.

    Returns:
        ``0`` when the note is absent, clean, or collapsed; ``1`` when the
        markers are broken, the note is legacy format, or the write was
        refused (symlink).
    """
    path = root / CONTINUATION_PATH
    if not path.is_file():
        return 0
    text = path.read_text(encoding="utf-8")
    if marker_problems(text):
        emit("handoff: panel markers are broken — refusing to collapse.")
        return 1
    if _is_legacy_note(text):
        emit(
            "handoff: legacy format detected — run `forge-continuation state` "
            "once to migrate, then rerun handoff."
        )
        return 1
    collapsed = _collapse_landed_lines(root, text)
    if collapsed == text:
        return 0
    if not _write_note_atomically(path, collapsed):
        return 1
    emit("handoff: collapsed landed-PR lines to `- PR #N merged`.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Build the ``forge-continuation`` argument parser.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="forge-continuation",
        description=(
            "Keep .plan/CONTINUATION.md's generated status panel current and "
            "check its written section's line budget."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    state = sub.add_parser(
        "state",
        help="Rewrite the status panel; every byte outside it stays identical.",
    )
    state.add_argument(
        "--with-pr",
        action="store_true",
        help="Re-read the open PR's mergeability, CI and wrap-up freshness "
        "from GitHub; without it the last PR fields carry forward with "
        "their as-of label.",
    )
    state.add_argument(
        "--attempt",
        metavar="RESULT",
        help=(
            "Record a commit attempt: `passed`, `blocked:<step>`, `error` "
            "or `interrupted` (free-form; sanitized)."
        ),
    )
    check = sub.add_parser(
        "check",
        help="Report the written section's line/item usage against "
        "[tool.forge.continuation].judgment_max_lines / judgment_max_items, "
        "dangling Detail pointers and orphan detail files, plus lines naming "
        "landed work; exit 1 on bad markers.",
    )
    check.add_argument(
        "--strict",
        action="store_true",
        help="Also exit 1 when over either budget, any written line names "
        "landed (closed/merged) work, or any pointer/file is orphaned, so a "
        "caller can gate on the note.",
    )
    clean = sub.add_parser(
        "clean",
        help="Delete .plan/ detail files that no Detail: pointer names and "
        "that are older than --days; never touches CONTINUATION.md.",
    )
    clean.add_argument(
        "--days",
        type=int,
        default=14,
        metavar="N",
        help="Age threshold in days (default 14).",
    )
    clean.add_argument(
        "--yes",
        action="store_true",
        help="Delete without asking; without it, candidates are only listed "
        "and a non-interactive run refuses.",
    )
    reset = sub.add_parser(
        "reset",
        help="Replace the written section with a skeleton and regenerate the "
        "panel; refuses on live work unless --force.",
    )
    reset.add_argument(
        "--force",
        action="store_true",
        help="Override the live-work refusal (unpushed commits, dirty tree, open PR).",
    )
    sub.add_parser(
        "handoff",
        help="Pre-/clear ritual: refresh the panel with PR state, collapse "
        "landed-#N lines to `- PR #N merged`, run check --strict, and print "
        "the safe-to-clear verdict or the blockers.",
    )
    return parser


def main(argv: list[str] | None = None, *, repo_root: Path | None = None) -> int:
    """Run ``forge-continuation``.

    Args:
        argv: Argument vector; ``None`` reads ``sys.argv``.
        repo_root: Repository whose note is written; ``None`` uses the
            current directory, as the CLI does.

    Returns:
        The subcommand's exit code.
    """
    args = _build_parser().parse_args(argv)
    root = repo_root if repo_root is not None else Path.cwd()
    if args.command == "check":
        return check_note(root, strict=args.strict)
    if args.command == "clean":
        return clean_details(root, days=args.days, yes=args.yes)
    if args.command == "reset":
        return reset_note(root, force=args.force)
    if args.command == "handoff":
        return handoff(root)
    return refresh_state(root, with_pr=args.with_pr, attempt=args.attempt)


if __name__ == "__main__":
    sys.exit(main())
