bump: patch

- `is_ci()` ignores ambient `CI=true` inside an agent session (`VIBE_SESSION`), so `forge-pr-watch await` waits
- a CI self-skip now records its reason in `code_health/pr_watch_<N>.log` instead of leaving a 0-byte log
- `/pr` Step 7 requires proof of life from an armed watch (process alive, first log line present)
