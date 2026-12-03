# Emergency PR publication (`forge-emergency`)

The rule: an emergency bypass is **armed only by a human** —
`FORGE_EMERGENCY_ACK=1 forge-emergency start`, the env marker being the
auditable authorization. An agent never arms it on its own judgment,
and it defers ceremony alone: never a FOUNDATION §2 hook, never the
CVE-scan refusal, and of pre-commit only steps that already self-skip
in CI. Policy: [FOUNDATION §6](../FOUNDATION.md#6-git--pr-workflow)
("PR finalization" — the `forge-emergency` paragraph). This page holds
the mechanics `/forge-pr` Step 0.9 points to.

## When armed

`forge-emergency status` reports `ARMED`. Then skip the verification
steps and, in order:

1. `forge-pr-wrapup compose --base origin/<base>` — with emergency
   armed it renders `wrapup-mode: emergency` and the ledger issue in
   place of the reporter sections. Fill the summary slot with what
   ships.
2. Push and run `forge-pr-create`. It claims the one-shot bypass and
   publishes; the bypass is spent only once the PR exists, recording
   the PR number repayment trusts — never a free-text ledger comment.
   A failed publish with no PR hands the bypass back for a retry.
3. If the outcome is reported unclear, follow what it names:
   `forge-emergency record-pr <N>` if the PR exists, otherwise ask the
   human to run `FORGE_EMERGENCY_ACK=1 forge-emergency end --abandon`.
4. Post the wrap-up (`forge-pr-wrapup post --pr <N>`) and a
   title-only squash comment, and spawn the monitor as normal.

## Repayment after delivery

When the emergency PR merges: run the full verification retroactively
(`/pr <N>` against the landed state), post the real wrap-up, then
`forge-emergency end` closes the ledger. The bypass is a loan with a
named due date, not an exemption.
