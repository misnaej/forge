"""Unit tests for forge.pr_wrapup — validate/compose/post lifecycle, and the CLI.

# MOCKING STRATEGY: `validate_wrapup`, `refresh_sections` and `post_gates` are
# pure (text/mapping in, text or violations out) and are exercised directly
# with hand-built bodies — no mocking at all. `_collapse` / `post_wrapup` /
# `main` (`validate`/`post` subcommands) patch the names `pr_wrapup` imports
# from `forge.gh_comments` and `forge.pr_squash_comment` directly in its own
# module namespace (``forge.pr_wrapup.<name>``) — the paging/attribution
# contract behind those names is `gh_comments`'s own, covered in
# ``tests/test_gh_comments.py``. `main`'s `post` subcommand additionally
# patches `gh_pr_view` / `fetch_quietly` / `behind_ahead` / `repo_root` (a real
# ``tmp_path`` repo, never the checkout this suite runs from) and
# `refresh_state` — all real `gh`/git seams `post` now reaches before it ever
# gets to `post_wrapup`. The PR title no longer reaches the continuation note
# (the panel holds only forge-derived, sanitized values), so there is no
# argv-separator case to pin. The emergency
# waiver (`_is_emergency_post`) is exercised with a real sentinel file
# (`forge.emergency.write_state`), never a patched `read_state`. `main`'s
# `compose` subcommand runs against a real (`init_git_repo`) ``tmp_path`` repo
# too, patching only `repo_root` plus whichever of `gh_pr_view` /
# `wrapup_freshness` / `run_gate_evidence` a given plan mode reaches (delta,
# light-regen respectively); an armed emergency uses a real sentinel file
# (`forge.emergency.write_state`), never a patched `armed_state`.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from forge import pr_wrapup as mod
from forge.emergency import EmergencyState, write_state
from forge.git_utils import code_health_dir
from forge.pr_delta import FOLLOW_UP_RE
from forge.pr_plan import WrapupFreshness
from forge.pr_squash_comment import SQUASH_MARKER
from forge.pr_wrapup_compose import slot, summarize_rollup, word_budget
from tests.conftest import CapturedCalls, commit_all, init_git_repo


@pytest.fixture(autouse=True)
def _passing_precommit_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default the post gate's evidence check to PASS.

    Tests that exercise the verdict gate itself override this stub with
    their own `monkeypatch.setattr(mod, "verdict", ...)`.
    """
    monkeypatch.setattr(mod, "verdict", lambda _root: (True, []))


if TYPE_CHECKING:
    from pathlib import Path


VERIFIED_AT = "verified-at: 7ab3e4e   (PR #56, branch fix/foo)"

# One clean, one-line body per required section — the happy-path baseline
# every head-contract test layers on top of.
_CLEAN_SECTION_BODIES: dict[str, str] = {
    "Design Check": "PASS — no issues.",
    "Security Review": "PASS — no issues.",
    "Documentation Check": "PASS — no issues.",
    "Code Quality": "PASS",
    "CI Status": "PASS",
    "Recommendation": "Approve and merge.",
}


def _sections_text(
    *, exclude: str | None = None, overrides: dict[str, str] | None = None
) -> str:
    """Render the required sections, one clean line each unless overridden.

    Args:
        exclude: A section title to omit entirely, or ``None`` for all six.
        overrides: Per-title body text replacing the clean default.

    Returns:
        The ``## `` section text, ready to append after the head.
    """
    overrides = overrides or {}
    parts = [
        f"## {title}\n{overrides.get(title, line)}\n"
        for title, line in _CLEAN_SECTION_BODIES.items()
        if title != exclude
    ]
    return "\n".join(parts)


def _body(
    head_lines: list[str],
    *,
    exclude_section: str | None = None,
    overrides: dict[str, str] | None = None,
) -> str:
    """Assemble a wrap-up body from *head_lines* plus the required sections.

    Args:
        head_lines: Lines before the first ``## `` section.
        exclude_section: A required section title to drop, or ``None``.
        overrides: Per-title section body overrides, or ``None``.

    Returns:
        The full wrap-up text.
    """
    return (
        "\n".join(head_lines)
        + "\n\n"
        + _sections_text(exclude=exclude_section, overrides=overrides)
    )


# ---------------------------------------------------------------------------
# Composite fixtures — realistic bodies reused across several assertions
# ---------------------------------------------------------------------------


@pytest.fixture
def clean_wrapup_body() -> str:
    """A realistic, fully report-by-exception wrap-up: valid()."""
    return (
        f"{VERIFIED_AT}\n"
        "wrapup-mode: full\n"
        "This PR adds the forge-pr-wrapup CLI: it validates a wrap-up body "
        "against the report-by-exception rule, posts it as the PR's newest "
        "comment, collapses every earlier marker-carrying wrap-up into a "
        "details block, and re-posts the squash-merge comment so it stays "
        "last.\n"
        "prior-art-searched: yes\n"
        "- searched for existing wrap-up validators; forge-pr-squash-comment "
        "was the closest prior art, so its comment-lifecycle plumbing (list, "
        "post, delete, patch) was extracted into a shared gh_comments module "
        "both CLIs now import\n"
        "\n" + _sections_text()
    )


@pytest.fixture
def realistic_findings_wrapup_body() -> str:
    """A wrap-up carrying one real (non-clean) finding: valid()."""
    return (
        f"{VERIFIED_AT}\n"
        "wrapup-mode: full\n"
        "This PR adds the forge-pr-wrapup CLI, sharing its GitHub comment "
        "plumbing with forge-pr-squash-comment through a new gh_comments "
        "module.\n"
        "prior-art-searched: yes\n"
        "- forge-pr-squash-comment's listing/post/delete helpers were the "
        "closest prior art and are now shared, not duplicated\n"
        "\n"
        + _sections_text(
            overrides={
                "Design Check": (
                    "Found: the wrap-up and squash-comment CLIs duplicated "
                    "paginated-listing and attribution-check logic. Disposition: "
                    "extracted both into `forge.gh_comments`, imported by each "
                    "CLI; both existing test suites re-pointed at the shared "
                    "module."
                )
            }
        )
    )


@pytest.fixture
def overlong_narrating_wrapup_body() -> str:
    """A narrated, header-less wrap-up: many distinguishable violations."""
    return (
        "This wrap-up forgot its header entirely, so nothing here can be "
        "trusted as a verification record.\n"
        "Here is a second sentence narrating what happened during the "
        "review, at some length, for no good reason at all.\n"
        "And a third line piling on more narration that the "
        "report-by-exception rule exists specifically to forbid in a "
        "wrap-up.\n"
        "\n"
        "## Design Check\n"
        "PASS — reviewed every changed file line by line and found nothing "
        "worth flagging, though it took a while to be sure of that.\n"
        "Also double-checked the design against the FOUNDATION principles "
        "document just to be thorough about it.\n"
        "\n"
        "## Security Review\n"
        "PASS — no secrets, no injection points, nothing suspicious in the "
        "diff after a careful manual read-through of every hunk.\n"
        "Ran a mental threat model over the new subprocess calls as well, "
        "just in case.\n"
        "\n"
        "## Documentation Check\n"
        "PASS — docstrings look fine, Args and Returns match the "
        "signatures, nothing else worth mentioning here today.\n"
        "Spent extra time confirming every Google-style section was present "
        "and accurate.\n"
        "\n"
        "## Code Quality\n"
        "PASS — ruff is clean, tests pass, nothing else to say.\n"
        "Also re-ran the whole suite a second time for good measure.\n"
        "\n"
        "## CI Status\n"
        "PASS — every job green on the latest push.\n"
        "Refreshed the status page twice to be sure nothing flaked.\n"
        "\n"
        "## Recommendation\n"
        "Approve and merge whenever convenient for the reviewer.\n"
        "No further changes are required before this can land.\n"
    )


# ---------------------------------------------------------------------------
# validate_wrapup — unfilled compose slots reported first
# ---------------------------------------------------------------------------


def test_validate_wrapup_reports_unfilled_slots_before_other_violations() -> None:
    """SCENARIO: a compose draft with an unfilled slot AND a missing section.

    EXPECTED BEHAVIOR: the unfilled-slot violation is listed first — it
    names the concrete cause an author fixes before the vaguer
    missing-section message even matters.
    """
    body = _body([VERIFIED_AT, slot("summary")], exclude_section="CI Status")
    problems = mod.validate_wrapup(body)
    assert problems[0].startswith("unfilled slot `summary`")
    assert any("missing section `## CI Status`" in p for p in problems[1:])


# ---------------------------------------------------------------------------
# validate_wrapup — header contract
# ---------------------------------------------------------------------------


def test_validate_wrapup_accepts_a_clean_report_by_exception_body(
    clean_wrapup_body: str,
) -> None:
    """A fully clean, one-line-per-section wrap-up has no violations."""
    assert mod.validate_wrapup(clean_wrapup_body) == []


def test_validate_wrapup_accepts_a_body_with_one_real_finding(
    realistic_findings_wrapup_body: str,
) -> None:
    """One non-clean section earns its extra word-budget allowance."""
    assert mod.validate_wrapup(realistic_findings_wrapup_body) == []


def test_validate_wrapup_reports_many_violations_for_a_narrated_body(
    overlong_narrating_wrapup_body: str,
) -> None:
    """A header-less, narrated, over-budget body fails on several distinct rules."""
    problems = mod.validate_wrapup(overlong_narrating_wrapup_body)
    assert any("verified-at" in p for p in problems)
    assert any("not all bullets" in p and "narration" in p for p in problems)
    assert any("is clean (PASS) but runs" in p for p in problems)
    assert any("is a status line" in p for p in problems)
    assert not any("budget" in p for p in problems)
    assert len(problems) >= 4


@pytest.mark.parametrize("marker_line", [SQUASH_MARKER, f"  {SQUASH_MARKER}\t"])
def test_validate_wrapup_rejects_an_embedded_squash_marker_line(
    clean_wrapup_body: str, marker_line: str
) -> None:
    """A line that is exactly the squash marker (whitespace aside) is refused.

    Args:
        clean_wrapup_body: A body that otherwise validates.
        marker_line: The offending line to append.
    """
    problems = mod.validate_wrapup(clean_wrapup_body + marker_line + "\n")
    assert any("squash-merge section" in p for p in problems)


def test_validate_wrapup_refuses_a_malformed_fill_marker(
    clean_wrapup_body: str,
) -> None:
    """Behavior test: an unparseable fill marker still blocks posting.

    Args:
        clean_wrapup_body: A body that otherwise validates.
    """
    problems = mod.validate_wrapup(clean_wrapup_body + "<!-- forge:fill a (b -->\n")
    assert any("unfilled slot" in p for p in problems)


def test_validate_wrapup_accepts_an_inline_mention_of_the_squash_marker() -> None:
    """A sentence that merely mentions the marker mid-line is not a squash section."""
    body = _body(
        [VERIFIED_AT, "wrapup-mode: full", "One summary line."],
        overrides={"Recommendation": f"Approve; see the {SQUASH_MARKER} comment."},
    )
    assert not any("squash-merge section" in p for p in mod.validate_wrapup(body))


def test_validate_wrapup_requires_verified_at_first_line() -> None:
    """A body whose first line is not the verified-at header is refused."""
    body = _body(["not a header", "One summary line."])
    assert any("verified-at" in p for p in mod.validate_wrapup(body))


def test_validate_wrapup_rejects_zero_summary_lines() -> None:
    """A header with no summary sentence at all is refused."""
    problems = mod.validate_wrapup(_body([VERIFIED_AT]))
    assert any(
        "a summary belongs between the header and the first section" in p
        for p in problems
    )


def test_validate_wrapup_accepts_a_labelled_bullet_summary(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Behavior test: the labelled-bullets summary the slot asks for passes.

    The compose slot asks for one labelled bullet per outcome while the
    checker once refused any multi-line summary, so the only way to pass
    was to cram every label onto one line.
    """
    body = _body(
        [
            VERIFIED_AT,
            "- **shipped:** the wrap-up checker accepts a bullet per outcome.",
            "- **verified:** the two suites pass on this head.",
            "- **deferred:** nothing is left owed.",
        ]
    )
    with caplog.at_level(logging.WARNING):
        problems = mod.validate_wrapup(body)
    assert problems == []
    assert "no outcome label" not in caplog.text


@pytest.mark.parametrize(
    "summary",
    [
        ["First summary sentence.", "Second summary sentence."],
        ["- **shipped:** the change landed.", "Stray narration after the bullet."],
    ],
    ids=["pure-prose-run", "bullet-plus-stray-narration"],
)
def test_validate_wrapup_rejects_a_multi_line_summary_that_is_not_all_bullets(
    summary: list[str],
) -> None:
    """A multi-line summary with any non-bullet line is narration, and is refused.

    The mixed case guards the `all(...)` check: loosening it to `any(...)`
    would still refuse pure prose but let a bullet plus narration through.

    Args:
        summary: The summary lines placed under the verified-at header.
    """
    body = _body([VERIFIED_AT, *summary])
    problems = mod.validate_wrapup(body)
    assert any("found 2 lines, not all bullets" in p for p in problems)


def test_validate_wrapup_does_not_count_title_mode_comment_or_prior_art_lines() -> None:
    """Non-metadata lines don't count toward the one-summary-line budget.

    A `# ` title, `wrapup-mode:`, an HTML comment, and prior-art evidence
    do not count toward the one-summary-line budget.
    """
    body = _body(
        [
            VERIFIED_AT,
            "# PR Wrap-up",
            "wrapup-mode: full",
            "<!-- internal note -->",
            "The one real summary line.",
            "prior-art-searched: yes",
            "- evidence line one",
            "- evidence line two",
        ]
    )
    assert mod.validate_wrapup(body) == []


# ---------------------------------------------------------------------------
# validate_wrapup — required sections
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing", mod.REQUIRED_SECTIONS)
def test_validate_wrapup_rejects_a_missing_required_section(missing: str) -> None:
    """Each required section's absence is reported by name.

    Args:
        missing: The required section title to omit from the body.
    """
    body = _body([VERIFIED_AT, "One summary line."], exclude_section=missing)
    problems = mod.validate_wrapup(body)
    assert any(f"missing section `## {missing}`" in p for p in problems)


def test_validate_wrapup_refuses_a_multiline_clean_section() -> None:
    """A clean (non-status) section spanning more than one line is narration."""
    body = _body(
        [VERIFIED_AT, "One summary line."],
        overrides={
            "Design Check": "PASS — no issues.\nAlso double-checked everything twice."
        },
    )
    problems = mod.validate_wrapup(body)
    assert any("is clean (PASS) but runs 2 lines" in p for p in problems)


def test_validate_wrapup_accepts_a_multiline_findings_section() -> None:
    """Multiline findings sections are permitted under the extra budget.

    A non-clean (findings) section may run multiple lines — that is what
    the extra word-budget allowance is for.
    """
    body = _body(
        [VERIFIED_AT, "One summary line."],
        overrides={
            "Design Check": (
                "Found: an unused import lingered in pr_wrapup.py. Disposition: "
                "removed before commit; no behavior change."
            )
        },
    )
    assert mod.validate_wrapup(body) == []


def test_validate_wrapup_refuses_a_multiline_status_section() -> None:
    """A status section is one line whatever it says — findings or not."""
    body = _body(
        [VERIFIED_AT, "One summary line."],
        overrides={"Code Quality": "PASS\nAlso re-ran the suite twice."},
    )
    problems = mod.validate_wrapup(body)
    assert any("`## Code Quality` is a status line" in p for p in problems)


# ---------------------------------------------------------------------------
# validate_wrapup — word budget
# ---------------------------------------------------------------------------


def _budget_inputs(
    total_words: int, *, findings: int
) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Build ``_warn_if_long`` inputs with an exact word count and finding count.

    Args:
        total_words: Words the budget counts across head and sections.
        findings: Required non-status sections reporting a real finding.

    Returns:
        ``(head, sections)`` for ``mod._warn_if_long``.
    """
    names = ["Design Check", "Security Review", "Documentation Check"]
    sections = [(name, ["Found: two words"]) for name in names[:findings]]
    sections += [(name, ["PASS"]) for name in names[findings:]]
    padding = total_words - mod._count_words([], sections)
    return [" ".join(["w"] * padding)], sections


@pytest.mark.parametrize(
    ("findings", "ceiling", "threshold"),
    [(0, 120, 144), (1, 160, 192), (3, 240, 288)],
)
def test_length_problems_bands_at_the_ceiling_and_the_refusal_threshold(
    caplog: pytest.LogCaptureFixture, *, findings: int, ceiling: int, threshold: int
) -> None:
    """Behavior: silent at ceiling, warns (no problem) up to threshold, then refuses.

    The budget scales by ``FINDING_ALLOWANCE`` per finding, so both lines
    move with it; the expected numbers are literals.

    Args:
        findings: Number of real-finding sections.
        ceiling: Expected word ceiling for that many findings.
        threshold: Expected last word count not refused.
    """
    assert word_budget(findings) == ceiling
    cases = [
        (ceiling, False, False),
        (ceiling + 1, True, False),
        (threshold, True, False),
        (threshold + 1, False, True),
    ]
    for words, warns, refuses in cases:
        caplog.clear()
        head, sections = _budget_inputs(words, findings=findings)
        with caplog.at_level(logging.WARNING):
            problems = mod._length_problems(head, sections)
        assert (f"is {words} words, over the" in caplog.text) is warns
        assert bool(problems) is refuses
        if refuses:
            assert f"{words} words" in problems[0]
            assert str(threshold) in problems[0]


def test_length_problems_refuses_a_thousand_word_body_not_an_under_budget_one(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Behavior: a ~1000-word body is refused; an under-budget one is silent."""
    with caplog.at_level(logging.WARNING):
        assert len(mod._length_problems(*_budget_inputs(1000, findings=0))) == 1
        assert mod._length_problems(*_budget_inputs(50, findings=0)) == []
    assert "over the" not in caplog.text


def test_validate_wrapup_accepts_a_verbose_clean_body_inside_the_refusal_band() -> None:
    """Behavior: verbose clean body over the 120-word ceiling, under 144, validates."""
    status_long = (
        "PASS — reviewed the change carefully end to end, re-read every "
        "touched file twice, and found absolutely nothing at all worth "
        "calling out or flagging here today."
    )
    body = _body(
        [
            VERIFIED_AT,
            (
                "This wrap-up exists purely to validate the shared word-budget "
                "contract with a longer than usual but still single-line summary "
                "sentence for the test, padded out a little further so the total "
                "comfortably clears the default budget" + " and more" * 4 + "."
            ),
        ],
        overrides={
            "Design Check": status_long,
            "Security Review": status_long,
            "Documentation Check": status_long,
            "Recommendation": (
                "Approve and merge whenever the reviewer is ready to do so, "
                "no blockers remain."
            ),
        },
    )
    assert mod.validate_wrapup(body) == []


@pytest.mark.parametrize(
    ("summary_words", "warns", "refuses"),
    [(103, False, False), (104, True, False), (127, True, False), (128, False, True)],
)
def test_validate_wrapup_bands_by_the_budget_of_a_clean_body(
    summary_words: int,
    caplog: pytest.LogCaptureFixture,
    *,
    warns: bool,
    refuses: bool,
) -> None:
    """A clean body: silent at 120 words, warns to 144, produces a problem at 145.

    The clean sections add 17 words, so 103 summary words total 120, 104
    total 121 (warns), 127 total 144 (warns), 128 total 145 (refused).

    Args:
        summary_words: Words in the one-line summary.
        warns: Whether the over-ceiling warning is expected.
        refuses: Whether a length problem is expected from ``validate_wrapup``.
    """
    body = _body([VERIFIED_AT, " ".join(["word"] * summary_words)])
    with caplog.at_level(logging.WARNING):
        problems = mod.validate_wrapup(body)
    assert ("over the 120-word ceiling" in caplog.text) is warns
    if refuses:
        assert len(problems) == 1
        assert "wrap-up is 145 words" in problems[0]
        assert "144" in problems[0]
    else:
        assert problems == []


def test_validate_wrapup_warns_but_does_not_refuse_an_unlabelled_summary(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Behavior: an unlabelled summary bullet warns; it never adds a problem."""
    with caplog.at_level(logging.WARNING):
        unlabelled = mod.validate_wrapup(_body([VERIFIED_AT, "- a thing landed"]))
    assert unlabelled == []
    assert "no outcome label" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        labelled = mod.validate_wrapup(_body([VERIFIED_AT, "- **shipped:** a thing"]))
    assert labelled == []
    assert "no outcome label" not in caplog.text


# ---------------------------------------------------------------------------
# _warn_if_restating — judgment slots must not assert status compose renders
# ---------------------------------------------------------------------------


def _restating_warnings(
    caplog: pytest.LogCaptureFixture, *, summary: str, recommendation: str, mode: bool
) -> str:
    """Run ``_warn_if_restating`` on a built body and return the log text.

    Args:
        caplog: The log capture fixture.
        summary: The one summary line.
        recommendation: The Recommendation section body.
        mode: Whether the head carries a ``wrapup-mode: light`` line.

    Returns:
        Everything logged at WARNING while the detector ran.
    """
    head_lines = [VERIFIED_AT] + (["wrapup-mode: light"] if mode else []) + [summary]
    body = _body(head_lines, overrides={"Recommendation": recommendation})
    head, sections = mod._split(body)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert mod._warn_if_restating(head, sections) is None
    return caplog.text


@pytest.mark.parametrize("slot_name", ["summary", "recommendation"])
@pytest.mark.parametrize(
    "line",
    [
        "Merge after CI. New CLI = bump: minor.",
        "Approve and merge.",
        "Ready to merge; cc @reviewer. Follow-up to #1032; no issue closed.",
        "light-code: reporters skipped; publishing re-runs the classifier fail-closed",
        "Adds a CI Status refresh so the posted wrap-up cannot go stale.",
        "Fixes the pre-commit step that discarded computed repairs.",
        "Design flagged a dead return value; fixed in abc1234.",
    ],
)
def test_warn_if_restating_is_silent_on_real_lines_that_assert_no_status(
    caplog: pytest.LogCaptureFixture, line: str, slot_name: str
) -> None:
    """Behavior: lines from merged wrap-ups that assert no status never warn.

    This is the load-bearing test. A detector that warns on prose describing
    work trains authors to ignore every warning, so the false-positive rate
    is the whole value of the check. The last three lines mention CI,
    pre-commit and a reporter verdict respectively without asserting status.

    Args:
        line: A real line, placed in the slot under test.
        slot_name: Which judgment slot carries *line*.
    """
    summary = line if slot_name == "summary" else "Adds the thing."
    recommendation = line if slot_name == "recommendation" else "Approve and merge."
    text = _restating_warnings(
        caplog, summary=summary, recommendation=recommendation, mode=False
    )
    assert "already covers" not in text


@pytest.mark.parametrize(
    ("line", "sibling", "span"),
    [
        ("Ready. Suite green; pre-commit passes.", "## Code Quality", "Suite green"),
        (
            "Ready. Suite green; pre-commit passes.",
            "## Code Quality",
            "pre-commit passes",
        ),
        ("Ship it - all checks pass.", "## CI Status", "all checks pass"),
        ("Merge. 4918 tests passed.", "## Code Quality", "4918 tests passed"),
        ("blocking pre-commit PASS", "## Code Quality", "blocking pre-commit PASS"),
    ],
)
def test_warn_if_restating_names_the_span_and_the_sibling_section(
    caplog: pytest.LogCaptureFixture, line: str, sibling: str, span: str
) -> None:
    """Behavior: a status claim warns, naming the matched span and the sibling.

    Args:
        line: A Recommendation line asserting status.
        sibling: The section the warning must name.
        span: The matched text the warning must quote.
    """
    text = _restating_warnings(
        caplog, summary="Adds the thing.", recommendation=line, mode=False
    )
    assert span in text
    assert sibling in text


def test_validate_wrapup_verdict_ignores_status_claims() -> None:
    """Behavior: the restatement detector warns only; it never refuses."""
    clean = _body([VERIFIED_AT, "Adds the thing."])
    claiming = _body(
        [VERIFIED_AT, "Adds the thing."],
        overrides={"Recommendation": "Suite green; all checks pass."},
    )
    assert mod.validate_wrapup(claiming) == mod.validate_wrapup(clean) == []


@pytest.mark.parametrize("slot_name", ["summary", "Recommendation"])
def test_warn_if_restating_checks_both_judgment_slots(
    caplog: pytest.LogCaptureFixture, slot_name: str
) -> None:
    """Behavior: a status claim warns from the summary and from the Recommendation.

    Args:
        slot_name: The slot carrying the claim; the warning must name it.
    """
    claim = "Suite green."
    in_summary = slot_name == "summary"
    text = _restating_warnings(
        caplog,
        summary=claim if in_summary else "Adds the thing.",
        recommendation="Approve and merge." if in_summary else claim,
        mode=False,
    )
    assert f"the {slot_name} says" in text


def test_warn_if_restating_skips_a_compose_authored_recommendation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Behavior: under a ``wrapup-mode:`` line only the summary is checked."""
    recommendation_only = _restating_warnings(
        caplog, summary="Adds the thing.", recommendation="Suite green.", mode=True
    )
    assert "already covers" not in recommendation_only
    summary_claim = _restating_warnings(
        caplog, summary="Suite green.", recommendation="Approve and merge.", mode=True
    )
    assert "the summary says" in summary_claim


def test_summary_lines_ignores_machine_written_lines() -> None:
    """Behavior: headers, mode, prior-art block and HTML comments are not prose."""
    head = [
        VERIFIED_AT,
        "verified-base: abc1234",
        "wrapup-mode: light",
        "<!-- internal note -->",
        "The one real summary line.",
        "prior-art-searched: yes",
        "- evidence line one",
        "- evidence line two",
    ]
    assert mod._summary_lines(head) == ["The one real summary line."]


def test_validate_wrapup_accepts_the_same_body_once_one_section_is_a_real_finding() -> (
    None
):
    """Real findings earn back the per-finding allowance.

    Converting one padded clean section into a real finding earns the
    per-finding allowance back — same rough length, no other change.
    """
    status_long = (
        "PASS — reviewed the change carefully end to end, re-read every "
        "touched file twice, and found absolutely nothing at all worth "
        "calling out or flagging here today."
    )
    finding = (
        "Found: the Design Check reviewer had to trace one shared helper "
        "through two call sites before confirming the refactor preserved "
        "behavior end to end across both callers. Disposition: no change "
        "needed; documented here since it took real investigation rather "
        "than a glance."
    )
    body = _body(
        [
            VERIFIED_AT,
            (
                "This wrap-up exists purely to validate the shared word-budget "
                "contract with a longer than usual but still single-line summary "
                "sentence for the test, padded out a little further so the total "
                "comfortably clears the default budget."
            ),
        ],
        overrides={
            "Design Check": finding,
            "Security Review": status_long,
            "Documentation Check": status_long,
            "Recommendation": (
                "Approve and merge whenever the reviewer is ready to do so, "
                "no blockers remain."
            ),
        },
    )
    assert mod.validate_wrapup(body) == []


def test_validate_wrapup_excludes_a_large_fenced_block_from_the_word_count() -> None:
    """A fenced block (quoted tool output) never counts toward the budget."""
    fenced = (
        "```\n"
        + "\n".join(["this fenced noise line has several words in it"] * 30)
        + "\n```"
    )
    body = _body(
        [VERIFIED_AT, "One clean summary line describing the change."],
        overrides={"Design Check": f"PASS — no issues.\n\n{fenced}"},
    )
    assert mod.validate_wrapup(body) == []


# ---------------------------------------------------------------------------
# validate_wrapup — attribution wiring
# ---------------------------------------------------------------------------


def test_validate_wrapup_wires_the_shared_attribution_gate() -> None:
    """An AI-attribution phrase anywhere in the body is rejected.

    The phrase list, the path-shaped exemption, and the bare-vendor-token
    backstop are ``gh_comments.validate_no_ai_attribution``'s own contract,
    covered in ``tests/test_gh_comments.py``; this only pins that
    ``validate_wrapup`` calls into it.
    """
    body = _body(
        [VERIFIED_AT, "One summary line."],
        overrides={"Recommendation": "Approve and merge — Generated with Claude."},
    )
    problems = mod.validate_wrapup(body)
    assert any("pattern detected" in p for p in problems)


def test_check_attribution_accepts_fenced_bare_product_mention() -> None:
    """Quoted evidence in a code fence may name the product.

    Pins that the wrap-up gate opts into the fenced-vendor-token
    exemption; the exemption's own contract lives in
    ``tests/test_gh_comments.py``.
    """
    text = "Evidence:\n```\nClaude Code keys its plugin cache\n```\n"
    assert mod._check_attribution(text) == []


def _ci_body(ci_line: str, summary: str = "One summary line.") -> str:
    """Build a wrap-up whose CI Status section is *ci_line*.

    Args:
        ci_line: Text for the CI Status section.
        summary: The head's summary line.

    Returns:
        The full wrap-up text.
    """
    return _body([VERIFIED_AT, summary], overrides={"CI Status": ci_line})


def test_validate_wrapup_accepts_a_vendor_named_ci_check_in_a_code_span() -> None:
    """Behavior test: a CI job named for the vendor is reported, not authored."""
    assert mod.validate_wrapup(_ci_body("❌ failed: `claude-review`")) == []


def test_validate_wrapup_still_refuses_the_vendor_word_in_the_summary() -> None:
    """Behavior test: the CI carve-out does not widen to the rest of the wrap-up."""
    problems = mod.validate_wrapup(
        _ci_body("❌ failed: `claude-review`", summary="Thanks Claude for the help.")
    )
    assert any("(in '" in p for p in problems)


def test_validate_wrapup_refuses_a_credit_phrase_inside_the_ci_line() -> None:
    """Behavior test: a code span in CI Status does not hide an explicit credit."""
    problems = mod.validate_wrapup(_ci_body("❌ failed: `Generated with Claude`"))
    assert any("pattern detected in CI Status" in p for p in problems)


def test_validate_wrapup_refuses_a_bare_vendor_word_outside_a_ci_code_span() -> None:
    """Behavior test: only code spans skip the backstop in the CI line."""
    problems = mod.validate_wrapup(_ci_body("❌ failed: `build`, thanks Claude"))
    assert any("(in '" in p for p in problems)


def test_check_attribution_does_not_treat_a_fenced_ci_heading_as_the_ci_section() -> (
    None
):
    """Behavior test: a ``## CI Status`` inside a fence is quoted text, not the section.

    So the vendor word in the real summary is still refused rather than
    being swallowed into a bogus CI section.
    """
    text = "Summary: thanks Claude.\n```\n## CI Status\n`x`\n```\n"
    assert mod._check_attribution(text) != []


# ---------------------------------------------------------------------------
# _collapse
# ---------------------------------------------------------------------------


def test_collapse_patches_one_marker_comment_into_a_details_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SCENARIO: one earlier wrap-up is still visible when a new one posts.

    MOCK SETUP: ``patch_comment`` is faked to record its call.
    EXPECTED BEHAVIOR: it is called once with a ``<details>`` wrapper naming
    both SHAs, the original body kept verbatim inside; returns 1.
    """
    captured = CapturedCalls()

    def _fake_patch(comment_id: int, body: str) -> bool:
        """Record the patch call as ``[id, body]`` and report success.

        Args:
            comment_id: Comment id under edit.
            body: The new body being written.

        Returns:
            ``True`` (the edit is accepted).
        """
        captured.calls.append([str(comment_id), body])
        return True

    monkeypatch.setattr(mod, "patch_comment", _fake_patch)
    old_body = "verified-at: 1234567 (PR #1)\nOld wrap-up body text."
    collapsed = mod._collapse([{"id": 42, "body": old_body}], "89abcde")
    assert collapsed == 1
    assert len(captured.calls) == 1
    comment_id, new_body = captured.calls[0]
    assert comment_id == "42"
    assert (
        "<details><summary>Superseded by verified-at 89abcde — this wrap-up "
        "verified 1234567</summary>" in new_body
    )
    assert old_body in new_body


def test_collapse_skips_an_already_collapsed_comment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A body already starting with `<details>` is left alone — no double wrap."""

    def _fail_patch(comment_id: int, body: str) -> bool:
        """Fail the test if an already-collapsed comment is patched again.

        Args:
            comment_id: Unused.
            body: Unused.

        Raises:
            AssertionError: Always.
        """
        msg = "already-collapsed comment must not be patched again"
        raise AssertionError(msg)

    monkeypatch.setattr(mod, "patch_comment", _fail_patch)
    existing = [
        {"id": 42, "body": "<details><summary>old</summary>\nbody\n</details>\n"}
    ]
    assert mod._collapse(existing, "89abcde") == 0


def test_collapse_uses_a_placeholder_sha_when_none_is_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A comment with no `verified-at:` line names `?` as the old SHA."""
    captured = CapturedCalls()
    monkeypatch.setattr(
        mod,
        "patch_comment",
        lambda comment_id, body: captured.calls.append([str(comment_id), body]) or True,
    )
    mod._collapse([{"id": 42, "body": "no header in this comment at all"}], "89abcde")
    assert "this wrap-up verified ?</summary>" in captured.calls[0][1]


def test_collapse_does_not_count_a_failed_patch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected edit is not counted as collapsed — it stays visible, uncollapsed."""
    monkeypatch.setattr(mod, "patch_comment", lambda *_a, **_kw: False)
    existing = [{"id": 42, "body": "verified-at: 1234567\nold body"}]
    assert mod._collapse(existing, "89abcde") == 0


# ---------------------------------------------------------------------------
# post_wrapup
# ---------------------------------------------------------------------------


def test_post_wrapup_runs_list_then_post_then_collapse_then_ensure_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SCENARIO: a normal post with one earlier wrap-up to collapse.

    MOCK SETUP: every collaborator is faked to append its own call marker
    to one shared ``CapturedCalls`` list.
    EXPECTED BEHAVIOR: listing runs before the post (so the new comment is
    never mistaken for one it supersedes), the collapse after, and
    ``ensure_last`` last (keeps the squash comment newest).
    """
    captured = CapturedCalls()

    def _fake_list(pr_number: int, marker: str) -> list[dict[str, object]]:
        """Record the listing call and return one earlier wrap-up.

        Args:
            pr_number: PR number passed through by the caller.
            marker: Marker string passed through by the caller.

        Returns:
            One canned earlier wrap-up comment.
        """
        captured.calls.append(["list", str(pr_number), marker])
        return [{"id": 1, "body": "verified-at: 1234567\nold"}]

    def _fake_post(pr_number: int, body: str) -> int:
        """Record the post call and report success.

        Args:
            pr_number: PR number passed through by the caller.
            body: Stamped body passed through by the caller (unused).

        Returns:
            ``0``.
        """
        captured.calls.append(["post", str(pr_number)])
        return 0

    def _fake_patch(comment_id: int, body: str) -> bool:
        """Record the collapse call and report success.

        Args:
            comment_id: Comment id passed through by the caller.
            body: New body passed through by the caller (unused).

        Returns:
            ``True``.
        """
        captured.calls.append(["patch", str(comment_id)])
        return True

    def _fake_ensure_last(pr_number: int) -> int:
        """Record the ensure_last call and report success.

        Args:
            pr_number: PR number passed through by the caller.

        Returns:
            ``0``.
        """
        captured.calls.append(["ensure_last", str(pr_number)])
        return 0

    monkeypatch.setattr(mod, "list_marker_comments", _fake_list)
    monkeypatch.setattr(mod, "post_new_comment", _fake_post)
    monkeypatch.setattr(mod, "patch_comment", _fake_patch)
    monkeypatch.setattr(mod, "ensure_last", _fake_ensure_last)

    rc = mod.post_wrapup(61, "verified-at: 89abcde\nnew wrap-up body")
    assert rc == 0
    assert captured.calls == [
        ["list", "61", mod.WRAPUP_MARKER],
        ["post", "61"],
        ["patch", "1"],
        ["ensure_last", "61"],
    ]


def test_post_wrapup_returns_early_on_post_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed post never runs the collapse or the ensure-last re-post."""

    def _fail(*_a: object, **_kw: object) -> None:
        """Fail the test if called after a failed post.

        Args:
            *_a: Positional arguments (unused).
            **_kw: Keyword arguments (unused).

        Raises:
            AssertionError: Always.
        """
        msg = "must not run after a failed post"
        raise AssertionError(msg)

    monkeypatch.setattr(mod, "list_marker_comments", lambda *_a, **_kw: [])
    monkeypatch.setattr(mod, "post_new_comment", lambda *_a, **_kw: 3)
    monkeypatch.setattr(mod, "patch_comment", _fail)
    monkeypatch.setattr(mod, "ensure_last", _fail)
    assert mod.post_wrapup(61, "verified-at: 89abcde\nbody") == 3


def test_post_wrapup_still_posts_when_listing_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed listing only warns — the new wrap-up is posted regardless."""
    posted: list[str] = []
    monkeypatch.setattr(mod, "list_marker_comments", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        mod, "post_new_comment", lambda _pr, body: posted.append(body) or 0
    )
    monkeypatch.setattr(mod, "ensure_last", lambda _pr: 0)
    with caplog.at_level(logging.WARNING):
        rc = mod.post_wrapup(61, "verified-at: 89abcde\nbody")
    assert rc == 0
    assert posted
    assert "could not list earlier wrap-ups" in caplog.text


# ---------------------------------------------------------------------------
# refresh_sections
# ---------------------------------------------------------------------------


def test_refresh_sections_replaces_existing_ci_status_and_issue_management_bodies() -> (
    None
):
    """Both target sections' bodies are replaced; every other section is untouched."""
    body = _body([VERIFIED_AT, "One summary line."])
    body = body.replace(
        "## Code Quality", "## Issue Management\nplaceholder\n\n## Code Quality"
    )
    refreshed = mod.refresh_sections(
        body, ci_status="✅ passed (2 checks)", issue_management="Closes #9"
    )
    assert "## Issue Management\n\nCloses #9\n\n## Code Quality" in refreshed
    assert "## Code Quality\nPASS\n\n## CI Status" in refreshed
    assert "## CI Status\n\n✅ passed (2 checks)\n\n## Recommendation" in refreshed
    assert "placeholder" not in refreshed
    assert "pending" not in refreshed
    assert refreshed.startswith(
        f"{VERIFIED_AT}\nOne summary line.\n\n## Design Check\nPASS — no issues.\n\n"
        "## Security Review\nPASS — no issues.\n\n## Documentation Check\n"
        "PASS — no issues.\n\n"
    )
    assert refreshed.endswith("## Recommendation\nApprove and merge.\n")


def test_refresh_sections_inserts_issue_management_before_code_quality() -> None:
    """No existing Issue Management section.

    One is inserted right before Code Quality.
    """
    body = _body([VERIFIED_AT, "One summary line."])
    refreshed = mod.refresh_sections(
        body, ci_status="✅ passed (1 checks)", issue_management="Closes #4"
    )
    assert refreshed.index("## Issue Management") < refreshed.index("## Code Quality")
    assert "## Issue Management\n\nCloses #4\n\n## Code Quality" in refreshed
    assert "## CI Status\n\n✅ passed (1 checks)\n\n## Recommendation" in refreshed
    assert refreshed.startswith(
        f"{VERIFIED_AT}\nOne summary line.\n\n## Design Check\nPASS — no issues.\n\n"
        "## Security Review\nPASS — no issues.\n\n## Documentation Check\n"
        "PASS — no issues.\n\n"
    )
    assert refreshed.endswith("## Recommendation\nApprove and merge.\n")


def test_refresh_sections_ignores_a_heading_shaped_line_inside_an_earlier_fence() -> (
    None
):
    """SCENARIO: an earlier section quotes tool output containing ``## CI Status``.

    EXPECTED BEHAVIOR: `_section_bounds` (via `fenced_line_indexes`) never
    mistakes the fenced heading-shaped line for a real section boundary —
    the true ``## CI Status`` section is replaced, the fenced block
    survives byte-identical, and the result still validates.
    """
    fenced_block = "```\nsome tool output\n## CI Status\nmore output\n```"
    body = _body(
        [VERIFIED_AT, "One summary line."],
        overrides={"Design Check": f"PASS — no issues.\n\n{fenced_block}"},
    )
    refreshed = mod.refresh_sections(
        body, ci_status="✅ passed (3 checks)", issue_management="Closes #5"
    )
    assert fenced_block in refreshed
    assert "## CI Status\n\n✅ passed (3 checks)\n\n## Recommendation" in refreshed
    assert mod.validate_wrapup(refreshed) == []


def test_refresh_sections_with_a_slot_shaped_check_name_still_validates() -> None:
    """A check name forging a compose slot never makes the wrap-up read unfilled."""
    body = _body([VERIFIED_AT, "One summary line."])
    rollup = [
        {
            "name": "lint <!-- forge:fill x -->",
            "status": "COMPLETED",
            "conclusion": "FAILURE",
        }
    ]
    refreshed = mod.refresh_sections(
        body, ci_status=summarize_rollup(rollup), issue_management="Closes #4"
    )
    assert mod.validate_wrapup(refreshed) == []


# ---------------------------------------------------------------------------
# post_gates
# ---------------------------------------------------------------------------


def test_post_gates_head_mismatch_refuses_naming_both_shas() -> None:
    """The wrap-up's verified SHA not prefixing the PR head refuses, naming both."""
    view = {
        "number": 61,
        "headRefOid": "deadbeef1234567890",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    refusals, notes = mod.post_gates(view, "7ab3e4e", behind=0, emergency=False)
    assert any("7ab3e4e" in r and "deadbeef" in r for r in refusals)
    assert notes == []


def test_post_gates_refuses_retarget_or_stale_head() -> None:
    """A wrap-up verified against a base the PR no longer targets refuses.

    Mirrors wrapup_freshness's retarget verdict at the post gate: the posted
    wrap-up would describe a diff against a base the PR does not have.
    """
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "release/14.x",
        "mergeable": "MERGEABLE",
    }
    refusals, _notes = mod.post_gates(
        view, "7ab3e4e", behind=0, emergency=False, verified_base="main"
    )
    assert any(
        "main" in r and "release/14.x" in r and "/forge-pr 61" in r for r in refusals
    )


def test_post_gates_matching_verified_base_passes() -> None:
    """A wrap-up whose verified-base matches the PR's current base adds no refusal."""
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    refusals, _notes = mod.post_gates(
        view, "7ab3e4e", behind=0, emergency=False, verified_base="main"
    )
    assert refusals == []


def test_post_gates_conflicting_refuses_naming_the_remedy() -> None:
    """A CONFLICTING branch refuses, naming forge-update-branch and its `--continue`."""
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "CONFLICTING",
    }
    refusals, _notes = mod.post_gates(view, "7ab3e4e", behind=0, emergency=False)
    assert any(
        "forge-update-branch --base main" in r and "--continue" in r for r in refusals
    )


def test_post_gates_behind_base_refuses() -> None:
    """A branch behind its base refuses, naming the count and the merge."""
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    refusals, _notes = mod.post_gates(view, "7ab3e4e", behind=3, emergency=False)
    assert any(
        "3 commit(s) behind origin/main" in r and "forge-update-branch" in r
        for r in refusals
    )


def test_post_gates_emergency_exempts_the_behind_base_refusal() -> None:
    """An armed emergency may publish while behind base — never while conflicting.

    The exemption is also named as a note (never silent) so a reader sees
    that the behind-base check was skipped on purpose, not overlooked.
    """
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    refusals, notes = mod.post_gates(view, "7ab3e4e", behind=3, emergency=True)
    assert refusals == []
    assert any("behind" in n for n in notes)


def test_post_gates_unknown_mergeability_is_a_note_not_a_refusal() -> None:
    """GitHub not having computed mergeability yet is reported, not refused."""
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "UNKNOWN",
    }
    refusals, notes = mod.post_gates(view, "7ab3e4e", behind=0, emergency=False)
    assert refusals == []
    assert any("UNKNOWN" in n for n in notes)


@pytest.mark.parametrize(
    ("is_draft", "names_draft"), [(True, True), (False, False)], ids=["draft", "ready"]
)
def test_post_gates_all_skipped_rollup_adds_a_note_never_a_refusal(
    *, is_draft: bool, names_draft: bool
) -> None:
    """All-skipped CI adds note; draft cause named only for drafts.

    Args:
        is_draft: Whether the PR is marked as a draft.
        names_draft: Whether the note should mention that it is a draft.
    """
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e1234567890abcdef",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "isDraft": is_draft,
        "statusCheckRollup": [
            {"name": "ci", "status": "COMPLETED", "conclusion": "SKIPPED"}
        ],
    }
    refusals, notes = mod.post_gates(view, "7ab3e4e", behind=0, emergency=False)
    assert refusals == []
    assert len(notes) == 1
    assert "CI has not run" in notes[0]
    assert ("draft" in notes[0]) is names_draft


def test_post_gates_behind_none_is_a_note_not_a_refusal() -> None:
    """An unresolvable base comparison is reported, not refused."""
    view = {
        "number": 61,
        "headRefOid": "7ab3e4e999",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    refusals, notes = mod.post_gates(view, "7ab3e4e", behind=None, emergency=False)
    assert refusals == []
    assert any("skipped" in n for n in notes)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def test_main_validate_prints_each_violation_and_exits_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every violation is printed with the `pr-wrapup:` prefix; exit 2."""
    path = tmp_path / "wrapup.md"
    path.write_text("not a header\n", encoding="utf-8")
    assert mod.main(["validate", str(path)]) == 2
    out = capsys.readouterr().out
    assert "pr-wrapup: " in out
    assert "verified-at" in out


def test_main_validate_reports_a_clean_body_as_valid(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    clean_wrapup_body: str,
) -> None:
    """A clean body prints the `is valid.` confirmation and exits 0."""
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    assert mod.main(["validate", str(path)]) == 0
    assert f"{path} is valid." in capsys.readouterr().out


def test_main_reports_an_unreadable_file_as_exit_two(
    tmp_path: Path,
) -> None:
    """A missing body file is a clean exit 2, not an unhandled exception."""
    missing = tmp_path / "does-not-exist.md"
    assert mod.main(["validate", str(missing)]) == 2


def test_main_post_with_violations_never_calls_post_wrapup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Validation runs before posting — an invalid body never reaches gh."""

    def _fail(*_a: object, **_kw: object) -> int:
        """Fail the test if `post_wrapup` runs for an invalid body.

        Args:
            *_a: Positional arguments (unused).
            **_kw: Keyword arguments (unused).

        Raises:
            AssertionError: Always.
        """
        msg = "must not post an invalid wrap-up"
        raise AssertionError(msg)

    path = tmp_path / "wrapup.md"
    path.write_text("not a header\n", encoding="utf-8")
    monkeypatch.setattr(mod, "post_wrapup", _fail)
    assert mod.main(["post", "--pr", "61", "--body-file", str(path)]) == 2


def _pr_view(**overrides: object) -> dict[str, object]:
    """Build a ``gh pr view --json ...`` payload, overridable per test.

    Args:
        **overrides: Fields to replace on top of a clean, mergeable default.

    Returns:
        The dict ``gh_pr_view`` would return.
    """
    view: dict[str, object] = {
        "number": 61,
        "headRefOid": "7ab3e4e1234567890abcdef1234567890abcdef",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [
            {"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}
        ],
        "body": "Closes #42",
        "title": "Some PR title",
    }
    view.update(overrides)
    return view


def test_main_post_gate_refusal_exits_three_and_never_posts_or_appends(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
) -> None:
    """SCENARIO: the PR head has moved past the wrap-up's verified SHA.

    MOCK SETUP: `gh_pr_view` reports a head that does not prefix-match the
    wrap-up's `verified-at:` SHA; `post_wrapup` and `refresh_state`
    are faked to fail the test if called at all.
    EXPECTED BEHAVIOR: exit 3 (`EXIT_REFUSED`), no post, no continuation append.
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod,
        "gh_pr_view",
        lambda *_a, **_kw: _pr_view(headRefOid="deadbeef0000"),
    )
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))

    def _fail(*_a: object, **_kw: object) -> int:
        """Fail the test if run after a gate refusal.

        Args:
            *_a: Positional arguments (unused).
            **_kw: Keyword arguments (unused).

        Raises:
            AssertionError: Always.
        """
        msg = "must not run after a gate refusal"
        raise AssertionError(msg)

    monkeypatch.setattr(mod, "post_wrapup", _fail)
    monkeypatch.setattr(mod, "refresh_state", _fail)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])
    assert rc == mod.EXIT_REFUSED


def test_main_post_clean_run_writes_refreshed_body_posts_and_appends_continuation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
) -> None:
    """SCENARIO: every gate passes.

    MOCK SETUP: `gh_pr_view` reports a matching head, a mergeable branch, and
    a passing rollup; `fetch_quietly`/`behind_ahead` report the branch even
    with base; `post_wrapup` and `refresh_state` are faked to
    record their calls.
    EXPECTED BEHAVIOR: the file on disk is rewritten with the refreshed body
    (CI Status and Issue Management updated from the PR view), `post_wrapup`
    is called with that exact refreshed body, and the CONTINUATION record is
    appended naming the PR number and title.
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    post_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        mod, "post_wrapup", lambda pr, body: post_calls.append((pr, body)) or 0
    )
    continuation_calls: list[tuple[Path, bool]] = []
    monkeypatch.setattr(
        mod,
        "refresh_state",
        lambda root, *, with_pr: continuation_calls.append((root, with_pr)) or 0,
    )

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    assert rc == 0
    assert len(post_calls) == 1
    posted_pr, posted_body = post_calls[0]
    assert posted_pr == 61
    assert "Closes #42" in posted_body
    assert "✅ passed (1 checks)" in posted_body
    assert path.read_text(encoding="utf-8") == posted_body
    assert continuation_calls == [(tmp_path, True)]


@pytest.mark.parametrize(
    "is_draft",
    [
        pytest.param(True, id="draft_pr_gets_ready_note"),
        pytest.param(False, id="ready_pr_gets_no_note"),
    ],
)
def test_main_post_notes_a_still_draft_pr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clean_wrapup_body: str,
    *,
    is_draft: bool,
) -> None:
    """SCENARIO: a clean post on a PR that is (or is not) still draft.

    MOCK SETUP: as the clean-run test, with `gh_pr_view` reporting `isDraft`.
    EXPECTED BEHAVIOR: exit 0; a draft PR gets a note naming
    `gh pr ready 61` after the post, a ready PR gets none.

    Args:
        is_draft: The `isDraft` value the faked PR view reports; the
            still-draft note must appear exactly when it is true.
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod, "gh_pr_view", lambda *_a, **_kw: _pr_view(isDraft=is_draft)
    )
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    monkeypatch.setattr(mod, "post_wrapup", lambda *_a, **_kw: 0)
    monkeypatch.setattr(mod, "refresh_state", lambda *_a, **_kw: 0)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    out = capsys.readouterr().out
    assert rc == 0
    assert ("is still draft" in out) is is_draft
    assert ("gh pr ready 61" in out) is is_draft


def test_main_post_names_only_the_pr_bodys_closing_refs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_wrapup_body: str
) -> None:
    """SCENARIO: stacked branch; a branch commit closes #701, the PR body #42.

    MOCK SETUP: as the clean-run test, plus `_branch_messages` returning a
    `Closes #701` message — if post still searched commits it would list it.
    EXPECTED BEHAVIOR: the posted body names #42 only (behavior test: forge
    squash-merges, so only the body's keywords close issues).
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    monkeypatch.setattr(mod, "_branch_messages", lambda *_a, **_kw: "Closes #701")
    post_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        mod, "post_wrapup", lambda pr, body: post_calls.append((pr, body)) or 0
    )
    monkeypatch.setattr(mod, "refresh_state", lambda *_a, **_kw: 0)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    assert rc == 0
    assert "Closes #42" in post_calls[0][1]
    assert "#701" not in post_calls[0][1]


def test_main_post_no_continuation_flag_skips_the_append(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
) -> None:
    """``--no-continuation`` still posts but never calls `refresh_state`."""
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    monkeypatch.setattr(mod, "post_wrapup", lambda _pr, _body: 0)

    def _fail(*_a: object, **_kw: object) -> int:
        """Fail the test if the continuation record is appended.

        Args:
            *_a: Positional arguments (unused).
            **_kw: Keyword arguments (unused).

        Raises:
            AssertionError: Always.
        """
        msg = "must not append continuation with --no-continuation"
        raise AssertionError(msg)

    monkeypatch.setattr(mod, "refresh_state", _fail)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path), "--no-continuation"])
    assert rc == 0


def _emergency_body_in_head() -> str:
    """Build a valid wrap-up whose HEAD carries ``wrapup-mode: emergency``.

    Returns:
        A wrap-up text ``_is_emergency_post`` reads the marker from.
    """
    return _body([VERIFIED_AT, "wrapup-mode: emergency", "One summary line."])


def _emergency_body_in_section(*, fenced: bool) -> str:
    """Build a valid wrap-up with the emergency marker inside a section body.

    The marker text sits in a genuine (non-clean) finding — never in the
    head ``_is_emergency_post`` reads — so the body stays a text any
    author could write, fenced-evidence quote included.

    Args:
        fenced: Whether the marker line sits inside a fenced block.

    Returns:
        A wrap-up text carrying the marker outside its head.
    """
    marker = "wrapup-mode: emergency"
    placed = f"```\n{marker}\n```" if fenced else marker
    finding = f"Found: something happened.\n{placed}\nDisposition: nothing further."
    return _body(
        [VERIFIED_AT, "One summary line."], overrides={"Design Check": finding}
    )


@pytest.mark.parametrize(
    ("body", "sentinel_pr", "expect_posted"),
    [
        pytest.param(
            _emergency_body_in_section(fenced=False),
            None,
            False,
            id="marker-in-a-section-body-never-counts",
        ),
        pytest.param(
            _emergency_body_in_section(fenced=True),
            None,
            False,
            id="marker-inside-a-fenced-section-never-counts",
        ),
        pytest.param(
            _emergency_body_in_section(fenced=False),
            61,
            False,
            id="marker-in-a-section-body-with-a-matching-sentinel-still-refuses",
        ),
        pytest.param(
            _emergency_body_in_head(), None, False, id="head-marker-with-no-sentinel"
        ),
        pytest.param(
            _emergency_body_in_head(),
            999,
            False,
            id="head-marker-with-a-sentinel-for-a-different-pr",
        ),
        pytest.param(
            _emergency_body_in_head(),
            61,
            True,
            id="head-marker-with-a-sentinel-for-this-pr",
        ),
    ],
)
def test_main_post_emergency_waiver_needs_head_marker_and_matching_sentinel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    body: str,
    sentinel_pr: int | None,
    *,
    expect_posted: bool,
) -> None:
    """SCENARIO: a branch 3 commits behind base claims the emergency waiver.

    MOCK SETUP: `gh_pr_view` reports a matching head and a MERGEABLE
    branch; `behind_ahead` reports 3 commits behind; when *sentinel_pr* is
    given, a REAL sentinel file (`forge.emergency.write_state`) records it
    — never a patched `read_state`. `post_wrapup` / `refresh_state`
    are faked to record whether they ran. `tmp_path` needs no git init on
    the success path — `_branch_messages` degrades softly, per the
    existing clean-run test.
    EXPECTED BEHAVIOR: the behind-base refusal is waived ONLY when the
    marker sits in the wrap-up's head (never a section body, fenced or
    not) AND a sentinel structurally records this exact PR — every other
    combination refuses with exit 3 and never posts.

    Args:
        body: The wrap-up text under test.
        sentinel_pr: PR number a real sentinel records, or `None` for no
            sentinel at all.
        expect_posted: Whether this combination should succeed and post.
    """
    path = tmp_path / "wrapup.md"
    path.write_text(body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (3, 0))
    if sentinel_pr is not None:
        write_state(
            tmp_path,
            EmergencyState(
                ledger_issue=777,
                reason="prod is down",
                expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                spent=True,
                pr_number=sentinel_pr,
            ),
        )
    post_calls: list[int] = []
    continuation_calls: list[Path] = []
    monkeypatch.setattr(
        mod, "post_wrapup", lambda pr, _body: post_calls.append(pr) or 0
    )
    monkeypatch.setattr(
        mod,
        "refresh_state",
        lambda root, **_kwargs: continuation_calls.append(root) or 0,
    )

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    if expect_posted:
        assert rc == 0
        assert post_calls == [61]
        assert continuation_calls
    else:
        assert rc == mod.EXIT_REFUSED
        assert post_calls == []
        assert continuation_calls == []


def test_main_post_refuses_when_the_refreshed_body_fails_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
) -> None:
    """SCENARIO: `refresh_sections` corrupts an otherwise-valid wrap-up.

    MOCK SETUP: `mod.refresh_sections` is patched to drop the ``## CI
    Status`` section entirely — a refresh-time regression, not an
    authoring mistake; `post_wrapup` is faked to fail the test if called.
    EXPECTED BEHAVIOR: exit 2 (a body defect, distinct from the gate's
    exit 3), no post, and the file on disk is untouched — the write only
    happens after the refreshed body validates.
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    monkeypatch.setattr(
        mod, "refresh_sections", lambda text, **_kw: text.replace("## CI Status", "")
    )

    def _fail(*_args: object, **_kwargs: object) -> int:
        """Fail the test if `post_wrapup` runs for an invalid refreshed body.

        Args:
            *_args: Unused arguments.
            **_kwargs: Unused keyword arguments.
        """
        msg = "must not post an invalid refreshed wrap-up"
        raise AssertionError(msg)

    monkeypatch.setattr(mod, "post_wrapup", _fail)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    assert rc == 2
    assert path.read_text(encoding="utf-8") == clean_wrapup_body


# ---------------------------------------------------------------------------
# main — compose
# ---------------------------------------------------------------------------


def test_main_compose_writes_the_wrapup_file_and_prints_the_slot_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``compose`` in a real (git-initialized) tmp repo, plan supplied via ``--plan``.

    MOCK SETUP: only `repo_root` is patched to the tmp repo — everything
    else (`added_paths`, `run_git`, `resolve_steps`, ...) runs for real
    against the empty tmp repo, degrading harmlessly (no diff, no
    `code_health/` logs yet).
    EXPECTED BEHAVIOR: `code_health/pr_wrapup.md` is written with exactly
    the one remaining `summary` slot, and the CLI reports that count.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 0
    out = capsys.readouterr().out
    assert "1 slot(s) to fill: summary" in out
    assert str(mod.WORD_BUDGET) in out
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "wrapup-mode: light" in written
    # The reasons go to stdout, not into the (word-budgeted) wrap-up.
    assert "small diff" not in written
    assert "pr-wrapup: light-code because: small diff" in out


def test_main_compose_with_a_findings_slot_quotes_the_raised_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A reporter with findings adds a slot, so ``compose`` quotes the raised target.

    MOCK SETUP: real tmp repo, full-mode plan, one design report whose body
    carries a finding (so its section renders as a findings slot).
    EXPECTED BEHAVIOR: the printed target is `word_budget(1)` and says the
    finished wrap-up is measured against it "or lower".
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "full", "reporters": ["design-checker"], "reasons": []})
    )
    report_path = tmp_path / "design.md"
    report_path.write_text("FAIL — one problem\n- finding\n", encoding="utf-8")

    rc = mod.main(
        [
            "compose",
            "--base",
            "HEAD",
            "--plan",
            str(plan_path),
            "--design",
            str(report_path),
        ]
    )

    assert rc == 0
    out = capsys.readouterr().out
    assert "findings: design-checker" in out
    assert f"up to {word_budget(1)} words" in out
    assert "or lower" in out


def test_main_compose_reports_a_compose_error_as_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A full-mode plan with no reporter report files given refuses.

    Missing evidence causes exit 2.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "mode": "full",
                "reporters": [
                    "design-checker",
                    "security-checker",
                    "docs-types-checker",
                ],
                "reasons": [],
            }
        )
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 2
    assert "missing report for required reporter" in capsys.readouterr().out


def test_main_compose_dash_prefixed_base_refuses_and_quarantines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A `--base` value shaped like a flag is refused (exit 2) and quarantines.

    Mirrors `pr_plan.main`'s and `git_utils.fetch_quietly`'s own dash-prefix
    guard: `_cmd_compose` checks `args.base` first, but still resolves
    `repo_root()` so a previous wrap-up can be parked as
    `pr_wrapup.stale.md` (#981).

    MOCK SETUP: `repo_root` patched to a real (git-initialized) tmp repo
    holding a pre-existing `code_health/pr_wrapup.md`.
    EXPECTED BEHAVIOR: exit 2, the wrap-up is moved to
    `pr_wrapup.stale.md` with a refusal header, content preserved.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    health = code_health_dir(tmp_path)
    health.mkdir(parents=True, exist_ok=True)
    (health / "pr_wrapup.md").write_text("old wrap-up\n", encoding="utf-8")

    rc = mod.main(["compose", "--base=-evil"])

    assert rc == 2
    assert "invalid --base" in capsys.readouterr().out
    assert not (health / "pr_wrapup.md").exists()
    stale = (health / "pr_wrapup.stale.md").read_text(encoding="utf-8")
    assert stale.startswith("<!-- refused compose at ")
    assert "invalid --base '-evil' -->" in stale.splitlines()[0]
    assert stale.endswith("old wrap-up\n")


def test_main_compose_refusal_quarantines_existing_wrapup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A ComposeError refusal (missing reporter reports) parks the old wrap-up.

    MOCK SETUP: real tmp repo with a pre-existing `code_health/pr_wrapup.md`;
    a full-mode plan with no report files, so `_gather_inputs` raises.
    EXPECTED BEHAVIOR: exit 2, wrap-up moved to `pr_wrapup.stale.md` with the
    refusal header naming the ComposeError reason, original content intact.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    health = code_health_dir(tmp_path)
    health.mkdir(parents=True, exist_ok=True)
    (health / "pr_wrapup.md").write_text("old wrap-up\n", encoding="utf-8")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "mode": "full",
                "reporters": ["design-checker"],
                "reasons": [],
            }
        )
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 2
    assert "missing report for required reporter" in capsys.readouterr().out
    assert not (health / "pr_wrapup.md").exists()
    stale = (health / "pr_wrapup.stale.md").read_text(encoding="utf-8")
    assert stale.startswith("<!-- refused compose at ")
    assert "missing report for required reporter" in stale.splitlines()[0]
    assert stale.endswith("old wrap-up\n")


def test_main_compose_refusal_without_existing_wrapup_creates_no_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal with no previous wrap-up leaves no `.stale.md` behind.

    MOCK SETUP: real tmp repo, no `code_health/` content, full-mode plan
    with a missing report.
    EXPECTED BEHAVIOR: exit 2 and no `pr_wrapup.stale.md` is created.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "full", "reporters": ["design-checker"], "reasons": []})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 2
    capsys.readouterr()
    health = code_health_dir(tmp_path)
    assert not (health / "pr_wrapup.stale.md").exists()
    assert not (health / "pr_wrapup.md").exists()


def test_main_compose_success_deletes_a_leftover_stale_wrapup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A successful compose removes a quarantined `.stale.md` from a prior refusal.

    MOCK SETUP: real tmp repo with a leftover `code_health/pr_wrapup.stale.md`
    and a light-code plan (writes the wrap-up, exit 0).
    EXPECTED BEHAVIOR: `pr_wrapup.md` written, `pr_wrapup.stale.md` deleted.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    health = code_health_dir(tmp_path)
    health.mkdir(parents=True, exist_ok=True)
    (health / "pr_wrapup.stale.md").write_text("stale\n", encoding="utf-8")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 0
    capsys.readouterr()
    assert (health / "pr_wrapup.md").exists()
    assert not (health / "pr_wrapup.stale.md").exists()


def test_main_compose_armed_emergency_skips_reporters_and_sets_wrapup_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: a real armed `forge-emergency` sentinel exists in the repo.

    MOCK SETUP: none — `forge.emergency.write_state` writes a real,
    currently-armed sentinel (not spent, expiry an hour out); `_gather_inputs`
    reads it through the real `armed_state`, never a patched one.
    EXPECTED BEHAVIOR: the written wrap-up carries `wrapup-mode: emergency`
    and every reporter section reads `SKIPPED (emergency: ledger #<N>)`.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    write_state(
        tmp_path,
        EmergencyState(
            ledger_issue=777,
            reason="prod is down",
            expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        ),
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"mode": "full", "reporters": [], "reasons": []}))

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "wrapup-mode: emergency" in written
    assert written.count("SKIPPED (emergency: ledger #777)") == 3


def test_main_compose_delta_mode_renders_prior_sha_rollup_and_checked_issue_management(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `compose --pr N` with a delta-mode plan (reporters unchanged).

    MOCK SETUP: `mod.gh_pr_view` returns a PR view carrying a closing
    keyword and a passing rollup; `mod.wrapup_freshness` returns the prior
    wrap-up's `verified-at:` SHA — the two real `gh` seams `_gather_inputs`
    reaches in delta mode.
    EXPECTED BEHAVIOR: every reporter section renders compose's mechanical
    delta line naming the prior SHA, CI Status carries the rollup summary,
    and Issue Management carries no "provisional" suffix
    — the PR body was read (`pr_body_checked=True`).
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod,
        "gh_pr_view",
        lambda *_a, **_kw: {
            "body": "Closes #99",
            "statusCheckRollup": [
                {"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}
            ],
        },
    )
    monkeypatch.setattr(
        mod,
        "wrapup_freshness",
        lambda _pr: WrapupFreshness(fresh=True, latest_verified_at="abc1234"),
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"mode": "delta", "reporters": [], "reasons": []}))

    rc = mod.main(["compose", "--base", "HEAD", "--pr", "61", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert written.count("NOT RE-RUN (delta)") == 3
    assert "abc1234" in written
    assert "✅ passed (1 checks)" in written
    assert "Closes #99" in written
    assert "provisional" not in written


def test_main_compose_names_an_issue_the_body_closes_inside_a_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: the PR body closes one issue on a bare line and one mid-sentence.

    MOCK SETUP: `mod.gh_pr_view` returns that body and a passing rollup;
    `mod.wrapup_freshness` returns a prior SHA so delta mode needs no
    reporters.
    EXPECTED BEHAVIOR: Issue Management lists the bare-line issue and
    names the mid-sentence one as also closed — the body is wired through
    compose to the renderer.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod,
        "gh_pr_view",
        lambda *_a, **_kw: {
            "body": "Closes #508\n\nThis also closes #504's doctor half.\n",
            "statusCheckRollup": [
                {"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}
            ],
        },
    )
    monkeypatch.setattr(
        mod,
        "wrapup_freshness",
        lambda _pr: WrapupFreshness(fresh=True, latest_verified_at="abc1234"),
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({"mode": "delta", "reporters": [], "reasons": []}))

    rc = mod.main(["compose", "--base", "HEAD", "--pr", "61", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert (
        "Closes #508 — GitHub would also close (on merge into the default branch): #504"
    ) in written


def test_main_compose_draft_pr_with_only_skipped_checks_renders_draft_wording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `compose --pr N` on a draft whose workflows skipped every job.

    MOCK SETUP: `mod.gh_pr_view` returns `isDraft: True` and one skipped
    check; the light-code plan needs no reporter reports.
    EXPECTED BEHAVIOR: CI Status says CI did not run and names the draft,
    and never claims a pass.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod,
        "gh_pr_view",
        lambda *_a, **_kw: {
            "body": "Closes #7",
            "isDraft": True,
            "statusCheckRollup": [
                {"name": "ci", "status": "COMPLETED", "conclusion": "SKIPPED"}
            ],
        },
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--pr", "61", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "CI not run" in written
    assert "(draft PR)" in written
    assert "✅ passed" not in written


def _commit_closing(repo: Path, message: str) -> None:
    """Add one commit on top of the initial one, carrying *message*.

    Args:
        repo: Initialized repo whose ``HEAD~1`` is then the compose base.
        message: The commit message.
    """
    # Seed the file first so the base..HEAD diff modifies rather than adds
    # it: an added file would demand a prior-art report from compose.
    (repo / "f.txt").write_text("seed", encoding="utf-8")
    commit_all(repo, "seed")
    (repo / "f.txt").write_text("x", encoding="utf-8")
    commit_all(repo, message)


def test_main_compose_with_a_pr_body_ignores_closing_keywords_in_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: stacked branch; the parent's commit closes #701, the PR body #696.

    MOCK SETUP: real git repo with a `Closes #701` commit past the base;
    `mod.gh_pr_view` returns a body closing #696.
    EXPECTED BEHAVIOR: Issue Management names only #696 — forge squash-merges,
    so only the body's keywords close anything (behavior test).
    """
    init_git_repo(tmp_path)
    _commit_closing(tmp_path, "feat: parent work\n\nCloses #701")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        mod,
        "gh_pr_view",
        lambda *_a, **_kw: {"body": "Closes #696", "statusCheckRollup": []},
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": []})
    )

    rc = mod.main(
        ["compose", "--base", "HEAD~1", "--pr", "61", "--plan", str(plan_path)]
    )

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "Closes #696" in written
    assert "#701" not in written


def test_main_compose_without_a_pr_keeps_commit_refs_marked_provisional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `compose` before any PR exists.

    MOCK SETUP: real git repo with a `Closes #701` commit past the base; no
    `--pr`, so `gh_pr_view` is never consulted.
    EXPECTED BEHAVIOR: the commit's ref is listed, marked provisional because
    no PR exists yet (behavior test).
    """
    init_git_repo(tmp_path)
    _commit_closing(tmp_path, "feat: work\n\nCloses #701")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": []})
    )

    rc = mod.main(["compose", "--base", "HEAD~1", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "Closes #701 — provisional" in written
    assert "because no PR exists yet" in written


def test_main_compose_pr_view_unavailable_reports_unknown_ci_and_unsearched_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `compose --pr N` when `gh` cannot read the PR at all.

    MOCK SETUP: `mod.gh_pr_view` returns `None` (gh failure, missing auth,
    or an unknown PR) — the light-code plan needs no reporter reports, so
    this isolates `_ci_status` / `render_issue_management`'s degrade path.
    EXPECTED BEHAVIOR: CI Status reads `unknown — could not read PR #61`
    (never the "pending" wording reserved for a PR that does not exist
    yet), and Issue Management carries the "provisional" suffix naming that
    the PR body could not be read
    suffix — the closing-keyword search fell back to commit messages alone.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: None)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--pr", "61", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "unknown — could not read PR #61" in written
    assert "provisional: read from the branch's commit messages" in written
    assert "because the PR body could not be read" in written


def test_main_compose_pr_view_without_rollup_reports_no_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: `compose --pr N` reads a PR whose checks haven't started yet.

    MOCK SETUP: `mod.gh_pr_view` returns a readable view carrying no
    `statusCheckRollup` key at all — isolates `_ci_status`'s "no checks
    reported" fallback from its `view is None` branch, covered by the
    sibling test above.
    EXPECTED BEHAVIOR: CI Status reads `no checks reported` — distinct
    from both the "pending" wording (no PR yet) and the "unknown" wording
    (PR unreadable): here the PR IS readable, it just has no rollup.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: {"body": "Closes #7"})
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--pr", "61", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "no checks reported" in written


@pytest.mark.parametrize("passed", [False, True])
def test_main_compose_light_regen_gates_or_fences_the_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    passed: bool,
) -> None:
    """SCENARIO: light-regen mode runs the provenance gates.

    MOCK SETUP: `mod.run_gate_evidence` is patched to return a fixed
    `(passed, block)` pair — the real gate subprocess is `run_gate_evidence`'s
    own seam (`tests/test_git_utils.py`), not `_gather_inputs`'s.
    EXPECTED BEHAVIOR: a failing gate refuses composing (exit 2, naming the
    refusal); a passing gate carries the evidence fence into the
    Documentation Check section.

    Args:
        passed: Whether the mocked gate evidence check passes.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    block = "## Provenance gates\n\nProvenance gates pass.\n\n```\nstep output\n```\n"
    monkeypatch.setattr(mod, "run_gate_evidence", lambda *_a, **_kw: (passed, block))
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-regen", "reporters": [], "reasons": []})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    if not passed:
        assert rc == 2
        assert "light-regen provenance gates failed" in capsys.readouterr().out
    else:
        assert rc == 0
        written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(
            encoding="utf-8"
        )
        start = written.index("## Documentation Check")
        end = written.index("## Issue Management")
        doc_section = written[start:end]
        assert "```\nstep output\n```" in doc_section


def test_main_compose_code_quality_overrides_unstamped_environment_step_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SCENARIO: an unstamped environment-step log sits next to a clean PASS row.

    MOCK SETUP: none — `_code_quality` reads the real `code_health/` files
    and calls the real `precommit.freshness_verdicts` for the tmp repo,
    where `env_sync` is a default-on step with `StepDef.checks_files=False`.
    EXPECTED BEHAVIOR: `freshness_verdicts` overrides `env_sync`'s freshness
    verdict to `n/a` before `_code_quality` renders, so an unstamped
    `env_sync.log` never turns a passing row into a "not verified at this
    tree" warning — an environment step judges the machine, not the tree,
    so its own log is never expected to carry a tree stamp.
    """
    init_git_repo(tmp_path)
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    health = code_health_dir(tmp_path)
    health.mkdir(exist_ok=True)
    (health / "precommit_timing.log").write_text(
        "# produced-at: tree=unknown head=abc1234 2026-01-01T00:00:00+00:00\n"
        "forge-precommit per-step timing (newest run overwrites)\n\n"
        f"{'env_sync':<28} {1.0:>7.1f}s  PASS\n\n"
        f"{'total':<28} {1.0:>7.1f}s\n",
        encoding="utf-8",
    )
    (health / "env_sync.log").write_text("env_sync: ok\n", encoding="utf-8")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps({"mode": "light-code", "reporters": [], "reasons": ["small diff"]})
    )

    rc = mod.main(["compose", "--base", "HEAD", "--plan", str(plan_path)])

    assert rc == 0
    written = (code_health_dir(tmp_path) / "pr_wrapup.md").read_text(encoding="utf-8")
    assert "not verified at this tree: env_sync" not in written


# ---------------------------------------------------------------------------
# follow-ups: FOLLOW_UP_RE / follow_up_refs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("deferred to #12", ["12"]),
        ("filed as #12", ["12"]),
        ("Deferred to #5", ["5"]),
        ("FILED AS #6", ["6"]),
        ("deferred to a later PR", []),
        ("deferred to PR #12", []),
        ("filed as issue #12", []),
        ("defered to #12", []),
        ("filed as #12345678", []),
        ("redeferred to #3", []),
        ("undeferred to #3", []),
    ],
)
def test_follow_up_re_matches_only_the_two_exact_forms(
    line: str, expected: list[str]
) -> None:
    """Behavior: only `deferred to #N` / `filed as #N` name a follow-up issue.

    Args:
        line: Disposition text.
        expected: Issue numbers the pattern must capture.
    """
    assert FOLLOW_UP_RE.findall(line) == expected


def test_follow_up_refs_counts_reporter_sections_only_in_order_without_duplicates() -> (
    None
):
    """Behavior: fenced and non-reporter text is ignored; order is first-seen."""
    text = (
        f"{VERIFIED_AT}\n\n"
        "## Design Check\n- finding A — deferred to #30\n"
        "```\nfiled as #99\n```\n\n"
        "## Security Review\n- finding B — filed as #20\n- finding C — filed as #30\n\n"
        "## Code Quality\ndeferred to #77\n"
    )

    assert mod.follow_up_refs(text) == [30, 20]


def test_follow_up_refs_without_reporter_sections_is_empty() -> None:
    """Behavior: a wrap-up without reporter sections yields no refs, not an error."""
    assert mod.follow_up_refs("## Code Quality\nfiled as #5\n") == []


def test_main_post_carries_the_findings_follow_ups_into_issue_management(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SCENARIO: an authored finding says it was filed as #9.

    MOCK SETUP: as the clean-run post test (fake `gh_pr_view`, fetch,
    behind_ahead, `post_wrapup`, `refresh_state`).
    EXPECTED BEHAVIOR: the posted wrap-up's Issue Management carries the
    `Follow-ups: #9` line next to the closing keyword, and the CLI prints
    `follow-ups: #9` once the post succeeded.
    """
    body = clean_wrapup_body.replace(
        "## Design Check\nPASS — no issues.",
        "## Design Check\n- naming drift — Filed as #9",
    )
    path = tmp_path / "wrapup.md"
    path.write_text(body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    post_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        mod, "post_wrapup", lambda pr, text: post_calls.append((pr, text)) or 0
    )
    monkeypatch.setattr(mod, "refresh_state", lambda *_a, **_kw: 0)

    rc = mod.main(["post", "--pr", "61", "--body-file", str(path)])

    assert rc == 0
    assert "Closes #42\nFollow-ups: #9" in post_calls[0][1]
    assert "follow-ups: #9" in capsys.readouterr().out.splitlines()


def test_main_post_without_follow_ups_prints_no_follow_ups_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_wrapup_body: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SCENARIO: a clean wrap-up whose findings name no issue is posted.

    MOCK SETUP: as the follow-ups post test above.
    EXPECTED BEHAVIOR: neither a `Follow-ups:` line in the post nor a
    `follow-ups:` line on stdout — no line claims a checked "none".
    """
    path = tmp_path / "wrapup.md"
    path.write_text(clean_wrapup_body, encoding="utf-8")
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "gh_pr_view", lambda *_a, **_kw: _pr_view())
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_kw: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_kw: (0, 1))
    post_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        mod, "post_wrapup", lambda pr, text: post_calls.append((pr, text)) or 0
    )
    monkeypatch.setattr(mod, "refresh_state", lambda *_a, **_kw: 0)

    assert mod.main(["post", "--pr", "61", "--body-file", str(path)]) == 0
    assert "Follow-ups:" not in post_calls[0][1]
    assert "follow-ups:" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# wrapup_names_head — shared wrap-up/HEAD check (hoisted from pr_create, #1026)
# ---------------------------------------------------------------------------


def test_wrapup_names_head_matches_short_header_sha() -> None:
    """A header ``verified-at:`` with the short SHA matches the full HEAD."""
    text = "verified-at: abc1234\n\n## Design Check\npass\n"
    assert mod.wrapup_names_head(text, "abc1234567890abcdef") is True


def test_wrapup_names_head_full_sha_in_header() -> None:
    """A full SHA in the header matches a full HEAD."""
    head = "abc1234567890abcdef" * 2
    assert mod.wrapup_names_head(f"verified-at: {head}\n", head) is True


def test_wrapup_names_head_ignores_stamps_below_header() -> None:
    """An older verified-at quoted in the body never verifies a different HEAD."""
    text = "verified-at: abc1234\n\nbody quotes verified-at: deadbee here\n"
    assert mod.wrapup_names_head(text, "deadbee99") is False


def test_wrapup_names_head_mismatch() -> None:
    """A header naming another commit does not match."""
    assert mod.wrapup_names_head("verified-at: abc1234\n", "def4567890") is False


def test_code_quality_leads_with_plain_verdict_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SCENARIO: `_code_quality` at a tree whose pre-commit verdict is PASS.

    The wrap-up is the merge-readiness report, so the verdict must lead in
    plain words (#1267): `verified: PASS at <sha>`, never an emoji-only group.
    EXPECTED BEHAVIOR: first words of the rendered line are `verified: PASS at`.
    """
    monkeypatch.setattr(mod, "verdict", lambda _root: (True, []))
    monkeypatch.setattr(mod, "run_git", lambda *_a, **_k: "abc1234\n", raising=False)
    (tmp_path / "code_health").mkdir()
    line = mod._code_quality(tmp_path)
    assert line.startswith("verified: PASS at abc1234")


def test_code_quality_leads_with_not_verified_when_verdict_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SCENARIO: verdict fails; the wrap-up must say NOT VERIFIED in words.

    EXPECTED BEHAVIOR: line starts with `NOT VERIFIED at`, naming the failing steps.
    """
    monkeypatch.setattr(mod, "verdict", lambda _root: (False, ["verdict: FAIL — ruff"]))
    monkeypatch.setattr(mod, "run_git", lambda *_a, **_k: "abc1234\n", raising=False)
    (tmp_path / "code_health").mkdir()
    line = mod._code_quality(tmp_path)
    assert line.startswith("NOT VERIFIED at abc1234")
    assert "ruff" in line


def test_gate_post_refuses_when_precommit_verdict_not_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SCENARIO: wrap-up names HEAD correctly, but the tree's verdict is not PASS.

    Fail closed on evidence (#1267): a wrap-up must not be posted as verified
    when forge-precommit does not pass at the named tree.
    EXPECTED BEHAVIOR: _gate_post returns a refusal naming the verdict.
    """
    monkeypatch.setattr(mod, "verdict", lambda _root: (False, ["verdict: FAIL — ruff"]))
    monkeypatch.setattr(mod, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "fetch_quietly", lambda *_a, **_k: True)
    monkeypatch.setattr(mod, "behind_ahead", lambda *_a, **_k: (0, 0))
    monkeypatch.setattr(mod, "_is_emergency_post", lambda *_a, **_k: False)
    view = {
        "number": 61,
        "headRefOid": "abc1234def5678",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
    }
    text = "verified-at: abc1234def5678\nverified-base: main\n"
    refusals = mod._gate_post(tmp_path, view, text, 61)
    assert any("not PASS" in r for r in refusals)


def test_validate_warns_on_unverified_code_quality(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SCENARIO: validate a wrap-up whose Code Quality says NOT VERIFIED.

    Validate warns, never refuses (#1267): the refusal belongs to post.
    EXPECTED BEHAVIOR: a warning is logged naming the unverified verdict.
    """
    text = "verified-at: abc1234\n\n## Code Quality\n\nNOT VERIFIED at abc1234 — ruff\n"
    with caplog.at_level(logging.WARNING, logger="forge.pr_wrapup"):
        mod.validate_wrapup(text)
    assert any("unverified" in r.message for r in caplog.records)
