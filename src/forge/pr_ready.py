"""forge-pr-ready — mark a PR ready only when its verification evidence is posted.

The draft→ready transition is a protocol step, not a free command. A PR
becomes reviewable only after its wrap-up comment names the HEAD it
verified and its squash-merge message is posted; the push gate already
demands the same wrap-up evidence, and this command demands the same pair
before ``gh pr ready`` runs. Under harnesses where hooks are advisory a
raw ``gh pr ready`` bypasses every prose rule — this CLI is the gate that
still runs, mirroring ``forge-pr-create`` for publication.

Usage:

- ``forge-pr-ready <N>``
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys

from forge.gh_comments import SQUASH_MARKER, WRAPUP_MARKER, list_marker_comments
from forge.git_utils import configure_cli_logging, repo_root, run_git
from forge.pr_wrapup import wrapup_names_head


configure_cli_logging()
logger = logging.getLogger(__name__)


def _head_sha(root: object) -> str | None:
    """Return the checkout's full HEAD sha, or ``None`` outside a checkout.

    Args:
        root: Checkout to read HEAD from.

    Returns:
        The full sha, or ``None``.
    """
    head = run_git("rev-parse", "HEAD", cwd=root, check=False).strip()  # type: ignore[arg-type]
    return head or None


def _gate(pr_number: int, head: str) -> str | None:
    """Return why readying PR *pr_number* is refused, or ``None`` when allowed.

    Requires a wrap-up comment (WRAPUP_MARKER) whose ``verified-at:`` names
    *head*, and a squash-merge comment (SQUASH_MARKER). A listing that
    cannot be read is a refusal, not a pass: "could not look" and "none
    posted yet" demand different behaviour, and only the second is a
    missing-evidence refusal.

    Args:
        pr_number: The pull request number.
        head: The checkout's full HEAD sha the wrap-up must name.

    Returns:
        A refusal reason, or ``None``.
    """
    try:
        wrapups = list_marker_comments(pr_number, WRAPUP_MARKER)
    except Exception:
        logger.warning("wrap-up listing threw; refusing", exc_info=True)
        wrapups = None
    if wrapups is None:
        return (
            f"could not list comments on PR #{pr_number}, so whether a wrap-up "
            "verifies this tree is unknown."
        )
    if not any(
        wrapup_names_head(str(wrapup.get("body", "")), head) for wrapup in wrapups
    ):
        return (
            f"PR #{pr_number} has no wrap-up comment whose verified-at names "
            f"{head[:7]} — post one (`/forge-pr` Step 4) before readying."
        )
    try:
        squash = list_marker_comments(pr_number, SQUASH_MARKER)
    except Exception:
        logger.warning("squash listing threw; refusing", exc_info=True)
        squash = None
    if squash is None:
        return (
            f"could not list comments on PR #{pr_number}, so whether a "
            "squash-merge message is posted is unknown."
        )
    if not squash:
        return (
            f"PR #{pr_number} has no squash-merge comment — post one "
            "(`forge-pr-squash-comment`) before readying."
        )
    return None


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="forge-pr-ready",
        description=(
            "Refuse unless the PR's wrap-up names HEAD and its squash comment "
            "is posted, then run gh pr ready."
        ),
    )
    parser.add_argument("pr", type=int, help="Pull request number to ready.")
    return parser


def main() -> int:
    """Entry point for ``forge-pr-ready``.

    Returns:
        ``0`` when the PR was readied, ``2`` when refused or ``gh`` failed.
    """
    args = _build_parser().parse_args()
    root = repo_root()
    head = _head_sha(root)
    if head is None:
        logger.error(
            "REFUSED: %s is not a git checkout, so no HEAD exists to verify "
            "the wrap-up against.",
            root,
        )
        return 2
    refusal = _gate(args.pr, head)
    if refusal is not None:
        logger.error("REFUSED: %s", refusal)
        return 2
    logger.info(
        "readying PR #%d — wrap-up verifies %s, squash comment posted",
        args.pr,
        head[:7],
    )
    try:
        proc = subprocess.run(["gh", "pr", "ready", str(args.pr)], check=False)
    except OSError:
        logger.exception("REFUSED: could not run gh. Install the GitHub CLI.")
        return 2
    return 0 if proc.returncode == 0 else 2


if __name__ == "__main__":  # pragma: no cover - entry point
    sys.exit(main())
