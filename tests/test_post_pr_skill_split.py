"""Migration test: post-PR cleanup steps live in post-pr, not in next.

Pins the split from issue #1216: /forge-post-pr owns merged-PR cleanup
(pr-watch digest, metrics record, branch pruning, post-pr triage);
/forge-next owns task selection and must not carry those steps.
"""

from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS = REPO_ROOT / "skills"

POST_PR = (SKILLS / "post-pr" / "SKILL.md").read_text(encoding="utf-8")
NEXT = (SKILLS / "next" / "SKILL.md").read_text(encoding="utf-8")


def test_post_pr_skill_exists_and_is_user_invocable() -> None:
    """The new skill has valid frontmatter with user-invocable: true."""
    assert POST_PR.startswith("---\n")
    assert "name: post-pr" in POST_PR
    assert "user-invocable: true" in POST_PR


def test_post_pr_owns_digest_read() -> None:
    """forge-pr-watch digest lives in post-pr, not next."""
    assert "forge-pr-watch digest" in POST_PR
    assert "forge-pr-watch digest" not in NEXT


def test_post_pr_owns_metrics_record() -> None:
    """forge-metrics record lives in post-pr, not next."""
    assert "forge-metrics record" in POST_PR
    assert "forge-metrics record" not in NEXT


def test_post_pr_owns_branch_pruning() -> None:
    """Operational remote-prune step lives in post-pr, not in next's Phase 1."""
    assert "forge-next-prep --prune-remote" in POST_PR
    # next/SKILL.md may mention it in hard rules, but not as an operational step
    phase1 = NEXT.split("## Phase 1")[1].split("## Phase 2")[0]
    assert "forge-next-prep --prune-remote" not in phase1


def test_post_pr_owns_post_pr_triage() -> None:
    """issue-triage post-pr mode is delegated from post-pr, not next."""
    assert "`post-pr` mode" in POST_PR
    assert "`post-pr` mode" not in NEXT


def test_next_points_to_post_pr() -> None:
    """next/SKILL.md tells post-merge sessions to use /forge-post-pr."""
    assert "/forge-post-pr" in NEXT
