# A wait on a review-gated PR spends full bounds, and the re-arm rule makes it unbounded

- surface: forge-pr-watch
- release: forge 21.1.0.dev3+g96d06704
- seen: 2026-12-03
- branch: feat/backlog-ordering

## Evidence

The bound-spent message and the re-arm loop are
`src/forge/pr_watch.py:_watch_until`, which reopens a window while the PR
is open and exits `EXIT_TIMEOUT` once the total bound is spent. The events
a poll can see come from `src/forge/pr_watch.py:_poll_once`, which reads
`state`, `mergeable`, `headRefOid` and `comments` — no review state.

PR #1207, three consecutive `forge-pr-watch await --pr 1207` runs, each
exiting 3 with the bound spent and nothing seen:

    PR #1207: nothing happened in 20263s (11 window(s) of 1800s); …
    PR #1207: nothing happened in 20203s (11 window(s) of 1800s); …
    PR #1207: nothing happened in 20229s (11 window(s) of 1800s); …

~17 hours of waiting. The PR did not move between any two of them:
`state OPEN`, `mergeable MERGEABLE`, `mergeStateStatus BLOCKED`,
`reviewDecision REVIEW_REQUIRED`, head `96d0670` throughout, comment
count unchanged at 3 (collapsed wrap-up, current wrap-up, squash
message). CI concluded green before the first bound expired.

Every event the wait watches for — merge, CI failure, conflict, review
comment — needs a human or a push. The PR was complete, waiting on one
required review.

## What it costs

`/forge-pr` Step 7: "re-arm when the wait's bound is spent". Right for a
PR that can still change on its own. On one whose only remaining gate is
a human review it is an unbounded loop — each bound re-invokes the
session for a no-op, and the session cannot separate "nothing has
happened yet" from "nothing can happen without a person".

## What would fix it

`reviewDecision REVIEW_REQUIRED` with green checks and a clean merge
state is a distinguishable condition: nothing but a person will move it.
A wait could say so on its first bound — "waiting on review, not on
CI" — so the re-arm decision is made against what is actually pending.
Whether it should then keep waiting, hand off to the `digest` catch-up
read at next task start, or wait on a longer window, is the judgment the
rule currently settles one way for every case.

## Partly addressed

An approving review now ends the wait, so the event a review-gated PR is
waiting for is one the wait can see. Still open: a wait that spends its
bound does not say that only a person can move the PR.
