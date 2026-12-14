#!/usr/bin/env bash
# Block raw commit-creating and push invocations from Bash.
#
# `revert` and `cherry-pick` are here because they create commits through
# git's sequencer, which runs no pre-commit hook at all — so they were a
# way to land an unchecked commit on any branch, including the protected
# base, past every guard in this family. The forms that end the operation
# (`--abort` / `--quit` / `--skip`) or stage without committing
# (`--no-commit` / `-n`) create nothing and stay allowed: they are how an
# agent gets out of a conflicted sequencer state.
# Also blocked, for every agent: ref plumbing (`update-ref`,
# `fast-import`) and inline interpreter code that names git (a tripwire,
# not a boundary — see the rule below).
# FOUNDATION §3 mandatory-delegation — commits and pushes go through the
# `forge-commit` CLI, which runs pre-commit and enforces the git guards
# in its own code (hooks see only agent-typed commands, never a CLI's own
# calls). No caller is exempt: every rule here applies to every agent.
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

# Anchor + rationale live in the shared lib (one home for the whole
# git-guard family — issue #348).
ANCHOR_LIB="$(dirname "$0")/git_anchor.sh"
if [ ! -r "$ANCHOR_LIB" ]; then
    # Fail CLOSED: a missing/unreadable lib (corrupted plugin cache)
    # must block, not silently disarm the whole guard family — only
    # exit 2 is a block signal in the PreToolUse contract.
    echo "BLOCKED: guard anchor lib missing at $ANCHOR_LIB — refusing the command rather than running unguarded." >&2
    exit 2
fi
source "$ANCHOR_LIB"
guard_begin
# No pathname expansion: the per-invocation word splitting below
# (`toks=($inv)`) must never glob a word such as `*`.
set -f
# Commands are found on the command-positions view (git_anchor.sh): a
# quoted mention is not a commit, `bash -c "git commit …"` is. Asking a
# guarded verb for help runs nothing and stays allowed.
CMDPOS=$(command_positions "$COMMAND")
# Scratch-repo carve-out (FOUNDATION §11 probing): repo-local verbs are
# allowed when every git invocation is verifiably addressed at a
# forge-scratch-repo. push is NEVER carved out. Fail closed.
SCRATCH=no
guard_scratch_target "$COMMAND" >/dev/null 2>&1 && SCRATCH=yes
if echo "$CMDPOS" | grep -qE "${GIT_ANCHOR}push\b" \
    && ! guard_help_only "$CMDPOS" "${GIT_ANCHOR}push\b"; then
    echo "BLOCKED: raw 'git push' from Bash is forbidden by FOUNDATION §3 mandatory-delegation. Use \`forge-commit -m \"<msg>\" <files>\` (commit + push; \`forge-commit --push-only\` pushes already-made commits) — it commits exactly the named files through the pre-commit hook, pushes with the right tracking flags and enforces the git guards in its own code. Push is not carved out for scratch repos." >&2
    exit 2
fi
if [ "$SCRATCH" = no ] \
    && echo "$CMDPOS" | grep -qE "${GIT_ANCHOR}commit\b" \
    && ! guard_help_only "$CMDPOS" "${GIT_ANCHOR}commit\b"; then
    echo "BLOCKED: raw 'git commit' from Bash is forbidden by FOUNDATION §3 mandatory-delegation (allowed only inside a verifiable forge-scratch-repo). Use \`forge-commit -m \"<msg>\" <files>\` (commit + push; \`forge-commit --push-only\` pushes already-made commits) — it commits exactly the named files through the pre-commit hook, pushes with the right tracking flags and enforces the git guards in its own code." >&2
    exit 2
fi

# Commit-creating sequencer verbs. The exempt forms create no commit.
#
# Checked PER INVOCATION, never over the whole line: a single global
# match would let an exempt flag anywhere — `git revert HEAD; git
# cherry-pick --abort`, or even a shell comment `git revert HEAD
# #--abort` that bash never executes — exempt a real commit-creating
# invocation earlier in the same command. Each occurrence is extracted
# with its own argument list (terminated by `;`, `&`, `|`, `)`, or `#`
# so a comment cannot smuggle a flag in) and judged alone; one
# unexempted invocation blocks the command. Invocations come from the
# --words view: only real invocations are judged (a quoted mention is not
# one), and a quoted `"--abort"` handed to a real invocation still counts
# as the flag it is.
SEQUENCER_RE="${GIT_ANCHOR}(revert|cherry-pick)\b"
SEQUENCER_EXEMPT_RE="(--(abort|quit|skip|no-commit)|[[:space:]]-n)\b"
sequencer_blocked() {
    local invocation
    while IFS= read -r invocation; do
        [ -n "$invocation" ] || continue
        # Everything past a standalone `--` is a pathspec, not a flag —
        # `git revert HEAD -- --no-commit` passes a path, it does not
        # exempt the commit.
        invocation="${invocation%% -- *}"
        [[ $invocation =~ $SEQUENCER_EXEMPT_RE ]] || return 0
    done <<< "$(command_positions --words --no-redir "$COMMAND" | grep -oE "${SEQUENCER_RE}[^;&|)#]*" || true)"
    return 1
}
if [ "$SCRATCH" = no ] \
    && echo "$CMDPOS" | grep -qE "$SEQUENCER_RE" \
    && ! guard_help_only "$CMDPOS" "$SEQUENCER_RE" && sequencer_blocked; then
    echo "BLOCKED: 'git revert' / 'git cherry-pick' create a commit through git's sequencer, which runs NO pre-commit hook — forbidden by FOUNDATION §3 for the same reason as raw 'git commit'. To undo a change, make a new commit through the normal flow. To leave a conflicted sequencer state, '--abort' / '--quit' / '--skip' stay allowed, as does '--no-commit'. If a human truly needs this, run it yourself with: ! $COMMAND" >&2
    exit 2
fi

# Ref plumbing: `update-ref` moves a branch to any commit (the last step
# of assembling a commit by hand from `write-tree` + `commit-tree`), and
# `fast-import` writes whole histories. Neither runs a hook.
REFPLUMB_RE="${GIT_ANCHOR}(update-ref|fast-import)\b"
if [ "$SCRATCH" = no ] \
    && echo "$CMDPOS" | grep -qE "$REFPLUMB_RE" \
    && ! guard_help_only "$CMDPOS" "$REFPLUMB_RE"; then
    echo "BLOCKED: 'git update-ref' / 'git fast-import' write refs and history directly, past every hook — forbidden for agents (FOUNDATION §3). Commits go through \`forge-commit -m \"<msg>\" <files>\`; a probe that needs a repo with particular commits uses \`forge-scratch-repo build\`. If a human truly needs this, run it yourself with: ! $COMMAND" >&2
    exit 2
fi

# Inline interpreter code that runs git. A guard reads the shell command,
# so git started from a `python3 -c` / `node -e` / heredoc script is
# invisible to every rule above — the route that would otherwise make
# commits past the commit guard. Blocked when an interpreter at a
# command position (bare, path-qualified, or behind a runner such as
# `env`, `uv run`, `pixi run`, `conda run`) receives inline code — `-c`,
# `-e`, `-E`, `-p`, `--eval`, `--print`, `deno eval`, `-` or a heredoc /
# here-string —
# or a bare interpreter reads its script from a pipe, AND that code names
# `git` as a word (`.git`, `git_utils`, `github` do not count). This is a
# tripwire for the recorded route, not a
# boundary: a script file run as `python x.py`, or a verb assembled at
# runtime, is not seen (documented residuals, git_anchor.sh).
# A redirection word (GUARD_REDIR, git_anchor.sh) may stand before the
# interpreter or the runner and among the runner's arguments
# (`>x python -c …`, `env 2>&1 python -c …`), and the runner may be
# path-qualified like the interpreter (`/usr/bin/env python3 -c …`;
# GUARD_BINPATH, git_anchor.sh).
INTERP_PFX='(([[:alnum:]_]+=[^[:space:]]+|then|do|else|elif|[{!]|-[^[:space:]]+|'"${GUARD_REDIR}"')[[:space:]]+)*'
INTERP_RUNNER='('"${GUARD_BINPATH}"'(command|env|exec|builtin|sudo|nice|nohup|time|timeout|stdbuf|xargs|uvx|npx|bunx|(uv|pixi|poetry|pipenv|pdm|hatch|rye|conda|mamba|micromamba)[[:space:]]+run)([[:space:]]+([^[:space:];&|()]+|'"${GUARD_REDIR}"'))*[[:space:]]+)?'
INTERP_NAME='([^[:space:];&|()]*/)?(python[0-9.]*|pypy[0-9.]*|node|nodejs|perl|ruby|bun|deno|php)'
INTERP_RE="(^|[;&|()])[[:space:]]*${INTERP_PFX}${INTERP_RUNNER}${INTERP_NAME}([[:space:]]|\$)"
INTERP_TOKEN_RE='^(.*/)?(python[0-9.]*|pypy[0-9.]*|node|nodejs|perl|ruby|bun|deno|php)$'
GIT_WORD_RE='(^|[^[:alnum:]_.-])git([^[:alnum:]_./-]|$)'

# _interp_code_source <invocation> — classifies what code the
# interpreter in one invocation runs, by walking ITS options left to
# right (the first interpreter-named word is the interpreter; anything
# before it is a runner). Prints `inline` (code on the command line:
# `-c`/`-e`/`-E`/`-p`/`--eval`/`--print`, also clustered like `-Ic`),
# `evalarg` (`deno eval`: inline code the scanner moved off the line),
# `stdin` (`-`, a heredoc or here-string, or a bare interpreter fed by a
# pipe) or nothing (a script file or `-m module` — not inline code, so
# `python3 -m pytest -k git` is not this rule's business).
#
# Sets SRC rather than printing it, and splits words with the shell's own
# word splitting (pathname expansion is off for the hook): it runs once
# per interpreter invocation, and a process per invocation let a long
# chain run this hook past its timeout — which allows the command.
_interp_code_source() {
    local inv="$1" tok k=-1 i skip=0 piped=0 interp
    local -a toks
    SRC=""
    case "$inv" in [[:space:]]*'|'* | '|'*) piped=1 ;; esac
    # Drop the separator run the anchor matched (`|`, `;`, `(` …), which
    # may be glued to the first word.
    inv="${inv#"${inv%%[![:space:]\;\&\|\(]*}"}"
    toks=($inv)
    for ((i = 0; i < ${#toks[@]}; i++)); do
        if [[ "${toks[$i]}" =~ $INTERP_TOKEN_RE ]]; then k=$i; break; fi
    done
    [ "$k" -ge 0 ] || return 0
    interp="${toks[$k]##*/}"
    for ((i = k + 1; i < ${#toks[@]}; i++)); do
        tok="${toks[$i]}"
        if [ "$skip" = 1 ]; then skip=0; continue; fi
        case "$tok" in
            '<<'*) SRC=stdin; return 0 ;;
            -) SRC=stdin; return 0 ;;
            --) return 0 ;;
            -W | -X | -Q | --require | --import | --loader | --experimental-loader | --preload) skip=1 ;;
            -d) case "$interp" in php*) skip=1 ;; esac ;;
            # These letters mean different things per interpreter, so the
            # interpreter decides: perl and ruby `-I dir` take a value
            # (perl's detached `-M` is skipped the same way, which can only
            # over-block); ruby, node and bun `-r lib` take one; php `-r`
            # IS the inline code; python's `-I` (isolated mode) and deno's
            # `-r` (reload) take none, so treating them as valued would
            # hide the inline code that follows.
            -I | -M) case "$interp" in perl* | ruby*) skip=1 ;; esac ;;
            -r)
                case "$interp" in
                    php*) SRC=inline; return 0 ;;
                    ruby* | node* | bun*) skip=1 ;;
                esac
                ;;
            --eval | --eval=* | --print | --print=*) SRC=inline; return 0 ;;
            -m) return 0 ;;
            --*) ;;
            -*[ceEp]*) SRC=inline; return 0 ;;
            -*) ;;
            # `deno eval <code>` runs the code it is given: its first
            # positional word is a subcommand, and `eval` is the inline one.
            # The scanner reads the code after any `eval` word as a shell
            # payload of its own, so it is not on this invocation's line
            # (SRC=evalarg: _inline_interp_git reads the raw text instead).
            eval) case "$interp" in deno*) SRC=evalarg ;; esac; return 0 ;;
            *) return 0 ;;
        esac
    done
    # Reached the end with no script and no inline code: the interpreter
    # reads its program from stdin — a pipe, or a heredoc on a later line.
    [ "$piped" = 1 ] && SRC=stdin
    return 0
}

_inline_interp_git() {
    local view inv
    # Redirections are blanked (--no-redir), so neither `python 2>&1 -c …`
    # nor `python <in -c …` ends the invocation or reads as a script file
    # before the `-c`; a heredoc or here-string operator is not a
    # redirection to blank and still marks a program on stdin.
    view=$(command_positions --words --no-redir "$COMMAND")
    while IFS= read -r inv; do
        [ -n "$inv" ] || continue
        _interp_code_source "$inv"
        # Only the code the interpreter runs counts — `python -c 'print(1)'
        # && git status` runs git from the shell, not the interpreter. A
        # heredoc body is not on the invocation's line, so for one the raw
        # text from the first `<<` on is read; a program arriving on stdin
        # from a pipe is read from the whole raw command. Both are matched
        # with bash's own regex engine — no process per invocation.
        case "$SRC" in
            inline) [[ $inv =~ $GIT_WORD_RE ]] && return 0 ;;
            evalarg) [[ ${COMMAND#*eval} =~ $GIT_WORD_RE ]] && return 0 ;;
            stdin)
                if [[ $inv == *'<<'* ]]; then
                    [[ ${COMMAND#*<<} =~ $GIT_WORD_RE ]] && return 0
                else
                    [[ $COMMAND =~ $GIT_WORD_RE ]] && return 0
                fi
                ;;
        esac
    done <<< "$(printf '%s\n' "$view" | grep -oE "${INTERP_RE}[^;&|]*" || true)"
    return 1
}
if echo "$CMDPOS" | grep -qE "$INTERP_RE" && _inline_interp_git; then
    echo "BLOCKED: inline interpreter code that runs git is invisible to the git guards, so it is refused for agents. If you need a repo to experiment in, use \`forge-scratch-repo snapshot\` / \`build\` and address it with \`git -C <path>\`; commits in the real checkout go through \`forge-commit -m \"<msg>\" <files>\`. If the operation you need is blocked, report it — never route around a guard (FOUNDATION §2). If a human truly needs this, run it yourself with: ! $COMMAND" >&2
    exit 2
fi
