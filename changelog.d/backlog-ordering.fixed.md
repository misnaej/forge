bump: minor

- The Backlog Index orders each tier by filing date, as the rule requires
- Ordering by last activity ranked issues by when they were last triaged
- **Action:** an Index line now reads `filed:`, not `activity:`
- `forge-plan-check track-order --with-untracked` ranks untracked issues too
- A lone issue ranks as a group of one; blocked or PR-covered stays in-flight
- The triage `recommend-next` mode reads that order instead of deriving one
- **Action:** `quick-win` and assignee no longer rank it; they are context
