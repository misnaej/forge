"""forge-pr-wrapup — compose, validate and post the PR wrap-up, retiring older ones.

The wrap-up is the verification record a reviewer trusts most: which
reporters ran at which commit, what they found, how each finding was
dispositioned. Two things go wrong when it is posted by hand. It grows —
the report-by-exception rule (``forge-docs/agent-contracts.md``: "a clean
check is ONE line") lives in agent prose, and prose is a remembered step —
and it never gets retired, so every earlier wrap-up on the PR keeps
reading as a current
attestation of a tree that no longer exists. This CLI makes both
mechanical: ``validate`` refuses a body that narrates clean checks (a long one
only warns), and ``post`` stamps the new wrap-up with a marker,
collapses every earlier marker-carrying wrap-up into a ``<details>``
block (history kept, one live attestation visible), and re-posts the
squash-merge comment so it stays the PR's newest.

The header contract (``verified-at:`` first line, optional
``wrapup-mode:`` and ``prior-art-searched:`` lines) is
``forge-docs/agent-contracts.md``'s, bar ``prior-art-searched:``, which
the agent template still owns; ``block_unverified_pr_create`` and
``forge-pr-plan --freshness`` read the same lines, so the collapse keeps
the original body — header included — verbatim inside the details block.

``compose`` renders the mechanical parts (header, mode line, skipped or
clean reporter sections, Issue Management, Code Quality, CI Status) into
``code_health/pr_wrapup.md`` and marks the judgment parts with
``<!-- forge:fill … -->`` slots (``forge.pr_wrapup_compose``). ``post``
then absorbs the rest of the posting task: it refuses a stale or
out-of-date publication, refreshes CI Status and Issue Management from
GitHub, posts, and appends the CONTINUATION record.

Usage:

- ``forge-pr-wrapup compose --base REF [--pr N] [--plan FILE] [--design FILE]
  [--security FILE] [--docs FILE] [--prior-art FILE]`` — write the wrap-up
  with slots; exit 2 when required evidence is missing
- ``forge-pr-wrapup validate <file>`` — exit 2 listing every violation
- ``forge-pr-wrapup post --pr N [--body-file FILE] [--no-continuation]`` —
  validate, gate (exit 3 on refusal), refresh, post, collapse superseded
  wrap-ups, keep the squash comment last, refresh the CONTINUATION status
  panel (PR fields included)
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Final

from forge.continuation import refresh_state
from forge.emergency_state import armed_state, read_state
from forge.gh_comments import (
    WRAPUP_MARKER,
    ValidationError,
    attribution_phrase,
    list_marker_comments,
    patch_comment,
    post_new_comment,
    validate_no_ai_attribution,
)
from forge.git_utils import (
    base_sync,
    behind_ahead,
    code_health_dir,
    configure_cli_logging,
    emit,
    fetch_quietly,
    repo_root,
    run_gate_evidence,
    run_git,
)
from forge.intake import intake_relative_dir
from forge.pr_delta import (
    FOLLOW_UP_RE,
    PROVENANCE_GATE_STEPS,
    VERIFIED_AT_RE,
    VERIFIED_BASE_RE,
    extract_verified_bases,
    extract_verified_shas,
    fenced_line_indexes,
    find_closing_refs,
    reviewable_adds,
    strip_fences,
    unlisted_closing_refs,
)
from forge.pr_plan import added_paths, classify, gh_pr_view, wrapup_freshness
from forge.pr_squash_comment import SQUASH_MARKER, ensure_last
from forge.pr_wrapup_compose import (
    FINDING_ALLOWANCE,
    PENDING_CI,
    REPORTER_SECTIONS,
    SUMMARY_LABELS,
    WORD_BUDGET,
    ComposeError,
    ComposeInputs,
    evidence_fence,
    pytest_summary_line,
    render_code_quality,
    render_issue_management,
    render_wrapup,
    rollup_not_run,
    summarize_rollup,
    unfilled_slots,
    unlabelled_summary_bullets,
    word_budget,
)
from forge.precommit import freshness_verdicts, resolve_steps, verdict
from forge.text_budget import BUDGET_RULE, length_verdict, refusal_threshold


if TYPE_CHECKING:
    from collections.abc import Mapping


configure_cli_logging()
logger = logging.getLogger(__name__)


# Sections every wrap-up carries (pr-manager's posting contract). Extra
# sections (Issue Management, Testing, ...) are allowed; these must exist.
REQUIRED_SECTIONS: Final[tuple[str, ...]] = (
    "Design Check",
    "Security Review",
    "Documentation Check",
    "Code Quality",
    "CI Status",
    "Recommendation",
)

# Sections that are status lines by nature — one line whatever they say.
STATUS_SECTIONS: Final[tuple[str, ...]] = (
    "Code Quality",
    "CI Status",
    "Recommendation",
)

# Status a judgment slot must not assert, because `compose` renders it
# mechanically into `## Code Quality` and `## CI Status` of the same
# comment. Measured over the newest wrap-up of 24 merged PRs: half
# carried such a claim, on lines holding 27% of all judgment-slot words.
# These match an assertion ("suite green", "472 tests pass"), never a
# mention — "Merge after CI" and "fixes the pre-commit step" describe
# work and must stay silent. Zero false positives over that corpus's 54
# slot lines; keep it that way when adding one. One known limit: a slot
# *quoting* the phrase to discuss this rule warns too, because nothing
# here can tell a quotation from a claim. Rewording costs a word, which
# is cheaper than a quoting heuristic — that would widen the hole this
# closes.
_RESTATED_STATUS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "## Code Quality",
        re.compile(
            r"\b(pre-?commit (is )?(green|passes|passed|clean)"
            r"|blocking pre-?commit PASS)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "## Code Quality",
        re.compile(
            r"\b(suite (is )?green|\d+ tests? pass(ed|es)?"
            r"|tests? (are )?green|full suite (green|passed))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "## CI Status",
        re.compile(
            r"\b(CI (is )?(green|passing|passed)|all checks? pass(ed|es)?"
            r"|checks? (are )?green)\b",
            re.IGNORECASE,
        ),
    ),
)

# A section opening with one of these is clean and must be exactly one line.
_CLEAN_PREFIXES: Final[tuple[str, ...]] = ("pass", "skipped", "n/a")

_HEADING_RE: Final[re.Pattern[str]] = re.compile(r"^##\s+(?P<title>.+?)\s*$")
# One inline code span: a backtick run, its content, the same-length run.
_CODE_SPAN_RE: Final[re.Pattern[str]] = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
_MODE_RE: Final[re.Pattern[str]] = re.compile(r"^wrapup-mode:\s*\S+", re.IGNORECASE)
_PRIOR_ART_RE: Final[re.Pattern[str]] = re.compile(r"^prior-art-searched:")

SUPERSEDED_SUMMARY: Final[str] = (
    "Superseded by verified-at {new} — this wrap-up verified {old}"
)

WRAPUP_NAME: Final[str] = "pr_wrapup.md"

# How many leading lines of a wrap-up count as its own header. Scoped on
# purpose: a wrap-up legitimately quotes older reporter stamps below its
# own, each carrying a ``verified-at:`` line that may name an earlier
# commit — a reporter that ran before a later fixup. Scanning the whole
# file would let any of those stand in for the file's own claim, so a
# wrap-up authored for one commit would verify a different one. Worse,
# ``code_health/`` is gitignored, so a wrap-up survives a branch switch:
# an unscoped match would let a leftover file from another branch satisfy
# the check.
HEADER_LINES: Final[int] = 5


def wrapup_names_head(wrapup_text: str, head_sha: str) -> bool:
    """Whether the wrap-up's OWN header names *head_sha*.

    Shared by every consumer of the wrap-up as publication evidence
    (``forge-pr-create``, the push gate in ``forge-commit``).

    Args:
        wrapup_text: Full wrap-up contents.
        head_sha: The commit to match.

    Returns:
        ``True`` when a header ``verified-at:`` and *head_sha* share a
        prefix in either direction — the header records a short SHA while
        ``rev-parse`` yields a full one.
    """
    header = "\n".join(wrapup_text.splitlines()[:HEADER_LINES])
    return any(
        head_sha.startswith(sha) or sha.startswith(head_sha)
        for sha in extract_verified_shas(header)
    )


# Where a refused compose parks the previous wrap-up, with a refusal
# header — preserved as evidence, but no longer postable as-is.
STALE_WRAPUP_NAME: Final[str] = "pr_wrapup.stale.md"

# Exit code for a publication `post` refuses (stale head, conflict, behind
# base) — distinct from 2 (invalid body) so a caller can tell a fixable
# text problem from a branch that needs re-verification.
EXIT_REFUSED: Final[int] = 3

_EMERGENCY_RE: Final[re.Pattern[str]] = re.compile(
    r"^wrapup-mode:\s*emergency\s*$", re.IGNORECASE | re.MULTILINE
)

# compose flag → forge-pr-plan reporter name.
_REPORT_FLAGS: Final[tuple[tuple[str, str], ...]] = (
    ("design", "design-checker"),
    ("security", "security-checker"),
    ("docs", "docs-types-checker"),
)

_PR_VIEW_FIELDS: Final[str] = (
    "number,headRefOid,baseRefName,mergeable,statusCheckRollup,isDraft,body,title"
)


def _split(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Split the body into its head and its ``## `` sections, in order.

    Args:
        text: The wrap-up markdown.

    Returns:
        ``(head_lines, [(title, body_lines), ...])`` with fenced blocks
        already removed — fences carry quoted tool output, never prose
        the budget should count.
    """
    head: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for line in strip_fences(text.splitlines()):
        match = _HEADING_RE.match(line)
        if match:
            current = []
            sections.append((match.group("title"), current))
        elif current is None:
            head.append(line)
        else:
            current.append(line)
    return head, sections


def _prior_art_block(head: list[str]) -> set[int]:
    """Return the indexes of the ``prior-art-searched:`` block within *head*.

    The block is the ``prior-art-searched:`` line and every following
    line up to the next blank one — the reporter's evidence, which the
    budget does not count.

    Args:
        head: Header lines before the first section.

    Returns:
        Set of line indexes in the prior-art block.
    """
    indexes: set[int] = set()
    inside = False
    for i, line in enumerate(head):
        if _PRIOR_ART_RE.match(line):
            inside = True
        elif inside and not line.strip():
            inside = False
        if inside:
            indexes.add(i)
    return indexes


def _summary_lines(head: list[str]) -> list[str]:
    """Return the head's summary lines — the author's prose, nothing else.

    Shared by the single-line check and the restatement warning so both
    agree on which lines the author wrote: the headers, the mode line and
    the prior-art evidence block are machine-written.

    Args:
        head: Lines before the first ``## `` section.

    Returns:
        The lines of the head that are author prose.
    """
    evidence = _prior_art_block(head)
    return [
        line
        for i, line in enumerate(head[1:], start=1)
        if line.strip()
        and i not in evidence
        and not _MODE_RE.match(line)
        and not VERIFIED_BASE_RE.match(line)
        and not line.startswith("# ")
        and not line.startswith("<!--")
    ]


def _check_head(head: list[str]) -> list[str]:
    """Validate the header contract and the shape of the summary.

    The summary is labelled bullets (§6), so a bullet per outcome is the
    expected shape and the count is not capped — capping it would make the
    rule unusable, which is what one line plus a bullet contract did:
    every label had to be crammed onto one line, losing the glance-ability
    the labels exist for. What is still refused is *narration*: an
    unlabelled run of prose lines where bullets belong.

    Args:
        head: Lines before the first ``## `` section.

    Returns:
        Violations, empty when the head is well-formed.
    """
    problems: list[str] = []
    if not head or not VERIFIED_AT_RE.match(head[0]):
        problems.append("first line must be the `verified-at: <sha>` header")
    summary_lines = _summary_lines(head)
    if not summary_lines:
        problems.append("a summary belongs between the header and the first section")
    elif len(summary_lines) > 1 and not all(
        line.strip().startswith("- ") for line in summary_lines
    ):
        problems.append(
            f"a multi-line summary is labelled bullets, one per outcome "
            f"(found {len(summary_lines)} lines, not all bullets); prose "
            "between the header and the first section is narration"
        )
    return problems


def _is_clean(body: list[str]) -> bool:
    """Return whether a section reports a clean check (its first line says so).

    Args:
        body: Section body lines.

    Returns:
        True when the first non-blank line starts with a clean prefix.
    """
    first = next((line.strip() for line in body if line.strip()), "")
    return first.lower().startswith(_CLEAN_PREFIXES)


def _check_sections(sections: list[tuple[str, list[str]]]) -> list[str]:
    """Validate presence and one-line shape of the required sections.

    Args:
        sections: ``(title, body_lines)`` pairs in document order.

    Returns:
        Violations, empty when every required section is present and
        every clean or status section is exactly one line.
    """
    problems: list[str] = []
    titles = {title.casefold(): body for title, body in sections}
    for required in REQUIRED_SECTIONS:
        body = titles.get(required.casefold())
        if body is None:
            problems.append(f"missing section `## {required}`")
            continue
        n_lines = sum(1 for line in body if line.strip())
        if n_lines <= 1:
            continue
        if required in STATUS_SECTIONS:
            problems.append(
                f"`## {required}` is a status line — one line, found {n_lines}"
            )
        elif _is_clean(body):
            problems.append(
                f"`## {required}` is clean (PASS) but runs {n_lines} lines — a clean "
                "check is ONE line; prose is for findings"
            )
    return problems


def _count_words(head: list[str], sections: list[tuple[str, list[str]]]) -> int:
    """Count the words the budget applies to (prose, not headers or evidence).

    Args:
        head: Header lines before the first section.
        sections: List of (title, body_lines) section tuples.

    Returns:
        Total word count of budgeted prose.
    """
    evidence = _prior_art_block(head)
    counted: list[str] = [
        line
        for i, line in enumerate(head)
        if i not in evidence
        and not VERIFIED_AT_RE.match(line)
        and not _MODE_RE.match(line)
        and not line.startswith("<!--")
    ]
    for _title, body in sections:
        counted.extend(line for line in body if not line.startswith("<!--"))
    return sum(len(line.split()) for line in counted)


def _warn_if_restating(head: list[str], sections: list[tuple[str, list[str]]]) -> None:
    """Warn when a judgment slot asserts status a sibling section renders.

    The summary and the Recommendation are the author's two slots; Code
    Quality and CI Status are written by ``compose`` from the evidence.
    A slot that says "suite green; pre-commit passes" spends the wrap-up's
    scarcest words repeating the two sections directly below it, and tells
    the reader nothing the comment did not already say.

    It matches the claim, never the sibling's value: a slot may legitimately
    disagree with CI — FOUNDATION §6 requires saying so plainly when CI is
    incomplete — so nothing here compares the two. A Recommendation written
    by ``compose`` itself (the light and emergency modes) is skipped, since
    the author did not write it.

    Warns; never refuses. Wrap-up length is checked separately by
    :func:`_length_problems`.

    Args:
        head: Lines before the first ``## `` section.
        sections: ``(title, body_lines)`` pairs in document order.
    """
    slots = [("summary", _summary_lines(head))]
    if not any(_MODE_RE.match(line) for line in head):
        bodies = {title.casefold(): body for title, body in sections}
        slots.append(("Recommendation", bodies.get("recommendation", [])))
    for slot_name, lines in slots:
        for line in lines:
            for sibling, pattern in _RESTATED_STATUS:
                found = pattern.search(line)
                if found:
                    logger.warning(
                        "wrap-up: the %s says %r, which `%s` already covers "
                        "— say what changed instead, and spend the words on "
                        "the finding.",
                        slot_name,
                        found.group(),
                        sibling,
                    )


def _length_problems(
    head: list[str], sections: list[tuple[str, list[str]]]
) -> list[str]:
    """Warn about a long wrap-up, or refuse one far past its ceiling.

    The ceiling is :func:`~forge.pr_wrapup_compose.word_budget` of the
    count of required non-clean, non-status sections — a limit, never a
    length to write toward. Over it the wrap-up posts with one warning,
    because re-cutting written text costs more than the words. Past
    :func:`~forge.text_budget.refusal_threshold` it is refused: the words
    worth cutting are the ones a reader does not need, and text that far
    over is carrying them.

    Args:
        head: Lines before the first section.
        sections: ``(title, body_lines)`` pairs in document order.

    Returns:
        One problem when the wrap-up is refused, else none; the warning
        band logs instead.
    """
    titles = {title.casefold(): body for title, body in sections}
    findings = sum(
        1
        for required in REQUIRED_SECTIONS
        if required not in STATUS_SECTIONS
        and (body := titles.get(required.casefold())) is not None
        and not _is_clean(body)
    )
    ceiling = word_budget(findings)
    words = _count_words(head, sections)
    verdict = length_verdict(words, ceiling)
    if verdict == "refuse":
        return [
            (
                f"wrap-up is {words} words, past the {refusal_threshold(ceiling)} "
                f"allowed for a {ceiling}-word ceiling ({WORD_BUDGET} + "
                f"{FINDING_ALLOWANCE} x {findings} findings). {BUDGET_RULE} Cut "
                "process state and bookkeeping first, then compress each "
                "findings section. Drop no disposition."
            )
        ]
    if verdict == "warn":
        logger.warning(
            "wrap-up is %d words, over the %d-word ceiling (%d + %d x %d "
            "findings) — posting anyway. %s Cut it in the file and re-run: "
            "process state and bookkeeping first, then compress each "
            "findings section. Drop no disposition.",
            words,
            ceiling,
            WORD_BUDGET,
            FINDING_ALLOWANCE,
            findings,
            BUDGET_RULE,
        )
    return []


def _check_attribution(text: str) -> list[str]:
    """Wrap the shared FOUNDATION §2 attribution gate as a violation list.

    Fenced evidence blocks are exempt from the bare-vendor backstop: they
    quote exact bytes (diffs, tool output) that may name the product
    without crediting it. Credit phrases are still refused inside them.

    The CI Status line is vetted on its own. Its code spans are CI job
    names that forge copies from GitHub, so a vendor word there (a job
    named ``claude-review``) is reported, not authored — only those spans
    skip the backstop; the rest of the line gets the full check, and a
    credit phrase is refused anywhere in it. The exemption is final only
    on ``post``, which rewrites that section from GitHub before this check
    runs, so authored text in it never ships. A job name containing a
    backtick is wrapped in a longer backtick run, so it stays one span.

    Args:
        text: The wrap-up markdown to validate.

    Returns:
        Violations if AI attribution is detected, empty list otherwise.
    """
    lines = text.split("\n")
    bounds = _section_bounds(lines, "CI Status")
    ci_body = ""
    if bounds is not None:
        start, end = bounds
        ci_body = "\n".join(lines[start + 1 : end])
        lines[start + 1 : end] = [""]
    try:
        validate_no_ai_attribution("\n".join(lines), exempt_fenced_vendor_tokens=True)
    except ValidationError as exc:
        return [str(exc)]
    phrase = attribution_phrase(ci_body)
    if phrase is not None:
        return [f"AI attribution pattern detected in CI Status: {phrase!r}"]
    try:
        validate_no_ai_attribution(_CODE_SPAN_RE.sub("``", ci_body))
    except ValidationError as exc:
        return [str(exc)]
    return []


def _warn_if_unlabelled(head: list[str]) -> None:
    """Warn when a summary bullet opens with no outcome label.

    The summary is what the reader reads first and often only, so each
    bullet names its own outcome instead of leaving good and bad news to
    be inferred from prose. Warn-only by design, like every other length
    and shape rule here: a wrap-up is not re-cut over formatting, and
    refusing one would cost more than the labels save.

    Args:
        head: The wrap-up's lines before the first section heading.
    """
    bad = unlabelled_summary_bullets(head)
    if not bad:
        return
    logger.warning(
        "%d summary bullet(s) open with no outcome label — nothing refuses "
        "it. Open each with one of %s in bold, e.g. `- **shipped:** …`, so "
        "what landed and what is still owed are separable at a glance. "
        "First: %s",
        len(bad),
        ", ".join(SUMMARY_LABELS),
        bad[0][:80],
    )


def validate_wrapup(text: str) -> list[str]:
    """Return every rule the wrap-up *text* breaks (empty means valid).

    Pure: text in, violations out — the rules are
    ``forge-docs/agent-contracts.md``'s header contract and report-by-exception
    paragraph, made checkable.
    Unfilled ``compose`` slots are reported first: they are the concrete
    cause of the vaguer header and budget messages that follow them.

    Args:
        text: The wrap-up markdown as it would be posted.

    Returns:
        Human-readable violations in document order.
    """
    slots = [
        f"unfilled slot `{name}` — replace its `<!-- forge:fill … -->` line"
        for name in unfilled_slots(text)
    ]
    head, sections = _split(text)
    length_problems = _length_problems(head, sections)
    _warn_if_restating(head, sections)
    _warn_if_unlabelled(head)
    if "NOT VERIFIED at" in text or "not verified at this tree" in text:
        logger.warning(
            "pr-wrapup: wrap-up carries an unverified Code Quality verdict — "
            "post refuses it until forge-precommit passes at the named tree (#1267)"
        )
    return (
        slots
        + _check_head(head)
        + _check_sections(sections)
        + _check_attribution(text)
        + _check_no_squash_section(text)
        + length_problems
    )


def _check_no_squash_section(text: str) -> list[str]:
    """Refuse a wrap-up that embeds the squash-merge message.

    The squash message is its own comment (FOUNDATION §6); a wrap-up
    carrying the squash marker on a line of its own is a pasted squash
    section, and the comment tools that find squash comments by their
    marker could act on it. A prose mention of the marker inside a
    sentence is fine.

    Args:
        text: The wrap-up markdown.

    Returns:
        One violation when a line is exactly the squash marker.
    """
    if any(line.strip() == SQUASH_MARKER for line in text.splitlines()):
        return [
            (
                f"the wrap-up embeds a squash-merge section (a `{SQUASH_MARKER}` "
                "line) — the squash message is a separate comment posted by "
                "forge-pr-squash-comment; remove it from the wrap-up"
            )
        ]
    return []


def _collapse(existing: list[dict[str, object]], new_sha: str) -> int:
    """Fold every earlier wrap-up into a ``<details>`` block, once.

    Args:
        existing: Marker-carrying wrap-ups captured *before* the new post.
        new_sha: The new wrap-up's ``verified-at`` SHA, named in the summary.

    Returns:
        How many comments were collapsed; already-collapsed ones are skipped.
    """
    collapsed = 0
    for comment in existing:
        body = str(comment.get("body", ""))
        if body.lstrip().startswith("<details>"):
            continue
        shas = extract_verified_shas(body)
        old = shas[0] if shas else "?"
        summary = SUPERSEDED_SUMMARY.format(new=new_sha, old=old)
        new_body = f"<details><summary>{summary}</summary>\n\n{body}\n\n</details>\n"
        if patch_comment(int(str(comment["id"])), new_body):
            collapsed += 1
    return collapsed


def post_wrapup(pr_number: int, body: str) -> int:
    """Post *body* as the PR's wrap-up, retiring the ones it supersedes.

    Order matters: the earlier wrap-ups are listed before the post, so
    the new one can never be mistaken for a superseded one; the collapse
    runs after the post is live, so a failure there leaves an extra
    visible attestation rather than a PR with none; the squash comment is
    re-posted last (its own CLI's invariant) because a wrap-up posted
    through this CLI is invisible to the ``keep_squash_comment_last``
    hook, which only sees the outer Bash command.

    Args:
        pr_number: GitHub PR number.
        body: The validated wrap-up markdown (marker appended here).

    Returns:
        ``0`` when the post succeeded; the ``gh`` exit code otherwise.
    """
    existing = list_marker_comments(pr_number, WRAPUP_MARKER)
    stamped = body.rstrip("\n") + "\n\n" + WRAPUP_MARKER + "\n"
    rc = post_new_comment(pr_number, stamped)
    if rc != 0:
        return rc
    shas = extract_verified_shas(body)
    new_sha = shas[0] if shas else "?"
    if existing is None:
        logger.warning("could not list earlier wrap-ups; none were collapsed")
    else:
        n = _collapse(existing, new_sha)
        emit(
            f"Posted wrap-up (verified-at {new_sha}); "
            f"collapsed {n} superseded wrap-up(s)."
        )
    # Keeps the squash comment newest; a PR with no squash comment yet
    # just logs — that is the normal first-wrap-up case, not a failure.
    ensure_last(pr_number)
    return 0


def _section_bounds(lines: list[str], title: str) -> tuple[int, int] | None:
    """Return the ``(heading, end)`` line indexes of section *title*.

    A heading-shaped line inside a fence (a quoted report, gate output) is
    not a section — the same reading ``_split`` gives ``validate_wrapup``,
    so a refresh never splices into a fence.

    Args:
        lines: The wrap-up split on newlines.
        title: Section title (case-insensitive).

    Returns:
        Heading index and the index of the next heading (or the end), or
        ``None`` when the section is absent.
    """
    fenced = fenced_line_indexes(lines)
    headings = [
        i for i, line in enumerate(lines) if i not in fenced and _HEADING_RE.match(line)
    ]
    start = next(
        (
            i
            for i in headings
            if (m := _HEADING_RE.match(lines[i]))
            and m.group("title").casefold() == title.casefold()
        ),
        None,
    )
    if start is None:
        return None
    end = next((i for i in headings if i > start), len(lines))
    return start, end


def follow_up_refs(text: str) -> list[int]:
    """Return the issues the wrap-up's findings were deferred to or filed as.

    Only the reporter sections count — that is where a finding's
    disposition is written — and only the exact forms ``deferred to #N``
    and ``filed as #N`` (in any case) outside fences: a quoted report naming an issue is
    not this PR's disposition.

    Args:
        text: The authored wrap-up, slots filled.

    Returns:
        Issue numbers in first-appearance order, without duplicates.
    """
    lines = text.split("\n")
    fenced = fenced_line_indexes(lines)
    refs: list[int] = []
    for title, _reporter in REPORTER_SECTIONS:
        bounds = _section_bounds(lines, title)
        if bounds is None:
            continue
        for i in range(bounds[0] + 1, bounds[1]):
            if i in fenced:
                continue
            for number in FOLLOW_UP_RE.findall(lines[i]):
                if int(number) not in refs:
                    refs.append(int(number))
    return refs


def refresh_sections(text: str, *, ci_status: str, issue_management: str) -> str:
    """Replace the CI Status and Issue Management bodies, leaving the rest as is.

    The two sections whose truth changes after authoring are rewritten at
    posting time: CI finishes, and Issue Management gains the PR body's
    closing keywords plus the follow-ups the now-filled findings name
    (:func:`follow_up_refs`; the caller renders both into
    *issue_management*). Every other byte of the authored wrap-up is kept.

    Args:
        text: The authored wrap-up.
        ci_status: New one-line CI Status.
        issue_management: New Issue Management text.

    Returns:
        The refreshed wrap-up. A missing Issue Management section is
        inserted before Code Quality (or appended when that is absent too).
    """
    lines = text.split("\n")
    for title, value in (
        ("CI Status", ci_status),
        ("Issue Management", issue_management),
    ):
        bounds = _section_bounds(lines, title)
        if bounds is not None:
            start, end = bounds
            lines[start + 1 : end] = ["", value, ""]
            continue
        anchor = _section_bounds(lines, "Code Quality")
        at = anchor[0] if anchor is not None else len(lines)
        lines[at:at] = [f"## {title}", "", value, ""]
    return "\n".join(lines)


def _conflict_refusal(base: str, rerun: str) -> str:
    """Return the refusal for a branch that conflicts with its base.

    Shared by ``forge-pr-create`` (before publication) and
    ``forge-pr-wrapup post`` so both name the same remedy.

    Args:
        base: The base branch name.
        rerun: The re-verification command to name (``/forge-pr`` or ``/forge-pr <N>``).

    Returns:
        The refusal text.
    """
    return (
        f"the branch conflicts with {base}: run `forge-update-branch --base {base}` "
        "(it stops on conflicts that need judgment; resolve them, then "
        f"`--continue`), then re-verify with {rerun}"
    )


def _behind_refusal(behind: int, base: str, rerun: str) -> str:
    """Return the refusal for a branch that is behind its base.

    Shared by ``forge-pr-create`` and ``forge-pr-wrapup post``.

    Args:
        behind: Commits the branch is behind ``origin/<base>``.
        base: The base branch name.
        rerun: The re-verification command to name (``/forge-pr`` or ``/forge-pr <N>``).

    Returns:
        The refusal text.
    """
    return (
        f"the branch is {behind} commit(s) behind origin/{base}: run "
        f"`forge-update-branch --base {base}`, then re-verify with {rerun}"
    )


def base_sync_verdict(
    *,
    conflicting: bool,
    behind: int | None,
    emergency: bool,
    base: str,
    rerun: str,
) -> tuple[list[str], list[str]]:
    """Judge a branch against its base: the one rule create and post share.

    Conflicting is refused in every mode; behind is refused unless the
    publication is an emergency (then noted); an unknown behind count is
    noted, never refused. ``forge-pr-create`` applies it before the pull
    request exists, ``forge-pr-wrapup post`` after — one function, so the
    two gates cannot drift apart. An undetermined conflict state is passed
    as ``False`` and noted by the caller, whose source for it differs
    (GitHub's mergeability vs a local merge probe).

    Args:
        conflicting: Whether merging the base is known to conflict.
        behind: Commits behind ``origin/<base>``; ``None`` when unknown.
        emergency: Whether this is an emergency publication.
        base: The base branch name.
        rerun: The re-verification command to name (``/forge-pr`` or ``/forge-pr <N>``).

    Returns:
        ``(refusals, notes)``.
    """
    refusals: list[str] = []
    notes: list[str] = []
    if conflicting:
        refusals.append(_conflict_refusal(base, rerun))
    if behind is None:
        notes.append(f"could not compare with origin/{base}; behind-base check skipped")
    elif behind > 0 and emergency:
        notes.append(
            f"the branch is {behind} commit(s) behind origin/{base}; allowed "
            "for the emergency publication"
        )
    elif behind > 0:
        refusals.append(_behind_refusal(behind, base, rerun))
    return refusals, notes


def post_gates(
    view: Mapping[str, object],
    verified_sha: str,
    *,
    behind: int | None,
    emergency: bool,
    verified_base: str | None = None,
) -> tuple[list[str], list[str]]:
    """Decide whether a wrap-up may be published on the PR as it is now.

    A merge by the tool would move HEAD and make the wrap-up stale on
    arrival, so every problem is a refusal naming the fix, never a repair.

    Args:
        view: ``gh pr view --json`` fields (``headRefOid``, ``baseRefName``,
            ``mergeable``, optionally ``number``, ``statusCheckRollup`` and
            ``isDraft`` for the CI-not-run note).
        verified_sha: The wrap-up's ``verified-at:`` SHA.
        behind: Commits the branch is behind ``origin/<base>``, or ``None``
            when that could not be determined.
        emergency: Whether the wrap-up is the recorded emergency PR's,
            which may be behind base (never conflicting).
        verified_base: The wrap-up's ``verified-base:`` header, ``None``
            when it carries none (older wrap-ups predate the header). A
            mismatch with the PR's current base refuses, mirroring
            :func:`forge.pr_plan.wrapup_freshness`'s retarget verdict.

    Returns:
        ``(refusals, notes)`` — any refusal blocks the post; notes only inform.
    """
    refusals: list[str] = []
    notes: list[str] = []
    head = str(view.get("headRefOid") or "")
    base = str(view.get("baseRefName") or "main")
    rerun = f"/forge-pr {view.get('number') or '<N>'}"
    if not head.startswith(verified_sha):
        refusals.append(
            f"the wrap-up verifies {verified_sha} but the PR head is "
            f"{head[:12] or 'unknown'} — re-verify with {rerun} (delta)"
        )
    if verified_base and verified_base != base:
        refusals.append(
            f"the wrap-up verifies against base {verified_base} but the PR "
            f"targets {base} — re-verify with {rerun} (delta)"
        )
    sync = base_sync(str(view.get("mergeable") or ""), behind)
    if sync.mergeable_unknown:
        notes.append("GitHub has not computed mergeability yet (UNKNOWN)")
    sync_refusals, sync_notes = base_sync_verdict(
        conflicting=sync.conflicting,
        behind=behind,
        emergency=emergency,
        base=base,
        rerun=rerun,
    )
    refusals.extend(sync_refusals)
    notes.extend(sync_notes)
    rollup = view.get("statusCheckRollup")
    if isinstance(rollup, list) and rollup_not_run(rollup):
        cause = (
            "the PR is a draft and its workflows skip drafts"
            if view.get("isDraft") is True
            else "every check was skipped"
        )
        notes.append(
            f"CI has not run on this PR ({cause}); local verification is the "
            "only evidence"
        )
    return refusals, notes


def _read_optional(path: Path | None) -> str | None:
    """Read *path* when given.

    Args:
        path: File to read, or ``None``.

    Returns:
        The file text, or ``None`` when no path was given.

    Raises:
        ComposeError: When the file cannot be read.
    """
    if path is None:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        msg = f"cannot read {path}: {exc}"
        raise ComposeError(msg) from exc


def _load_plan(
    root: Path, args: argparse.Namespace
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """Return the plan's ``(mode, reporters, reasons)``.

    Args:
        root: Repo root.
        args: Parsed ``compose`` arguments.

    Returns:
        From ``--plan`` JSON when given, else a fresh ``forge-pr-plan``
        classification.

    Raises:
        ComposeError: When the plan file is unreadable or the base cannot
            be classified.
    """
    try:
        if args.plan is not None:
            data = json.loads(args.plan.read_text(encoding="utf-8"))
            return (
                str(data["mode"]),
                tuple(data.get("reporters", ())),
                tuple(data.get("reasons", ())),
            )
        plan = classify(root, args.base, args.pr)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        msg = f"cannot read the plan: {exc}"
        raise ComposeError(msg) from exc
    except subprocess.CalledProcessError as exc:
        msg = f"cannot classify against {args.base}: git exited {exc.returncode}"
        raise ComposeError(msg) from exc
    return plan.mode, tuple(plan.reporters), tuple(plan.reasons)


def _code_quality(root: Path) -> str:
    """Render Code Quality from the timing log and each log's freshness.

    Args:
        root: Repo root.

    Returns:
        The one-line Code Quality status.
    """
    health = code_health_dir(root)
    timing = health / "precommit_timing.log"
    timing_text = timing.read_text(encoding="utf-8") if timing.is_file() else None
    verdicts = freshness_verdicts(root)
    try:
        steps = resolve_steps(root)
    except ValueError:
        steps = []
    smart = health / "smart_test.log"
    smart_text = smart.read_text(encoding="utf-8") if smart.is_file() else None
    rendered = render_code_quality(
        timing_text,
        verdicts,
        [step.name for step in steps],
        pytest_line=pytest_summary_line(smart_text),
        pytest_verdict=verdicts.get("smart_test"),
    )
    # The verdict line leads in plain words: a wrap-up is the merge-readiness
    # report, so "verified: PASS at <sha>" / "NOT VERIFIED at <sha>" must be
    # readable without decoding emoji groups mid-line (#1267).
    ok, lines = verdict(root)
    head = run_git("rev-parse", "--short", "HEAD", cwd=root, check=False).strip()
    verdict_line = (
        f"verified: PASS at {head}"
        if ok
        else f"NOT VERIFIED at {head}: {'; '.join(lines)}"
    )
    return f"{verdict_line} — {rendered}"


def _ci_status(pr_number: int | None, view: Mapping[str, object] | None) -> str:
    """Return the CI Status line for the PR as *view* shows it.

    Only a PR that does not exist yet is pending publication; an existing
    PR whose view could not be read says so instead of claiming it is
    unpublished.

    Args:
        pr_number: The PR, or ``None`` before it exists.
        view: ``gh pr view --json`` fields including ``statusCheckRollup``
            and ``isDraft``, or ``None`` when the PR could not be read.

    Returns:
        The one-line CI Status.
    """
    if pr_number is None:
        return PENDING_CI
    if view is None:
        return f"unknown — could not read PR #{pr_number}"
    rollup = view.get("statusCheckRollup")
    if not isinstance(rollup, list):
        return "no checks reported"
    return summarize_rollup(rollup, is_draft=view.get("isDraft") is True)


def _branch_messages(root: Path, base_ref: str) -> str:
    """Return the commit messages on HEAD since *base_ref*.

    Args:
        root: Repo root.
        base_ref: Base the branch forked from.

    Returns:
        Concatenated messages, or ``""`` when git fails.
    """
    if base_ref.startswith("-"):
        return ""
    return run_git(
        "log",
        "--format=%B",
        f"{base_ref}..HEAD",
        cwd=root,
        check=False,
        log_errors=False,
    )


def _also_closed(body: str, listed: list[int]) -> list[int]:
    """Return issues the PR body closes in prose that *listed* omits.

    Only the PR body is scanned: forge squash-merges, so the branch's own
    commit messages never reach the base branch and their prose closes
    nothing.

    Args:
        body: PR description; ``""`` when no PR exists yet.
        listed: Issue numbers the summary already shows as closed.

    Returns:
        Issue numbers in first-appearance order.
    """
    return [ref for ref in unlisted_closing_refs(body) if ref not in listed]


def _gather_inputs(root: Path, args: argparse.Namespace) -> ComposeInputs:
    """Collect everything ``compose`` renders from.

    Args:
        root: Repo root.
        args: Parsed ``compose`` arguments.

    Returns:
        The compose inputs.

    Raises:
        ComposeError: On unreadable inputs or failed light-regen gates.
    """
    mode, reporters, reasons = _load_plan(root, args)
    reports = {
        name: text
        for flag, name in _REPORT_FLAGS
        if (text := _read_optional(getattr(args, flag))) is not None
    }
    view = (
        gh_pr_view(args.pr, "body,statusCheckRollup,isDraft,baseRefName")
        if args.pr
        else None
    )
    body = str(view.get("body") or "") if view else ""
    # The base the wrap-up is verified against: the PR's real base when
    # one exists (a stacked PR's parent branch), else the --base ref
    # with any remote prefix stripped. Recorded as verified-base: so a
    # later retarget reads as stale in wrapup_freshness.
    if view is not None and view.get("baseRefName"):
        verified_base = str(view["baseRefName"])
    else:
        verified_base = args.base.removeprefix("origin/")
    # Forge squash-merges, so only the PR body's keywords ever close an
    # issue; commit messages are searched only before the PR exists, as
    # the best guess at what its body will say.
    refs = find_closing_refs(
        body if view is not None else _branch_messages(root, args.base)
    )
    emergency = armed_state(root)
    evidence = None
    if mode == "light-regen":
        passed, block = run_gate_evidence(
            root,
            ",".join(PROVENANCE_GATE_STEPS),
            success_headline="Provenance gates pass.",
            failure_headline="Provenance gates FAILED.",
            section_title="Provenance gates",
        )
        if not passed:
            msg = "light-regen provenance gates failed: run the full reporter round"
            raise ComposeError(msg)
        evidence = evidence_fence(block)
    return ComposeInputs(
        head_sha=run_git(
            "rev-parse", "--short", "HEAD", cwd=root, check=False, log_errors=False
        ),
        verified_base=verified_base,
        mode=mode,
        reasons=reasons,
        reporters=reporters,
        reports=reports,
        prior_art_report=_read_optional(args.prior_art),
        added_reviewable_paths=tuple(
            reviewable_adds(
                added_paths(root, f"{args.base}...HEAD"),
                intake_dir=intake_relative_dir(root),
            )
        ),
        issue_management=render_issue_management(
            refs,
            pr_body_checked=view is not None,
            pr_named=args.pr is not None,
            also_closed=_also_closed(body, refs),
        ),
        code_quality=_code_quality(root),
        ci_status=_ci_status(args.pr, view),
        emergency_ledger=emergency.ledger_issue if emergency else None,
        delta_prior_sha=(
            wrapup_freshness(args.pr).latest_verified_at
            if mode == "delta" and args.pr
            else None
        ),
        light_regen_evidence=evidence,
    )


def _quarantine_wrapup(root: Path, reason: str) -> None:
    """Park the previous wrap-up as ``pr_wrapup.stale.md`` with a header.

    A refused compose must not leave a stale wrap-up in place, postable
    as-is; moving it aside keeps it as evidence while making it invalid
    for posting. Crash paths never call this — only exit-2 refusals.

    Args:
        root: Repo root.
        reason: Why the compose was refused, recorded in the header.
    """
    code_health = code_health_dir(root)
    wrapup_path = code_health / WRAPUP_NAME
    if not wrapup_path.exists():
        return
    stale_path = code_health / STALE_WRAPUP_NAME
    timestamp = datetime.now(UTC).isoformat(timespec="seconds")
    header = f"<!-- refused compose at {timestamp}: {reason} -->\n"
    content = wrapup_path.read_text(encoding="utf-8")
    stale_path.write_text(header + content, encoding="utf-8")
    wrapup_path.unlink()


def _cmd_compose(args: argparse.Namespace) -> int:
    """Write ``code_health/pr_wrapup.md`` with slots for the author to fill.

    For a light-code wrap-up it also prints the classifier's reasons,
    which the wrap-up itself replaces with a one-line Recommendation.
    A refused compose (exit 2) quarantines any previous wrap-up first.

    Args:
        args: Parsed ``compose`` arguments.

    Returns:
        ``0`` when written; ``2`` when evidence is missing or unreadable,
        or ``--base`` looks like an option.
    """
    root = repo_root()
    if args.base.startswith("-"):
        reason = f"invalid --base {args.base!r}"
        emit(f"pr-wrapup: {reason}")
        _quarantine_wrapup(root, reason)
        return 2
    try:
        inputs = _gather_inputs(root, args)
        text = render_wrapup(inputs)
    except ComposeError as exc:
        emit(f"pr-wrapup: {exc}")
        _quarantine_wrapup(root, str(exc))
        return 2
    path = code_health_dir(root) / WRAPUP_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    (code_health_dir(root) / STALE_WRAPUP_NAME).unlink(missing_ok=True)
    slots = unfilled_slots(text)
    findings = sum(1 for name in slots if name.startswith("findings: "))
    todo = (
        f"{len(slots)} slot(s) to fill: {', '.join(slots)} — up to "
        f"{word_budget(findings)} words for the lot "
        f"({WORD_BUDGET} + {FINDING_ALLOWANCE} per findings slot); each "
        "findings marker states its own share. A clean findings section "
        "spends none of its share, so the final target is this figure or "
        "lower"
        if slots
        else "no slots to fill"
    )
    emit(f"pr-wrapup: wrote {path}; {todo}")
    if inputs.mode == "light-code" and inputs.reasons:
        # The wrap-up carries a one-line Recommendation; the full trail is
        # still owed to whoever ran compose.
        emit(f"pr-wrapup: light-code because: {'; '.join(inputs.reasons)}")
    return 0


def _is_emergency_post(root: Path, text: str, pr: int) -> bool:
    """Return whether *text* is the recorded emergency PR's own wrap-up.

    The head's ``wrapup-mode: emergency`` line alone is text any author —
    or a filled slot quoting it — can write, so waiving the behind-base
    refusal also needs the sentinel's structural record of this PR
    (``forge-emergency record-pr``), the same evidence repayment trusts.

    Args:
        root: Repo root.
        text: The wrap-up.
        pr: The PR being posted to.

    Returns:
        ``True`` only when the head declares emergency mode and the
        sentinel records *pr*.
    """
    head, _sections = _split(text)
    if not any(_EMERGENCY_RE.match(line) for line in head):
        return False
    state = read_state(root)
    return state is not None and state.pr_number == pr


def _emit_post_notes(pr: int, view: dict[str, object], follow_ups: list[int]) -> None:
    """Print what the caller should know once a wrap-up has posted.

    A posted wrap-up is when a PR becomes reviewable again, so a draft gets
    a reminder; flipping it is left to the caller, since a draft may be kept
    on purpose.

    Args:
        pr: The PR the wrap-up was posted to.
        view: The PR view read before posting (``isDraft`` is used).
        follow_ups: Issues the wrap-up names as follow-ups.
    """
    if view.get("isDraft") is True:
        emit(
            f"pr-wrapup: note: PR #{pr} is still draft — mark it ready "
            f"(gh pr ready {pr}) unless it was kept draft on purpose."
        )
    if follow_ups:
        # Informational: the issues placement will consider, as posted.
        emit("follow-ups: " + " ".join(f"#{ref}" for ref in follow_ups))


def _cmd_post(args: argparse.Namespace, text: str, path: Path) -> int:
    """Gate, refresh, post and record a validated wrap-up.

    Args:
        args: Parsed ``post`` arguments.
        text: The validated wrap-up.
        path: Where the wrap-up lives (rewritten with the refreshed text
            once it validates).

    Returns:
        ``0`` when posted; ``2`` when the refreshed body fails validation;
        ``3`` when a gate refuses or the PR cannot be read; ``gh``'s exit
        code when the post fails.
    """
    root = repo_root()
    view = gh_pr_view(args.pr, _PR_VIEW_FIELDS)
    if view is None:
        emit(f"pr-wrapup: refused: cannot read PR #{args.pr} with gh; nothing posted")
        return EXIT_REFUSED
    if _gate_post(root, view, text, args.pr):
        return EXIT_REFUSED
    body = str(view.get("body") or "")
    refs = find_closing_refs(body)
    follow_ups = follow_up_refs(text)
    refreshed = refresh_sections(
        text,
        ci_status=_ci_status(args.pr, view),
        issue_management=render_issue_management(
            refs,
            pr_body_checked=True,
            pr_named=True,
            also_closed=_also_closed(body, refs),
            follow_ups=follow_ups,
        ),
    )
    problems = validate_wrapup(refreshed)
    if problems:
        for problem in problems:
            emit(f"pr-wrapup: {problem}")
        return 2
    path.write_text(refreshed, encoding="utf-8")
    rc = post_wrapup(args.pr, refreshed)
    if rc != 0:
        return rc
    _emit_post_notes(args.pr, view, follow_ups)
    if not args.no_continuation:
        refresh_state(root, with_pr=True)
    return 0


def _gate_post(root: Path, view: dict[str, object], text: str, pr: int) -> list[str]:
    """Run the post gates, emit their notes and refusals, return the refusals.

    Args:
        root: Repository root used for the base fetch and emergency check.
        view: The ``gh pr view`` payload for the PR.
        text: The validated wrap-up being posted.
        pr: The PR number.

    Returns:
        The refusal messages; empty when the post may proceed.
    """
    base = str(view.get("baseRefName") or "main")
    counts = (
        behind_ahead(root, f"origin/{base}")
        if fetch_quietly(root, "origin", base)
        else None
    )
    verified_bases = extract_verified_bases(text)
    refusals, notes = post_gates(
        view,
        extract_verified_shas(text)[0],
        behind=counts[0] if counts is not None else None,
        emergency=_is_emergency_post(root, text, pr),
        verified_base=verified_bases[0] if verified_bases else None,
    )
    # Fail closed on evidence, not just on the header: a wrap-up naming
    # HEAD is only publishable when the pre-commit verdict at this tree is
    # PASS (#1267). Unknown counts as not verified, never as passed.
    ok, vlines = verdict(root)
    if not ok:
        refusals.append(
            "pre-commit verdict at this tree is not PASS "
            f"({'; '.join(vlines)}) — rerun forge-precommit, re-compose, repost (#1267)"
        )
    for note in notes:
        emit(f"pr-wrapup: note: {note}")
    for refusal in refusals:
        emit(f"pr-wrapup: refused: {refusal}")
    return refusals


def _build_parser() -> argparse.ArgumentParser:
    """Build the ``forge-pr-wrapup`` argument parser.

    Returns:
        The parser with ``compose``, ``validate`` and ``post`` subcommands.
    """
    parser = argparse.ArgumentParser(
        prog="forge-pr-wrapup",
        description=(
            "Compose, validate and post the PR wrap-up comment (FOUNDATION §6)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    comp = sub.add_parser(
        "compose",
        help="write code_health/pr_wrapup.md with slots for the judgment parts",
    )
    comp.add_argument("--base", required=True, metavar="REF", help="base ref")
    comp.add_argument("--pr", type=int, metavar="N", help="PR number, once it exists")
    comp.add_argument(
        "--plan",
        type=Path,
        metavar="FILE",
        help="forge-pr-plan JSON (default: classify)",
    )
    for flag, name in _REPORT_FLAGS:
        comp.add_argument(f"--{flag}", type=Path, metavar="FILE", help=f"{name} report")
    comp.add_argument(
        "--prior-art", type=Path, metavar="FILE", help="forge-prior-art report"
    )
    val = sub.add_parser(
        "validate", help="check a wrap-up body; exit 2 listing violations"
    )
    val.add_argument(
        "file", type=Path, help="wrap-up markdown (code_health/pr_wrapup.md)"
    )
    post = sub.add_parser(
        "post",
        help=(
            "validate, refuse a stale/conflicting/behind branch (exit 3), refresh "
            "CI Status and Issue Management, post, append the CONTINUATION record"
        ),
    )
    post.add_argument("--pr", type=int, required=True, metavar="N", help="PR number")
    post.add_argument(
        "--body-file",
        type=Path,
        metavar="FILE",
        help="wrap-up markdown (default: pr_wrapup.md in the log directory — "
        "code_health/, or $FORGE_CODE_HEALTH_DIR when set)",
    )
    post.add_argument(
        "--no-continuation",
        action="store_true",
        help="do not refresh the CONTINUATION status panel",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run ``compose``, ``validate`` or ``post``.

    Args:
        argv: Optional argument vector (defaults to ``sys.argv``).

    Returns:
        ``0`` on success; ``2`` when validation fails (every violation
        printed), a body file is unreadable, or compose lacks evidence or
        gets an option-like ``--base``;
        ``3`` when ``post`` refuses the publication; ``gh``'s exit code
        when the post fails.
    """
    args = _build_parser().parse_args(argv)
    if args.command == "compose":
        return _cmd_compose(args)
    if args.command == "validate":
        path: Path = args.file
    else:
        path = args.body_file or code_health_dir(repo_root()) / WRAPUP_NAME
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        logger.exception("pr-wrapup: cannot read %s", path)
        return 2
    problems = validate_wrapup(text)
    if problems:
        for problem in problems:
            emit(f"pr-wrapup: {problem}")
        return 2
    if args.command == "validate":
        emit(f"pr-wrapup: {path} is valid.")
        return 0
    return _cmd_post(args, text, path)


if __name__ == "__main__":
    sys.exit(main())
