#!/usr/bin/env bash
# PostToolUse(Bash): after a `git push`, say when the PR's posted wrap-up
# no longer describes the branch head.
#
# FOUNDATION §6 — `block_unverified_pr_create` proves the wrap-up at
# publication; every later push can silently outdate it. The push is the
# cause, and it happens in this session, so this is where the reminder
# belongs: it reaches the agent that just pushed, not a background
# monitor that may not be running (the §6 monitor's fifth signal covers
# pushes made elsewhere). A Claude Code hook rather than a git pre-push
# hook because the audience is the agent session — git hooks fire for
# any human terminal too, where "re-run /forge-pr" has no reader.
#
# Read-only: prints one line, never posts the refresh (that is `/forge-pr N`).
# Deliberately no `set -e`: every probe here may legitimately fail (no
# PR, no CLI, gh offline) and none are errors — a post-tool hook must
# never turn a working push into a failed one.
set -uo pipefail

INPUT=$(cat)
# Shared command-parsing lib (fail closed when missing — exit 2 is the
# only block signal in the PreToolUse contract).
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "BLOCKED: command-utils lib missing at $CMD_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
ANCHOR_LIB="$(dirname "$0")/git_anchor.sh"
# Advisory only: without the shared lib there is nothing to locate with,
# and a reminder must never turn into a failure.
[ -r "$ANCHOR_LIB" ] || exit 0
source "$(dirname "$0")/git_anchor.sh"  # sources lib/command_utils.sh, fail-closed on missing helpers
COMMAND=$(parse_command_segment)
[ -n "$COMMAND" ] || exit 0

# Found on the command-positions view: a quoted mention pushed nothing.
command_positions "$COMMAND" | grep -qE "${GIT_ANCHOR}push\b" || exit 0

command -v forge-pr-plan >/dev/null 2>&1 || exit 0

PR_STATE=$(gh pr view --json number,isDraft --jq '"\(.number) \(.isDraft)"' 2>/dev/null)
PR=${PR_STATE%% *}
DRAFT=${PR_STATE#* }
[ -n "$PR" ] || exit 0

# A wrap-up already authored for this HEAD is a refresh in flight
# (`/forge-pr` pushes its fix commits before posting) — no reminder needed.
REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || echo ".")
# Log directory: FORGE_CODE_HEALTH_DIR when set (absolute, or relative to
# the repo root), else <root>/code_health — the same rule as
# forge.git_utils.code_health_dir, so this hook and the Python readers agree.
CH_DIR=${FORGE_CODE_HEALTH_DIR:-code_health}
case "$CH_DIR" in /*) ;; *) CH_DIR="$REPO_ROOT/$CH_DIR" ;; esac
HEAD_SHA=$(git rev-parse HEAD 2>/dev/null || true)
# shellcheck source=wrapup_anchor.sh
source "$(dirname "$0")/wrapup_anchor.sh"
if [ -n "$HEAD_SHA" ] && wrapup_names_head "$CH_DIR/pr_wrapup.md" "$HEAD_SHA"; then
    exit 0
fi

VERDICT=$(forge-pr-plan --freshness --pr "$PR" 2>/dev/null) || exit 0
# `tostring`, not `// "null"`: jq's `//` treats false as falsy, which
# would fold the one verdict this hook exists for into "cannot tell".
FRESH=$(printf '%s' "$VERDICT" | jq -r '.fresh | tostring' 2>/dev/null)
# true = current; null = cannot tell (no gh, no wrap-up yet) — never alert.
[ "$FRESH" = "false" ] || exit 0

AT=$(printf '%s' "$VERDICT" | jq -r '.latest_verified_at // "?"')
HEAD7=$(printf '%s' "$VERDICT" | jq -r '.head_oid // "?"' | cut -c1-7)
MSG="[forge] wrap-up on PR #$PR was verified at $AT but the head is now $HEAD7 — re-run /forge-pr $PR to post a refreshed wrap-up (FOUNDATION §6)."
# The push that outdates a wrap-up is also the moment a rework begins;
# a ready PR should not stay ready through one (FOUNDATION §6).
if [ "$DRAFT" != "true" ]; then
    MSG="$MSG If this push starts a rework (not a review-comment fix), mark the PR draft: gh pr ready $PR --undo."
fi
echo "$MSG"
