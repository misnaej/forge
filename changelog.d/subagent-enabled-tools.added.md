bump: minor

- `install-forge-vibe` emits `enabled_tools` in every generated `.vibe/agents/*.toml`, mapped from the agent md's `tools:` frontmatter via a per-harness `tool_name_map` in `agent_harness.py`; an unmappable declared tool fails the install closed (#1084)
- `design-checker` Pre-Write briefing reads `code_health/` logs with the Read tool instead of a dead `cat` (#1084)
