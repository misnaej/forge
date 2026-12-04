# Base-sync gate and stacked PRs

The rule: a PR that is behind — or in conflict with — its base branch
is **not ready to finalize**. A green CI run on a stale base does not
mean the PR merges cleanly now. Check before reviewing, never silently
merge — and `forge-pr-create` repeats the check at publication, refusing
a branch behind or conflicting with its base. Policy: [FOUNDATION
§6](../FOUNDATION.md#6-git--pr-workflow) ("PR finalization" — the
gates that refuse). This page holds the `/forge-pr` Step 0.5
mechanics.

## The check

`<base>` is `[tool.forge].base_branch` when set, else the repo default
branch.

- **PR exists** (`gh`-based):
  ```bash
  git fetch origin --quiet
  gh pr view <PR#> --json baseRefName,mergeable,mergeStateStatus \
    --jq '{base: .baseRefName, mergeable, state: .mergeStateStatus}'
  git rev-list --left-right --count "origin/<base>...HEAD"   # left = behind
  ```
- **No PR yet** (git-only — nothing for `gh` to inspect):
  ```bash
  git fetch origin --quiet
  git rev-list --left-right --count "origin/<base>...HEAD"   # left = behind
  git merge-tree --write-tree "origin/<base>" HEAD >/dev/null \
    || echo CONFLICTING
  ```

## Verdicts

- **`mergeable: CONFLICTING`** → do not finalize yet. Run
  `forge-update-branch --base <base>` (it resolves generated artifacts
  and files the branch already holds). Exit 3 → spawn
  `forge:merge-resolver` for the listed files, which finishes with
  `--continue`; then re-run the check.
- **Behind but clean** (left count > 0, not conflicting) → run
  `forge-update-branch --base <base>` (commits the merge locally),
  push via `forge-commit --push-only`, and proceed saying what was
  done — no confirmation needed. It refreshes the branch so
  verification reflects the real merge result and re-triggers CI.
- **Up to date, `MERGEABLE`** → proceed to verification.

Merging the base re-triggers CI; do not wait for it — the wrap-up never
blocks on CI and states CI's status plainly.

## Stacked PRs

A PR whose base is another open PR's branch:

- `CONFLICTING` against the unmerged parent is the **expected steady
  state** — the §6 monitor does not alert on it for stack members, and
  a child's CI failures are marked as run against the unmerged parent.
- `forge-pr-watch stack` lists the open stack in dependency order with
  each PR's base, mergeability, freshness and monitor state.
- Wrap-up freshness is base-aware: the wrap-up records `verified-base:`
  next to `verified-at:`; when GitHub retargets the child after the
  parent merges, `forge-pr-plan --freshness` reports `fresh: false`
  naming the old and new base — refresh via `/pr <N>` delta.
- A stacked branch's first commit, before its PR exists, takes
  `forge-commit --base origin/<parent-branch>` so the fragment gate
  resolves against the parent.

## Stranded-changelog check

Single-track repos with a root `CHANGELOG.md`: a release tag cut while
the PR was open leaves its entries under an already-released heading —
nothing conflicts, so neither git nor the checks above notice. After
the fetch, run `forge-precommit --only changelog_version` (self-skips
where the convention doesn't apply). A `stranded` finding →
`forge-changelog restrand` (mechanical — moves this PR's entries under
the next open `## vX.Y.Z` heading and stages the result; `--bump
minor|major` when the change deserves more than a patch slot), commit,
and re-run the gate.
