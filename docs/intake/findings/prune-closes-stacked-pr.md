# forge-next-prep --prune-remote deletes a merged branch without checking for open PRs based on it; GitHub closes those PRs

- surface: forge-next-prep
- release: forge 23.12.2.dev5+g92166299b.d20261223
- seen: 2026-12-23
- branch: fix/vibe-hooks-move-1292

## Evidence

2026-12-23, session on fix/vibe-hooks-move-1292. PR #1295 (base main) merged;
its branch fix/vibe-hooks-agent-name-1292 was the BASE of still-open stacked
PR #1296. Post-merge cleanup ran `forge-next-prep --prune-remote`, which
deleted the merged remote branch. GitHub then CLOSED #1296 (closedAt
2026-12-23T15:08:38Z) instead of retargeting it to main. The prune output
listed "Left remote branches with an open PR: fix/vibe-hooks-move-1292" — it
checks open PRs whose HEAD is a candidate branch, but never checks open PRs
whose BASE is the branch being deleted. The lookup is head-only
(`src/forge/next_prep.py:_gh_prs_for_head`, using `gh pr list --head=...`), and
`src/forge/next_prep.py:_pr_verdict` protects only open PRs on that head.

Recovery cost: raw git push is agent-forbidden, so restoring the deleted base
ref needed a human-run `! git push origin 3c1b5b8:refs/heads/...`; then
`gh pr reopen` + REST PATCH base=main (GraphQL retarget errored twice),
then merging origin/main into the stacked branch (5 conflicted files, all
history-shape artifacts of the squash merge; verified tree-identical to the
pre-merge head). Roughly 30 minutes and one human command for a cleanup step
that should have been a no-op.

## What it costs

A routine post-merge cleanup closes a stacked child PR. Recovery needs a
human command (agent pushes are guard-blocked), a reopen, a base retarget,
and a merge-main-into-child with conflict resolution. Any session that
prunes merged branches while a stack is open hits this.

## What would fix it

`forge-next-prep --prune-remote` should refuse (or warn loudly and skip) any
branch that is the base of an open PR — query open PRs' baseRefName before
deleting, same as it already queries headRefName. Alternatively document that
stacked PRs must be retargeted BEFORE the parent branch is pruned, and have
/forge-post-pr do that retarget as part of cleanup.
