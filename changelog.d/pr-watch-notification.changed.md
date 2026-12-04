bump: minor

- `/forge-pr` Step 7 states the watch rule: a terminal `forge-pr-watch` job is the delivery, reported in the next reply before any other action; exit 0 = first watched event, not a failure
- `/forge-sentinel` keeps only a one-line pointer to `/forge-pr` Step 7, no restated rule
- New opt-in `agent_word_cap` pre-commit step fails locally when any agent/skill doc exceeds the 1500-word hard cap, so an over-cap doc never reaches CI
- `forge-pr-watch await` no longer exits on new comments — they are logged and surfaced by `digest`, but only merged/closed, CI failure or CONFLICTING end the wait
