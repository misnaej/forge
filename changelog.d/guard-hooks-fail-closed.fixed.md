bump: patch

- Guard hooks fail closed on a missing `git_anchor.sh`: an explicit readability guard with `exit 2` now sits before the first source, replacing the dead re-check that left the first source exiting non-blockingly
- `block_pr_ready` also guards the `gh api graphql` `markPullRequestReadyForReview` route, so the draft→ready transition cannot be reached via the API
- `check_continuation_budget` fails open (exit 0) on a missing library, matching its advisory header
- `git_anchor.sh` header consumer list regenerated to include `block_pr_ready.sh`, `block_destructive_api.sh`, `block_vibe_config.sh`, `check_continuation_budget.sh`
