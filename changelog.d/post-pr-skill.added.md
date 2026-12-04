bump: minor

- New `/forge-post-pr` skill owns post-merge cleanup: `forge-pr-watch digest --prune-terminal`, `forge-metrics record --pr`, `forge-next-prep --prune-remote`, `issue-triage post-pr`
- `/forge-next` no longer carries those steps; FOUNDATION §6 now names `/forge-post-pr` as the bounded post-merge form
