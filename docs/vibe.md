# Mistral Vibe integration (optional)

Forge's CLIs and git hooks are harness-agnostic; the agent surface (guards,
agents, skills, instructions) can also run under [Mistral Vibe](https://mistral.ai/vibe).
Opt in per repo with `[tool.forge.vibe] enabled = true`, then run
`install-forge-bootstrap` (its `vibe` step) or `install-forge-vibe` directly.
In a consumer repo the agent/skill/hook sources come from the installed forge
package (shipped under `src/forge/data/`), so no forge checkout is needed —
`install-forge-vibe` generates `.vibe/agents/*.toml` from them, and the agents
spawn by their `forge-` prefixed name (see below).

## What lands on disk (all generated, all gitignored)

| Artifact | Produced by | Notes |
|---|---|---|
| `.vibe/hooks.toml` | `forge-gen-vibe-hooks` | One entry per blocking event/matcher, every one `strict = true`, commands route through `forge-hook-dispatch --harness vibe --roster <abs path>`; the two Vibe-only `post_agent` extras (from `src/forge/data/vibe-hooks/extra-hooks.toml`) run directly with absolute packaged commands prefixed `PATH=<env bin>:$PATH` (so their CLIs resolve even when the hook PATH lacks the env bin) and no `strict` (Vibe forbids strict on post_agent) |
| `.vibe/forge-roster.json` | `install-forge-vibe` | Guard roster baked at generation time; dispatcher contains commands to the repo root and denies a roster claiming `project_root` outside its own location |
| `.vibe/agents/*.toml` + `.vibe/prompts/*.md` | `install-forge-vibe` | The forge subagents in Vibe's schema (`agent_type = "subagent"`, `system_prompt_id`); pinned via `active_model = "forge-<tier>"` using the preset aliases written to `.vibe/config.toml` (an unknown alias would reject the whole agent file, so forge ships the aliases itself) |
| `.agents/skills/*/SKILL.md` | `forge-gen-vibe-agents` | The shipped skills (incl. vendored `/forge-terse` levels), `CLAUDE.md` references rewritten to `AGENTS.md` |
| `AGENTS.md` | `install-forge-vibe` | Flattened from `FOUNDATION.md` + `CLAUDE.md`; see below |
| `.gitignore` entries | `install-forge-vibe` | Ensures `.vibe/`, `.agents/`, `AGENTS.md` stay untracked |
| `.vibe/config.toml` | `install-forge-vibe` | Appends forge-owned `[[models]]` presets (`forge-haiku`/`forge-sonnet`/`forge-opus`) when absent — never clobbers user models |

### Spawning the forge agents

Under Mistral Vibe, spawn forge agents by their `forge-` prefixed name, the same name every harness uses:

```python
agents.spawn(config_name="forge-prior-art")
```

The canonical agent and skill sources carry a `forge:<name>` marker; the
generators rewrite every shipped name to its `forge-<name>` form in the
generated prompts, skills and instruction file. Only names forge
ships are rewritten — a literal `forge:<name>` placeholder, and the continuation
note's `forge:state` markers, are left as written. The mapping lives in
`forge.agent_harness.map_plugin_references`, keyed off each harness profile's
`agent_namespace`, so a future target declares its namespace rather than adding
another rewrite path.

## Subagent child limit

Vibe never discards a subagent when its turn ends — the child stays idle
and reusable, but still counts against the child limit (default 32,
`subagent_max_children` in Vibe's runtime config), and agents have no
close/discard tool. Before spawning, send a follow-up message to an
existing idle child — its context persists — instead of spawning a new
one (`agents.send_message` on the child's name, not `agents.spawn`).

## AGENTS.md and `@`-includes

Vibe renders `AGENTS.md` verbatim — it has no `@include` directive (unlike
Claude Code's `CLAUDE.md`). Forge therefore resolves whole-line `@path`
directives **at generation time**, recursively, and writes one flattened
`AGENTS.md`. Markdown links (`[text](path)`) are left as lazy pointers in
both harnesses — the model reads them on demand, so inlining them would
only inflate context. A missing `@path` target or an include cycle is a
hard error at install time. Vibe also layers nested `AGENTS.md` files from
cwd up to the trust root natively, so per-directory rules need no flattening.

Regeneration happens on every `install-forge-vibe` run and on every
merge/checkout via the existing `post-merge` / `post-checkout` git hooks
(`run_vibe_regen`, gated on the opt-in, interactive-only). When an install
actually changed generated artifacts, the installer prints a notice:
**Vibe pins hooks and agents at session start — restart the session (or
`/reload`) to pick them up.** `install-forge-vibe --verify` and
`forge-doctor --harness vibe` both fail on a stale `AGENTS.md`.

## Trust requirement

Vibe loads project `.vibe/` and `AGENTS.md` **only for trusted folders** —
an untrusted checkout gets no guards and no instructions, silently. Trust
the folder in the Vibe CLI once; `forge-doctor` has a `vibe:trusted-folder`
check that reports when it is missing.

## Guards and the dispatcher

The 31 portable guards (Bash/Edit/Write `pre_tool`, bash `post_tool`) run
through `forge-hook-dispatch`, which re-feeds each guard the original stdin
bytes and fails closed: malformed stdin, missing/tampered roster, unknown
event, missing or crashing guard, timeout, or any internal error all emit a
deny verdict (`strict = true` covers the exit code). `claude-hooks/block_vibe_config.sh`
additionally blocks agent edits/deletes of `.vibe/`, `.agents/` and the
root `AGENTS.md` — gitignored files git never restores.

## What Vibe does not provide (and the workaround)

| Claude Code event | Status in Vibe | Workaround |
|---|---|---|
| `SessionStart` (foundation sync) | `session_start` exists but is non-blocking; nothing ships on it | foundation sync stays on the post-merge drift check; the plugin-version line was retired (its `plugin.json` no longer exists since #1032). The `post_agent` `vibe_session_start.sh` extra (match `main`) is the continuation-load mechanism on every Vibe version, injecting a once-per-session reminder plus the terse instruction |
| `PreCompact` state write | no equivalent | **shipped**: `post_agent` `vibe_continuation_state.sh` (match `main`) refreshes the status panel every turn |
| `SubagentStart` | no equivalent | `post_agent` fires per subagent (`match = config_name`) for timing/logging |
| `SubagentStop` blocking gate | post-turn, cannot block | not enforceable; listed as an unenforced protection at install |
| per-agent model tiers | subagents inherit the session model unless `active_model` is set | **shipped**: forge-owned `[[models]]` presets + `active_model = "forge-<tier>"` in generated agent TOMLs |

`install-forge-vibe` prints the unenforced protections on every run.

## How harness compatibility works

Forge's guards are Claude-shaped at the base with per-harness adapters on top today; the target architecture inverts this to a harness-neutral base contract. See [architecture.md — harness compatibility](architecture.md#harness-compatibility-claude-code-mistral-vibe-future).

## Terse output (terse)

Every generated subagent prompt (`.vibe/prompts/*.md`) carries an
always-on terse-output block, because Vibe has no blocking SessionStart/SubagentStart
hook to enforce a voice on subagents and skills don't inherit into spawned
subagents — the style rule lives in the prompt itself. On top of that:

The `/forge-terse` and `/forge-terse-max` voice skills are vendored into
`skills/` (Apache-2.0, attribution in `src/forge/data/VENDORED.md`) and
published to `.agents/skills/`. Vibe has no blocking SessionStart, so the
once-per-session `post_agent` hook `vibe_session_start.sh` injects the
terse instruction into the main session — reply `/stop terse` to turn it
off for the session. Main-session-only comes from the hook's
`match = "main"` (Vibe's matcher); the script itself reads no agent name.

## Checking the install

```bash
forge-doctor                  # auto-detects harnesses; --harness vibe forces vibe-only
forge-doctor --harness vibe   # hooks strict, roster, agents+prompts, skills, AGENTS.md drift, dispatcher, trusted folder
install-forge-vibe --verify   # exit 1 on any missing/stale artifact
```
