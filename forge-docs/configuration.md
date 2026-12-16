# Configuring forge in your repo

forge reads its configuration from your repo's **`pyproject.toml`** — there is
no separate `forge.toml` to manage. One artifact sits outside it: a C4
architecture model is its own file, so it may live in a `c4.toml` (or the path
named by `[tool.forge.c4].config`), and any `[tool.forge.c4]` keys left inline
are overlaid on that file's.

This page is the complete reference for the keys forge reads. The C4 model's
own *structure* — the `[[container]]`, `[[component]]` and `[[relationship]]`
tables — is documented in
[`docs/c4-architecture.md`](../docs/c4-architecture.md) instead: those tables
declare a model rather than set an option, so they are not keys with
defaults.

**For a live view of what forge reads in *your* repo right now** — current
values, unset defaults, and what you should add — run:

```bash
forge-config --list
```

`install-forge-bootstrap` prints the same advisor as a post-install nudge. The
two are the runtime counterpart to this page: this doc is the reference, the
CLI is the per-repo answer.

---

## Where forge config lives — two homes, on purpose

1. **`[tool.forge.*]`** — forge's own namespace. Every key forge invented.
2. **A third-party tool's native section** (e.g. `[tool.interrogate]`) — when
   forge wraps a real tool, it reads the tool's **own** config section directly
   and does **not** copy it under `[tool.forge.*]`. Re-exposing a tool's whole
   config under a forge namespace would be a needless wrapper; forge defers to
   the native section, exactly as it reads `ruff.toml` rather than duplicating
   it. These native sections are listed below so you know forge reads them.
   (FOUNDATION §8 "config-home rule".)

You never edit forge's source to configure it — only `pyproject.toml`.

One environment variable sits outside both homes: **`FORGE_CODE_HEALTH_DIR`**
relocates the `code_health/` log directory (absolute, or relative to the
repo root). It is a testing aid — point it at a temp directory in your test
suite's setup so tests that run forge CLIs never overwrite the real logs
agents read as evidence. Leave it unset everywhere else; if you do set it
for an agent session, set it before the session starts — the Claude Code
hooks that count a fixer's runs read their ledger from the same directory,
so moving it mid-session starts that count afresh. Keep a relocated
directory private to you: forge writes logs there and trusts what it reads.

## All keys and defaults

Every `[tool.forge.*]` key `forge-config` reads, with its default. Generated
by `forge-gen-config-doc`; the sections below explain each key.

<!-- forge:config:start -->
| Key | Default |
|---|---|
| `[tool.forge].base_branch` | `"main"` |
| `[tool.forge].source_dirs` | smart-detect (src/ or top-level packages) |
| `[tool.forge].test_dirs` | smart-detect (tests/ or test/) |
| `[tool.forge].exclude` | `[]` |
| `[tool.forge].parts` | {} (source and tests always available) |
| `[tool.forge.cli_wiring].enabled` | `false` |
| `[tool.forge.agent_doc].path` | unset (agent_doc step self-skips) |
| `[tool.forge.agent_doc].guarded_by` | unset (guard-map edge check self-skips) |
| `[tool.forge.agent_doc].extra_clis` | unset (no extra known CLIs) |
| `[tool.forge.agent_doc].extra_hooks` | unset (no extra known hooks) |
| `[tool.forge.agent_doc].extra_skills` | unset (no extra known skills) |
| `[tool.forge.vibe].enabled` | `false` |
| `[tool.forge.docstring_coverage].badge` | `false` |
| `[tool.forge.docstring_coverage].paths` | source_dirs + test_dirs |
| `[tool.forge.docstring_verification].paths` | source_dirs + test_dirs |
| `[tool.forge.test_naming_check].paths` | test_dirs (smart-detect) |
| `[tool.forge.slow_tests_report].paths` | source_dirs (smart-detect) |
| `[tool.forge.ruff].paths` | source_dirs + test_dirs |
| `[tool.forge.api_digest].paths` | `"source_dirs"` |
| `[tool.forge.precommit].disable` | `[]` |
| `[tool.forge.precommit].enable` | `[]` |
| `[tool.forge.precommit].scope` | `"all"` |
| `[tool.forge.precommit].scope_overrides` | `{}` |
| `[tool.forge.precommit].echo_ci_output` | `true` |
| `[tool.forge.doctest].paths` | source_dirs (smart-detect) |
| `[tool.forge.doctest].blocking` | `false` |
| `[tool.forge.typecheck].parts` | [] (the declared layout) |
| `[tool.forge.typecheck].paths` | [] (added to the declared roots) |
| `[tool.forge.typecheck].overrides` | `"{}"` |
| `[tool.forge.typecheck].blocking` | `false` |
| `[tool.forge.typecheck].file_set` | `"roots"` |
| `[tool.forge.typecheck].include_tests` | `false` |
| `[tool.forge.pip_audit].blocking` | `false` |
| `[tool.forge.pip_audit].cadence` | `"branch"` |
| `[tool.forge.pip_audit].max_age_hours` | `24.0` |
| `[tool.forge.cve_usage].paths` | source_dirs + test_dirs |
| `[tool.forge.release].auto` | unset |
| `[tool.forge.changelog].blocking` | `true` |
| `[tool.forge.changelog].exempt_paths` | `[]` |
| `[tool.forge.changelog].require_paths` | `[]` |
| `[tool.forge.changelog].precommit_enforce` | `true` |
| `[tool.forge.changelog].mode` | `"headings"` |
| `[tool.forge.audit_agents].reporter_agents` | `[]` |
| `[tool.forge.audit_agents].reporter_with_artifact_agents` | `[]` |
| `[tool.forge.audit_agents].exclude` | `[]` |
| `[tool.forge.pr].docs_only_globs` | `[]` |
| `[tool.forge.plan_check].hub_paths` | `[]` |
| `[tool.forge.plan_check].track_order` | `{category_precedence = ["security", "bug", "docs", "feature", "housekeeping"], count = "desc", newest = "desc"}` |
| `[tool.forge.layering].paths` | unset (source_dirs → auto-detect) |
| `[tool.forge.layering].layer` | unset (audit + step skipped) |
| `[tool.forge.layering].require_all_classified` | `false` |
| `[tool.forge.layering].unclassified_allow` | `[]` |
| `[tool.forge.smart_test].paths` | source_dirs + test_dirs |
| `[tool.forge.smart_test].follow_mock_patches` | `false` |
| `[tool.forge.smart_test].coverage_validate` | `false` |
| `[tool.forge.smart_test].coverage_json` | `"unset"` |
| `[tool.forge.smart_test].commit_directive_re` | built-in [depth-N] / [full] regex |
| `[tool.forge.smart_test].lifecycle_skip_days` | `30` |
| `[tool.forge.smart_test].nonpython_ignore` | built-in list (*.md, .plan/*, .gitignore) |
| `[tool.forge.smart_test].safe_fallback` | `"escalate"` |
| `[tool.forge.continuation].judgment_max_lines` | `60` |
| `[tool.forge.continuation].judgment_max_items` | `12` |
| `[tool.forge.memory_audit].threshold` | `5` |
| `[tool.forge.intake].dir` | `"docs/intake"` |
| `[tool.forge.intake].redact` | `[]` |
| `[tool.forge.telemetry].sample_interval` | `1.0` |
| `[tool.forge.telemetry].plot` | `true` |
| `[tool.forge.env_sync].blocking` | `true` |
| `[tool.forge.env_sync].rebuild_command` | unset (auto_rebuild step self-skips) |
| `[tool.forge.badges].enabled` | `false` |
| `[tool.forge.badges].readme` | `"README.md"` |
| `[tool.forge.badges].workflow` | ci.yml / ci.yaml, else first pull_request workflow |
| `[tool.forge.c4].config` | c4.toml (if present) |
| `[tool.forge.c4].output` | `"docs/architecture.dsl"` |
| `[tool.forge.c4].readme` | unset (no README block) |
| `[tool.forge.c4].strict_coverage` | `false` |
| `[tool.forge.c4].design_gate` | unset (no gate) |
| `[tool.forge.c4].paths` | source_dirs (smart-detect) |
| `[tool.forge.c4].direction` | `"LR"` |
| `[tool.forge.c4].edges` | `"imports"` |
| `[tool.forge.c4].container_edges` | inherit edges |
| `[tool.forge.c4].component_edges` | inherit edges |
| `[tool.forge.c4].blocking` | `true` |
| `[tool.forge.design_gate].paths` | source_dirs (smart-detect) |
| `[tool.forge.c4.render].pdf_fit` | `"auto"` |
| `[tool.forge.c4.render].pdf_page_size` | `"A4"` |
| `[tool.forge.c4.render].pdf_orientation` | `"landscape"` |
| `[tool.forge.c4.render].pdf_margin` | `10` |
| `[tool.forge.c4.render].wrapping_width` | `220` |
| `[tool.forge.c4.render].html_labels` | unset |
| `[tool.forge.c4.render].font_family` | unset |
| `[tool.forge.c4.render].font_size` | unset |
| `[tool.forge.c4.render].node_spacing` | unset |
| `[tool.forge.c4.render].rank_spacing` | unset |
| `[tool.forge.c4.render].elk_node_spacing` | unset |
| `[tool.forge.c4.render].elk_layer_spacing` | unset |
| `[tool.forge.c4.render].elk_base_value` | unset |
| `[tool.forge.c4.render].padding` | unset |
| `[tool.forge.c4.render].custom_css` | unset |
| `[tool.forge.c4.render].layout` | `"elk"` |
| `[tool.forge.c4.render].node_placement_strategy` | `"NETWORK_SIMPLEX"` |
| `[tool.forge.c4.render].force_node_model_order` | `true` |
| `[tool.forge.c4.render].theme` | `"neutral"` |
| `[tool.forge.c4.render].theme_colors` | `{}` |
| `[tool.forge.c4.render].diagram_padding` | unset |
| `[tool.forge.c4.render].consider_model_order` | unset |
| `[tool.forge.c4.render].merge_edges` | `false` |
| `[tool.forge.c4.render].cycle_breaking_strategy` | unset |
| `[tool.forge.c4.render].include_tags` | `[]` |
| `[tool.forge.c4.render].exclude_tags` | `[]` |
| `[tool.forge.c4.render].route_views` | `[]` |
<!-- forge:config:end -->

---

## Quick start

Most repos need only this:

```toml
[tool.forge]
base_branch = "main"
```

Everything else has a sensible default and is opt-in. Run `forge-config --list`
to see what, if anything, is worth adding for your repo.

---

## `[tool.forge]`

| Key | What it does | Set it when |
|---|---|---|
| `base_branch` | Protected base branch every PR targets and every release tags; protected from direct agent push. | Your release branch isn't `main`. |
| `source_dirs` | Repo **source** roots — the single definition every layout-aware tool scans (see below). Unset → smart auto-detect: `src/` if present, else top-level packages. | Your source lives outside `src/` — e.g. `source_dirs = ["src", "projects/lib"]`. |
| `test_dirs` | Repo **test** roots (added for tools that scan tests too). Unset → smart auto-detect of `tests/` then `test/`. | Your tests aren't under `tests/`. |
| `exclude` | Repo-wide glob patterns (fnmatch on repo-relative paths; a bare dir name excludes its whole subtree) skipped by the **whole-tree** steps `docstring_verification` and `test_naming_check`, and by `typecheck` when it hands the checker explicit files. See below. | You carry vendored / generated Python you don't author, already excluded from ruff + interrogate. |

### `exclude` — whole-tree steps skip what isn't yours

The whole-tree file-selecting steps — `docstring_verification` and
`test_naming_check` — select files two ways so a vendored or generated tree
you don't author is neither scanned nor blocked:

1. **Source-tree scoping.** `--scope all` means the whole *source* tree, not
   every tracked file: the tracked set is restricted to `source_dirs` (+
   `test_dirs`; test-naming uses `test_dirs` only). A path outside those roots
   (`.devcontainer/`, root-level tooling) is never scanned — no `exclude`
   entry needed. This mirrors how ruff / api-digest / coverage already scope.
2. **`[tool.forge].exclude` globs.** For paths *inside* your source roots that
   you still want skipped (vendored `src/…/vendor/`, generated `*.gen.py`),
   list glob patterns here. A bare directory name (`vendor` or `vendor/`)
   drops its whole subtree; a glob (`*.gen.py`, `vendor/**`) is matched
   (fnmatch) against the repo-relative path. This is the single place to name
   what forge's own steps ignore, matching what you already exclude from
   `ruff.toml` and `[tool.interrogate].exclude`.

```toml
[tool.forge]
exclude = ["src/pkg/vendor/**", "*_pb2.py"]
```

> **Prefer specific paths over broad wildcards.** A pattern as wide as
> `"src/**"` silently suppresses `docstring_verification` and
> `test_naming_check` across your whole source tree — the same over-exclusion
> footgun that `ruff` / `interrogate` `exclude` already carry. Scope to the
> sub-path you actually don't author.

### Source-dir resolution — one definition, every tool

`source_dirs` / `test_dirs` are the **single definition of where your code
is**. Every layout-aware forge tool — **ruff**, **api-digest**,
**docstring-coverage**, **doctest**, **typecheck** — resolves its scan roots
the same way, in this order:

1. **Per-tool parts** — `[tool.forge.<tool>].parts`, names from
   `[tool.forge.parts]` (see "How roots resolve" under `[tool.forge.precommit]`).
   Selects part of the tree for that one tool.
2. **Repo-wide** — `[tool.forge].source_dirs` (plus `test_dirs` for tools
   that scan tests, like ruff and coverage). **Set this once and every tool
   follows it.**
3. **Smart auto-detect** — when neither is set: `src/` if it exists, else
   top-level importable packages (dirs with `__init__.py`); tests from
   `tests/` then `test/`. This replaced an older fixed name-list that
   scanned phantom dirs and ignored your config.

Whichever of those gives the base, a per-tool `[tool.forge.<tool>].paths`
is then **added** to it — it never replaces it.

So to run all checks over a non-`src` layout, set `source_dirs` /
`test_dirs` once; reach for a per-tool `.paths` only when one tool needs
extra directories, or `parts` when it needs fewer. `forge-config --list` shows the resolved keys.

## `[tool.forge.pr]` — PR finalization

| Key | What it does | Set it when |
|---|---|---|
| `docs_only_globs` | Extra globs a PR diff may consist entirely of and still take the `/forge-pr` docs-only light path (skip design/security reporters + strict whole-tree pre-commit; run path-relevant gates only). Additive to the built-in `*.md` / `*.rst` / `*.txt` set; high-blast-radius paths (`agents/`, `skills/`, `claude-hooks/`, `.claude/`, `.github/workflows/`, configs) always force the full round. | Your repo keeps prose in another doc format (e.g. `*.adoc`). |

Glob semantics: matching is `fnmatch`, where `*` crosses `/` — so
`*.md` already covers nested paths, but a directory glob like
`notes/*` would match **any extension** under it (`notes/evil.py`)
and open a review bypass. Use extension-anchored globs only. Accepted
residuals of the light path (docs-types-checker still runs; human PR
review remains the reviewer of record): symlinked doc files and
prose-level injection content are not detected by path classification.

## `[tool.forge.cli_wiring]`

| Key | What it does | Set it when |
|---|---|---|
| `enabled` | Opt into the `cli_wiring` pre-commit step: every `[project.scripts]` entry must be reachable from a wiring source (install bootstrap, pre-commit, audit, hooks, agents, skills…). | Your repo ships `[project.scripts]` and follows forge's layout and you want unreachable CLIs caught. |

## `[tool.forge.agent_doc]`

| Key | What it does | Set it when |
|---|---|---|
| `path` | Repo-relative path of a hand-maintained agent-architecture doc; setting it opts into the `agent_doc` pre-commit step (`verify-forge-agent-doc`: full agent/skill coverage, no dangling hook/CLI/skill references, structural edge checks on the doc's mermaid graphs). | You keep an agent-architecture doc and want drift caught at commit time. |
| `guarded_by` | Table mapping an agent's doc node id to the guard hooks protecting it (e.g. `precommit_fixer = ["block_fixer_recon"]`); `verify-forge-agent-doc` requires each entry to appear as an agent→hook edge in the doc. | Your agent doc draws guard-hook edges and you want a removed/renamed guard flagged at commit time. |
| `extra_clis` / `extra_hooks` / `extra_skills` | Extra names the doc may reference without being flagged dangling — additive to the automatic resolution set (repo-local dirs + the shipped plugin roster + installed `forge-scripts` console scripts). Resolution only: extras are never required for coverage. | The doc names surface the checker cannot see — e.g. a plugin version newer than the pinned `forge-scripts`, or a third-party CLI. |

The dangling-reference checks resolve against the union of repo-local names (`agents/`, `.claude/agents/`, `skills/`, `.claude/skills/`, `claude-hooks/`, `.claude/hooks/`, `[project.scripts]`), forge's shipped plugin roster (skills + hooks, packaged with `forge-scripts`), and the installed `forge-scripts` console scripts — so a consumer doc can say "`precommit-fixer` runs `forge-precommit`" without listing forge's surface anywhere. Coverage requirements (every agent + skill mentioned) stay strictly repo-local.

## `[tool.forge.audit_agents]`

| Key | What it does | Set it when |
|---|---|---|
| `reporter_agents` | Consumer agent names classified as reporters by `forge-audit-agents`, additive to the shipped list — never replaces it — so the no-`Write`/`Edit` and `verified-at:` checks also apply to your own reporter agents. | You ship a consumer agent under `.claude/agents/` that follows the reporter pattern and want it held to the same template checks as forge's own reporters. |
| `reporter_with_artifact_agents` | Consumer reporter agents exempt from the no-`Write`/`Edit` check because their report IS a written artifact, additive to the shipped list. | Your consumer reporter (like forge's own `docs-types-checker`) legitimately writes/edits the doc it reports on. |
| `exclude` | Repo-relative paths `forge-audit-agents` skips — each an fnmatch glob (`.claude/agents/drafts/*.md`) or a directory prefix (`.claude/agents/vendor`) — applied with `--roots` too. Each excluded path is listed in `code_health/audit_agents.log`. Underscore-prefixed files and a frontmatter-less folder `README.md` are always skipped; a malformed value excludes nothing. | Your agents folder holds Markdown that is not an agent (notes, generated indexes) and its "missing frontmatter" rows can never be fixed. |

## `[tool.forge.hooks]` — Claude Code hooks

Read by the **shell** hooks (not the Python config surface), so
`forge-config --list` does not enumerate these keys.

| Key | Default | What it does | Set it when |
|---|---|---|---|
| `block_install_deps` | `true` | Controls the `block_install_deps` agent guard (FOUNDATION §2). `true` blocks every manager — the install, removal, sync, lock and update verbs of pip / conda / pipenv / poetry / uv, `uv tool run` / `uvx`, `<mgr> run pip install`, and every pixi verb outside its allowlist (below) — also behind a wrapper (`sudo -u user`, `env -C dir`, `timeout 5`, `xargs`, `find … -exec`, and the like) or `VAR=val` prefix, a path such as `/usr/bin/pip`, or dash flags before the verb (a manager option that takes a separate value, such as `pip --cache-dir d install`, still slips through); a **list** like `["pip", "conda"]` blocks only those managers (`conda` also covers mamba and micromamba, `uv` covers `uvx`); `false` disables it entirely. **pixi is governed by an allowlist**, unlike the other five: `run` / `shell` / `install` (which materialise `.pixi/` from the committed lock), `lock` (which solves the committed manifest and keeps existing pins) and the read-only `list` / `info` / `tree` are permitted, and every other verb blocks (`update`, `add`, `remove` and the like change what the project asks for) — including ones pixi has yet to ship. A bare `pixi run` (no `--locked`) is allowed with a note, since it re-solves the lock when the manifest moved. To exempt pixi entirely, drop it from the manager list. | A sandboxed/throwaway env legitimately wants agents to run setup, or you want to allow one manager (e.g. `pipenv`) while still blocking the rest. |
| `caveman` | `true` | The `caveman_mode` hook asks for caveman-full grammar in agent traffic at session start and whenever a helper agent starts; which text stays plain English is FOUNDATION §8 "Write terse". Grammar from the [caveman](https://github.com/JuliusBrussee/caveman) plugin, which is not required. It delivers the instruction only; `forge-agent-profile --tokens` shows whether reports shrink. `false` turns it off. | Your team prefers ordinary prose from agents, or you already run another terse-mode plugin. |

## `[tool.forge.precommit]` — turn steps on and off

The uniform lever over the pre-commit sequence. Applied on top of each
step's own self-skip (it never *weakens* a self-skip), and `disable` beats
`enable` when a name appears in both. The same effect for a single run is
available as `forge-precommit --only <names>` / `--skip <names>`.

| Key | What it does | Set it when |
|---|---|---|
| `disable` | Force-skip these default steps by name (e.g. `["pip_audit"]`). | You want a default step off repo-wide. |
| `enable` | Opt into normally-off steps by name: `doctest`, `typecheck`, `doc_consistency`, `api_digest_check`, `cli_reference_check`, `foundation_md_check`. | You want one of the opt-in steps below to run. |
| `scope` | Default file scope for the scope-aware steps — `"all"` (whole tracked source tree) or `"diff"` (only files modified vs main). | You want a faster, diff-only gate repo-wide (trades completeness for speed). |
| `scope_overrides` | Per-step scope, overriding `scope`. Keys are step names; values are `"all"` / `"diff"`. | You want most steps full-repo but one (or vice-versa) on the diff. |
| `echo_ci_output` | In CI, print each blocking step's own output under its log pointer, since the log is gone once the runner is. `false` keeps only the pointer; any non-boolean value keeps the default. | A step's output is too large or too sensitive for a public CI log. |

### Changing a step's scope

Four of forge's steps select files: **`ruff`**, **`docstring_verification`**,
**`test_naming_check`**, and **`typecheck`**. Each runs over the **whole
tracked tree by default** (`scope = "all"`) — the strict floor. To scope one
(or all) to the diff vs main instead:

```toml
[tool.forge.precommit]
scope = "all"                 # global default (this is already the default)

[tool.forge.precommit.scope_overrides]
ruff = "diff"                 # lint only changed files
docstring_verification = "diff"
typecheck = "diff"            # pyrefly only on changed files under its roots
# test_naming_check stays "all" (inherits the global default)
```

Resolution order per step: `scope_overrides.<step>` → `scope` → `"all"`. An
unrecognised value falls back to `"all"`. The other steps are either
inherently whole-repo (`repo_structure_check`, `cli_wiring`, …) or
scoped by their own `paths` key (`doctest`) — `scope` does not apply
to them. `forge-config --list` shows the resolved values.

For `typecheck`, `diff` selects only the modified files **under its resolved
roots**, so it always checks a subset of what `all` would.

**How roots resolve, for every layout-aware tool.** The settings add rather
than cancel: the declared layout (`source_dirs`, plus `test_dirs` where the
tool asks for tests) or the parts named in `parts`, then whatever `paths` lists.
`paths` **adds** to the roots; it does not replace them.
To scan *less*, name the subset as a part and select it — that is what parts
are for, and it is the migration path for a `paths` that used to narrow.

`[tool.forge.parts]` declares named groups of directories once, and any tool
selects them by name. `source` and `tests` always name the declared layout,
so a part cannot reuse those names and parts are not a third way of saying
where the code is. An unknown part name is refused rather than ignored.

**Nothing selected is a finding, not a pass (typecheck).** If the roots resolve to
nothing — renamed, deleted or outside the repo — or `file_set = "tracked"`
leaves no file after `exclude`, the step says so and fails at
whatever severity `blocking` sets. It used to report success, so a renamed
root disabled the gate silently. A `diff` run that matched no modified file
is still an ordinary skip: that is a quiet commit, not a broken
configuration.

**`[tool.forge].exclude` applies whenever forge picks the files** — the
tracked set and a diff. When pyrefly walks the root directories itself
(`file_set = "roots"`, the default, in `all` scope) forge never sees the
files, so pyrefly's own `project_excludes` applies instead and
`[tool.forge].exclude` does not. When the checker is handed explicit files it
ignores `project_excludes` from `pyrefly.toml`, so put those exclusions in
`[tool.forge].exclude`, which forge then applies.

**`blocking` accepts `true`, `false` or `"ci"`.** `"ci"` blocks only where
`forge.run_context.is_ci()` is true, so the same tree advises at a
workstation and fails where no one would read a warning. Any other value is
refused: every `blocking` read used to be a bare boolean cast, so
`blocking = "false"` blocked.

**Per-subtree settings.** `[tool.forge.typecheck.overrides."<prefix>"]` may
set `blocking`, and nothing else; longest matching prefix wins,
with no cascade. Because one checker run reports one exit code, a subtree
whose severity differs is checked in its own run, and a failure in a blocking
subtree fails the commit even when another subtree's failure would only
advise. Overrides need the checker handed files, so set
`file_set = "tracked"` or use `diff` scope; with directory walking they are
refused rather than ignored.

In `all` scope, `typecheck` picks its file set via
`[tool.forge.typecheck].file_set`:

- `"roots"` (default): pyrefly gets the root **directories** and walks them
  itself — gitignore and dot-directory handling is then pyrefly's walk, not
  forge's.
- `"tracked"`: forge selects the git-tracked files under the roots and passes
  them explicitly — gitignored paths are never selected, tracked files in
  dot-directories (e.g. `.devcontainer/scripts/`) are included, and forge's
  `[tool.forge].exclude` applies.

Caveat: pyrefly's explicit-file mode ignores `project_excludes` from
`pyrefly.toml`, so a consumer relying on that key should stay on `"roots"`
or move those exclusions to `[tool.forge].exclude`. (In `diff` scope forge
also hands files, so the same applies there.)

`forge-precommit --list-files [--only <steps>]` prints the exact paths a step
would hand its tool (`<step>: <path>` per line) without running anything, so
the selection is inspectable before you commit to a mode.

**Untracked files.** Some steps take their files from git and so skip any
file you have not `git add`-ed: in `diff` scope, the four steps above
(git's diff holds branch commits plus staged and unstaged edits to tracked
files, never an untracked file); in `all` scope, `docstring_verification`
and `test_naming_check` (they read the tracked set). `layering` and
`changelog_updated` skip untracked files in every scope — layering always
weighs only the changed files, and the changelog check counts a fragment
only once it is staged or committed (it still validates the format of one
on disk). `ruff` and `typecheck` in `all` scope walk their roots on disk and
do check untracked files, as do `smart_test` and `repo_structure_check`.
A run never adds an untracked file and never passes over one silently: the
affected step logs, the closing summary and `forge-precommit --verdict`
name each file and the steps that skipped it, for you to add (forgotten
work) or leave out (junk); a step that would skip on this repo is not named.
The `forge-audit-*` logs written with `--scope changed` carry the same note
in their summary. Gitignored files are never listed.

> **Why default `all`?** A `diff`-only gate passes a commit while leaving
> violations elsewhere in the tree unchecked — the gate then reflects "what
> you touched," not "what's clean." `all` is the honest floor (FOUNDATION §4).
> Use `diff` deliberately when whole-tree runtime is the bottleneck.

## `[tool.forge.pip_audit]` — CVE scan cadence

The scan reads the packages installed in your environment and a remote
advisory database. Neither changes because a commit happened, so running
it on every commit spends network time — between a twentieth and a third
of a commit's — on an answer that cannot have moved. It runs once per
branch by default, and PR finalization forces a scan. `forge-pr-create`
enforces that: it refuses to publish a branch whose sidecar records no
scan since the branch left its base — in every wrap-up mode, emergency
included — and names the fix (`FORGE_PIP_AUDIT_FORCE=1 forge-precommit
--only pip_audit`). It checks only that a scan ran; whether findings stop
anything is still `blocking`'s decision. A repo whose step selection
leaves `pip_audit` out (`[tool.forge.precommit] disable`) is not asked
for a scan.

A reused scan still reports its findings: the step's log opens with a
notice that the scan was reused, then carries the same report, marker
(`WARN` on findings, `FAIL` when `blocking = true`) and loudness banner a
fresh scan would. A blocking repo whose reused scan has findings rescans
instead, so a pin bump that fixed them is seen before the commit is
refused.

Every uncertain case scans: no previous scan, an unreadable one (stamp
or contents of `code_health/pip_audit.json`), one dated in the future,
or a cadence value forge does not recognise. Naming the step
(`forge-precommit --only pip_audit`) or setting
`FORGE_PIP_AUDIT_FORCE=1` also forces it.

| Key | What it does | Set it when |
|---|---|---|
| `cadence` | When the scan actually runs: `branch` (once since this branch forked), `hours` (with `max_age_hours`), or `always` (every commit). | You want a fixed rhythm, or the old every-commit behaviour. |
| `max_age_hours` | Age at which a previous scan stops counting, under `cadence = "hours"`. | Your tolerance for an older answer differs. |
| `blocking` | Fail the commit on a CVE finding (else non-blocking WARN). | A vulnerable dependency should refuse a commit. |

The reuse stamp is the scan time recorded inside `code_health/pip_audit.json` (its `scanned_at` field), so copying or restoring the file does not make an old scan look fresh. A sidecar written before that field existed falls back to the file's modification time, which a copy or cache restore resets to the moment of the copy; a field that is present but unusable, or a sidecar that cannot be read, means scan. Either way, do not cache that directory in CI: a restored scan describes the environment it was taken in, not the one the job built.

## `[tool.forge.doctest]` — opt-in doctest step

Runs `pytest --doctest-modules` so docstring `>>>` examples are executed,
not just present. Enable via `[tool.forge.precommit] enable = ["doctest"]`.

| Key | What it does | Set it when |
|---|---|---|
| `paths` | Scan roots for `--doctest-modules`. | Your doctested code lives elsewhere. |
| `blocking` | Fail the commit on a broken example (else non-blocking WARN). | You want doctest drift to refuse a commit. |

## `[tool.forge.typecheck]` — opt-in type-check step

Runs [pyrefly](https://github.com/facebook/pyrefly) (Rust, stable,
pyproject-native, reads/migrates `[tool.mypy]`). Enable via
`[tool.forge.precommit] enable = ["typecheck"]`. When enabled but
`pyrefly` is absent, the step fails loudly (it does not silently pass).
Non-blocking by default — a type-checker false positive that refuses a
commit trains `--no-verify`.

| Key | What it does | Set it when |
|---|---|---|
| `paths` | Directories added to the roots passed to pyrefly. | Some source lives outside the declared layout. |
| `parts` | Named parts from `[tool.forge.parts]` that replace the declared layout as the roots. | You want to check only part of the tree. |
| `blocking` | Fail the commit on a type error (else non-blocking WARN). | Your type baseline is clean and you want it enforced. |
| `include_tests` | Also scan `test_dirs` alongside `source_dirs` (ignored when `parts` is set). | You type-check your tests too. |

**Which interpreter pyrefly checks against.** The step passes pyrefly no
interpreter, so pyrefly finds one by its own discovery — and may find the
wrong environment: a stale `.venv` in a *parent* directory of the repo,
for instance. The symptom is `missing-import` errors for packages that are
installed in the environment you actually work in, on modules your change
never touched, and `VIRTUAL_ENV` / `CONDA_PREFIX` have been seen not to
override the discovery. Pin the
interpreter with pyrefly's own setting, `python-interpreter-path`, in
`pyrefly.toml` or `[tool.pyrefly]` (`pyrefly dump-config` prints
`Using interpreter: …` to confirm which one it picked). A path is
machine-specific, so it belongs in a local edit you do not commit, not in
the shared config — unless the repo deliberately pins its interpreter.
For a committed setting, pyrefly's portable forms are
`fallback-python-interpreter-name` (an executable name looked up on
`PATH`) and `conda-environment` (an environment name).

The `doc_consistency` step (`verify-forge-doc-consistency`, enabled the
same way) has no config table — it checks that every `[project.scripts]`
CLI is documented in `docs/cli-reference.md`, and is always non-blocking.

The `api_digest_check` step (`forge-gen-api-digest --check`, enabled the
same way) has no config table — it is the **blocking** drift gate for
`docs/api-digest.md`, mirroring how `c4` guards the C4 model. The
default-on `regen_docs` step already regenerates and re-stages the digest
non-blockingly whenever the commit changes its inputs; otherwise it only
checks the digest and warns when it is out of date, leaving it for a
commit of its own. Enable this when you also want a stale or incomplete
digest **refused** at commit time (e.g. to catch a generator error or an
out-of-date digest `regen_docs` would only warn on, or to gate the digest
in CI). Kept opt-in because the
digest changes on nearly every code PR, so the gate adds a
regenerate-before-commit step to routine work. Self-skips when
`docs/api-digest.md` is absent.

Two sibling **provenance gates** (enabled the same way, no config
tables) back the `/forge-pr` regen-verified light path for `forge-resync`
PRs (see the shipped `pr` skill's "Regen-verified light path" section)
— all three gates must pass before a resync diff may skip the reporter
round, and each also works standalone:

- `cli_reference_check` — `forge-gen-cli-reference --check`, the
  blocking drift gate for `docs/cli-reference.md` (mirror of
  `api_digest_check`). Self-skips when the doc is absent.
- `foundation_md_check` — verifies `FOUNDATION.md` byte-reproduces the
  installed forge foundation (the same rule `install-forge-claude-md`
  syncs by; the managed banner carries no version). A hand edit, an
  unmanaged file, a stale copy, or one still carrying the older versioned
  banner fails — run `install-forge-claude-md` once to rewrite it. An **editable-install self-reference** (the
  repo file IS the installed copy, as in forge's own repo) fails too:
  a byte-compare that would approve any edit proves nothing. Self-skips
  when no `FOUNDATION.md` exists.

## `[tool.forge.memory_audit]` — when `/forge-memory-audit` is offered

```toml
[tool.forge.memory_audit]
threshold = 5   # new memories since the last audit before /forge-next offers it
```

`forge-memory-audit status --memory-dir <dir>` reports the new-memory
count against `threshold`, the intake's lessons directory, and the
lesson groups seen twice or more — promotion candidates (FOUNDATION
§12). Lessons live in the intake (below).

## `[tool.forge.intake]` — where sightings are recorded

```toml
[tool.forge.intake]
dir = "docs/intake"        # root of lessons/ and findings/ (relative path inside the repo)
redact = ["<private-name>"] # names findings must never contain (case-insensitive)
```

One committed file per sighting of a problem not yet filed (FOUNDATION
§1): `lessons/` for this repo's own process, `findings/` for a forge
process misbehaving, anonymised for filing upstream. `forge-intake init`
(run by `install-forge-bootstrap`) creates the layout and moves a legacy
`docs/lessons.md` into it; `new` writes a stamped entry; `group` shows
recurrences with the occurrence header a filed issue carries; `retire`
deletes filed entries into `_LEDGER.md`. The `intake_check` pre-commit
step refuses secret-shaped strings in every entry, and in findings also
missing filing fields, evidence citing no `path:line` or `path:symbol`, machine paths and
`redact` names. A `dir` outside the repo falls back to the default with a
warning; skipped when the directory does not exist.

---

## `[tool.forge.smart_test]` — change-scoped test selection

Tunes [`forge-smart-test`](../docs/cli-reference.md#forge-smart-test), which runs
only the tests your change set affects. **No tests run at commit time** —
there is no `smart_test` pre-commit step; the CLI and the
`/forge-smart-test` skill work without any config, and CI carries the
periodic truly-all run (see [`ci-recipe.md`](ci-recipe.md)). Depth model and the
speed/coverage trade-off: [`forge-docs/smart-test.md`](smart-test.md).

| Key | What it does | Set it when |
|---|---|---|
| `paths` | Scan roots for the import graph (extra roots added to the repo layout). | Your code/tests live outside the configured `source_dirs`/`test_dirs`. |
| `follow_mock_patches` | Also treat `unittest.mock.patch("pkg.mod.attr")` string targets as dependency edges — `patch`/`patch.dict`/`mock.`/`mocker.` forms (`patch.object` is covered by its import). **Usually a no-op:** a test that patches `pkg.mod.attr` almost always also `import`s `pkg.mod`, so the patch edge duplicates an import edge that already selects the test. Changes selection only for the genuine patch-*only* case (chiefly `patch.dict("sys.modules", {…})` against a deferred import). Orthogonal to module naming — does not fix a source-dir/import-root mismatch. | Your tests couple to code purely through patching, with no import of the target (e.g. `sys.modules` injection). |
| `coverage_validate` | After the static pass, union the tests whose recorded coverage **contexts** touch a changed line (needs `coverage_json`). Catches runtime-only links (fixtures, dynamic dispatch). | You have a fresh per-test coverage export and want belt-and-suspenders selection. |
| `coverage_json` | Path to a `coverage json --show-contexts` export (recorded with `pytest --cov-context=test`) for `coverage_validate`. Also settable per-run via `--coverage-json`. A stale export under-selects — regenerate on `full` runs. | You enabled `coverage_validate`. |
| `lifecycle_skip_days` | Quiet window (days) after which an untouched development-marked test file leaves ordinary full runs (lifecycle-skipped, always reported; `--all-tests` re-includes). | You want a faster/slower demotion clock for stale development tests. |
| `nonpython_ignore` | fnmatch globs for changed non-Python paths that cannot affect tests; anything else escalates the run to full (safe fallback). | You have non-Python paths the default list doesn't cover. |
| `safe_fallback` | What a changed non-Python path outside `nonpython_ignore` does: `escalate` (run the full suite), `warn` (log every such path and keep the selected depth), `off` (ignore them; one warning says so). A changed conftest outside the test roots always escalates. An unknown value escalates with a warning. | Full-suite escalations cost more than the under-selection risk you accept — see the smart-test doc's "Safe fallback". |
| `commit_directive_re` | Regex for `--from-commit-message` to read a depth directive from the branch's commits, `base..HEAD` newest first (named groups `n` / `full`). | Your CI tags commits with a different directive syntax. |

## `[tool.forge.telemetry]` — resource profiling

Governs [`forge-telemetry`](../docs/cli-reference.md#forge-telemetry) (`forge-telemetry
-- <cmd> ...`) and `forge-smart-test --telemetry`: process-tree RSS + host CPU
sampled while the wrapped command runs, written to `code_health/telemetry.log`
(+ `telemetry.png` with matplotlib). Needs the `[telemetry]` extra
(`psutil` + `matplotlib`); invocation is always explicit — there is no
ambient enable switch. Usage guide, an example chart, and how to read a
profile: [`docs/telemetry.md`](../docs/telemetry.md).

| Key | What it does | Set it when |
|---|---|---|
| `sample_interval` | Seconds between samples (floored at 0.1). | Long runs drown the log (raise it) or short runs need finer resolution (lower it). |
| `plot` | Render `code_health/telemetry.png` alongside the text log when matplotlib is importable; otherwise text-only, logging a skip notice. | You never want the chart artifact. |

## `[tool.forge.layering]` — opt-in layer-composition gate

Drives [`forge-audit-layering`](../docs/cli-reference.md#forge-audit-layering) and
the optional `layering` pre-commit step. **Off by default** — the audit
reports nothing and the step self-skips unless at least one
`[[tool.forge.layering.layer]]` table exists. The contract is *positive*:
each direct child of a layer's package must reach every layer named in
`composes_all_of` through its transitive internal-import closure —
"must be built on X", which import-permission tools cannot express.
Pre-existing violations report as LOW and never block (the diff is the
baseline); a violation in an **added or renamed** module fails the step.
The layer tables are the enforcement source; a C4 model
(`[tool.forge.c4]`) describing the same packages stays the *descriptive*
view — keep the two aligned when both exist.

**What it does not express, and will not.** Two rules are the complement
of this one, and an import-permission tool (import-linter and its kin)
expresses both natively: **direction**, that a layer's members may not
import upward, and **forbidding** a named import outright. A child that
reaches both of two layers satisfies `composes_all_of` however its edges
point, and a package in no layer cannot be named by any clause — give it
a layer of its own with no `composes_all_of` if it must be nameable.

**It also fits some layers much better than others.** The clause is
sharp where every member shares a seam, and misfits a layer of
heterogeneous members, where a leaf that correctly imports nothing gets
flagged and the contract degrades into an `exempt` list. A layer needing
most of its children excused is a sign the clause is wrong for that
layer, not that the exemptions need better wording.

```toml
[[tool.forge.layering.layer]]
name = "pipelines"
package = "myproj.pipelines"
composes_all_of = ["domain"]
exempt = ["legacy_import_job"]   # visible, per-child exemptions

[[tool.forge.layering.layer]]
name = "domain"
packages = ["myproj.models", "myproj.rules"]   # multi-package layer
```

Scan roots are **source-only** by default: `[tool.forge].source_dirs` → smart
auto-detect, plus `[tool.forge.layering].paths` (the shared
`resolve_tool_roots` seam) — test directories are never scanned unless
named via explicit `--roots`, so a test package mirroring a source
namespace is not evaluated as a layer child.

| Key (per layer) | What it does |
|---|---|
| `name` | Layer name, referenced by other layers' `composes_all_of`. Must be unique — a duplicate is a config error. |
| `package` | Dotted package prefix owning the layer's modules. Exactly one of `package` / `packages` per layer — omitting both or setting both is a config error. |
| `packages` | Non-empty array of dotted prefixes for a layer spanning several top-level packages. Composing *any* of the prefixes satisfies a `composes_all_of` clause naming this layer. |
| `composes_all_of` | Layer names each direct child must compose (reach in its import closure). Omit for layers that are only *targets*. |
| `exempt` | Direct-child names excluded from evaluation — rendered as REVIEW findings so exemptions stay visible. Bare names: one entry covers a same-named child under every prefix. |

Config validation is strict — never coercing, never silent. Each of the
following produces a single HIGH config-error finding (anchored at
`pyproject.toml`):

- Omitting both `package` and `packages`, or setting both on one layer
- A non-string `name` or `package`; a `packages` that is not a non-empty
  array of strings
- A duplicate layer `name` (the first definition wins)
- A layer whose prefixes match **no modules on disk** (typo'd or emptied
  namespace) — one loud finding, and the layer is skipped as a
  `composes_all_of` target instead of failing every child of every
  composing layer

### `require_all_classified` — coverage gate for package-dissolve refactors

| Key (table-level) | What it does |
|---|---|
| `require_all_classified` | Every **top-level** source package must be classified — reached by some layer's prefix, or listed in `unclassified_allow`. An unclassified package is a **blocking HIGH** finding anchored at the package's first module. |
| `unclassified_allow` | Deliberate opt-outs, surfaced as REVIEW findings (visible, reviewed — never silent). A stale entry (matches no discovered package) or a redundant one (names an already-classified package) is flagged for removal. |

Why: `packages = [...]` makes a multi-package domain *expressible*; this
gate makes it *safe under refactoring*. When a dissolving umbrella
package promotes code into new top-level packages, each promotion must
be added to its domain's `packages` list — forget it and the layering
gate silently stops seeing exactly the code just moved. With the gate
on, the omission **fails at commit** instead.

Two things to know before enabling:

- **Granularity is top-level only.** A package counts as classified when
  any layer prefix shares its first dotted segment — so in a single-root
  layout (everything under `myproj.`), the root is always classified and
  the gate adds no protection; it earns its keep in multi-root layouts
  where dissolves mint new top-level packages. A new *sub*-package under
  an already-classified root is likewise not covered.
- **Findings are HIGH immediately, with no pre-existing baseline.** Turning
  the flag on with existing unclassified packages blocks commits until each
  is classified or allow-listed — seed `unclassified_allow` with the
  current unclassified set at opt-in, then shrink it deliberately.

`require_all_classified = true` with zero configured layers is a config
error, not a silent no-op.

## `[tool.forge.env_sync]` — install-freshness gate (default-on)

Runs **first** in the default sequence. A deadly-fast, in-process
`importlib.metadata` check (no subprocess, no network): every CLI declared
in this repo's `[project.scripts]` must be an installed console script.
Editable installs do **not** auto-register new entry points, so when a PR
adds a CLI, a contributor who hasn't reinstalled is silently missing it and
the gate runs old code. This catches that up front with the exact reinstall
command — it never installs anything itself (FOUNDATION §2). Self-skips when
there is no `[project.scripts]` table, the package isn't installed at all, or
the run is CI (a fresh runner checkout legitimately predates install —
FOUNDATION §15).

| Key | What it does | Set it when |
|---|---|---|
| `blocking` | Refuse the commit when a declared CLI is missing from the install (else non-blocking WARN). | You want stale-install drift surfaced without blocking — e.g. a repo where contributors don't editable-install their own package. |
| `rebuild_command` | The command the `auto_rebuild` step runs to heal a stale install (see below). With no command set, nothing auto-runs — `env_sync` stays detect-only. | You want a stale install fixed automatically instead of blocking the commit. Forge sets `"./dev/setup.sh"`. **Never set a bare `pip install`** — FOUNDATION §2. |

### `auto_rebuild` — heal before `env_sync` blocks (default-on, opt-out)

The `auto_rebuild` step runs **before** `env_sync`. When a pulled change adds a
`[project.scripts]` CLI and the editable install goes stale, `env_sync` would
block the very next commit. `auto_rebuild` heals it first: if a declared
console script is missing **and** `[tool.forge.env_sync].rebuild_command` is
set, it runs that command so `env_sync` (and every `require_cli` in the run)
see a fresh install.

It is bounded so it never installs unprompted (FOUNDATION §2): it acts only
when a script is actually missing, only with an **explicitly configured**
`rebuild_command` (a repo that sets none is untouched — the step self-skips),
only interactively (skips CI / non-interactive), and never when the
**`FORGE_NO_AUTO_REBUILD`** environment variable is set — the per-contributor
opt-out. Non-blocking: a failed rebuild warns and `env_sync` still renders its
actionable block.

```bash
# Disable auto-rebuild for your shell / this commit:
export FORGE_NO_AUTO_REBUILD=1
```

> **Trust boundary.** `rebuild_command` is the one pre-commit setting whose
> *command itself* comes from `pyproject.toml` (every other step runs a
> hardcoded CLI). It runs on a contributor's machine at commit time, so a PR
> that adds or changes `rebuild_command` deserves the same scrutiny as a change
> to `.githooks/pre-commit` or a new `[project.scripts]` entry. It is run as
> argv via `shlex.split` (never `shell=True`) and never in CI, but treat it as
> trusted-repo-only config.

## `[tool.forge.docstring_coverage]`

Forge-specific keys for the docstring-coverage reporter. (The coverage *gate*
itself — threshold, excludes, ignores — lives in `[tool.interrogate]` below;
these are the keys interrogate has no concept of.)

### Docstring enforcement — three deliberate layers

Forge ships THREE docstring enforcement mechanisms (FOUNDATION §8); they
overlap on purpose, each catching what the others miss:

| Layer | What it enforces | Scope | Blocking? |
|---|---|---|---|
| **ruff D100–D107** (`select = ["ALL"]`) | Docstring present on every module / class / public function / method / `__init__` / magic method | Modified files | YES |
| `verify-forge-docstrings` (`docstring_verification`) | If a docstring exists: **Args** match the signature, **Returns** present for non-`None` returns, no `self` / `cls` / `Returns: None` anti-patterns | Modified files | YES |
| `verify-forge-docstring-coverage` (`docstring_coverage`) | Aggregate % across the tree; per-file table; `MISSING:` list for the fixer; optional badge | Full `src/` tree | **NO — reporter** |

**Why interrogate is non-blocking:** ruff D100–D107 are the actual gate — a
missing docstring on a public symbol is refused there. Interrogate measures
**aggregate coverage across the full tree** (ruff only sees the diff) and
surfaces a `MISSING:` list `forge-precommit-fixer` acts on. Trivial nested
functions / closures are exempt (`ignore-nested-functions`), so blocking
here is redundant. `[tool.interrogate]` is the single source of truth for
the gate config (default threshold `fail-under = 90`, tighten per
FOUNDATION §4).

> **Naming — one thing, three names.** The config section
> `[tool.forge.docstring_coverage]`, the generated badge file
> `.badges/docstring-coverage.svg`, and what's colloquially called "the
> interrogate badge" are all the **same single artifact**: forge's
> docstring-coverage reporter, which is powered by
> [interrogate](https://interrogate.readthedocs.io/). The **canonical name is
> `docstring_coverage`** — forge names config sections by *responsibility*,
> not by the tool that backs them (`[tool.forge.typecheck]` not `pyrefly`,
> `[tool.forge.doctest]`, `[tool.forge.docstring_coverage]`), while reading
> the tool's own native `[tool.interrogate]` section directly. The badge SVG
> follows the same name — `.badges/docstring-coverage.svg` (see the ⚠️ upgrade
> note in `CHANGELOG.md`).

| Key | What it does | Set it when |
|---|---|---|
| `paths` | Directories **added** to the scan roots for the coverage report and badge, on top of the repo-wide layout above; set this only when docstring-coverage should scan something extra. Paths resolving outside the repo are rejected. | You want coverage scoped differently from the rest of forge — otherwise prefer setting `[tool.forge].source_dirs` once. |
| `badge` | Generate **interrogate's own** coverage badge (via `interrogate.badge_gen`) to `.badges/docstring-coverage.svg` for README embedding. forge invokes interrogate as a library, so this opt-in triggers the badge programmatically. | You want a coverage badge in your README. |

## `[tool.forge.c4]` — C4 architecture model

Configures `forge-gen-c4`, which emits a [C4](https://c4model.com) model
(Structurizr DSL by default, plus an offline HTML or raw Mermaid view) from
forge's import graph + a human-authored model. Opt into the `c4` pre-commit
step (`forge-gen-c4 --check` — keeps the committed diagram in sync with the
import graph) **by presence** of this table; it self-skips otherwise.

| Key | What it does | Set it when |
|---|---|---|
| `config` | Path to a standalone model file; a root `c4.toml` is auto-detected when present. | You keep the verbose model in its own file (like `ruff.toml`) rather than inline. |
| `output` | Where the generated Structurizr DSL is written. | You want the DSL artifact elsewhere. |
| `readme` | README path for the managed C4 block — one Mermaid diagram per level (System Context, Containers, then one per container's components), so the page is read as progressive zoom. Unset → no block is written. | You want the architecture embedded in a README. |
| `direction` | Graph direction for every generated diagram (`"LR"` or `"TB"`); threads into the Mermaid `graph` header and the DSL `autolayout`. | Layered container models read better top-to-bottom. |
| `edges` | Whether import-**derived** ("depends-on") edges are drawn: `"imports"` / `"both"` draw them, `"declared"` draws only hand-authored `[[relationship]]` edges. Declared edges always render. | You want a curated conceptual flow instead of the noisy import graph. |
| `container_edges` / `component_edges` | Per-view override of `edges` for the Container view / the per-container Component views. | You want the Container view to show a clean curated flow while Component views keep real import coupling. |
| `strict_coverage` | Makes `forge-gen-c4 --check` **fail** on any module mapped to no `[[component]]`, or any declared component prefix matching zero real modules (typo / dead prefix). | You use the component table as a drift-checked "every module accounted for" map and want stale entries to fail CI, not just warn. |
| `blocking` | Whether the `c4` pre-commit step **refuses** the commit when `forge-gen-c4 --check` exits non-zero. `false` reports the same finding as a non-blocking `WARN` instead — drift, an invalid model and an unsatisfied `required` relationship alike. | You are restructuring packages and want the drift reported without every move refusing the commit. |

**Every output is levelled.** The DSL, the managed README block and
`--format html` all carry the same C4 view set: System Context, then Containers,
then one Component view per container that owns components — read as
progressive zoom rather than one diagram holding everything. The committed
block stays the unfiltered picture; `render.include_tags` / `exclude_tags` and
`render.route_views` slim only the browsable HTML and PDF, so two repos sharing
a model commit the same diagrams.

That makes **container boundaries the thing that decides readability**: a
container owning a dozen components produces one dense Component view, and the
answer is more containers rather than a different layout. C4's test is whether
something is separately runnable, so a repo shipping many commands is usually
several containers. `component_edges = "declared"` is the other lever — it
drops import-derived edges from that level and keeps your curated
`[[relationship]]` ones, at the cost of the derived picture appearing only in
the DSL.

The model itself — the `system` / `person` / `external` / `container` /
`component` / `relationship` tables — lives in the external `c4.toml` (pointed
at by `config`) or inline under `[tool.forge.c4]`. With a model file in play,
the inline table is **overlaid** on it rather than ignored: tables merge key by
key, so a single knob kept in `pyproject.toml` takes effect while the file
supplies the rest, and arrays like `[[component]]` replace wholesale when the
inline table declares them. `config` is the one key read from `pyproject.toml`
only — it selects the file. The component-to-component edges are
machine-derived from the import graph; everything else is human-declared.

**`--format html` renders each C4 view (System Context / Containers / one per
container's Components) on its own scrollable tab**, at intrinsic size — large
models pan rather than shrink. Actors are grouped into an "Actors" band. The
diagrams are laid out by the **ELK engine** (vendored offline alongside Mermaid,
with a dagre fallback), which routes the Container view's dense cross-cluster
`container → external` edges far more cleanly than Mermaid's default dagre. The
emitted HTML is **fully offline**: it sidecars `mermaid.min.js` and
`mermaid-layout-elk.iife.min.js` next to itself, so keep all three files
together if you move the page. `[tool.forge.c4].direction` (above) orients every
diagram.

**Modeling reach.** `[[person]]` accepts an optional `container = "<name>"`
(now resolving to a container **or** a component) to target a subsystem rather
than the system as a whole. A `[[relationship]]`'s `source` / `destination`
may name **any** declared element — person, container, component, or external
system — so you can express container↔container edges, an actor → a specific
component, and produce/consume data flows (a component "publishes results to"
an external store, another "reads results from" it). An endpoint matching no
element warns and is skipped.

**Required edges.** A `[[relationship]]` may add `required = true`, which turns
it from a drawing into a **contract**: `forge-gen-c4 --check` fails unless the
source component's modules actually reach the destination component's in the
import graph, directly or transitively. This is the component-level counterpart
of `composes_all_of` in `[tool.forge.layering]`, so a composition rule can move
onto the architecture model without losing its must-reach half, and both answer
over the same **runtime** graph: an import that exists only under
`if TYPE_CHECKING:` satisfies neither, since it is erased at runtime. The drawn
diagram still counts such imports — the contract does not. Because the answer
comes from imports, both endpoints must be **components** (naming a person,
container or external system fails at model load, as does naming one component
twice), and the flag is meaningless on the runtime and subprocess edges a declared
relationship otherwise exists to capture. `required` needs no config key to
enable — it is per-edge opt-in already; `[tool.forge.c4].blocking = false`
downgrades its findings along with the rest of the step. When an external is the destination of a declared
relationship, the generic `system → external` edge is suppressed in the views
where the specific edge renders (Container / flat); the System Context view
keeps its clean radial `system → external`.

**Activation & tags.** Every `[[person]]` / `[[external]]` / `[[container]]` /
`[[component]]` accepts `active = false` (equivalently `hidden = true`) and
`tags = ["..."]` (each tag one token of letters, digits, `-` or `_`; anything
else is refused at load). A deactivated element stays in `c4.toml` but is omitted from
**all** generated outputs — along with the components an inactive container owns
and any relationship or import-derived edge that would dangle — so you author one
complete model and render slimmer views from it. `tags` drive the
`[tool.forge.c4.render].include_tags` / `exclude_tags` view filters (above), which
slim the **HTML/PDF views** by tag while leaving the committed DSL, README block,
and `--format mermaid` canonical. With
nothing flagged, output is unchanged.

```toml
[[container]]
name = "Legacy importer"
active = false        # kept in c4.toml, dropped from every view + the DSL

[[external]]
name = "Datadog"
tags = ["third-party"]   # exclude_tags = ["third-party"] slims it from views
```

**Grouping into bands.** `[[container]]` and `[[external]]` accept a
`group = "<band name>"`. In the **Container view**, elements sharing a `group`
cluster into one labelled band — containers band inside the system boundary,
externals beside it — so a dense system reads as a few organized zones
("Capabilities", "Our infrastructure", "Third-party", …). Ungrouped elements
render flat, unchanged. **A `group` on a `[[component]]` or a `[[person]]` is
refused at model load**: components are never banded inside their container, and
every person is placed in one fixed `Actors` band, so the key would be stored
and never read. Thin a dense Component view with `direction`, `tags` or
`render.route_views` instead.

```toml
[[container]]
name = "Auth"
group = "Capabilities"

[[container]]
name = "Postgres"
group = "Our infrastructure"
```

**Interactive HTML.** Each `--format html` diagram is interactive: hover a
node to reveal it, its incident edges, and their neighbours (the rest dim, while
the connection labels stay readable); click a container to jump to its
Components tab. Inline JS/CSS, fully offline, per-tab.

**PDF export.** `forge-gen-c4 --format pdf` writes a multi-page **vector** PDF
(`docs/architecture.pdf` by default). By default (`pdf_fit = "auto"`) **each C4
view prints to exactly one page, sized to that diagram** (tight crop — no
letterbox, no blank trailing sheet, the title always with its own diagram), so
the PDF page count equals the number of views and the reader's page/thumbnail nav
lines up with the diagram list one-to-one. It does this by rendering each view
separately and concatenating the single pages with **`pdfunite`** or **`qpdf`**
(poppler / qpdf — commonly present; if neither is installed it falls back to a
single fixed-page print). Mermaid renders client-side, so forge drives an
already-installed headless browser (Chrome / Chromium / Edge / Brave,
auto-detected; set `FORGE_C4_BROWSER=/path/to/browser` to pin one) via
`--print-to-pdf` — no new Python dependency and no network. If no browser is found
it says so and points at the manual route (open the `--format html` page, then
Print → Save as PDF). The page setup is tunable:

<!-- forge:config:c4-pdf:start -->
| Key | Default | What it does |
|---|---|---|
| `pdf_fit` | `"auto"` | `auto` (default) sizes **each page to its own diagram** — one tight page per view (needs `pdfunite`/`qpdf`; falls back to `contain` without them). `contain` scales every view to fit **one fixed page** (uniform pages; a wide-short view letterboxes). `width` fits a fixed page's width only (a tall view may span extra pages). |
| `pdf_page_size` | `"A4"` | Fixed-page size for `contain`/`width`: `A4`, `A3`, `A5`, `Letter`, `Legal`, `Tabloid` (unknown → A4). Ignored by `auto`. |
| `pdf_orientation` | `"landscape"` | `landscape` or `portrait` — `contain`/`width` only. |
| `pdf_margin` | `10` | Page margin in millimetres. |
<!-- forge:config:c4-pdf:end -->

**SVG export.** `forge-gen-c4 --format svg` writes **one standalone vector SVG
file per view** — `<stem>.<view-slug>.svg` next to `--output` (default
`docs/architecture.svg` → `docs/architecture.system_context.svg`,
`…containers.svg`, one per Component/route view). It reuses the same offline page
and already-installed headless browser as `--format pdf` (no new dependency, no
network), capturing each view's Mermaid-rendered `<svg>` — serialized in-browser
to well-formed XML at the diagram's intrinsic size, so each file opens crisp in a
browser, Inkscape, or an `<img>`/`<object>` embed. Like PDF, an SVG is a
browser-rendered artifact (non-reproducible coordinates), so `--check` is a
no-op, not a drift gate.

**Legibility of dense views.** With `auto` each view is at natural scale (never
shrunk), so legibility is a *layout* question, not a page-fit one. If a view is a
wide directional strip, compact it: group elements into
[bands](#toolforgec4render--html-rendering-knobs) (`group`), or set
`direction = "TB"` on `[tool.forge.c4]`. ELK's node/layer spacing is tunable
via `elk_node_spacing` / `elk_layer_spacing` / `elk_base_value` (see the render
knobs below); other native ELK options (`elk.aspectRatio`) are not reachable
through Mermaid's config today. **Note:** the non-hierarchical ELK engines
(`layout = "elk.stress"` / `"elk.force"`) are **rejected** — they drop
cross-cluster edges and overlap nodes on C4's multi-cluster views.

See [`docs/c4-architecture.md`](../docs/c4-architecture.md) for the design and
rationale, and [`skills/c4/SKILL.md`](../skills/c4/SKILL.md) for building a
model interactively.

### `[tool.forge.c4.render]` — HTML rendering knobs

Tunes the offline `--format html` view only — the DSL, README block, and
`--format mermaid` output are unaffected. Most keys pass straight through to
the page's `mermaid.initialize(...)`; the view filters at the end of the second
table are forge's own, and say so in place of a Mermaid setting. **All keys are
optional; the defaults reproduce the shipped look** (wrapped, auto-sized labels
+ the ELK layout), so you only set a key to deviate. Unknown keys are ignored.
Lives under `[render]` in a standalone `c4.toml`, or inline under
`[tool.forge.c4.render]` — set in both, the inline value wins, key by key.

<!-- forge:config:c4-render:start -->
| Key | Default | → Mermaid (scope) | What it does |
|---|---|---|---|
| `wrapping_width` | `220` | `flowchart.wrappingWidth` | Px width Mermaid wraps a label at. Descriptions arrive pre-wrapped, so this only catches lines still wider. |
| `html_labels` | unset | `htmlLabels` (root) | Render labels as HTML. Set `false` to dodge the Firefox empty-label bug (#5785). |
| `font_family` | unset | `fontFamily` (root) | Font stack (offline-safe stacks only — no web fonts). |
| `font_size` | unset | `fontSize` (root) | Base font size. |
| `node_spacing` | unset | `flowchart.nodeSpacing` | Gap between sibling nodes. **Honored under `layout = "dagre"` only** — the ELK engine ignores it; use `elk_node_spacing` for the ELK default. |
| `rank_spacing` | unset | `flowchart.rankSpacing` | Gap between ranks/layers. **Honored under `layout = "dagre"` only** — ELK ignores it; use `elk_layer_spacing` under ELK. |
| `elk_node_spacing` | unset | `elk.spacing.nodeNode` | Gap between sibling nodes under **ELK** (the ELK counterpart of `node_spacing`). Raising it visibly widens within-layer gaps. `unset` keeps the bundle default. |
| `elk_layer_spacing` | unset | `elk.layered.spacing.nodeNodeBetweenLayers` | Gap between layers under **ELK** (counterpart of `rank_spacing`). |
| `elk_base_value` | unset | `elk.spacing.baseValue` | ELK master spacing all unset per-pair spacings derive from — raises every gap proportionally. |
| `padding` | unset | `flowchart.padding` | Inner node padding. |
| `custom_css` | unset | `themeCSS` (root) | Raw-CSS escape hatch injected into the diagram. Every element's `tags` are emitted as Mermaid CSS classes on its node (e.g. `.agent`), so this can style by role — see the [element tag vocabulary](../docs/c4-architecture.md) for the reserved tag set. |
| `layout` | `"elk"` | `layout` (root) | `elk` (= `elk.layered`) or `dagre` — the two supported, **hierarchy-aware** engines (they keep C4's clusters separated and route every edge). ELK routes dense cross-cluster edges more cleanly and tunes spacing via `elk_node_spacing` / `elk_layer_spacing`; `dagre` tunes `node_spacing` / `rank_spacing`. The organic ELK engines (`elk.stress` / `elk.force` / `elk.radial`) are **rejected at config-load** — they silently drop edges + overlap nodes on multi-cluster views. |
| `node_placement_strategy` | `"NETWORK_SIMPLEX"` | `elk.nodePlacementStrategy` | ELK node placement (`BRANDES_KOEPF`, `NETWORK_SIMPLEX`, …). |
| `force_node_model_order` | `true` | `elk.forceNodeModelOrder` | Preserve declared node order. |
<!-- forge:config:c4-render:end -->

**Step 2 — theming + advanced ELK** (optional):

<!-- forge:config:c4-render-advanced:start -->
| Key | Default | → Mermaid (scope) | What it does |
|---|---|---|---|
| `theme` | `"neutral"` | `theme` (root) | Must be `"base"` for `theme_colors` to apply. |
| `theme_colors` | `{}` | `themeVariables` (theme vars) | Hex color overrides (e.g. `primaryColor`, `lineColor`, `tertiaryColor`); applied only under `theme = "base"`. |
| `diagram_padding` | unset | `flowchart.diagramPadding` | Padding around the whole diagram. |
| `consider_model_order` | unset | `elk.considerModelOrder` | ELK ordering hint (e.g. `NODES_AND_EDGES`). |
| `merge_edges` | `false` | `elk.mergeEdges` | Merge parallel edges. |
| `cycle_breaking_strategy` | unset | `elk.cycleBreakingStrategy` | ELK cycle-breaking (e.g. `GREEDY_MODEL_ORDER`). |
| `include_tags` | `[]` | _(HTML/PDF view filter)_ | When set, the HTML/PDF views keep only elements carrying one of these tags. The DSL, README block, and `--format mermaid` are canonical and unaffected. |
| `exclude_tags` | `[]` | _(HTML/PDF view filter)_ | The HTML/PDF views drop elements carrying any of these tags (applied after `include_tags`). The DSL / README / `--format mermaid` are unaffected. |
| `route_views` | `[]` | _(HTML/PDF extra tabs)_ | List of component names; each adds one extra HTML/PDF tab scoped to that component and the components one edge hop away — isolating a single relationship path out of a dense Container view. A name matching no connected component warns and is skipped. Unset adds no tab (canonical view set unchanged). |
<!-- forge:config:c4-render-advanced:end -->

```toml
[tool.forge.c4.render]
wrapping_width = 260
layout = "elk.layered"
theme = "base"

[tool.forge.c4.render.theme_colors]
primaryColor = "#eef4ff"
primaryBorderColor = "#3b6fb0"
lineColor = "#5a7a9a"
```

**Caveats** (Mermaid limitations, not forge's): subgraph / boundary titles may
ignore `wrapping_width` (Mermaid #6110); ELK sizes nodes from the **wrapped**
label, so there is no separate node-size override.

## `[tool.forge.cve_usage]` — usage-scoped CVE filter

A **second stage** on top of `pip_audit`. `pip_audit` flags vulnerable
*packages* (every CVE in your dependency tree); `verify-forge-cve-usage`
flags vulnerable *usage* — it greps your source for the patterns of CVEs
`pip-audit` is **currently** reporting, so you only see a warning when the
vulnerable code path is actually present.

**Opt in by presence** of a `cve_usage_patterns.toml` map at the repo root —
a `CVE-ID → {package, patterns, risk, mitigation}` table (your config; every
repo's vulnerable surface differs). The step self-skips when the map (or
pip-audit) is absent. It is **non-blocking** (advisory). A pattern is checked
only while its CVE is live, so upgrading the package makes the warning
disappear — a resolved CVE leaves nothing to prune.

The check can only search for a CVE you wrote a pattern for, so the log
opens with how many of the reported CVEs it checked (`Checked k of n
reported CVEs …`) and names every one it did not — no entry, or an entry
with no usable pattern (`patterns` not a list, empty, or a regex that does
not compile). Any unchecked CVE renders the step `WARN`; the all-clear
sentence appears only when every reported CVE was checked. A newly
reported CVE therefore shows up as NOT checked until its pattern is added.

Matching is line-based and skips **full-line comments** only — a pattern
mentioned in a trailing `# …` comment on a code line can still match, so keep
patterns specific to the genuinely vulnerable call.

```toml
# cve_usage_patterns.toml (repo root)
["CVE-2024-0001"]
package = "lxml"
patterns = ['lxml\.etree', 'from lxml import etree']
risk = "only exploitable parsing untrusted XML"
mitigation = "ensure XML sources are trusted"
```

| Key | What it does | Set it when |
|---|---|---|
| `paths` | Directories added to the scan roots, on top of the shared layout. | The vulnerable surface lives outside your normal source roots. |

## `[tool.forge.changelog]` — opt-in CHANGELOG gates

Two opt-in pre-commit steps for **single-track, tag-versioned** repos
following the [consumer changelog convention](../docs/consumer-release.md)
(enable via `[tool.forge.precommit] enable = ["changelog_version",
"changelog_updated"]`):

- **`changelog_version`** — the declared-version gate: every `##`
  heading is a recognized `vX.Y.Z` (a stray `## Unreleased` fails),
  headings strictly decrease, the latest `v*` tag has an entry, the top
  heading is never *behind* the latest tag (equality is valid — the
  normal state right after a release is cut), and on a feature branch no
  entries gain content under an already-released heading since the merge
  base (the stranded-entries race). Self-skips without a root
  `CHANGELOG.md`; in fragments mode it becomes the fragment gate.
- **`changelog_updated`** — the per-PR freshness gate: a change set that
  touches a changelog-requiring path without touching `CHANGELOG.md`
  fails (in fragments mode: without a `changelog.d/` fragment that is
  committed or staged — one that exists only in the working tree is named in
  the refusal but does not count, and neither does a gitignored one). Self-skips without a `CHANGELOG.md` and on the base branch;
  genuine no-version changes opt out via env, branch token, or commit
  tag — see the ["No-version opt-out"](../docs/consumer-release.md#enforcement)
  in `docs/consumer-release.md` for all three signals.

| Key | What it does | Set it when |
|---|---|---|
| `blocking` | Findings fail the commit; `false` downgrades both steps to a WARN. In fragments mode that covers the whole fragment gate — structure, the one-fragment rule and bullet length alike — while assembly and tagging still refuse a fragment they cannot read. | Staged adoption on a repo with a messy changelog history. |
| `exempt_paths` | Path prefixes `changelog_updated` ignores. | Scratch/experimental dirs whose changes need no entry. |
| `require_paths` | Prefixes that always require an entry, overriding `exempt_paths` (checked first). | A shipped subtree inside an otherwise exempt dir. |
| `mode` | Changelog model: `headings` (shared top-heading bullets) or `fragments` (per-PR `changelog.d/` files, level-only bump, assembled once at release — zero merge conflicts; CHANGELOG becomes an output, and the release version is computed by the assembler: `forge-changelog release` / `next-version`). | Parallel PRs keep colliding on the changelog. |
| `precommit_enforce` | `false` = deferred mode: local commits (human or agent) self-skip `changelog_updated`; genuine CI keeps failing — with an expected-until-wrap-up message — until the entry lands at PR wrap-up. See the ["Deferred entry timing"](../docs/consumer-release.md#enforcement) chain. | High-parallelism repos hitting mid-PR changelog merge conflicts. |

`precommit_enforce` and `blocking` are independent axes — timing vs
severity. With both `false`, CI's deferred check degrades to a WARN, so
the "red until wrap-up" guarantee no longer holds; keep `blocking =
true` when opting into deferred mode.

## `[tool.forge.release]` — fragments-mode release cadence

```toml
[tool.forge.release]
auto = "merge"
```

- **`auto`** (string, default unset): in a repo **without** a plugin
  manifest, `"merge"` enables tag-per-merge — the tag-release workflow runs `forge-changelog auto-tag` on every
  push to the base branch, cutting an annotated tag from the last tag
  plus the strongest semver level among the fragments merged since it
  (tag-tree membership marks fragments consumed). Tag refs sit outside
  branch rulesets, so no base-branch write access is needed. Any other
  value downgrades the job to a **loud pending-fragments warning** — a
  fragments-mode repo can never accumulate unreleased merges silently.
  Changelog assembly happens at `forge-changelog release` PRs, which
  may collate several auto-cut tags.
  **Single-track model**: tag-tree membership relies on consecutive
  tags sharing linear ancestry on the base branch — run `auto-tag`
  only from merges to that one branch (the shipped workflow does).

## `[tool.forge.badges]` — README status badges

`install-forge-readme-badges` writes a **drift-aware managed block**
(`<!-- forge:badges:start/end -->`) of status badges into your README;
content outside the markers is preserved on re-run. shields.io URLs where a
hosted source exists (CI, Python version, Ruff, license, forge channel,
Claude Code) and the local `.badges/docstring-coverage.svg` when present.
Wired into `install-forge-bootstrap`.

| Key | What it does | Set it when |
|---|---|---|
| `enabled` | Opt into writing the badge block. | You want forge to maintain a badge row in your README. |
| `readme` | README file the block is written into. | Your readme has a different name/path. |
| `workflow` | Workflow file under `.github/workflows` the CI badge points at. Unset, forge picks `ci.yml`/`ci.yaml`, else the first workflow whose `on:` includes `pull_request`; with neither it keeps the README's existing CI badge and warns. | The CI workflow has another name and is not `pull_request`-triggered. |

## `[tool.interrogate]` — native section, read by forge

This is **interrogate's own** config section (not forge's). forge reads it
directly for the docstring-coverage gate; you configure it exactly as you would
for standalone interrogate.

| Key | Default | What it does |
|---|---|---|
| `fail-under` | `90` | Coverage threshold. Set to your current passing baseline, raise over time (FOUNDATION §4, §8). |
| `exclude` | – | Globs to exclude from the scan. |
| `ignore-*` | `false` | The standard interrogate ignore flags (`ignore-init-method`, `ignore-nested-functions`, …) — forge passes them through. |

Example:

```toml
[tool.interrogate]
fail-under = 100
ignore-nested-functions = true
```

---

## Discovering and verifying your setup

```bash
forge-config --list
```

prints every `[tool.forge.*]` key forge reads (current value or `<default>`),
names the native sections like `[tool.interrogate]` it reads, and lists a
**Suggested setup** block for recommended-but-unset keys — so you (or an agent)
know precisely what to add. Run it after `install-forge-bootstrap`, after a
`forge-upgrade`, or any time you're unsure what forge is reading.

---

## Logging convention

The rule (FOUNDATION §9): use your repo's documented logging entry point —
your `CLAUDE.md` names it when you do not adopt `common.logging`. This page
holds the pattern.

- **In modules:** `logger = get_logger(__name__)` from `common.logging`.
  Never attach handlers in modules.
- **In entry-point scripts:** configure the root logger once, early, before
  heavy imports — `setup_logging(log_file=output_dir / "logs" / "pipeline.log")`.
  Module loggers propagate to root → one log file for every package.
- **Logs next to data:** a sub-process writing to a directory adds a local
  file handler; messages go to BOTH the local file AND the root logger.

### Forbidden

- `logging.basicConfig(...)` — use `setup_logging()`.
- `logging.getLogger(...)` directly — use `get_logger(...)` from
  `common.logging`.
- `logger: Logger | None = None` function params — propagation handles it.
- `logger = logger or get_logger(...)` fallbacks — same reason.
- Handlers on module loggers — only entry points configure handlers.

Tests: pytest `caplog` for log assertions; never create file loggers in
tests.

---

## Runtime context — `forge.run_context`

The rule (FOUNDATION §15): every forge tool, hook, CLI and pre-commit step
with divergent interactive vs non-interactive behavior **MUST** consult
`forge.run_context`, never inline its own `$CI`-style check. The module owns
detection for the whole repo:

- `is_ci()` — true only when a `_CI_MARKERS` environment variable is set.
- `is_non_interactive()` — true without a human at the terminal (any
  `_CI_MARKERS`, or `sys.stdin.isatty()` false). Conservative: in doubt,
  true (over-suppressing dev-loop aids beats hard-failing in CI).
- `git_auth_mode()` — best-effort usable auth context (`ssh`,
  `https-token`, `https-anonymous`, `none`), so callers pick a URL form the
  runner can authenticate with instead of blocking on a credential prompt.
- `progress_logger(step_name)` — start / done banners with elapsed time
  around long substeps; CI logs show boundaries, hangs stay visible.

"Divergent behavior" = any of: prompting or recommending manual action;
hard-failing on a prerequisite expected-missing in CI; running inside a
`post-checkout` / `post-merge` hook that may fire before forge-scripts is
installed; one line of output before minutes of work; hard-coding a URL
form / auth method the runner may lack. Enforcement is greppable:
CI-relevant files import `forge.run_context`; review rejects inline
`os.environ.get("CI")` checks; new CI markers go in `_CI_MARKERS` — one
place, every tool.
