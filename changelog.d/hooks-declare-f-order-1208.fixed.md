bump: patch

- Nine claude-hooks now run a one-line `declare -F parse_command_segment` guard immediately after sourcing `lib/command_utils.sh`, so a stale lib exits 2 with a BLOCKED message instead of 127 before the first helper call
