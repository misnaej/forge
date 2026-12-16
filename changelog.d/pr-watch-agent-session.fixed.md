bump: patch

- `is_ci()` no longer reports CI inside an agent session: a session marker (e.g. `VIBE_SESSION`) overrides ambient `CI=true`, so `forge-pr-watch await` actually waits where a human is present
- a CI self-skip now records its reason in `code_health/pr_watch_<N>.log` instead of leaving a 0-byte log
- `/pr` Step 7 requires proof of life from an armed watch (process alive, first log line present)
