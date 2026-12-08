#!/usr/bin/env bash
# Block dependency-installation commands (FOUNDATION §2: agents must not
# install dependencies — it breaks carefully configured environments).
#
# Covers the install, removal, sync, lock and update verbs of pip, conda
# (with mamba / micromamba), pipenv, poetry and uv (with `uv tool run` /
# `uvx`), every pixi verb outside its allowlist (below), and the
# `<mgr> run pip install ...` wrapper forms that slip past a
# start-anchored `pip` match.
#
# pixi is scoped differently from the other five, deliberately, and is the
# only one governed by an ALLOWLIST. `pixi run` / `pixi shell` /
# `pixi install` materialise a gitignored `.pixi/` inside the checkout from
# the committed lock: deterministic, disposable, and no shared environment
# to damage — not what FOUNDATION §2 protects. Those verbs, `lock` (which
# solves the committed manifest and keeps existing pins), and the
# read-only `list` / `info` / `tree`, are permitted; every other pixi verb
# blocks, including ones pixi has yet to ship. Enumerating verbs to block
# kept missing them (`update`, `project ... add`, `exec`), so the short,
# stable permitted set is named instead and the guard fails closed.
# One rider: a bare `pixi run` DOES re-solve and rewrite the lock when the
# manifest changed underneath it, so the hook advises `--locked` (which
# still installs, but fails instead of silently rewriting) the first time
# an agent runs without it.
#
# The other five managers remain denylists and share the same structural
# gap — a verb nobody enumerated is allowed. That asymmetry is historical,
# not designed. Inverting them is a larger change than this one: each has
# its own verb surface to classify, and none was the reported problem.
#
# A command boundary is `;`, `&`, `|`, a parenthesis or brace, a leading
# `!`, or one of the keywords `then`/`else`/`elif`/`do`. Matching only the
# first three let a command hide from every rule in this file behind any
# of the others: `(pip install x)`, `{ pip install x; }`, `! pip install x`
# and `if true; then pip install x; fi` were all allowed.
#
# Every rule runs on the shared command-positions view (git_anchor.sh), not
# the raw text: quoted prose, grep patterns and heredoc bodies that merely
# name a manager verb are blanked there, so they never match, while a
# command wrapped in `bash -c "…"` / `eval` stays visible and is judged as
# if typed directly. Flag-bearing tails (`<mgr> run … pip install`,
# `forge-upgrade … --apply`) are read from the --words view, where a quoted
# argument is still the argument the manager receives. A help request
# (`pip install --help`) installs nothing and stays allowed.
#
# Opt-out via [tool.forge.hooks] in the repo's pyproject.toml:
#   block_install_deps = false                 # allow every manager
#   block_install_deps = ["pip", "conda"]      # block only these
#                                              # (names: pip, conda,
#                                              #  pipenv, poetry, uv, pixi;
#                                              #  conda covers mamba and
#                                              #  micromamba, uv covers uvx)
#   (unset / true)                             # block all (safe default)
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
# Anchors and the command-positions views live in the shared lib (one home
# for every guard that locates a command).
ANCHOR_LIB="$(dirname "$0")/git_anchor.sh"
if [ ! -r "$ANCHOR_LIB" ]; then
    # Fail CLOSED: a missing/unreadable lib (corrupted plugin cache) must
    # block, not silently disarm the guard — only exit 2 blocks in the
    # PreToolUse contract.
    echo "BLOCKED: guard anchor lib missing at $ANCHOR_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$ANCHOR_LIB"
# Fail CLOSED on a lib that predates a helper this hook calls: an
# undefined function returns 127 inside an `if`, which reads as "not
# found" and would allow the command.
if ! declare -F guard_begin command_positions guard_help_only invoked guard_chunks > /dev/null \
    || [ -z "${_GUARD_PREFIX:-}" ] || [ -z "${GUARD_WRAPPERS:-}" ]; then
    echo "BLOCKED: the guard anchor lib at $ANCHOR_LIB lacks a helper this hook needs (older or damaged plugin copy) — refusing the command rather than running unguarded." >&2
    exit 2
fi
guard_begin

# Resolve the opt-out config. Prints ALL, NONE, or a comma-list of
# managers. Defaults to ALL when pyproject / python / the key is absent —
# the safe baseline matches FOUNDATION §2.
BLOCKED=$(
    python3 - "${CLAUDE_PROJECT_DIR:-.}/pyproject.toml" 2>/dev/null <<'PY' || echo ALL
import sys, tomllib

try:
    with open(sys.argv[1], "rb") as fh:
        val = (
            tomllib.load(fh)
            .get("tool", {})
            .get("forge", {})
            .get("hooks", {})
            .get("block_install_deps", True)
        )
except (OSError, tomllib.TOMLDecodeError):
    val = True
if val is False:
    print("NONE")
elif isinstance(val, list):
    print(",".join(str(v).lower() for v in val))
else:
    print("ALL")
PY
)
[ "$BLOCKED" = "NONE" ] && exit 0

# blocked <manager> — true when this manager is in the blocked set.
blocked() {
    [ "$BLOCKED" = "ALL" ] || printf ',%s,' "$BLOCKED" | grep -q ",$1,"
}

block() {
    echo "BLOCKED: Agents must not install dependencies. Tell the user the exact command to run themselves with: ! $COMMAND" >&2
    exit 2
}

# Both views blank redirections (--no-redir), so one between a manager
# and its verb (`pip 2>&1 install`, `pip <in install`) reads as blank
# space and the `&` of `2>&1` never splits an invocation.
CMDPOS=$(command_positions --no-redir "$COMMAND")
WORDS=$(command_positions --words --no-redir "$COMMAND")
# The command boundary every rule below starts from (see the header), then
# the shared command-prefix run from git_anchor.sh — `VAR=val`, wrapper
# words (`sudo`, `env`, `nice`, `timeout 5`, …, each optionally
# path-qualified, with their options and an option's value, so
# `sudo -u user pip install` is seen), compound keywords and redirection
# words — then an optional directory path before the manager itself
# (`/usr/bin/pip`). The views are blanked, so a leading redirection
# arrives as whitespace after the boundary; the redirection term is left
# for the heredoc and here-string openers (`<<<x pip install`), which the
# blanking keeps.
CMD_PFX='(^|[;&|(){}!])[[:space:]]*'"${_GUARD_PREFIX}${GUARD_BINPATH}"
# `invoked <regex>` (git_anchor.sh) reads CMDPOS above.

# Wrapper install forms (`<mgr> run pip install …`, `<mgr> run conda install …`)
# are checked FIRST so a read-only `<mgr> run …` allowlist entry below can't
# shadow them. The bare `pip`/`conda` rule below anchors the install verb to a
# command start or shell separator, so the inner manager of a `… run conda
# install` (preceded only by whitespace after `run`) would otherwise slip
# through — this catches it explicitly.
#
# `run` and the install verb are NOT required to be adjacent: anything up to
# the next shell separator may sit between them. Requiring adjacency let both
# `conda run -n base pip install` and `pixi run --locked pip install` through —
# the second being the very form this hook's own --locked advisory recommends.
# `python -m pip` is covered here too; the bare-pip rule below understands that
# form but anchors to a command start, which `run` has already consumed.
# Dash flags may sit between a manager and its verb (`pip -q install`,
# `pip --user uninstall`) here and in every rule below; a flag that takes
# a separate value (`pip --cache-dir d install`) is an accepted
# slip-through (unlike a wrapper option that takes one, which the shared
# prefix reads).
MGR_FLAGS='([[:space:]]+-[^[:space:]]+)*'
if invoked "${CMD_PFX}"'(conda|mamba|micromamba|pipenv|uv|poetry|pixi)[[:space:]]+run\b' &&
    echo "$WORDS" | grep -qE "${CMD_PFX}"'(conda|mamba|micromamba|pipenv|uv|poetry|pixi)[[:space:]]+run\b[^;&|]*\b((python[0-9.]*[[:space:]]+-m[[:space:]]+)?pip[0-9.]*'"${MGR_FLAGS}"'[[:space:]]+(install|uninstall)|(conda|mamba|micromamba)'"${MGR_FLAGS}"'[[:space:]]+(install|uninstall|create|remove|update|upgrade|env[[:space:]]+(create|update|remove))|uv'"${MGR_FLAGS}"'[[:space:]]+(add|sync|lock|remove|(pip|tool|python)[[:space:]]+(install|uninstall|sync|upgrade))|pipenv'"${MGR_FLAGS}"'[[:space:]]+(install|sync|lock|update|uninstall)|poetry'"${MGR_FLAGS}"'[[:space:]]+(add|install|update|lock|remove))\b' &&
    { blocked pip || blocked conda || blocked pipenv || blocked uv || blocked poetry || blocked pixi; }; then
    block
fi

# pixi is an ALLOWLIST, not a denylist — the one manager here that is.
# Enumerating pixi verbs to block kept missing them: `update` bumps pins,
# `project ... add` writes the manifest, `exec` materialises a temp env of
# arbitrary packages, and the subcommand surface keeps growing. So the verbs
# that only materialise or lock what the committed manifest already asks for
# (`lock` solves the manifest, keeping existing pins — the user's own
# manifest edit, written down) are named, and everything else
# blocks — including verbs pixi has not shipped yet. A read-only verb caught
# by that default costs one `!`; a missed install defeats the guard.
#
# Judged PER SEGMENT, so a read-only segment never vouches for the rest of
# the command: `pixi list && pixi add x` must block on the `add` despite
# the `list`.
PIXI_ALLOWED_VERBS='run|shell|install|lock|list|info|tree'

if blocked pixi; then
    # The verb is the FIRST token after `pixi`, flags included. Skipping
    # dash-prefixed tokens looked friendlier but failed open: a flag
    # that takes a value put that value in the verb slot, so
    # `pixi --manifest-path run lock` read as the allowed `run` and the
    # real verb was never inspected. Anything that is not immediately
    # an allowed verb blocks; `pixi -q list` costs one `!`. Terminal forms
    # (`--version`, `-V`, `--help`, `-h`, `help`) dispatch no subcommand.
    #
    # CMDPOS has its redirections blanked, so the `&` of `2>&1 pixi add x`
    # cannot cut `pixi` away from its segment start. Every segment is
    # judged in ONE awk pass: per-segment processes let a few hundred
    # harmless `pixi run x;` segments run this hook past its timeout, and a
    # timed-out hook does not block. Prints the first disallowed verb.
    # A segment opens with the same prefix run as every other rule here
    # (`sudo pixi add`, `FOO=1 /usr/bin/pixi add`); PFX holds no backslash,
    # so awk -v passes it through unchanged. Segments end at every command
    # boundary the header lists — this hook's own charset; a splitter
    # failure is "cannot judge", which blocks.
    if ! PIXI_SEGMENTS=$(guard_chunks ';&|(){}!' "$CMDPOS"); then
        verb="(the pixi verb check could not run)"
    else
        verb=$(printf '%s\n' "$PIXI_SEGMENTS" | LC_ALL=C awk -v OK="$PIXI_ALLOWED_VERBS" \
            -v PFX="^[[:space:]]*${_GUARD_PREFIX}${GUARD_BINPATH}pixi([[:space:]]+|$)" '
match($0, PFX) {
    n = split(substr($0, RSTART + RLENGTH), T, /[[:space:]]+/)
    v = ""
    for (i = 1; i <= n; i++) if (T[i] != "") { v = T[i]; break }
    if (v == "" || v == "--version" || v == "-V" || v == "--help" || v == "-h" || v == "help") next
    if (v !~ ("^(" OK ")$")) { print v; exit }
}') || verb="(the pixi verb check could not run)"
    fi
    if [ -n "$verb" ]; then
        echo "BLOCKED: \`pixi $verb\` is not on the agent allowlist ($(printf '%s' "$PIXI_ALLOWED_VERBS" | tr '|' ' ')). Unrecognised pixi verbs block by default — most of pixi's surface writes pixi.toml, pixi.lock, or the global tool store. If this one only reads, tell the user to run it themselves with: ! $COMMAND" >&2
        exit 2
    fi
    # The same allowlist for a pixi run INSIDE a manager's `run`: the
    # segment check above reads only the outer verb, so `pixi run pixi add x`
    # passed on its allowed `run`. Read from the --words view like the
    # `<mgr> run pip install` rule; every `pixi <verb>` behind a `run` up to
    # the next separator is judged, so an allowed verb never vouches for a
    # later one. Text that merely names pixi there blocks too: fail closed.
    inner=$(printf '%s\n' "$WORDS" | grep -oE "${CMD_PFX}"'(conda|mamba|micromamba|pipenv|uv|poetry|pixi)[[:space:]]+run\b[^;&|]*' |
        grep -oE '(^|[[:space:]])([^[:space:]]*/)?pixi[[:space:]]+[^[:space:]]+' | awk '{print $2}') || inner=""
    for v in $inner; do
        case "$v" in --version | -V | --help | -h | help) continue ;; esac
        if ! printf '%s\n' "$v" | grep -qxE "($PIXI_ALLOWED_VERBS)"; then
            echo "BLOCKED: \`pixi $v\` behind a \`run\` is not on the agent allowlist ($(printf '%s' "$PIXI_ALLOWED_VERBS" | tr '|' ' ')). Tell the user to run it themselves with: ! $COMMAND" >&2
            exit 2
        fi
    done
fi

# pip / conda — anchored to command start or after a shell separator so a
# substring inside a quoted body (e.g. an issue body mentioning `pip
# install`) doesn't trigger; `xargs pip install` and `find … -exec pip
# install` are commands too.
# Removing a package changes the environment as surely as adding one, so
# the removal verbs block too. mamba and micromamba are conda's drop-in
# front ends and share its opt-out name.
if blocked pip && invoked "${CMD_PFX}"'(python[0-9.]*[[:space:]]+-m[[:space:]]+)?pip[0-9.]*'"${MGR_FLAGS}"'[[:space:]]+(install|uninstall)\b'; then
    block
fi
if blocked conda && invoked "${CMD_PFX}"'(conda|mamba|micromamba)'"${MGR_FLAGS}"'[[:space:]]+(install|uninstall|create|remove|update|upgrade|env[[:space:]]+(create|update|remove))\b'; then
    block
fi
if blocked pipenv && invoked "${CMD_PFX}"'pipenv'"${MGR_FLAGS}"'[[:space:]]+(install|sync|lock|update|uninstall)\b'; then
    block
fi
if blocked poetry && invoked "${CMD_PFX}"'poetry'"${MGR_FLAGS}"'[[:space:]]+(add|install|update|lock|remove)\b'; then
    block
fi
# `uv tool run` and its alias `uvx` fetch and execute an arbitrary package
# from the index — the same shape as `pixi exec`, with no committed lock
# behind it. `uv pip` / `tool` / `python` install, uninstall, sync and
# upgrade all change an environment or the global tool store.
if blocked uv && invoked "${CMD_PFX}"'uv'"${MGR_FLAGS}"'[[:space:]]+(add|sync|lock|remove|(pip|tool|python)[[:space:]]+(install|uninstall|sync|upgrade)|tool[[:space:]]+run)\b'; then
    block
fi
if blocked uv && invoked "${CMD_PFX}"'uvx([[:space:]]|$)'; then
    block
fi

# `pixi run` without --locked / --frozen re-solves and rewrites pixi.lock
# when the manifest moved — the one mutation the allow-list above cannot
# rule out statically. Advisory, not a block: the command is legitimate
# (it is how tests run), and an agent that adopts the flag never sees this
# line again.
if blocked pixi && echo "$CMDPOS" | grep -qE "${CMD_PFX}"'pixi[[:space:]]+(run|shell)\b' &&
    ! echo "$WORDS" | grep -qE '\-\-(locked|frozen)\b'; then
    echo "NOTE: \`pixi run\` / \`pixi shell\` rewrite pixi.lock when the manifest changed. Pass \`--locked\` — it still installs from the lock, but fails instead of re-solving (FOUNDATION §2)."
fi

# forge-upgrade --apply runs pip install --force-reinstall internally;
# it's an explicit setup-script affordance, not for agents.
if invoked "${CMD_PFX}"'forge-upgrade(\s|$)' &&
    echo "$WORDS" | grep -qE "${CMD_PFX}"'forge-upgrade(\s|$).*--apply\b'; then
    echo "BLOCKED: forge-upgrade --apply runs pip install. Agents must not. Tell the user the exact command to run themselves with: ! $COMMAND" >&2
    exit 2
fi
