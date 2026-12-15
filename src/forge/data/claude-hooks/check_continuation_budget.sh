#!/usr/bin/env bash
# PostToolUse(Write|Edit|Bash): after a write to .plan/CONTINUATION.md, print the
# written section's budget check (FOUNDATION §10) so the agent sees the usage
# at the moment it is written. Advisory only — every path exits 0: a blocked
# write of the handoff note is worse than a fat note, so this hook reports,
# never gates. Registered in plugin.json as separate "Write"/"Edit" matcher
# groups (a combined "Write|Edit" matcher would be misread as an agent regex
# by gen_vibe_hooks and mapped to match every post_tool event); on Vibe they
# become post_tool write_file/edit via forge-gen-vibe-hooks. It also rides the
# shared "Bash" group, because the note is just as often rewritten by a shell
# command (heredoc, redirect, sed -i) as by the Write/Edit tools — a harness
# that steers an agent toward shell editing would otherwise skip the check
# entirely, which is the one moment FOUNDATION §10 wants it reported. It joins
# that group rather than adding a second "Bash" one: a roster keys hooks by
# matcher, so a duplicate matcher drops one group's hooks outright.
set -uo pipefail

command -v jq >/dev/null 2>&1 || exit 0
INPUT=$(cat)
# Shared command-parsing lib. Advisory hook: a missing lib exits 0 (report,
# never gate) — a blocked write of the handoff note is worse than a fat note.
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "WARN: command-utils lib missing at $CMD_LIB — skipping budget check." >&2
    exit 0
fi
source "$(dirname "$0")/git_anchor.sh"  # sources lib/command_utils.sh, fail-closed on missing helpers
FILE_PATH=$(jq -r '.tool_input.file_path // empty' <<< "$INPUT")
if [ -n "$FILE_PATH" ]; then
    case "$FILE_PATH" in
        .plan/CONTINUATION.md|*/.plan/CONTINUATION.md) ;;
        *) exit 0 ;;
    esac
else
    # Bash: no file_path to match on, so look for the note in the command.
    COMMAND=$(parse_command_segment)
    case "$COMMAND" in
        *CONTINUATION.md*) ;;
        *) exit 0 ;;
    esac
fi

ROOT=${CLAUDE_PROJECT_DIR:-}
if [ -z "$ROOT" ] || [ ! -e "$ROOT/.git" ]; then
    CWD=$(jq -r '.cwd // "."' <<< "$INPUT")
    ROOT=$(git -C "$CWD" rev-parse --show-toplevel 2>/dev/null) || exit 0
fi
command -v forge-continuation >/dev/null 2>&1 || exit 0

(cd "$ROOT" && forge-continuation check) || true
exit 0
