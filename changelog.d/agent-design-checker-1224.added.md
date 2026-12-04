bump: minor

- New `forge-agent-design-checker` reporter agent applying 10 semantic design rules to agent/skill doc changes
- `forge-audit-agents` now checks `forge:` delegation markers resolve to existing agents
- New `agent_design_check` pre-commit step (opt-in) running delegation-marker resolution on changed agent/skill files
