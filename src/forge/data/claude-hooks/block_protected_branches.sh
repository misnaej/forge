#!/usr/bin/env bash
# Block direct `git commit` / `git push` on protected branches. Defaults
# to blocking `main` (FOUNDATION §2); the protected list can be
# overridden by setting
# `[tool.forge] base_branch` in pyproject.toml (used by
# forge's own repo for its release workflow — most consumers leave it
# alone).
#
# No caller is exempt. The canonical commit/push path is the
# `forge-commit` CLI, which enforces this guard in its own code.
#
# Reads `[tool.forge]` via an inline `python3 -c` heredoc rather than
# importing `forge.config` from forge-scripts. The duplication is
# intentional: the hook fires on every `git commit` / `git push` and
# must not require forge-scripts to be installed or importable.
#
# Failure posture: fail safe to the default protected set. On any
# failure (missing python3, no pyproject, malformed TOML, tomllib
# unavailable on Python 3.10), the protected list collapses to
# `["main"]` — the documented default (FOUNDATION §2), matching
# the sibling `block_branch_deletion` hook. A parse failure never
# *narrows* protection; GitHub branch protection remains the
# authoritative gate.
set -e
INPUT=$(cat)
# Shared command-parsing lib (fail closed when missing — exit 2 is the
# only block signal in the PreToolUse contract).
CMD_LIB="$(dirname "$0")/lib/command_utils.sh"
if [ ! -r "$CMD_LIB" ]; then
    echo "BLOCKED: command-utils lib missing at $CMD_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$CMD_LIB"
# Fail CLOSED on a lib that predates a helper this hook calls: an
# undefined function returns 127, which the PreToolUse contract does
# not read as a block.
if ! declare -F parse_command_segment > /dev/null; then
    echo "BLOCKED: the command-utils lib at $CMD_LIB lacks a helper this hook needs (older or damaged plugin copy) — refusing the command rather than running unguarded." >&2
    exit 2
fi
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
# Fail CLOSED on a lib that predates a helper this hook calls.
if ! declare -F guard_begin command_positions guard_help_only > /dev/null; then
    echo "BLOCKED: the guard anchor lib at $ANCHOR_LIB lacks a helper this hook needs (older or damaged plugin copy) — refusing the command rather than running unguarded." >&2
    exit 2
fi
guard_begin
# Only inspect git commit / git push — checkout, status, log, etc. always
# allowed. Commands are found on the command-positions view (git_anchor.sh):
# a quoted mention is not a push, `bash -c "git push origin main"` is; a
# help request commits and pushes nothing.
CMDPOS=$(command_positions "$COMMAND")
if ! echo "$CMDPOS" | grep -qE "${GIT_ANCHOR}(commit|push)\b" \
    || guard_help_only "$CMDPOS" "${GIT_ANCHOR}(commit|push)\b"; then
    exit 0
fi
REPO_ROOT=$(echo "$INPUT" | jq -r '.cwd // empty')
if [ -n "$REPO_ROOT" ] && ! echo "$REPO_ROOT" | grep -qE '^/'; then
    REPO_ROOT="."
fi

# Read the protected-branch list from pyproject.toml. python3 is already a
# hard dependency of every forge repo (forge IS Python), so this is safe.
# Defaults to "main" when:
#   - pyproject.toml is missing
#   - tomllib is unavailable (Python < 3.11)
#   - [tool.forge] is empty or absent
# Emits one branch per line. Portable to bash 3.2 (macOS default) — no
# mapfile / readarray.
protected=$(python3 - "${REPO_ROOT:-.}" <<'PY' 2>/dev/null || printf 'main\n'
import sys
from pathlib import Path
try:
    import tomllib
except ImportError:
    print("main"); raise SystemExit(0)
root = Path(sys.argv[1])
pp = root / "pyproject.toml"
if not pp.is_file():
    print("main"); raise SystemExit(0)
try:
    data = tomllib.loads(pp.read_text())
except Exception:
    print("main"); raise SystemExit(0)
section = data.get("tool", {}).get("forge", {})
print(section.get("base_branch", "main"))
PY
)

# (1) Refspec-destination guard. The DESTINATION of an `src:dst` push
# refspec is the authoritative target, so a push from an unprotected
# current branch can still land on a protected one:
# `git push origin HEAD:main`, `feature:main`, `feature:refs/heads/main`,
# `+main`. The current-branch check below never sees these. Nothing may
# push directly to a protected branch (FOUNDATION §2).
if echo "$CMDPOS" | grep -qE "${GIT_ANCHOR}push\b"; then
    # EVERY invocation in the command, not just one: a literal
    # `^…git push` sed left prefixed forms unstripped, and stripping
    # through the last match instead judged only the final destination —
    # a chain could carry a protected push in front of a harmless one.
    # Each match stops at the next separator, so tokens never leak
    # between invocations, and a subshell's `)` is never part of a ref.
    # Invocations come from the --words view: only real pushes are read,
    # and a quoted refspec (`"HEAD:main"`) is still the refspec git gets.
    # Redirections are blanked, so `2>&1` ends no invocation early and its
    # target is never taken for a remote or refspec.
    #
    # All invocations are judged in ONE awk pass: per-token processes let a
    # few hundred harmless pushes run this hook past its timeout, and a
    # timed-out hook does not block. Per invocation: option words are
    # skipped (`-u`, `--force`, `--force-with-lease=…`), the first bare
    # word is the remote, every later one a refspec whose destination —
    # after the last `:`, without a leading `+` or `refs/heads/` — is
    # compared with the protected list.
    dst=$(command_positions --words --no-redir "$COMMAND" \
        | grep -oE "${GIT_ANCHOR}push\b[^;&|)]*" \
        | LC_ALL=C awk -v ANCHOR="${GIT_ANCHOR}push" -v PROTECTED="$protected" '
BEGIN { NP = split(PROTECTED, P, /[[:space:]]+/) }
{
    if (!match($0, ANCHOR)) next
    n = split(substr($0, RSTART + RLENGTH), T, /[[:space:]]+/)
    remote = 0
    for (i = 1; i <= n; i++) {
        t = T[i]
        if (t == "" || substr(t, 1, 1) == "-") continue
        if (!remote) { remote = 1; continue }
        d = t; sub(/^.*:/, "", d); sub(/^\+/, "", d); sub(/^refs\/heads\//, "", d)
        for (j = 1; j <= NP; j++) if (P[j] != "" && d == P[j]) { print d; exit }
    }
}') || dst="(the refspec check could not run)"
    if [ -n "$dst" ]; then
        echo "BLOCKED: push targets protected branch '$dst' (per [tool.forge] in pyproject.toml). Open a PR; never push directly to a protected branch. If truly intentional, the user runs it: ! $COMMAND" >&2
        exit 2
    fi
fi

# (2) Current-branch guard. Membership check via line-anchored grep so a
# branch literally named "main" doesn't match "mainframe" (and vice versa).
branch=$(git -C "${REPO_ROOT:-.}" branch --show-current 2>/dev/null)
if echo "$protected" | grep -qFx "$branch"; then
    echo "BLOCKED: Cannot commit/push on '$branch' (protected branch per [tool.forge] in pyproject.toml). Create a feature branch first, or if intentional, the user can run: ! $COMMAND" >&2
    exit 2
fi
exit 0
