"""Forge-local needs-forge-report gate — print-only candidate listing.

Forge-only policy must not ship: the ``needs-forge-report`` label and the
report-to-forge filing marker are forge-repo conventions (the wrapper
``.claude/agents/issue-triage-forge.md`` creates the label; it never
enters ``CANONICAL_LABELS``), so this command lives in ``dev/`` and is
invoked only from that wrapper. Print-only by design: applying the label
is a mutation that stays with the triage agent (FOUNDATION §2/§7).

The gate order is the wrapper's rule, made mechanical after the
2026-11-24 incident mislabelled 32 issues (#1083): author check first,
unknown skips, marker test last. The marker prefix literal is owned by
``skills/report-to-forge/SKILL.md`` Step 6 — keep the two in sync.

Run from the repo root with the dev env active::

    python dev/forge_report_gate.py

Exit codes: 0 no candidates, 1 candidates listed, 2 any read unknown.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Final

from forge.plan_staleness import WriterCheck
from forge.plan_staleness_gh import GhSource

if TYPE_CHECKING:
    from forge.plan_staleness import GitHubSource

#: Filing-marker prefix; owner: skills/report-to-forge/SKILL.md Step 6.
MARKER_PREFIX: Final[str] = "<!-- forge:report-to-forge v"

#: The forge-local label this gate recommends; never in CANONICAL_LABELS.
GATED_LABEL: Final[str] = "needs-forge-report"


def main(source: GitHubSource | None = None) -> int:
    """List open issues the gate would label, and unreadable ones.

    Args:
        source: GitHub reads; defaults to :class:`GhSource`. Tests inject
            a fake here, as every other CLI main does.

    Returns:
        0 when no issue is a candidate, 1 when candidates are listed,
        2 when any permission or listing read failed (fail closed).
    """
    source = source if source is not None else GhSource()
    issues = source.open_issues()
    if issues is None:
        print("unknown: the open-issue listing could not be read")
        return 2
    is_writer = WriterCheck(source)
    gated: list[int] = []
    unknown: list[int] = []
    for issue in issues:
        if GATED_LABEL in issue.labels:
            continue
        verdict = is_writer(issue.author)
        if verdict is None:
            unknown.append(issue.number)
            continue
        if verdict:
            # Maintainer: STOP — no label, no audit line, nothing posted.
            continue
        has_marker = any(
            line.lstrip().startswith(MARKER_PREFIX)
            for line in issue.body.splitlines()
        )
        if not has_marker:
            gated.append(issue.number)
    for number in gated:
        print(f"gated: #{number}")
    for number in unknown:
        print(f"unknown: #{number}")
    if unknown:
        print("verdict: unknown")
        return 2
    print(f"verdict: {'finding' if gated else 'clean'}")
    return 1 if gated else 0


if __name__ == "__main__":
    sys.exit(main())
