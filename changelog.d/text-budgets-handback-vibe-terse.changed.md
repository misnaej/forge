bump: minor

- Cap subagent hand-back reports at 300 words (summary + pointer to a `code_health/` artifact), stated in the agent template and judged warn/refuse by `forge-agent-profile`'s `long-report-*` flags
- Auto-inject the terse instruction once per Vibe main session via the existing `post_agent` `vibe_session_start.sh` hook; `/stop terse` turns it off
