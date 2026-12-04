bump: minor

- Four shipped skills (`/pr`, `/next`, `/plan-batch`, `/sentinel`) are under the 1500-word HARD ceiling, now test-enforced beside the agent cap; the audit names HARD (fails) vs SOFT (advisory) ceilings
- New `forge-plan-check claim <N> [--post --branch]` subcommand: collision check and claim posting; pickup re-check + claim marker + hard-skip now bind every session, not just `/sentinel`
- FOUNDATION compaction: PR-description/squash mechanics, logging pattern, run-context detail, label schema, extension patterns and cost-ratio detail moved to `forge-docs/` pages and role docs, each with its own ceiling; new pages `pr-emergency.md`, `pr-stacked-and-base-sync.md`, `pr-permissions.md`, `pr-code-review.md`
- Every shipped agent and skill doc carries its hard rules in a block at the top
- `/forge-pr-comments` hard rule: review criticism of a reusable pattern is codified in the rule surface in the same PR (template/skill docs directly; FOUNDATION/CLAUDE.md proposed only)
