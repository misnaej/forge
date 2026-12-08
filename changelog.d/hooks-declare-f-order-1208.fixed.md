bump: patch

- Nine claude-hooks now run `declare -F parse_command_segment` immediately after sourcing `lib/command_utils.sh`, so a stale lib exits 2 with a BLOCKED message instead of 127 before any completeness check
