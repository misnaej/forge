#!/usr/bin/env bash
# Block agent-initiated PR merges.
#
# Merging a PR is high blast radius (puts code on the base branch, bypasses
# further review) and effectively irreversible without force-push to main.
# Agents should never make that call autonomously — the human is in the loop
# at the merge step.
#
# To merge a PR, the user runs the command themselves (the `!` prefix at the
# Claude Code prompt sends the command through the user's shell, bypassing
# agent hooks):
#     ! gh pr merge 9 --squash --delete-branch
set -e
INPUT=$(cat)
# Shared command-parsing lib (fail closed when missing — exit 2 is the
# only block signal in the PreToolUse contract).
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "BLOCKED: command-utils lib missing at $CMD_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$(dirname "$0")/git_anchor.sh"  # sources lib/command_utils.sh, fail-closed on missing helpers
COMMAND=$(parse_command_segment)
# Anchors + their rationale live in the shared lib (one home for the
# whole git-/gh-guard family).
ANCHOR_LIB="$(dirname "$0")/git_anchor.sh"
if [ ! -r "$ANCHOR_LIB" ]; then
    # Fail CLOSED: a missing/unreadable lib (corrupted plugin cache) must
    # block, not silently disarm the guard — only exit 2 blocks in the
    # PreToolUse contract.
    echo "BLOCKED: guard anchor lib missing at $ANCHOR_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$ANCHOR_LIB"
guard_begin

# `gh pr merge` at a real invocation position (see GH_ANCHOR in
# git_anchor.sh for the exact shape). A plain space ahead of `gh` with
# no separator or wrapper token is NOT an invocation — that lets
# `echo gh pr merge` through, which is harmless (we want to block actual
# merges, not text mentions of the command). Found on the
# command-positions view (git_anchor.sh), so a quoted mention never fires
# and `bash -c "gh pr merge 1"` does; a help request merges nothing.
CMDPOS=$(command_positions "$COMMAND")
if echo "$CMDPOS" | grep -qE "${GH_ANCHOR}pr[[:space:]]+${GH_OPTS}merge\b" \
    && ! guard_help_only "$CMDPOS" "${GH_ANCHOR}pr[[:space:]]+${GH_OPTS}merge\b"; then
    echo "BLOCKED: agents must not merge PRs. Merging is the user's call. Have the user run: ! $COMMAND" >&2
    exit 2
fi

# Direct API merges that achieve the same effect: a real `gh api` call,
# whose (often quoted) endpoint or GraphQL query is read from the --words
# view — the REST merge endpoint, or a GraphQL mutation that merges now
# (`mergePullRequest`), on green (`enablePullRequestAutoMerge`, the same
# effect as the blocked `gh pr merge --auto`) or through the merge queue
# (`enqueuePullRequest`). A query read from a file (`-F query=@q.graphql`),
# from stdin (`--input -`), from a shell variable or command substitution,
# or behind a `gh alias` is not visible here.
if echo "$CMDPOS" | grep -qE "${GH_ANCHOR}api\b" \
    && command_positions --words --no-redir "$COMMAND" | grep -qE "gh[[:space:]]+${GH_OPTS}api[^|]*(pulls/[0-9]+/merge|graphql[^|]*(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest))"; then
    echo "BLOCKED: agents must not merge PRs via the API. Have the user run: ! $COMMAND" >&2
    exit 2
fi

exit 0
