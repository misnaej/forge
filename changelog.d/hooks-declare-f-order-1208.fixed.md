bump: patch

- `git_anchor.sh` now fail-closes with a single `declare -F parse_command_segment` check right after sourcing `lib/command_utils.sh`, and all guard hooks source the anchor lib directly — a stale lib exits 2 with a BLOCKED message instead of 127 before the first helper call
