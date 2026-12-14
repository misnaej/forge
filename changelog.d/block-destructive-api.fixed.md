bump: patch

- new `block_destructive_api` guard default-denies all destructive GitHub API deletions: any `gh api -X DELETE`, `gh <sub> delete` wrappers, and GraphQL `delete<Mutation>` tokens
- `block_branch_deletion` keeps its protected-branch coverage and message; FOUNDATION §2 and git-safety.md document the new rule
