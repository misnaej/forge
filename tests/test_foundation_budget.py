"""Shrink-only word budget for FOUNDATION.md — advisory, never a gate.

FOUNDATION.md is inlined into every agent session in every forge consumer
repo, so its size is a per-session cost worth watching. This module
reports that cost; it does not block on it.

**Why it warns rather than fails.** As a hard gate it stopped changes
whose content was wanted, and the way past it was to compress prose
already written as tightly as its meaning allowed — paying in clarity,
in a file whose whole job is to be understood on first read, to buy back
a handful of words. That trade is the wrong way round: a rule nobody can
follow without mangling it is worse than a slightly longer rule. Size is
a review lens here, the same standing FOUNDATION §18 gives cost
("Enforcement is a review lens, never a gate — no build fails on a
duration").

The number still has to be visible, or the ratchet stops working: the
warning names the overage so it shows in every run's summary, and a
reviewer can ask whether the addition earned its words.

forge-docs/ pages carry ceilings too, by a later maintainer decision
reversing the earlier one that left them uncapped. The reasoning that
exempted them — they are read on demand, not loaded every session — is
why their ceilings are generous rather than why they have none: without
any, moving procedure out of FOUNDATION reduces the session cost and
hides the growth somewhere nobody measures, and the detail an agent
reads on demand gets worse in exactly that blind spot.

Each page's ceiling is its own stated decision — a reference catalogue
and a procedure page have no common right length, and a number seeded
from the page's size tracks the page instead of deciding it (the
near-ceiling warning below reports exactly those). A new page must be
added to the table, so growing the surface is deliberate rather than
incidental.
"""

import warnings
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]

# Current reference point; rounded, then only ever lowered as the file
# shrinks. Exceeding it warns — see the module docstring.
FOUNDATION_WORD_BASELINE = 8500
# Headroom allowed between the baseline and the real count before the
# baseline is considered stale and worth lowering.
SLACK = 200

# Per-page ceilings for the pages FOUNDATION points at. Every entry is a
# stated decision with its reason in the comment — the number is where a
# split becomes the right answer, not where the page happens to sit. A
# ceiling, never a target: the shortest page carrying its detail is the
# right one (`forge-docs/instruction-compaction.md`). Lower one when a
# page shrinks; raise one only when the added detail is worth naming in
# the PR that raises it.
FORGE_DOCS_CEILINGS: dict[str, int] = {
    # Agent-authoring reference: role/tool-set tables, the template
    # contract, the authoring path and the extension patterns. Raised
    # from 2100, then to 2700 with reason: the compaction track moved the
    # consumer extension patterns (from FOUNDATION §16), the hard/soft
    # ceiling wording and the authoring-path decision in (now 2471).
    "agent-authoring.md": 2700,
    # Reporter/output-shape contracts the audits parse; small by design.
    "agent-contracts.md": 1000,
    # Full backlog-track lifecycle (screen → group → plan → ship → merge
    # order) plus the canonical label schema (moved from FOUNDATION §14).
    # Past this, split per phase. Raised from 1300, then to 2300 with
    # reason: the page was already 1808 before the label schema landed.
    "backlog-tracks.md": 2300,
    # A decision, not a measurement of the page: this is the only page a
    # consumer copies verbatim, and it now carries five workflows plus the
    # secret-scan gate and the allowlist discipline needed to tune it.
    # Past this it stops being adoptable in one sitting and should be split
    # per workflow rather than grown — so the number is where a split
    # becomes the right answer, not where the page happens to sit.
    "ci-recipe.md": 4900,
    # The whole [tool.forge] reference; past this, split per tool family.
    # Raised from 9800, then to 12500 with reason: the page was already
    # 11208, and the compaction track moved the logging and runtime-context
    # patterns in from FOUNDATION §9/§15 (now 11572).
    "configuration.md": 12500,
    # The cross-session handoff protocol; small by design.
    "continuation.md": 800,
    # The compaction method itself: three questions, three prohibitions.
    "instruction-compaction.md": 1200,
    # Git guard forms and allowed exceptions; the enumerations live here.
    "git-safety.md": 2500,
    # Harness drift rules; small by design.
    "integration-staleness.md": 800,
    # Metrics surface: tables and record formats, not prose.
    "metrics.md": 2400,
    # Offer-once contract for the billed code-review built-in; small by
    # design, past this it is padding.
    "pr-code-review.md": 500,
    # The armed-emergency publication path; one ledger, one bypass,
    # repayment — past this, split the ledger protocol from the flow.
    "pr-emergency.md": 600,
    # Permission-rule promotion plus local tidying, shared by /pr and
    # /next; past this, split promotion from tidying.
    "pr-permissions.md": 600,
    # Base-sync gate verdicts plus stacked-PR mechanics; past this,
    # split stacked PRs from the base-sync gate.
    "pr-stacked-and-base-sync.md": 900,
    # Fixer modes plus the dispatch table; past this, split per mode.
    # Raised from 1300 with reason: the page was already 1424.
    "precommit-fixer.md": 1500,
    # The depth-model spec; the guarantees are the content.
    "smart-test.md": 1700,
    # Token levers with sources; ranked lists, not prose.
    "token-optimization.md": 1400,
}

# A ceiling within this share of its page is reported: a ceiling seeded
# from the page's size tracks the page instead of deciding it.
NEAR_CEILING_RATIO = 0.95


def _near_ceiling(count: int, ceiling: int) -> bool:
    """Return True when *ceiling* sits within NEAR_CEILING_RATIO of *count*.

    Args:
        count: The page's measured word count.
        ceiling: The page's FORGE_DOCS_CEILINGS entry.

    Returns:
        True when the page fills at least NEAR_CEILING_RATIO of its
        ceiling, i.e. the ceiling is close enough to the page to be
        tracking it.
    """
    return ceiling <= count / NEAR_CEILING_RATIO


def _foundation_word_count() -> int:
    """Return the whitespace word count of FOUNDATION.md."""
    return len((REPO_ROOT / "FOUNDATION.md").read_text(encoding="utf-8").split())


def test_foundation_word_budget_is_reported() -> None:
    """Report FOUNDATION.md's size against the baseline; never fail on it.

    SCENARIO: the file is at, under, or over the word baseline.
    EXPECTED BEHAVIOR: an overage emits a warning naming the count and
    the overage, so it appears in the run's warning summary and in
    review. The test itself always passes — blocking on this is what
    this module deliberately stopped doing.
    """
    count = _foundation_word_count()
    if count > FOUNDATION_WORD_BASELINE:
        warnings.warn(
            f"FOUNDATION.md has {count} words, baseline is "
            f"{FOUNDATION_WORD_BASELINE} (over by "
            f"{count - FOUNDATION_WORD_BASELINE}). Advisory: condense in "
            "place, or move procedure to a forge-docs page and leave a "
            "one-line rule plus a pointer — but not at the cost of the "
            "rule being understood.",
            stacklevel=1,
        )


def test_foundation_baseline_not_stale() -> None:
    """Report when the file has shrunk well below the baseline.

    SCENARIO: FOUNDATION.md is more than SLACK words under the baseline,
    so the baseline no longer describes the file.
    EXPECTED BEHAVIOR: a warning asking for the baseline to be lowered.
    Advisory for the same reason as the budget itself: a stale reference
    point is a bookkeeping matter, not a defect in the change that
    revealed it.
    """
    count = _foundation_word_count()
    if FOUNDATION_WORD_BASELINE - count > SLACK:
        warnings.warn(
            f"FOUNDATION.md shrank to {count} words; lower "
            f"FOUNDATION_WORD_BASELINE to {count}.",
            stacklevel=1,
        )


def test_forge_docs_pages_report_their_own_budgets() -> None:
    """Report each pointed page against its ceiling; never fail on it.

    SCENARIO: a page under ``forge-docs/`` is at, under or over its own
    ceiling, or is new and absent from the table.
    EXPECTED BEHAVIOR: an overage or an untabled page warns, naming the
    page, so moving procedure out of FOUNDATION cannot hide growth where
    nothing measures it. Never fails — same standing as the FOUNDATION
    budget above.
    """
    pages = sorted((REPO_ROOT / "forge-docs").glob("*.md"))
    for page in pages:
        count = len(page.read_text(encoding="utf-8").split())
        ceiling = FORGE_DOCS_CEILINGS.get(page.name)
        if ceiling is None:
            warnings.warn(
                f"forge-docs/{page.name} has no ceiling in "
                f"FORGE_DOCS_CEILINGS ({count} words). Add one, so a new "
                "pointed page is a deliberate addition to the surface.",
                stacklevel=1,
            )
            continue
        if count > ceiling:
            warnings.warn(
                f"forge-docs/{page.name} has {count} words, ceiling is "
                f"{ceiling} (over by {count - ceiling}). Advisory: a "
                "ceiling is not a target — condense, or say in the PR why "
                "the added detail earns its words.",
                stacklevel=1,
            )
        elif _near_ceiling(count, ceiling):
            warnings.warn(
                f"forge-docs/{page.name} has {count} words, ceiling is "
                f"{ceiling} (page is {100 * count // ceiling}% of its "
                "ceiling). Advisory: a ceiling tracking its page is a "
                "target with a stricter name — restate it as a decision.",
                stacklevel=1,
            )


def test_near_ceiling_detects_ceiling_tracking_its_page() -> None:
    """A ceiling within NEAR_CEILING_RATIO of the page reads as tracking it."""
    assert _near_ceiling(2030, 2100)  # 96.7% of the ceiling
    assert not _near_ceiling(1135, 1200)  # 94.6% — below the ratio
    assert _near_ceiling(1300, 1300)  # page at the ceiling: always "near"
    assert not _near_ceiling(0, 1200)
