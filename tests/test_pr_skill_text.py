"""Pin the shipped ``/pr`` skill text for the pr-escapes fixes.

#1162: Step 3's doc-sync list names ``docs/intake/``, so an intake record
written during the flow is staged with the PR that produced it.
#846: Step 3.95 treats ANY draft PR — opened in this run or an earlier
one — as a decision point, readied via ``forge-pr-ready`` unless the user
re-confirms draft in this run.
"""

from __future__ import annotations

from pathlib import Path


SKILL = (
    Path(__file__).parents[1] / "src" / "forge" / "data" / "skills" / "pr" / "SKILL.md"
)


def _skill_text() -> str:
    """Return the shipped skill's text.

    Returns:
        The SKILL.md content.
    """
    return SKILL.read_text(encoding="utf-8")


def test_step_3_sync_list_names_docs_intake() -> None:
    """#1162: Step 3 names ``docs/intake/`` among the documents to sync."""
    text = _skill_text()
    step3 = text.split("## Step 3:", 1)[1].split("## Step 3.5", 1)[0]
    assert "`docs/intake/`" in step3


def test_step_395_treats_any_draft_as_a_decision_point() -> None:
    """#846: Step 3.95 covers drafts from earlier runs, not only Step 0's."""
    text = _skill_text()
    step395 = " ".join(
        text.split("## Step 3.95:", 1)[1].split("## Step 4", 1)[0].split()
    )
    assert "opened in this run or an earlier one" in step395
    assert "forge-pr-ready <PR#>" in step395
    assert "re-confirms keeping it draft in this run" in step395
