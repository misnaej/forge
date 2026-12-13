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

    nothing happened in 20263s (11 window(s) of 1800s)
    nothing happened in 20203s (11 window(s) of 1800s)
    nothing happened in 20229s (11 window(s) of 1800s)

~17 hours of waiting. The PR did not move between any two of them:
`state OPEN`, `mergeable MERGEABLE`, `mergeStateStatus BLOCKED`,
`reviewDecision REVIEW_REQUIRED`, head `96d0670` throughout, comment
count unchanged at 3 (collapsed wrap-up, current wrap-up, squash
message). CI concluded green before the first bound expired.

It could not have moved. Every event the wait watches for — a merge, a
CI failure, a conflict, a review comment — needs either a human or a
push, and the PR was complete and waiting on one required review.

## What it costs

`/forge-pr` Step 7 says a timeout is not an answer and to start the wait
again while the PR is open, because a watch nobody restarts is the
log-only monitor's silence by another route. That is right for a PR that
can still change on its own. For one whose only remaining gate is a
human review it prescribes an unbounded loop: each bound re-invokes the
session to report that nothing happened and re-arm, and the session
cannot tell the difference between "quiet because nothing has happened
yet" and "quiet because nothing can happen without a person".

Three identical reports to the user is where it stops being free. The
fourth re-arm here was made to follow the rule, not because anything
suggested the wait would catch something.

## What would fix it

Unclear, and worth more thought than a guess — recording the shape
rather than proposing the change.

`reviewDecision REVIEW_REQUIRED` with green checks and a clean merge
state is a distinguishable condition: nothing but a person will move it.
A wait could say so on its first bound — "waiting on review, not on
CI" — so the re-arm decision is made against what is actually pending.
Whether it should then keep waiting, hand off to the `digest` catch-up
read at next task start, or wait on a longer window, is the judgment the
rule currently settles one way for every case.
