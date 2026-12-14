#!/usr/bin/env bash
# Block agent-initiated DESTRUCTIVE GitHub API deletions.
#
# block_branch_deletion.sh guards one endpoint (the protected branch).
# Every other destructive path an agent can type goes through ungated:
#   - gh api -X DELETE <any endpoint>  (releases, tags, workflow runs,
#     deploy keys, environments, packages, branch protection, the repo)
#   - gh <sub> delete wrappers         (gh release delete, gh repo delete,
#     gh run delete, gh cache delete, ...) — the `gh api` parser never sees
#     these, the word `api` never appears
#   - GraphQL delete mutations         (deleteRef, deleteRelease, ...) via
#     `gh api graphql -f query=...`
# Most have no restore path, and server-side rulesets do NOT stop a
# privileged (bypass-actor) account — an agent runs with the user's
# credentials, so the client-side guard is the only reliable line.
#
# Default-deny: ANY parsed REST DELETE is refused (no sanctioned forge flow
# issues one — merged-branch pruning goes through `git push` via
# forge-next-prep --prune-remote and is untouched). GraphQL query text is
# scanned for delete<Mutation> tokens; like the rebase guard this is a
# tripwire, not a sandbox. If a human truly intends a deletion, they run
# the command directly with `! ...`.
set -e
INPUT=$(cat)
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "BLOCKED: command-utils lib missing at $CMD_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$(dirname "$0")/git_anchor.sh"
ANCHOR_LIB="$(dirname "$0")/git_anchor.sh"
if [ ! -r "$ANCHOR_LIB" ]; then
    echo "BLOCKED: guard anchor lib missing at $ANCHOR_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$ANCHOR_LIB"
if ! declare -F guard_begin command_positions guard_gh_api_calls guard_gh_delete_wrappers > /dev/null; then
    echo "BLOCKED: the guard anchor lib at $ANCHOR_LIB lacks a helper this hook needs (older or damaged plugin copy) — refusing the command rather than running unguarded." >&2
    exit 2
fi
guard_begin

COMMAND=$(parse_command_segment)
[ -z "$COMMAND" ] && exit 0

# Cheap bail: no gh invocation at all.
CMDPOS=$(command_positions "$COMMAND")
echo "$CMDPOS" | grep -qE "${GH_ANCHOR}" || exit 0

verdict=""

# 1. REST: any parsed DELETE row blocks (empty allowlist).
GH_ROWS=$(guard_gh_api_calls "$COMMAND") || GH_ROWS="__unreadable__"
if [ "$GH_ROWS" = "__unreadable__" ]; then
    verdict="the gh api parse failed — refusing rather than running unguarded"
else
    rest=$(printf '%s\n' "$GH_ROWS" | LC_ALL=C awk -F'\t' '
        toupper($1) == "DELETE" { print $2; exit }')
    [ -n "$rest" ] && verdict="gh api DELETE ${rest}"
fi

# 2. Wrappers: gh <sub> delete ...
if [ -z "$verdict" ]; then
    WRAP=$(guard_gh_delete_wrappers "$COMMAND") || WRAP="__unreadable__"
    if [ "$WRAP" = "__unreadable__" ]; then
        verdict="the gh wrapper parse failed — refusing rather than running unguarded"
    elif [ -n "$WRAP" ]; then
        verdict="gh $(printf '%s' "$WRAP" | head -1)"
    fi
fi

# 3. GraphQL: delete<Mutation> tokens in -f/--field/query values of gh api
#    graphql calls (the FIELDS column of the api rows).
if [ -z "$verdict" ]; then
    gq=$(printf '%s\n' "$GH_ROWS" | LC_ALL=C awk -F'\t' '
        ($2 " " $3) ~ /(^|[^A-Za-z])delete[A-Z]/ {
            match($2 " " $3, /delete[A-Z][A-Za-z]*/)
            print substr($2 " " $3, RSTART, RLENGTH); exit
        }')
    [ -n "$gq" ] && verdict="GraphQL mutation ${gq}"
fi

if [ -n "$verdict" ]; then
    echo "BLOCKED: refusing a destructive GitHub API call (${verdict}). REST DELETEs, gh delete wrappers and delete mutations are irreversible and bypass server-side rulesets when run with a privileged account (an agent runs with your credentials). If this is genuinely intended, run it yourself: ! ${COMMAND}" >&2
    exit 2
fi
exit 0
