"""forge-pr-draft — return a ready PR to draft on rework.

The reverse of ``forge-pr-ready``: FOUNDATION §6 mandates that a rework
returns a ready PR to draft. Withdrawing a readiness claim needs no
evidence — the wrap-up named the pre-rework head, which is exactly why
the PR must not read as ready — so unlike ``forge-pr-ready`` this CLI
gates on nothing and simply runs ``gh pr ready --undo``.

Usage:

- ``forge-pr-draft <N>``
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys

from forge.git_utils import configure_cli_logging


configure_cli_logging()
logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="forge-pr-draft",
        description=(
            "Return PR <N> to draft (gh pr ready --undo). No evidence gate: "
            "withdrawing a readiness claim verifies nothing."
        ),
    )
    parser.add_argument("pr", type=int, help="Pull request number to draft.")
    return parser


def main() -> int:
    """Entry point for ``forge-pr-draft``.

    Returns:
        ``0`` when the PR was returned to draft, ``2`` when ``gh`` failed.
    """
    args = _build_parser().parse_args()
    logger.info("returning PR #%d to draft", args.pr)
    try:
        proc = subprocess.run(
            ["gh", "pr", "ready", "--undo", str(args.pr)], check=False
        )
    except OSError:
        logger.exception("could not run gh. Install the GitHub CLI.")
        return 2
    return 0 if proc.returncode == 0 else 2


if __name__ == "__main__":  # pragma: no cover - entry point
    sys.exit(main())
