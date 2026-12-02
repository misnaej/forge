bump: minor

- The Backlog Index orders each tier by filing date, as required
- Ordering by last activity ranked issues by when they were last triaged
- **Action:** an Index line now reads `filed:`, not `activity:`
- `track-order --with-untracked` ranks untracked issues as groups of one
- A waiting, blocked or PR-covered subject is in-flight, never ranked
- The triage `recommend-next` mode reads that order instead of deriving one
- **Action:** `quick-win` and assignee no longer rank it; they are context
