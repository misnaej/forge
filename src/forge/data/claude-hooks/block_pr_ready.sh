#!/usr/bin/env bash
# Block agent-initiated `gh pr ready` — the draft→ready transition is a
# protocol step, not a free command. The reverse (`gh pr ready --undo`,
# ready→draft on rework) withdraws a claim and needs no evidence, so it is
# exempt below and routed through `forge-pr-draft`.
#
# A PR becomes ready only after its wrap-up verifies the tree it names and
# its squash-merge message is posted. `forge-pr-ready` enforces both before
# calling `gh pr ready`; a raw call bypasses the check on harnesses where
# hooks are advisory. The push is already gated the same way
# (forge-commit --push-only refuses without a wrap-up naming HEAD).
set -e
INPUT=$(cat)
# Shared command-parsing lib (fail closed when missing — exit 2 is the
# only block signal in the PreToolUse contract).
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "BLOCKED: command-utils lib missing at $CMD_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$(dirname "$0")/git_anchor.sh" || { echo "BLOCKED: guard anchor lib missing — refusing unguarded." >&2; exit 2; }
COMMAND=$(parse_command_segment)
# Anchors + their rationale live in the shared lib (one home for the
# whole git-/gh-guard family).
guard_begin

# `gh pr ready` at a real invocation position (see GH_ANCHOR in
# git_anchor.sh for the exact shape). A plain space ahead of `gh` with
# no separator or wrapper token is NOT an invocation — that lets
# `echo gh pr ready` through, which is harmless (we want to block actual
# transitions, not text mentions of the command). Found on the
# command-positions view (git_anchor.sh), so a quoted mention never fires
# and `bash -c "gh pr ready 1"` does; a help request readies nothing.
CMDPOS=$(command_positions "$COMMAND")
# The reverse transition (ready→draft, `gh pr ready --undo`) withdraws a
# readiness claim and needs no evidence, so it is not caught by a guard
# written for asserting readiness — route it through `forge-pr-draft`.
READY_RE="${GH_ANCHOR}pr[[:space:]]+${GH_OPTS}ready\b"
if echo "$CMDPOS" | grep -qE "$READY_RE" \
    && ! echo "$CMDPOS" | grep -qE "${READY_RE}[[:space:]]+(--undo|--draft)\b" \
    && ! guard_help_only "$CMDPOS" "$READY_RE"; then
    echo "BLOCKED: mark a PR ready with \`forge-pr-ready <N>\`, not a raw \`gh pr ready\`." >&2
    echo "forge-pr-ready refuses unless PR #N carries a wrap-up comment whose verified-at names the current HEAD and a squash-merge comment — the same evidence the push gate demands. Have the user run: ! $COMMAND" >&2
    exit 2
fi

# Direct API route to the same draft→ready transition: the GraphQL
# mutation `markPullRequestReadyForReview`, reachable via `gh api graphql`.
# A query read from a file (`-F query=@q.graphql`), stdin (`--input -`), a
# shell variable or command substitution, or behind a `gh alias` is not
# visible here.
if echo "$CMDPOS" | grep -qE "${GH_ANCHOR}api\b" \
    && command_positions --words --no-redir "$COMMAND" | grep -qE "gh[[:space:]]+${GH_OPTS}api[^|]*graphql[^|]*markPullRequestReadyForReview"; then
    echo "BLOCKED: mark a PR ready with \`forge-pr-ready <N>\`, not a raw API call. Have the user run: ! $COMMAND" >&2
    exit 2
fi

exit 0
