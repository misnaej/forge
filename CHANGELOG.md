# Changelog

Notable changes to forge, by release on **`main`**.

Every forge release ships on `main` — pin `@main` to track the entries
below, or pin a `vX.Y.Z` tag to freeze. Each release's entry is
assembled at release time from the per-PR `changelog.d/` fragments its
PRs shipped.

**Reading this as a forge consumer.** When jumping several versions at
once: read every entry newer than your current version, top to bottom,
and read each **⚠️ Upgrade notes** lane first — that's the actions your
repo may need (breaking changes, config, new mandatory behavior).
Releases without that lane are additive or internal and need nothing
from you.

**Format.** Per release: an optional **⚠️ Upgrade notes** lane
(assembled from `upgrade` fragments), then change groups by changelog
fragment type (**Features / Changes / Fixes / Removed / Docs**).
Follows [Keep a Changelog](https://keepachangelog.com/) in spirit;
versions follow forge's rolling-next convention.

## v26.0.0 — 2026-12-23

### ⚠️ Upgrade notes
- `forge-design-gate` checks nothing unless `design_gate` is in `[tool.forge.precommit].enable`
- if you relied on the `[design_gate]` table alone, add `design_gate` there
- a table without that opt-in is reported as not checked
- remove any `design_gate = false` override you added to decline the gate

## v25.0.3 — 2026-12-23

### Changes
- Move Vibe-only hook scripts and wiring into packaged vibe-hooks directory
- Claude installer copies base guards only; Vibe scripts no longer shipped to Claude

## v25.0.2 — 2026-12-23

### Fixes
- Fix inert Vibe hooks: drop agent_name check, rely on match
- Resolve Vibe extra hook commands to absolute packaged paths
- Retire dead plugin-version line (plugin.json removed in #1032)

## v25.0.1 — 2026-12-23

### Fixes
- `[tool.forge.pr].watch_ignore_authors`: listed accounts' PR comments no longer end `forge-pr-watch await` (#1291)
- forge's own comments recognised by the author's repo permission, `authorAssociation` only as fallback
- the watch's exit line names each comment's author, association and forge marker
- `/forge-pr-comments` also reads conversation comments and review text, not only inline comments
- an approving review ends the wait, naming commit, currency and reviewer's write access

## v25.0.0 — 2026-12-22

### ⚠️ Upgrade notes
- [design_gate] `exempt` entries migrate from a plain string list to `[[design_gate.composes.exempt]]` tables with `child` and `reason`; stale exemptions naming removed children are reported until deleted
- `forge-design-gate` validates the `[design_gate]` table (unknown keys, undeclared container names in `reaches`, empty packages); strictness configurable via `[tool.forge.design_gate].strict` (default true = blocking)
- `classified_findings` now takes `changed_paths` and emits HIGH when an unclassified package's path is touched
- bare namespace roots in component `modules` no longer claim dotted children
- `forge-design-gate` gains `--paths` to accept a caller-supplied changed-path set; the pre-commit step passes staged+modified files so modify-only commits are covered
- design-gate findings anchor at the resolved C4 model path instead of a hardcoded `c4.toml`

## v24.0.0 — 2026-12-21

### ⚠️ Upgrade notes
- remove forge-audit-layering, the layering pre-commit step, and [tool.forge.layering]; the composes contract lives on the C4 model as [design_gate] rules via forge-design-gate
- the shipped design-checker agent runs `forge-design-gate` on any `[design_gate]` table, yours included
- to decline: `design_gate = false` under `[tool.forge.c4]`, until a later release makes it opt-in

## v23.13.0 — 2026-12-21

### Changes
- Cap subagent hand-back reports at 300 words (summary + pointer)
- Auto-inject the terse instruction once per Vibe session; `/stop terse` off

## v23.12.2 — 2026-12-17

### Changes
- dogfood the design_gate pre-commit step in forge itself: the two retired layering contracts (forge.audit composes forge.audit.common; forge.smart_test composes forge.import_graph with 5 visible exemptions) now live as [design_gate] composes rules in c4.toml
- continuation protocol: the note holds only what resumes ongoing work — finished projects and task data never persist, landed references are removed rather than stubbed

## v23.12.1 — 2026-12-16

### Fixes
- `is_ci()` ignores ambient `CI=true` inside an agent session (`VIBE_SESSION`), so `forge-pr-watch await` waits
- a CI self-skip now records its reason in `code_health/pr_watch_<N>.log` instead of leaving a 0-byte log
- `/pr` Step 7 requires proof of life from an armed watch (process alive, first log line present)

## v23.12.0 — 2026-12-16

### Features
- `install-forge-vibe` emits `enabled_tools` in generated subagent TOML from the md `tools:` frontmatter; unmapped tool names fail closed (#1084)
- `design-checker` Pre-Write briefing reads `code_health/` logs with the Read tool, not `cat` (#1084)

## v23.11.0 — 2026-12-16

### Features
- add `forge-design-gate` CLI and opt-in `design_gate` pre-commit step enforcing `[design_gate]` C4-model rules

## v23.10.2 — 2026-12-16

### Changes
- deactivate the layering pre-commit step in forge itself; the step and CLI remain shipped for consumers until the design-gate machinery replaces them (#1274)

## v23.10.1 — 2026-12-16

### Fixes
- `forge-pr-squash-comment` refuses to post with no wrap-up comment on the PR (#1154)
- `forge-pr-create` refuses a body closing an issue the branch never mentions (#1078)
- `/pr` readies any draft via `forge-pr-ready` once verified, unless draft re-confirmed this run (#846)
- `forge-pr-watch await` reports failed-poll counts and takes a per-PR pid lock (#1080)
- `forge-pr-squash-comment` bullet floor is advisory, like the ceiling (#1156)
- `/pr` Step 3 syncs `docs/intake/` so intake records ride the PR (#1162)
- `forge-pr-plan --freshness` reports unpushed local commits on the PR branch (#1160)

## v23.10.0 — 2026-12-15

### Features
- new `forge-pr-draft <N>` CLI returns a ready PR to draft (`gh pr ready --undo`) with no evidence gate; the block_pr_ready hook exempts the `--undo`/`--draft` direction, restoring the FOUNDATION §6 rework transition

### Fixes
- `forge-update-branch` now validates the branch name for AI attribution at entry (before any merge starts) and checks only the generated merge-message body, so a vendor-named branch is refused with a clean tree instead of leaving a staged merge that `--continue` also refuses
- wrap-up Code Quality now leads with a plain verdict line (`verified: PASS at <sha>` / `NOT VERIFIED at <sha>`); `forge-pr-wrapup post` refuses when the tree's pre-commit verdict is not PASS; `validate` warns on an unverified verdict (#1267)

## v23.9.3 — 2026-12-15

### Fixes
- ruff.toml gains an editing-guidelines header with a per-code legend; the unapproved `# noqa: BLE001` in pr_watch.py moves to a reasoned per-file-ignores entry
- FOUNDATION §8: config files own their editing guidelines in their header; pyproject.toml, .gitleaks.toml, .vibe/config.toml headers state their edit rules

## v23.9.2 — 2026-12-15

### Fixes
- `forge-upgrade` derives the unassembled-notes cutoff and enumeration from the same live upstream tag list, so a released target tag is no longer mis-flagged as unassembled
- Removed `_pending_action_count`, a `--check` surface that could only ever report zero

## v23.9.1 — 2026-12-15

### Fixes
- Guard hooks now fail closed on a missing `git_anchor.sh`: a single `source … || exit 2` line replaces the dead re-check block
- `block_pr_ready` also guards the `gh api graphql` `markPullRequestReadyForReview` route, so the draft→ready transition cannot be reached via the API
- `check_continuation_budget` fails open (exit 0) on a missing library, matching its advisory header
- `git_anchor.sh` header consumer list regenerated to include `block_pr_ready.sh`, `block_destructive_api.sh`, `block_vibe_config.sh`, `check_continuation_budget.sh`

## v23.9.0 — 2026-12-15

### Features
- FOUNDATION §5 ranks the response to a selected rule no code can satisfy: fix code, then a scoped per-file-ignores entry, never `# noqa`, never weaken tests; precommit-fixer hand-back gains the "a rule no code can satisfy" category

### Fixes
- `forge-pr-watch await` now wakes on new reviewer comments, matching FOUNDATION §6: a comment surviving the forge-comment filter ends the wait instead of only being logged

## v23.8.3 — 2026-12-14

### Fixes
- `forge-gen-cli-reference` names a stale install (`./dev/setup.sh`) when discovered CLIs disagree with declared `[project.scripts]`, instead of blaming the doc for drift
- `foundation_md_check` reports the editable-install self-reference as skipped n/a instead of FAIL, so the evidence pack no longer calls an unverifiable artifact out of date

## v23.8.2 — 2026-12-14

### Fixes
- forge-scratch-repo now writes a `forge.scratchRepo` marker into each scratch repo's local git config
- git guards (raw_git minus push, git_destructive, git_rebase) exempt repo-local verbs only when every git invocation is verifiably addressed at a marked scratch repo; push and remote-facing hooks unchanged

## v23.8.1 — 2026-12-14

### Fixes
- new `block_destructive_api` guard default-denies all destructive GitHub API deletions: any `gh api -X DELETE`, `gh <sub> delete` wrappers, and GraphQL `delete<Mutation>` tokens
- `block_branch_deletion` keeps its protected-branch coverage and message; FOUNDATION §2 and git-safety.md document the new rule

## v23.8.0 — 2026-12-14

### Features
- new `verify-forge-workflow-injection` CLI fails on attacker-controlled `${{ }}` contexts interpolated into GitHub Actions `run:` scripts (allowlist, fail closed)
- opt-in `workflow_injection` pre-commit step and gating step in forge's ci.yml; hazard documented in forge-docs/ci-recipe.md
- PyYAML promoted to core dependencies so the security check can never silently no-op

## v23.7.2 — 2026-12-14

### Fixes
- precommit-fixer RUF001–RUF003 row now requires parse-verifying the escape edit (parsed value unchanged, else revert) and reporting the written text's parsed value, not the intended code point

## v23.7.1 — 2026-12-13

### Fixes
- The handoff note's staleness warning fires; it could not on any platform
- A missing or unreadable stamp now says the age is unknown, not nothing
- Vibe's injected note renders real newlines, not a literal `\n`

## v23.7.0 — 2026-12-10

### Features
- add `forge-continuation handoff` subcommand: refreshes the panel with PR state, collapses landed-#N lines to `- PR #N merged`, runs `check --strict`, prints the safe-to-clear verdict or blockers

### Changes
- forward-only reset skeleton (`## Intent` / `## Follow-ups (parked)` / `## Constraints` / `## Next step`)
- legacy-format detection in `check`; full-note fenced embed with staleness warning at Vibe session start

## v23.6.2 — 2026-12-09

### Fixes
- fix(dev): setup.sh aborts on a failed install-forge-bootstrap step (set -e), dropping the warn-only fallback
- fix(dev): a failed claude/vibe harness install is now fatal — no sessions starting without skills or guard hooks
- docs(dev): dev/README.md setup bullet notes bootstrap failure aborts setup

## v23.6.1 — 2026-12-09

### Fixes
- `git_anchor.sh` now fail-closes with a single `declare -F parse_command_segment` check right after sourcing `lib/command_utils.sh`, and all guard hooks source the anchor lib directly — a stale lib exits 2 with a BLOCKED message instead of 127 before the first helper call

## v23.6.0 — 2026-12-09

### Features
- `forge-docs/agent-utility-campaigns.md` defines the routine A/B procedure for
  testing whether a candidate agent earns its fixed context (bench with/without at
  writing and review points, compare via `bench report` + `forge-agent-profile --tokens`)
- Two candidate agents added for the first campaign: `documentation-rules` (FOUNDATION §8
  doc rules, invoked at writing and review) and `ruff-checker` (ruff.toml / FOUNDATION §5
  lint rules, propose-only, invoked at review/precommit)
- `misnaej/forge-bench` sandbox revived with `results/` for campaign records
- `forge-metrics publish` page now carries a bench section (new-tokens chart +
  per-run table) and an agent-utility campaigns table with keep/not-kept
  verdicts (`--campaigns FILE`), so every experiment shows on the public page
- New `forge-pr-ready <N>` CLI gates the draft→ready transition: refuses unless the PR carries a wrap-up comment whose `verified-at` names current HEAD and a squash-merge comment
- New `block_pr_ready.sh` hook refuses raw `gh pr ready` and names `forge-pr-ready` as the gated path, wired into `hooks.toml`
- `/forge-pr` and `/forge-sentinel` skills now call `forge-pr-ready` instead of raw `gh pr ready`

### Fixes
- `forge-intake group` no longer prints "on 1 branch" for entries with no branch recorded; they are now listed as "N with no branch recorded"
- `forge-pr-create --body-file /dev/stdin` (and `/dev/fd/0`) is normalised to `-` so `gh` reads stdin on every harness — under Vibe it read an empty stdin and created a 0-char PR body
- Stdin bodies are now read locally, so the description length refusal and close-keyword warning apply to heredoc bodies, and an empty body is refused before publication

## v23.5.0 — 2026-12-08

### Features
- New `forge-agent-design-checker` reporter agent applying 10 semantic design rules to agent/skill doc changes
- `forge-audit-agents` now checks `forge:` delegation markers resolve to existing agents
- New `agent_design_check` pre-commit step (opt-in) running delegation-marker resolution on changed agent/skill files

## v23.4.0 — 2026-12-04

### Changes
- FOUNDATION §8 WHY-not-WHAT rule extended to config files (TOML/YAML) and all docs; config-comment header added to pyproject.toml

## v23.3.1 — 2026-12-04

### Changes
- FOUNDATION §1 now requires external/web-research claims to be verified through `forge-knowledge-search` before being stated as fact
- `forge-design-checker` Recipe 6 flags external claims in diffs (PR descriptions, issue bodies, plan comments) that lack knowledge-search verification

## v23.3.0 — 2026-12-04

### Features
- New `/forge-post-pr` skill owns post-merge cleanup: `forge-pr-watch digest --prune-terminal`, `forge-metrics record --pr`, `forge-next-prep --prune-remote`, `issue-triage post-pr`
- `/forge-next` no longer carries those steps; FOUNDATION §6 now names `/forge-post-pr` as the bounded post-merge form

## v23.2.0 — 2026-12-04

### Changes
- `/forge-pr` Step 7 states the watch rule: a terminal `forge-pr-watch` job is the delivery, reported in the next reply before any other action; exit 0 = first watched event, not a failure
- `/forge-sentinel` keeps only a one-line pointer to `/forge-pr` Step 7, no restated rule
- New opt-in `agent_word_cap` pre-commit step fails locally when any agent/skill doc exceeds the 1500-word hard cap, so an over-cap doc never reaches CI
- `forge-pr-watch await` no longer exits on new comments — they are logged and surfaced by `digest`, but only merged/closed, CI failure or CONFLICTING end the wait

## v23.1.2 — 2026-12-04

### Changes
- `CLAUDE.md` startup rule: shells start in the repo root and cwd persists between calls — agents do not prefix commands with `cd <repo> &&`; out-of-repo git uses `git -C <path>` (FOUNDATION §11)

## v23.1.1 — 2026-12-04

### Changes
- `CLAUDE.md` startup rules: the dev conda env is activated by the user before the session (agents assume it; stop and ask when `which python` resolves outside it) and `.plan/CONTINUATION.md` is read at the start of every session

## v23.1.0 — 2026-12-04

### Features
- `forge-plan-check claimed [issue ...] [--json]` lists open issues whose `[sentinel] taken up` marker is still in execution
- Bare issue IDs by default, one per line; `--json` adds author, date, branch
- Same trust rule as `claim`: stranger markers ignored, unreadable access unknown

## v23.0.1 — 2026-12-04

### Fixes
- `--from-commit-message` scans `base..HEAD` newest first, not `HEAD` alone
- a base merge no longer buries a `[depth-N]`/`[full]` directive
- no directive found now logs the resolved tier

## v23.0.0 — 2026-12-04

### ⚠️ Upgrade notes
- Rename the shipped voice skills `/forge-caveman` → `/forge-terse` and `/forge-ultracave` → `/forge-terse-max` (aliases `/terse ultra`, `/terse status`)
- Remove the unused shipped `/forge-megacave` skill (and the `/terse wenyan` alias)

### Changes
- Four shipped skills (`/pr`, `/next`, `/plan-batch`, `/sentinel`) are under the 1500-word HARD ceiling, now test-enforced beside the agent cap; the audit names HARD (fails) vs SOFT (advisory) ceilings
- New `forge-plan-check claim <N> [--post --branch]` subcommand: collision check and claim posting; pickup re-check + claim marker + hard-skip now bind every session, not just `/sentinel`
- FOUNDATION compaction: PR-description/squash mechanics, logging pattern, run-context detail, label schema, extension patterns and cost-ratio detail moved to `forge-docs/` pages and role docs, each with its own ceiling; new pages `pr-emergency.md`, `pr-stacked-and-base-sync.md`, `pr-permissions.md`, `pr-code-review.md`
- Every shipped agent and skill doc carries its hard rules in a block at the top
- `/forge-pr-comments` hard rule: review criticism of a reusable pattern is codified in the rule surface in the same PR (template/skill docs directly; FOUNDATION/CLAUDE.md proposed only)

## v22.0.1 — 2026-12-03

### Fixes
- `forge-audit-agents` counts each document once — generated copies skipped, named
- `FORGE_DOCS_CEILINGS` entries are stated decisions, not page sizes
- Near-ceiling pages (≥95%) are reported; stale `cli-reference.md` fails CI here

## v22.0.0 — 2026-12-03

### ⚠️ Upgrade notes
- Remove the shipped `forge-weekly-summary` agent and `/forge-weekly` skill

## v21.2.0 — 2026-12-03

### Fixes
- The Backlog Index orders each tier by filing date, as required
- Ordering by last activity ranked issues by when they were last triaged
- **Action:** an Index line now reads `filed:`, not `activity:`
- `track-order --with-untracked` ranks untracked issues as groups of one
- A waiting, blocked or PR-covered subject is in-flight, never ranked
- The triage `recommend-next` mode reads that order instead of deriving one
- **Action:** `quick-win` and assignee no longer rank it; they are context

## v21.1.0 — 2026-12-02

### Fixes
- A merge cannot finish while a conflicted path holds conflict markers
- A generated artifact whose generator reads it could reach that state
- **Action:** none; such a merge was never valid
- A path only one side added is staged, not asked about
- A generated artifact is deferred to `--continue`, not called judgment
- A merge that cannot start quotes the real reason

## v21.0.0 — 2026-12-02

### ⚠️ Upgrade notes
- A type-check run selecting no files reports it, not passes
- A renamed or deleted root used to disable the gate silently
- `paths` adds to every tool's declared roots, never replacing them
- **Action:** audit every `[tool.forge.<tool>].paths`; it now widens
- To scan less, declare the subset under `[tool.forge.parts]` and select it
- **Action:** a previously green zero-file run now warns or fails
- `blocking` takes `true`, `false` or `"ci"`; any other value is refused
- **Action:** `blocking = "false"` used to block; write `false`
- A malformed path list is refused, not split into characters
- **Action:** write `source_dirs = ["src"]`, never `source_dirs = "src"`
- A dropped scan root warns once, where only debug showed it
- A `file_set` typo respects `blocking` instead of always hard-failing
- `[tool.forge].exclude` applies to the tracked and diff file sets
- Per-subtree `[tool.forge.typecheck.overrides]` set `blocking`

## v20.1.1 — 2026-12-01

### Fixes
- `resolve_cli` resolves tools from the running env, never a foreign PATH copy
- `fix-forge-ruff` pin guard and pre-commit step argvs use the resolved binary

## v20.1.0 — 2026-12-01

### Features
- New `forge-plan-check track-order` ranks open `track:` groups by tier, category, size, newest member
- Default weights overridable via `[tool.forge.plan_check].track_order` in the repo's pyproject.toml

### Changes
- A squash bullet past 15 words is named, never refused
- The terse-bullet rule prints every run, not only a dry one
- FOUNDATION, the PR skill and the agent state limits, not targets
- They had said nothing checked it, and not to rewrite

## v20.0.2 — 2026-12-01

### Fixes
- The upgrade-hint test asserts the hint's own words, not release-note prose
- It passed or failed with whatever the printed release window held

## v20.0.1 — 2026-12-01

### Fixes
- Two intake notes are removed: the defects they recorded are already fixed

## v20.0.0 — 2026-12-01

### ⚠️ Upgrade notes
- Diagram labels wrap, so a box is never as wide as its sentence
- Every relationship label wraps on the same width
- A backtick in a description no longer ends its own label; it becomes `#96;`
- A view that cannot render now fails the run and is named
- Previously it warned and exited 0, leaving a diagram quietly missing
- **Action:** run `forge-gen-c4`; the drift check fails on the old diagrams
- Rendering rules documented, each naming the test that enforces it

## v19.0.0 — 2026-12-01

### ⚠️ Upgrade notes
- A tag equal to a Mermaid statement keyword is refused at load
- Mermaid cannot parse such a view and draws an error instead
- Keywords: `graph`, `flowchart`, `subgraph`, `end`, `class`, `classDef`, `style`, `linkStyle`, `click`
- **Action:** rename the tag; capitalising suffices, the collision being case-sensitive
- A `"` in a description is escaped as `#quot;`
- An intake citation may name `path:symbol`, not only `path:line`
- A `required` relationship scans the source once, not twice

## v18.1.1 — 2026-12-01

### Fixes
- `forge-gen-c4` now refuses a `tags` entry in `c4.toml` that is not a single token of letters, digits, `-` or `_` (e.g. `"third party"`), instead of drawing a broken diagram
- **Action:** only if `forge-gen-c4` now errors naming an element and tag: rename that tag, e.g. `"third-party"`; update any `include_tags` / `exclude_tags` entry that used the old spelling
- The docstring-coverage verdict reports counts, so a shortfall can no longer print as `100.0% < fail-under 100.0%`

## v18.1.0 — 2026-12-01

### Changes
- The managed README C4 block now carries one diagram per level — System Context, Containers, then one per container — instead of a single flat graph
- **Action:** run `forge-gen-c4` after upgrading; the `c4` pre-commit step fails on the old block until you do
- The committed block stays unfiltered: tag filters and `route_views` still slim only the HTML and PDF
- Tag colours now reach every levelled view, including the HTML tabs, which never had them

## v18.0.1 — 2026-12-01

### Fixes
- A `required` relationship is answered over the runtime import graph, not the drawn one
- An `if TYPE_CHECKING:` import no longer satisfies a contract: import it at runtime, or drop `required`
- The drawn diagram still shows a type-only dependency as an edge
- `forge-gen-c4` and `forge-audit-layering` now agree on what counts as an import

## v18.0.0 — 2026-12-01

### ⚠️ Upgrade notes
- A `group` on a `[[component]]` or `[[person]]` is now refused at model load instead of silently ignored
- **Action:** delete `group = ...` from every `[[component]]` and `[[person]]` table in your C4 model; the load error names the table and element. The key was never rendered, so removing it changes no output
- Banding stays available on `[[container]]` and `[[external]]`, where it is rendered

## v17.0.1 — 2026-11-30

### Fixes
- `group` on a `[[component]]` or `[[person]]` is documented as parsed-but-ignored; banding applies to containers and externals
- The layering gate states its scope: direction and forbidding stay an import-permission tool's job, and the clause misfits a heterogeneous layer
- Forge's own C4 model covers 57 previously unmapped modules, drops a dead prefix, and renders top-to-bottom

## v17.0.0 — 2026-11-27

### ⚠️ Upgrade notes
- Inline `[tool.forge.c4]` keys now overlay the model file, no longer inert
- **Action:** review that table before upgrading — inert keys start taking effect
- `forge-config --list` reports C4 keys from the resolved model table
- `[tool.forge.c4].blocking = false` downgrades every `c4` finding to a warning
- `[[relationship]]` accepts `required = true`; `--check` fails when imports never reach
- All 27 `[tool.forge.c4.render]` keys reach the generated reference and `forge-config`
- A model file resolving outside the repository is refused, symlinks included

## v16.6.1 — 2026-11-27

### Changes
- Forge's own CLAUDE.md now states the mechanical-first planning-time default (CLI over agent for tree-determined work).

## v16.6.0 — 2026-11-27

### Fixes
- CI blocks a secret found in a branch's own commits
- Shipped CI recipe carries the same digest-pinned scan step
- FOUNDATION §2 states the gate, and names what it does not cover
- A credential reaching history is rotated, never allowlisted
- PR description refuses far past its ceiling; squash only warns
- Destructive-git forms are hook-covered; the pr skill said otherwise

## v16.5.2 — 2026-11-26

### Fixes
- `changelog_version` declared `reads_index`, so staging a fragment stales its log instead of reading fresh.
- `forge-upgrade --check` now warns on unassembled release notes and enumerates the affected tags.

## v16.5.1 — 2026-11-26

### Fixes
- Run-time agent contracts now ship as `forge-docs/agent-contracts.md`
- Agent authoring template ships as `forge-docs/agent-authoring.md`
- Consumers reach both: no converter installs the template as an agent
- Citations across agents, the pr skill and FOUNDATION repointed
- Pointer form resolves from both harnesses' generated copies
- Duplicate idle-child rule dropped; FOUNDATION §3 owns it

## v16.5.0 — 2026-11-26

### Features
- New `[tool.forge.typecheck].include_tests = true` scans `test_dirs` alongside `source_dirs`.

## v16.4.0 — 2026-11-26

### Fixes
- `forge-precommit-fixer` never restructures control flow to fix a finding.
- A top-level rename now updates every repo-wide reference.
- Docstring fixes touch only the flagged lines.
- Self-inflicted breakage means revert or STUCK, never PASS.
- `forge-precommit-fixer` runs on `opus` instead of `haiku`.
- Shipped `precommit-fixer` agent doc fits the 1500-word hard cap again; wording only, no rule changed.

## v16.3.1 — 2026-11-26

### Fixes
- `forge-slow-tests-report --coverage-json` and `forge-smart-test --coverage-json` now stream the `coverage json --show-contexts` export one file entry at a time through a shared loader, instead of parsing the whole document into memory. Peak RSS no longer scales with the export size (measured on a 0.85 GiB export: ~3.5 GiB whole-document vs ~60 MiB streamed), so large suites no longer get the reporter killed by the OS with no output.
- An export too large for the memory actually available (file size × 2 against cgroup/`MemAvailable`/physical memory) is now declined with a warning naming the export size and the available memory — a diagnosable decline instead of a silent signal death.
- The decline prints the reporter's usual "no usable coverage export" skip line and still exits 0, so the documented non-gating contract now holds under memory pressure too.

## v16.3.0 — 2026-11-26

### Changes
- A changelog bullet past 24 words now refuses the commit.
- The 12-word ceiling still advises, and names the longest bullet.
- The staged copy of a fragment is judged, not the disk copy.
- Fragments mode now honours `[tool.forge.changelog].blocking`.
- Squash-merge bullets are written terse, not prose.
- Only the fragment a branch adds is judged for length.

## v16.2.3 — 2026-11-26

### Fixes
- `forge-commit` no longer refuses a commit its own staging staled.
- A re-run that regenerates a staged doc is named and still refused.
- An index-move refusal names the `--only` refresh, not a full run.
- A refusal now shows every row that explains it.

## v16.2.2 — 2026-11-26

### Fixes
- A conftest edit to non-`autouse` fixtures selects only the tests requesting them.
- Edits that cannot be proven narrow still select the whole subtree.
- A changed file that no longer parses stays in the selection graph.

## v16.2.1 — 2026-11-25

### Fixes
- Instructions no longer name machinery deleted with the plugin.
- `/forge-next` no longer runs a flag that was removed.
- Agent docs no longer list retired logs, steps and CLIs.
- `--help` output drops plugin checks forge does not run.
- Configuration, CI, release and step docs drop the retired steps.
- Two helpers left callerless by the plugin's removal are gone.

## v16.2.0 — 2026-11-25

### Features
- The `typecheck` step gains an opt-in `[tool.forge.typecheck].file_set = "tracked"` mode: forge selects the git-tracked files under the resolved roots (gitignored paths never selected, tracked dot-directory files included) instead of letting pyrefly walk the root directories itself. The default stays `"roots"`.
- `forge-precommit --list-files [--only <steps>]` prints the exact paths a step would hand its tool, one `<step>: <path>` per line, running nothing.
- The `typecheck` step's docstring and `configuration.md` now describe both modes accurately, including that pyrefly's `project_excludes` are ignored in explicit-file mode.

## v16.1.1 — 2026-11-25

### Fixes
- `forge-precommit` freshness stamps now carry an `index=` component alongside `tree=`, and steps that read staged state (`regen_docs`, `changelog_updated`) are judged against it — staging a file no longer leaves a verdict reading `fresh` over stale evidence, and a `SKIP` from an index-reading step fails once the index moves. Old stamps without `index=` still parse and read `unknown` for those steps, forcing one full re-run.

## v16.1.0 — 2026-11-25

### Features
- `forge-smart-test --history` prints the full-run history that forge has been recording all along: one line per run with wall time, file count, development fraction, lifecycle skips, and the files that failed outside a would-be depth-2 selection. The ledger at `code_health/smart_test_history.log` had a writer and no reader, so every full run appended a line that nothing ever read back. Read wall time against file count — a suite that is growing is not a suite that is getting slower.
- `forge-smart-test --lifecycle` names the development-marked test files and how long each has gone untouched, flagging those past the quiet window as skipped. The history line counts how many files a run skipped; this says which, and how close the rest are. A skipped file re-enters the moment it changes, and CI's truly-all run executes every one of them.
- Both read recorded state, run no tests, and never gate: they exit 0 whatever they find, including when the ledger is missing or unparsable. `/forge-perf` now reads both as part of its analyze mode.

## v16.0.1 — 2026-11-25

### Fixes
- `forge-pr-watch` resolves `owner/repo` from `https://` and `ssh://` origins; an unparseable origin now says to pass `--repo` instead of failing later inside `gh`.
- `block_fixer_recon` allows `forge-gen-api-digest`, matching the precommit-fixer agent's Allowed-CLIs table.
- `configuration.md` states that only a committed or staged changelog fragment satisfies `changelog_updated`; a working-tree-only fragment is named in the refusal but does not count.

## v16.0.0 — 2026-11-25

### ⚠️ Upgrade notes
- Pre-commit no longer runs tests, and cannot be configured to. The opt-in `smart_test` pre-commit step is gone, with the four settings that only existed to drive it: `precommit_depth`, `blocking`, `full_run_max_age_hours` and `cadence_mode`. Commits never wait for a test run.
- **`forge-smart-test` never deselects in CI.** Lifecycle deselection skips development-marked test files that nothing has touched lately; it is safe only if something else runs them periodically. That something is now CI, enforced in code rather than documented: under `forge.run_context.is_ci()` the selector refuses to deselect, so any `full` job in CI is truly all and needs no `--all-tests`. Without this a CI job running plain `--depth full` would have skipped those files forever while reporting green.
- The periodic truly-all run that makes lifecycle deselection safe is now CI's job, not a tracked timestamp's. The `.forge-full-run` stamp is deleted along with the code that read and wrote it. In forge's own repo that stamp had sat 86 days stale against a 48-hour guarantee, because its only reader was a step nobody had enabled — while CI was in fact running the whole suite on every pull request.
- Adopting this in a consumer repo: delete `precommit_depth`, `blocking`, `full_run_max_age_hours` and `cadence_mode` from `[tool.forge.smart_test]`, and delete the `.forge-full-run` file if your repo tracks one. Then make sure CI runs the full suite — if it already does on every pull request, you have the guarantee and there is nothing more to add; otherwise add one job on default-branch pushes running `forge-smart-test --depth full`, with an optional `schedule:` trigger for quiet periods. Ready-made jobs are in `forge-docs/ci-recipe.md`. Leaving a removed key in place is harmless but ignored; leaving `"smart_test"` in `[tool.forge.precommit].enable` is a loud error naming the unknown step.
- `forge-smart-test`, `/forge-smart-test`, depth-tier selection and lifecycle deselection are unchanged for local and CI use.
- New page `forge-docs/instruction-compaction.md` says what belongs in a file every agent session loads: a passage earns its place only if it binds every repo whatever features they enabled, applies to more than one role, and would be acted on wrongly before anyone thought to open a pointer. **It is written for your own `CLAUDE.md` as much as for `FOUNDATION.md`** — same per-session cost, same growth, and unlike FOUNDATION you own every word of it. Its last section walks your file through the same three questions. Applying them to FOUNDATION's testing rules cut 292 words that every session carried for a scheme most repos never switch on.
- Word budgets are ceilings, not targets, and every `forge-docs/` page now has its own, so moving detail out of FOUNDATION reduces it instead of hiding it somewhere unmeasured.

## v15.2.1 — 2026-11-25

### Changes
- The PR wait's alert log and comment cursor moved to their own module.
- Four agent docs lost prose that restated FOUNDATION, freeing headroom.
- Forge's own issue gate checks author access before anything else.

### Fixes
- Waiting on a pull request no longer stops after one window.
- It re-arms until the PR ends or `--total-bound` is spent, six hours by default.
- `--bound` now sizes one window; `--once` keeps the old single wait.
- `--interval` under 30 seconds is refused, as is a `--bound` below one interval or above `--total-bound`.

## v15.2.0 — 2026-11-24

### Changes
- **`/memory-audit` is now dispatched to a background agent at implementation start** — `/next` at task pickup and `/sentinel` at plan pickup spawn it as a background child that runs propose-only and writes its report to `code_health/memory-audit-proposals.md` (gitignored, survives the session). No more competing for attention mid-task, and a decline no longer vanishes: the proposals file is the trace.
- **One re-offer after the wrap-up posts**: `/pr` offers `/memory-audit` once more when pending proposals exist — the natural pause — never blocking, one re-ask only.
- The rule-surface PR offer and the on-demand invocation are unchanged; interactive audits still confirm-first and never run silently.

## v15.1.1 — 2026-11-24

### Fixes
- A wrap-up no longer reports a reviewer verdict nobody gave.
- A refresh that re-runs no reporter now says so, instead of "PASS".
- A verdict from an older commit says the head is unverified.
- Waiting on a pull request no longer wakes you on your own comments.
- `forge-pr-watch digest --prune-terminal` clears a settled PR's log once read.
- A commit message may name forge's own CLIs again.

## v15.1.0 — 2026-11-24

### Features
- **The continuation note's written section is now capped by items, not only lines.** `forge-continuation check` reports `N/12 items` alongside the line budget (`[tool.forge.continuation].judgment_max_items`, default 12); an item is a top-level heading or list bullet, fenced code excluded. Unlike lines, items cannot be reworded away — trimming means deleting an entry or rehoming it. `--strict` gates on both budgets.
- **Detail pointer files with an orphan check in both directions.** Long detail moves to `.plan/<slug>.md`, named from the note with one `- Detail: .plan/<slug>.md` line; `check` reports dangling pointers and unreferenced files, and the file plus its bullet leave in the same edit when the work lands.
- **New `forge-continuation clean [--days N] [--yes]`** deletes detail files that are unreferenced *and* older than N days (default 14); it only lists without `--yes`, refuses when non-interactive, and never touches `CONTINUATION.md`.
- The full protocol now lives in `forge-docs/continuation.md` (self-contained); FOUNDATION §10 is a pointer to it.

## v15.0.0 — 2026-11-24

### ⚠️ Upgrade notes
- If your own scripts or docs call `forge-pr-squash-comment` in a repo that uses changelog fragments, start each `--bullet` with the fragment bullets it covers, e.g. `--bullet "[1,2] text"`. Without that the post is refused until every fragment bullet is covered. Run `forge-pr-squash-comment --dry-run` to see the bullets numbered. The `[1,2]` never appears in the posted message. The forge-shipped agents and skills already do this.
- A squash-merge message over 45 words now only warns and posts; it is no longer refused for length.
- If you call `forge-pr-watch start`, `list` or `stop`, replace them: run `forge-pr-watch await --pr <N>` as a background job. It waits for a merge, CI failure, conflict or review comment, then exits, and that exit hands the event to your session. `forge-pr-watch digest` still shows what earlier waits logged.

## v14.7.1 — 2026-11-20

### Fixes
- **fix-forge-ruff version-guards the ruff binary on PATH.** Before any `ruff format` / `ruff check` invocation (CI reporting mode included), `ruff --version` is checked against the repo's own ruff pin in `pyproject.toml` (FOUNDATION §5 one-minor pin). A foreign ruff now fails loudly with exit 2 and writes the refusal to `code_health/ruff.log` instead of rewriting files — ruff 0.11.x's N802 unsafe autofix renamed `ast.NodeVisitor.visit_*` dispatch methods in `verify_docstrings.py` / `verify_test_naming.py` and broke the verifiers at runtime while the step reported success.

## v14.7.0 — 2026-11-20

### Changes
- An agent no longer claims a session runs stale definitions.
- It says which surface reloaded and what a restart settles.
- An agent stops at the edge of what was asked.
- A status report mid-flow no longer ends a turn.
- Length limits are ceilings, not lengths to write toward.
- Text far past its ceiling is now refused, not just warned.
- A long pull request description earns an advisory.
- Skill instructions are measured against the agent length cap.
- A regenerated integration installs the shared guard library too.
- Guards no longer all refuse every command after an upgrade.

## v14.6.1 — 2026-11-20

### Fixes
- **One shared command-segment reader for all guard hooks.** `claude-hooks/lib/command_utils.sh` now holds the command-positions scanner (moved verbatim from `git_anchor.sh`, which sources it) plus `parse_command_segment()`, the single extraction point for `.tool_input.command`; all 22 hooks use it instead of per-hook jq one-liners.
- **`block_vibe_config.sh` blocks mutations, not mentions.** The Bash branch no longer substring-matches `.vibe`/`.agents`/`AGENTS.md` in the raw command, so read-only compound commands like `cat .vibe/hooks.toml && ls` or `grep -r AGENTS.md docs/ | wc -l` pass; a destructive verb with a protected path argument, a redirect into a protected path, or an indirected form (`D=.vibe; rm -rf "$D"`) still blocks, verified per verb form (rm, cp, mv, sed -i, tee, redirects, heredocs).

## v14.6.0 — 2026-11-20

### Changes
- Merges to `main` no longer lose their release tag.
- `forge-pr-watch digest` reports what a monitor saw; `/forge-next` reads it.
- A monitor stops when its pull request is merged or closed.
- A standing condition is reported once per revision, not every minute.
- New comments are reported, including a second on the same revision.
- Monitor text is flattened to one printable line.
- Each report says how long ago it was written.
- Starting a monitor without naming a pull request works again.
- A detached checkout refuses rather than guessing a pull request.
- Review reports label each point: shipped, fixed, verified, deferred, blocked.
- Changelog bullets stay short; an advisory names any that run long.
- A major release must carry upgrade notes.
- Upgrading across a major with no notes says so.
- Syncing a branch with no commits of its own fast-forwards.
- A question no longer stops work when its answer was not needed.

### Fixes
- **Docstring rewraps no longer churn `docs/api-digest.md`.** The digest's summary now takes the first docstring paragraph with all internal whitespace collapsed, so a formatting-only rewrap leaves the digest unchanged instead of failing `api_digest_check` — and `forge-gen-api-digest` is now in the fixer's Allowed-CLIs, so it can regenerate the digest in-pass.
- **The fixer doc states the PR-flow sequencing rule where it applies:** every content edit before the first `precommit-fixer` dispatch; an edit after its closing run stales every `code_health/` log and the commit is refused.

## v14.5.3 — 2026-11-20

### Fixes
- **`forge-update-branch` says when a base merge left the PR's wrap-up stale.** A merge moves the head by construction, so a posted wrap-up's `verified-at:` stops naming it the moment the merge commits; the command now logs that verdict — stale SHA vs new head, with the `/forge-pr <N>` delta refresh as the remedy — while still exiting 0, instead of leaving the author to meet the refusal at the next gate.
- **`forge-pr-wrapup post` refuses a wrap-up whose `verified-base:` no longer matches the PR's base**, mirroring the retarget check `forge-pr-plan --freshness` already reported: a wrap-up verified against another base describes a diff the PR does not have.

## v14.5.2 — 2026-11-19

### Fixes
- **Staging a changelog assembly by hand now tells you where to commit it.** One command opens the assembly pull request outright; another only stages the same work, for when you want to commit it yourself. The second never mentioned that the first recognises an already-open assembly solely by its branch name — so an assembly committed on any other branch is invisible to it, and the scheduled weekly run opens a duplicate alongside. It now names the branch to use, and warns that the entries it just consumed will make the first command report nothing pending until the assembly lands.
- The release documentation no longer describes the staging command as a way to inspect an assembly without consequence, and credits the duplicate guard to the command that actually has it rather than the one it happened to sit beneath.

## v14.5.1 — 2026-11-18

### Changes
- The contributor guide now says a merge can miss its release tag: the next tag picks up its entries, and `forge-changelog tag-gaps` reports the gap once the release job runs. Affects forge's own contributors only.

### Fixes
- **The wrap-up comment's length budget now reaches the writer before the text is written, instead of arriving as a complaint about text already finished.** The budget was previously enforced by refusing an over-long wrap-up; when that refusal became a warning, nothing was left to carry the number — it appeared in no instruction, no template and no command output, only in a message that fired after the fact and suggested shortening the *next* one. Wrap-ups roughly tripled. Each slot in the file now states its own allowance, the command that creates the file prints the total, and the warning says what to cut from the text in front of you. The number itself still lives in exactly one place and every mention is rendered from it, so there is nothing to keep in sync.
- The same "shorten the next one" wording is gone from the commit-message warning, which had the same problem: advice you cannot act on without writing a second commit.
- Nothing newly refuses. Over-length still posts and still commits, by design — the fix is telling the writer the budget early, not reinstating a gate.

## v14.5.0 — 2026-11-18

### Features
- **The health check now says when forge itself is out of date, not just when its pieces disagree with each other.** It already compared the installed package against the git hooks and reported them aligned — which they can be while both are equally old. That is what happened: it reported alignment at one version while the checkout had already moved a release ahead, so the reassuring line was true about agreement and silent about being current. It now also reports an installed build that is behind the newest release its own checkout is built on, naming both versions and the command that refreshes it.
- **Why a build goes stale at all**, since the report now explains it: the version is worked out when the package is installed, and a release cut afterwards is not picked up until the next install. Right after a merge, that is every checkout.
- Only forge's own working copy is judged this way. In a project that merely uses forge, the newest tag is that project's own version and has nothing to say about which forge is installed, so no comparison is made.
- **One rule now decides which forge build is newer, everywhere that asks.** A development build counts as preceding the release it anticipates rather than matching it — which is what being exactly one patch behind looks like, and was previously invisible. Five places ask that question and four of them answered it the blind way, so four reports change, all of them in the same direction and all naming the same fixes they always did:
  - The comparison between the installed package and the git hooks now reports one as behind the other where it used to call them level.
  - The commit-time gate on the git hooks now blocks that case instead of allowing it.
  - The notice that a newer forge is available now appears for a checkout one patch behind, where it used to stay silent.
  - The count of upgrade steps still owed no longer skips the steps belonging to the release a development build is on its way to.

## v14.4.0 — 2026-11-18

### Features
- **A merge that ships without a release tag of its own is now reported instead of passing unnoticed.** Every merge is supposed to cut a release tag, computed from the changelog entries that merge brought. When something stops that — a refused tag push, or tagging failing for its own reasons — the next merge quietly counts the orphaned entries into its own tag. The version stays correct, so nothing looks wrong; what is lost is that one merge has no release naming it, and the following release notes cover two merges' work. `forge-changelog tag-gaps` reads the repository history and says so, checking the merge at hand by default or any span of history on request. The tagging job runs it after tagging, including when tagging itself failed, so the report does not depend on the thing that broke. A merge whose tests never went green skips that job altogether, and finding one of those still means running the check over a chosen span of history.
- **A refused tag push now explains itself.** A remote can refuse to accept a tag whose commit holds a different copy of the automation's own workflow files than the current branch does — which happens whenever a later merge edits one of them. The refusal used to be reported as a push that failed for no discoverable reason, sending the reader to look for a race between two runners that never happened. It now names the cause, says that this merge has no tag yet and how to get one, and names the one credential change that removes the refusal.

## v14.3.1 — 2026-11-18

### Fixes
- **A managed-block marker is no longer mistaken for an agent reference and rewritten.** Shipped instructions name each other in a neutral form that each harness rewrites into its own namespace at install time. A managed block — the kind a tool writes between two comment markers so it can find and refresh its own output later — is spelled the same way, and when its first segment happened to match the name of a shipped skill, the rewriter treated the marker as a reference and renamed it. The architecture-diagram feature was affected: the installed instructions told you to write a marker its own generator then refused, so the feature could not be adopted by following them. Nothing silently misbehaved — the generator fails loudly — but the instructions and the tool disagreed, and the instructions were wrong.
- **The distinction is now structural rather than a list of names to avoid.** A reference ends at the name; a marker carries a further segment after it. That single difference tells them apart, so a marker is safe whatever it is called. The hazard was already known for the handoff note's own markers and had been held off by refusing to ever ship a skill or agent with the colliding name — a prohibition that had to be remembered separately for each marker, and was not remembered for this one. That reservation is gone, and the three other marker families that were relying on luck are now safe by construction.
- Nothing else about installing changes: a genuine reference is still rewritten exactly as before, and a name forge does not ship is still left alone.
- `install-forge-vibe` / `forge-gen-vibe-agents` now prune stale unprefixed entries (skills, prompts, agent TOMLs) left in the generated dirs by the `forge:` → `forge-` rename — prune-on-generate via a shared `prune_stale_generated()` helper, with `--check` reporting them without deleting; `forge-doctor`'s vibe checks fail on any stale unprefixed entry until a re-run prunes it (count vs shipped stays informational)
- `forge-docs/ci-recipe.md` accuracy fixes: prose paragraphs removed from inside the §2 yaml fence, `../docs/*.md` links that are dead in installed consumer packages repointed to absolute GitHub URLs, §4 now documents the fragments-mode tag-on-merge `workflow_run` + `forge-changelog auto-tag` job (gated on `[tool.forge.release].auto = "merge"`) that `docs/release-process.md` already claimed the recipe wires; `tag-release.yml` comment points at `forge-docs/ci-recipe.md` §4

## v14.3.0 — 2026-11-18

### Changes
- **A pull-request wrap-up no longer spends its scarcest words telling you what it already told you.** The wrap-up renders two sections from the evidence — one for the local checks, one for continuous integration — and then asks its author for a summary and a recommendation. Measured across the newest wrap-up of twenty-four merged pull requests, half of them used those two slots to repeat the two sections: "suite green; pre-commit passes", directly above a section saying exactly that. Those lines held just over a quarter of every word the author contributed. The rule is now that those slots say what changed and what the reader has to decide, and the tool warns when one restates a section instead. It warns and still passes, like every other length and content rule here.
- **The warning matches a claim, never a mention.** A line that says the change *adds* a continuous-integration refresh, or *fixes* the local-check step, or that a reviewer flagged something now fixed, is describing work and stays silent — the distinction was checked against twenty-four real wrap-ups before the rule shipped, and found no false alarms in fifty-four lines of author prose. Saying that continuous integration *disagrees* with the local result is likewise untouched: reporting that is required, and nothing here compares the two values.
- **A pull-request description keeps release bookkeeping out of its summary.** No word counts for the repository's own documents, no note that a changelog entry exists, no check status outside the testing section. Thirty-seven per cent of merged descriptions carried one of those.
- **A commit message follows the same content rule as the squash message it will become**, which until now only the squash message stated.

## v14.2.0 — 2026-11-18

### Changes
- `forge-commit` commits locally by default; pushing is opt-in via `--push` / `--push-only` and `--no-push` is removed (clean break). A push is now refused (exit 1, the commit stays local) unless publication evidence exists: a wrap-up naming the current HEAD (`code_health/pr_wrapup.md`), an open PR for the branch (review-fix pushes), or an armed `forge-emergency` — FOUNDATION §6's "verification precedes publication" is now enforced on the push seam, not only at PR creation, so an implementation commit can no longer reach the remote before verification ran. Raw `git push` was already refused by `block_raw_git`; `FORGE_SKIP_WRAPUP_GATE=1` remains the recorded user bypass. An unreadable `gh` PR listing fails closed
- `forge.git_utils.find_open_pr_by_head` (new): tri-state open-PR-by-head lookup that raises `GhLookupError` on any `gh` failure so gates fail closed; `forge.pr_wrapup.wrapup_names_head` (hoisted from `forge.pr_create._verified`) is the shared wrap-up-names-HEAD check used by both `forge-pr-create` and the push gate

## v14.1.0 — 2026-11-18

### Changes
- **A word budget no longer refuses anything you have written.** Commit messages, squash-merge messages and PR wrap-ups each name a target the prompt asks for; a message past it warns once and still goes out. Refusing at a word count sent the author back to re-cut text that was already written and already correct, which costs more than the words it saves. The margin before that single warning is also wider than it was.
- **What makes a message quick to read turned out to be what it leaves out, not how long it is.** Across the last sixty merged squash messages, a quarter carried at least one bullet that told the reader nothing — that tests passed, that pre-commit was green, that a changelog fragment existed, how many words one of forge's own documents now has, how many tests or suppressions were touched. Those accounted for about a tenth of all the words spent on bullets. Continuous integration already proves the first, the fragment is already enforced, and the rest is bookkeeping that means nothing in a project's permanent history. So the rule is now about content: a bullet states a change in behaviour or what it means for the reader, and never reports process state or internal counts. That rule, not a lower number, is what shortens a message.
- **The post-merge triage pass now touches only what the merge changed** — the issues the pull request closed, the validated plans its diff outdated, and its own follow-ups. It no longer looks for the next thing to work on, which charged every single merge for a pass over the whole backlog nobody had asked for; picking work is a separate, deliberate act.
- **The backlog index now refreshes itself about once a day, for free.** It used to be rebuilt on every merge, which is far more often than a backlog changes shape. Rather than move that to a timed job, the index is rebuilt by the first merge that happens after it has gone a day stale, and every other merge skips it. The staleness check reads the index's own last-updated time, which the data already being fetched carries, so a merge that skips pays nothing and a quiet week costs nothing at all. `forge-backlog-index --if-stale-hours <H>` makes this available to anything else that runs often, and the decision belongs to the command rather than to whoever calls it.
- **The next stage of a plan is offered, never started.** When work was laid out as several stages and one of them merges, the routine that picks up next work now names the following stage and waits. A plan stated once is not standing permission for each of its parts: between stages the plan may have been reordered, narrowed or dropped, and only the person who made it knows.
- **A fault inside the continuous-integration shortcut is now visible.** A check that can tell when a tree has already been tested is allowed to fail safely — when it cannot decide, the full suite simply runs. That safety was also its blind spot: a permanently broken check would have gone on quietly paying for a redundant full run on every build. It now raises a warning on the run itself, naming the kind of fault, while still never failing the build. Only the fault's type is reported, never its message: the message is arbitrary text, and a build log is a place where certain text is read as an instruction rather than printed.

## v14.0.3 — 2026-11-18

### ⚠️ Upgrade notes

A background PR monitor started before this release never ran. Re-start
monitors on any pull request you still rely on being watched.

### Fixes
- **Every background PR monitor died before its first poll, so nothing forge promises to watch was ever watched.** The monitor is the piece that surfaces new review comments, runs the local cleanup when a PR merges, warns that a branch has started conflicting with its base, reports a CI run that failed, and notices that a wrap-up no longer describes the commit it names. None of it has ever run. The command reported a started monitor and registered it, and the process was already gone: it was launched by interpolating its arguments into a line of Python source, which handed a path to the loop as text where the loop expected a path object, and the first thing it did with that argument failed. Three things kept it quiet — the child's output was discarded, the one place that would have noticed the damage caught a different class of error, and no type checker reads inside a generated source string. Found because five monitors registered over two days had all recorded no poll. **Action required:** none, but a monitor started before this release was never doing anything, so a PR you believed was being watched was not. Re-start monitors on PRs you still care about.
- **The monitor's alerts had nowhere to go even if it had lived.** Its alerts are log lines on standard error, and standard error was discarded. Each monitor now writes to `code_health/pr_watch_<pr>.log`, truncated when that PR's monitor starts, and the start command names the file. Because the monitor runs detached from the session that started it, that file is the only channel — nothing reads it for you yet.
- **The cause is fixed, not just the symptom.** The monitor now runs as an internal subcommand with ordinary arguments, so each one is converted and checked where a type checker can see it, and no value is ever interpolated into source text. A test starts a real monitor and fails unless it records a poll — the gap that let this survive was that no test ever ran the process.
- **`forge-pr-watch list` now distinguishes a monitor that died before polling from one that finished**, and points at its log and the command to restart it. A failure that leaves a plausible-looking record is worse than a loud one.
- **Stopping a monitor could signal an unrelated process, and listing one could call it alive.** The check that confirmed a recorded process was really a monitor matched anything whose command line merely mentioned the module — a test run, an editor — so once the operating system reused that process id, stopping a monitor could terminate something else. Listing was looser still: it asked only whether some process held that id, so a reused id read as a healthy monitor. Both now use one check, which matches the monitor's own subcommand. Clearing records left behind by merged pull requests reports what it removed, instead of saying nothing was stopped and returning a failure code while having pruned them; and a monitor that is alive but refuses to be signalled now stays in the registry and is reported, rather than being dropped and leaving a running process nothing tracks. Such a monitor also fails the command, even alongside one that stopped: you asked for them all, and a script that reads only the exit code must not be told otherwise.

## v14.0.2 — 2026-11-18

### ⚠️ Upgrade notes

Four checks, three of them guards, had stopped matching after the agent
rename. Run `install-forge-claude` (or `install-forge-vibe`) and
**restart the session** to arm the restored guards. If you maintain your
own wiring that matches an agent by the old `forge:<name>` form, rename
it.

### Fixes
- **The gate that refuses a version number in a changelog fragment now says which string it found and where.** It rejected a fragment that mentioned a *past* release in its prose — correctly, since the assembler is the only writer of version numbers — but the message named neither the line nor the string, and read as "do not name the version you are releasing", so a sentence like "renamed in the agent-prefix release" looked allowed. Two fragments were refused that way in a row, and because `auto-tag` runs the same validation, the merges they rode went untagged until the prose was rewritten. The message now quotes the offending string with its line number and states that a past release in prose counts; the release documentation says so too.
- **A validated plan could stop being found, stalling autonomous execution in silence.** The comment prefix that carries a plan was spelled two ways: forge's reader and the shipped triage agent used `[issue-triage] plan-validated:`, while the foundation rules documented `[forge-issue-triage] plan-validated:` — the prefixed form agents gained when they were renamed. An agent following the rules posted the prefixed spelling; the reader looked for the unprefixed one and did not match it, because the prefix sits between the bracket and the name rather than after it. The issue kept its `plan-ready` label, still inviting execution, while the plan behind it had become invisible. Both spellings were already in use on live issues, so this was reachable rather than theoretical.
- **The marker is now the prefixed form everywhere it is written** — reader, the triage agent, the planning, PR and sentinel skills, and the documentation — so one spelling is produced from here on.
- **The old spelling is still read, deliberately and temporarily.** Plans posted under it are sitting on open issues; refusing them would orphan work a human already validated. Both forms are accepted for a transition, and the unprefixed one is never written. It will be retired once no open issue carries one; the check is recorded as a search rather than a date, and tracked as its own task so it does not rest on anyone remembering. **No action required** if you use forge's own tooling: existing plans keep working, and anything posted from now on uses the new spelling. **If you have your own tooling that reads this marker**, teach it to accept both spellings — plans written from now on carry only the prefixed one.
- **Four checks had silently stopped working after agents were renamed, and three of them were guards.** When shipped agents were renamed, the places that *announce* a name were updated and the places that *match* on one were not — and a comparison against a name nothing is called any more does not fail, it just stops recognising anything. The pre-commit fixer's shell restriction stood aside for the real fixer, so it was not restricting; the hook that requires the fixer to reach a verdict was never invoked at all, because the wiring selected it by a pattern that matched nothing; the cap that notices the fixer running past its three-run limit could never fire; and per-agent token accounting folded every forge agent into its "something else" bucket, so recorded figures attributed nothing. All four work again. **Action required:** run `install-forge-claude` (or `install-forge-vibe`) and then **restart the session** — a running session keeps the hooks it loaded at startup, so the restored guards do not take effect until it does. If you maintain your own wiring or wrapper that matches an agent by the old `forge:<name>` form, rename it.
- **The cause is fixed, not just the names.** Forge's hook wiring now names an agent by its permanent stem rather than by the name it is addressed under, and the installer resolves that to whatever the current name is — building the pattern, and telling the guard which agent it restricts. No guard script and no pattern spells an agent name any more, so renaming an agent cannot leave one behind. A stem naming no shipped agent fails at install time rather than quietly matching nothing, checked against the agents actually present on disk, because the alternative read returns an empty list when it fails and would have approved anything. The resolved name is also refused if it holds anything a pattern could read specially, since a pattern the harness will not compile matches nothing — the same silent failure by another route.
- **A guard that cannot tell which agent it restricts now stands aside rather than blocking, and `forge-doctor` is what reports it.** Blocking would be worse: one of these guards runs on every shell command, and the other runs when an agent tries to stop, so failing closed over a configuration fault takes a session down or wedges an agent. The guard writes a message, but a hook's output is not generally shown when it allows the call — so the detection that matters is `forge-doctor`'s integration line, which reports exactly the drift that causes this and names the command that fixes it.
- Messages, help text and documentation that named agents and slash commands in their retired forms are corrected throughout, including the base-sync tool's advice to "spawn forge:merge-resolver", which a reader had to translate before it would work. The forge-only triage wrapper in this repo was delegating to a name that resolved only on a machine that still had the retired plugin installed.

## v14.0.1 — 2026-11-18

### Fixes
- `install-forge-vibe` now fails closed when a guard script is missing from the installed package: exit 2, nothing written, message names the script and `Reinstall forge-scripts.` — previously the roster sidecar still named the missing script and the guard was silently disarmed at runtime (a missing hook command exits 127, which does not block the tool call); validation covers wired scripts, sourced helpers (discovered from script text, so a missing helper is still caught), and the Vibe-only extras; also runs under `--verify`, and a test pins that a consumer file at a forge-owned hook path is overwritten by the shipped guard

## v14.0.0 — 2026-11-17

### ⚠️ Upgrade notes

Breaking. Adopting this release needs all of the following, in order.

1. Uninstall the old Claude Code plugin:
   `claude plugin uninstall forge@forge --scope user`, and again with
   `--scope local` in any checkout that had its own.
2. Run `install-forge-claude` (or `install-forge-vibe`), then **restart
   the session** — a running session keeps the agents and hooks it
   loaded at startup.
3. Rename the forge references you own, from `forge:<name>` to
   `forge-<name>`: wrapper agents, `Task(subagent_type=…)` and
   `Skill(skill=…)` calls, your `CLAUDE.md`, docs and scripts. Slash
   commands move with it — `/pr` is now `/forge-pr`, `/commit` is
   `/forge-commit`, and so on for every shipped skill. Rename any file
   of your own beginning with `forge-`; that prefix is forge's now.
4. Remove any CI step or config that names a retired CLI:
   `forge-plugin-sync`, `install-forge-claude-settings`,
   `verify-forge-manifest`, the `plugin_sync` and `manifest_json`
   pre-commit steps, `[tool.forge.plugin_sync]`, or
   `forge-doctor --plugin-name`. Each breaks until removed.
5. Optional: to have a release tag cut on every merge, set
   `[tool.forge.release].auto = "merge"`. Without it the tag job warns
   and cuts nothing.

Your own unprefixed agents and skills need no change.

### Changes
- **The Claude Code plugin is gone. Forge's agents, skills and guards are now generated into your repo**, the same way the Mistral Vibe integration already was. `install-forge-claude` writes them into `.claude/` — agents, skills, the guard scripts, their registration in `.claude/settings.json`, and a `.claude/.gitignore` naming which files are forge's. The bootstrap runs it, and the managed `post-merge` / `post-checkout` hooks re-run it, so the version you have installed is the version you run. There is no marketplace, no per-checkout install, and no cache that can go stale. **Action required:** uninstall the old plugin once — `claude plugin uninstall forge@forge --scope user`, plus `--scope local` in any checkout that had its own — then run `install-forge-claude` and restart the session. It clears the settings keys that named the plugin. Retired with it: `forge-plugin-sync`, `install-forge-claude-settings`, `verify-forge-manifest`, the `plugin_sync` and `manifest_json` pre-commit steps, the `[tool.forge.plugin_sync]` config table, and `forge-doctor --plugin-name`. Any CI step or config of yours that names one of these breaks until it is removed.
- **Agents and skills are now named with a `forge-` prefix, which renames what you type.** `forge:design-checker` becomes `forge-design-checker`, and the slash commands move with it: `/pr` is now `/forge-pr`, `/commit` is `/forge-commit`, `/next` is `/forge-next`, and so on for every shipped skill. The prefix is part of the generated file name, so forge's agents are distinguishable from yours on sight and cannot collide with them. The same names are used on every harness, so one reference works wherever it is read. **Action required:** rename the references you own — `forge:<x>` to `forge-<x>` in your own wrapper agents, in `Task(subagent_type=...)` and `Skill(skill=...)` calls, and in your `CLAUDE.md`, docs and scripts; use `/forge-<skill>` where you used `/<skill>`; and rename any file of your own that starts with `forge-`, since that prefix is now forge's. Your unprefixed agents and skills need no change and will no longer collide with a shipped name.
- **Installing forge from a tag could fail and leave a repo with no forge at all.** The shipped agent, skill and guard sources were symlinks into the repository root, and git tracks a directory symlink as a file: the generated source manifest listed it as a file to ship, and the build then tried to copy a directory, aborting with `can't copy '<path>': doesn't exist or not a regular file`. Because the old version is removed before the new one is built, an upgrade that hit this left nothing installed — in a repository whose commit path needs forge to run. The sources are now real directories inside the package, so nothing there is a symlink and no manifest can describe one. Reported by a consumer who hit it moving a pin, and reproduced here before the fix.
- **A release tag is cut on every merge**, computed from the changelog fragments that merge brought, and the tag is the only place a version lives. Nothing in the tree declares one, so two copies can no longer disagree — the failure this replaces stranded a release that was assembled but never tagged, then produced a version that moved *backwards* while passing every check. `CHANGELOG.md` prose is assembled afterwards by a scheduled pull request, filing each fragment under the tag that already shipped it. **Action required for a consumer who wants tags cut this way:** set `[tool.forge.release].auto = "merge"`; without it the tag job warns and cuts nothing. Retired with it: rolling-next versioning, the `plugin_version` guard, `forge-rebump`, and `forge-next-prep --tag`.
- `forge-doctor` reports one `claude:integration` line — current, drifted with the files named, or not generated — in place of the three plugin-install checks.
- **Everything forge ships now counts as high-blast-radius for PR verification.** Moving the shipped sources into the package meant a pull request editing a shipped agent or skill prompt was classified as documentation-only, which skips the design and security reviewers, and a small follow-up edit to any shipped file — guard scripts included — took the abbreviated delta re-check instead of a full one. Both are closed: the whole packaged-data directory is treated as shipped surface, so a new kind of shipped file is covered without anyone adding it to a list. The deliberate consequence is that edits to anything in there, vendored assets and packaged docs among them, now require the full verification round rather than the documentation-only path.

## v13.1.0 — 2026-11-17

### Fixes
- `forge-precommit` now refuses to run inside a linked git worktree (exit 2, `--git-common-dir` != `--git-dir`) with an error naming `forge-scratch-repo`, instead of silently resolving hooks and `code_health/` against the worktree; FOUNDATION §11 probing rule now states the scratch-repo-over-worktrees preference (word-neutral swap)
- A lint or formatting problem that the tooling can repair itself no longer passes a continuous-integration run. The step repaired what it could and reported that as a pass, which is right on a workstation — the repair goes into the commit being made — but wrong on a runner, where nothing is committed, so the repair was computed, thrown away, and the run went green. Every repairable problem, formatting included, was therefore unable to fail a CI run. A project whose own continuous integration was green on such a problem will now see it reported, so the first run after upgrading may fail where it did not before. On a runner the step now reports instead of repairing. On a workstation it still repairs, except for the suppression case below.
- A lint suppression that suppresses nothing now fails instead of being removed silently. One such suppression was added, removed, re-added and removed again across four pull requests, every one of them passing, because removing it counted as a repair. Seven that had never suppressed anything are gone.

## v13.0.0 — 2026-11-16

### Features
- New `forge-tree-verified`: CI can stop re-running a test suite against a tree it already tested. A squash-merge rewrites the commit, its parent and its message but never the tree, so for a suite whose result depends only on the tree, the run on the merge commit repeats the run from the pull request. The CLI answers whether the tree really is identical, and the shipped CI recipe gates its test step on the answer, so a merge stops paying for a run whose result is already known.
- Whether that applies is a question about your tests, not a fact about testing. A suite that reads git history — a version derived from tag distance or commit SHA, as setuptools-scm does — or the clock, a cadence stamp, a lifecycle window or the network is not determined by the tree alone, and skipping could hide a real failure in exactly those places. The recipe says so where someone deciding will read it.
- It skips only the test execution, and only on a push whose tree matches. Everything else still runs on the default branch, pre-commit included, and the job still reports on the commit. A skip names its evidence — tree, pull request, head commit, workflow, run and job — so it can be re-checked by hand, and every other outcome names its reason in one line.
- Fail-closed throughout: not in CI, not a push, no merged pull request for the commit, more than one candidate, an unreachable API, a differing tree, a head that did not contain the base, a check that was skipped rather than passed, a check still running, or an anticipated fault all run the full suite. Any other exception ends the step, which the recipe's `continue-on-error` turns into a suite run rather than a failed job. A missing permission reads as `api unavailable (token/permissions?)` rather than as a silent skip.
- Two cases it refuses deliberately, because each would otherwise skip a suite that never ran: a pull-request run tests the merge of the branch with its base rather than the branch itself, so the branch must already have contained the base; and a job skipped for a bot or a draft is not a job that passed, so a named job must have concluded success.
- What it trusts is a job of the workflow asking the question, found through the Actions API, rather than a check of a given name. A check-run's name identifies nothing: anything with permission to write checks can post one under any name, a step using the built-in token posts it under GitHub's own identity, and two workflows in the same repository can share a job name by accident. Asking which run of this workflow file ran for that pull request's own head, and how its job concluded, is a question only someone who can change the workflow can answer falsely. A commit can belong to more than one pull request, and a fork's pull request runs in the same list, so the run must match the branch and repository the merged pull request came from, not merely the commit. Adopting the gate therefore needs `actions: read` in the workflow's permissions, and the recipe says what a matrix or reusable workflow does to the job's displayed name.
- From the same work, a note for anyone writing a new CLI: `docs/step-invocation.md` now says to write stdout with `forge.git_utils.emit` rather than `print`. A bare `print` is what ruff's `T201` flags, and its fix deletes the statement, which is how this CLI lost its own output for a while behind a passing lint step.
- The saving depends on branch protection requiring branches to be up to date before merging. Without it a behind branch can be squashed, the trees differ, and the gate declines — costing a normal test run, so such a repo is unimproved rather than worse off. Note also that an identical tree is not an identical environment: a skipped run does not re-prove the suite against newer dependency releases, so `forge-precommit` keeps running on the default branch and a scheduled full run remains the way to get that signal on a timer.
- `forge-continuation check` now also reports how many written-section lines name landed work (a closed issue or merged PR, resolved with one batched GraphQL query), and gains `--strict`, which exits 1 when over budget or any line names landed work. Without a usable `gh` the staleness line reads `unavailable`, never zero.
- New advisory `check_continuation_budget.sh` PostToolUse hook (Write/Edit matchers) prints the budget check after every write to `.plan/CONTINUATION.md`; it reports, never blocks.
- FOUNDATION §10 gains the note's out-list — never hold what git, GitHub or another file re-derives — and the rule that a thin note means the work landed: read the log.
- `forge-continuation` gains a `reset` subcommand: replaces the written section with the five §10 headings, regenerates the status panel, never deletes the file. Refuses while the panel shows live work (unpushed commits, dirty tree, open PR) unless `--force`; self-skips in CI.
- A bare `forge-continuation state` run (no `--with-pr`) now reports every PR field as `unknown` instead of carrying the previous run's answer forward under a fresh header — a session can no longer act on a PR that merged hours earlier.
- The documented refresh paths (`block_continuation_delete.sh`, `/next` skill) now name `forge-continuation state --with-pr`.
- New `forge-pr-watch` CLI owns the background PR monitor lifecycle: `start --pr N` spawns a bounded poll loop (declared `--bound`, default 30 min) after an arming check verifies all five signals are parseable (gh present, auth ok, repo resolved, pr-view JSON, comments JSON) — a blind start is a loud non-zero exit, never silent. `list` reads the registry (`.plan/pr_monitors.json`, gitignored); `stop --pr N` verifies the process command line before signalling, so a stale pid is reported, never killed. Self-skips in CI.
- `forge-pr-plan --freshness` gains a `--repo owner/repo` flag (works outside a checkout) and a structured `cause` field in its JSON verdict (`no-gh` / `no-repo` / `no-pr-view` / `no-head` / `no-verified-at` / `ok`) so a blind watch is distinguishable from a quiet one; the `fresh: null` skip contract is unchanged.
- Session start now prints the loaded forge plugin release on both harnesses: the Claude SessionStart hook (`check_foundation_sync.sh`) and a new Vibe `session_start` extra (`print_loaded_plugin_version.sh`, match `startup|resume`, with the `post_agent` extras kept as the older-Vibe fallback) both print `forge plugin loaded: <version> (live slot; /reload-plugins re-reads it)`, derived from the hook's own slot. Docs (`FOUNDATION.md` §11, `forge-docs/plugin-staleness.md`, `docs/claude-code-plugin.md`, `docs/vibe.md`) stop claiming the loaded slot is unknowable; the "no check confirms the restart" rule is unchanged.
- Stacked PRs get first-class support in the commit gate, freshness check and monitor. `forge-commit --base origin/<parent-branch>` gives a stacked branch's first commit (before its PR exists) a sanctioned base for the one-fragment gate, and the gate's refusal now names that remedy; the PASS log prints the resolved base and fragment count. Wrap-ups record `verified-base:` next to `verified-at:`, and `forge-pr-plan --freshness` reports a base retarget (stacked child moved onto the merged parent's base) as `fresh: false` naming old and new base. The PR monitor no longer alerts on `CONFLICTING` for a PR whose base is another open PR's branch, and marks a stack child's CI failures as run against the unmerged parent. New `forge-pr-watch stack` lists the open stack in dependency order with each PR's base, mergeability, freshness and monitor state.
- New shipped doc `forge-docs/token-optimization.md`: provider-declared prompt-cache pricing (Anthropic and Mistral, with source URLs), cache-busting causes, how to measure with `forge-agent-profile --tokens`, and ranked cost levers
- New agent `token-optimizer`: reports ranked billed-token drains (fresh vs cache-read split, per-harness cache%, waste flags) with concrete actions, per the new doc
- `install-forge-vibe` now works in consumer repos: the plugin manifest, `agents/`, `skills/` and `claude-hooks/` ship inside the forge package (under `src/forge/data/`, symlinked at build time) and a new `shipped_path` resolver picks the checkout's own copies when present and the packaged copies otherwise. Previously the installer exited 1 in any repo without a forge checkout, so a consumer Vibe session got no `.vibe/agents/*.toml` and no forge subagents to spawn.
- Verified in a bare consumer repo: 13 agent TOML + prompt pairs, 19 skills, hooks.toml and roster generated; `install-forge-vibe --verify` and `forge-doctor --harness vibe` pass (agents/hooks/roster/skills/models checks green); the built wheel contains all shipped files.
- `forge-agent-profile --tokens` now shows the Vibe main session in its "Main session, per active skill" table. Root sessions in the Vibe unified store (`$VIBE_HOME/logs/session/unified/<id>/journal`, or `--vibe-sessions`) are folded into per-skill token usage: each completion's usage lands in the skill active when it was generated, and a `skill` tool call switches the active skill for the completions after it. Previously the table only read Claude Code transcripts, so under Vibe it showed nothing from the current session.
- Sessions from other checkouts of the same repo are matched by `origin` slug, same as the subagent-run ingestion; root sessions are always read in full because a main session is not windowed by the report's runs.
- The empty-state message now names both token sources, and `--tokens` / `--vibe-sessions` help, `docs/cli-reference.md` and `docs/api-digest.md` say the Vibe store is read too.
- Journal parsing stays crash-free on hostile-shaped records: non-finite token counts, pathologically nested JSON, and overflowing timestamps are skipped, never raised on.
- New agent rule (FOUNDATION §3, `agents/_TEMPLATE.md`, `docs/vibe.md`): under Vibe, reuse an existing idle subagent via a follow-up message instead of spawning a new one — Vibe never discards children on turn end, the child limit (default 32, `subagent_max_children`) counts idle children, and agents have no close/discard tool

### Changes
- Internal refactor, no behavior change: gh-api command parsing now lives in one place. `git_anchor.sh` gains `guard_gh_api_calls`, which emits `METHOD`/`ENDPOINT`/`FIELDS` per real `gh ... api` call (every `-X`/`--method` spelling, attached or separate, lowercase or clustered); `block_branch_deletion.sh` and `block_force_push.sh` consume its rows instead of hand-rolled parsing, and all three ref-write guards now fail closed when the anchor lib predates a helper they call.
- The packaged roster of names forge ships now has a single reader. Two had grown up separately — one enriching a consumer's agent doc, one deciding which references a harness generator rewrites — and they disagreed: one let a misshapen roster crash the agent-doc check, the other swallowed more failures but read a scalar as characters. Every failure and every unexpected shape now degrades to an empty set in one place.
- A scalar where the roster expects a list of names is now treated as no names at all. Read as a list of characters, it would have offered each character as a name for a generator to rewrite in prose.
- `forge-update-branch` no longer pushes: it merges the base, commits the merge locally, and stops. The `--no-push` flag is removed with the default push. Publish the branch with `forge-commit --push-only` (or a normal `forge-commit`), whose push seam now requires a passing pre-commit verdict — so a branch reaches the remote only through a path that ran the checks, and checks deferred mid-merge (`FORGE_MERGE_SYNC` / `FORGE_WIP_SYNC`) are paid at push time instead of never. Exit code 2 ("push failed") no longer exists for this command.
- **Breaking change**: scripts relying on exit 0 from `forge-update-branch` meaning "merged and pushed" must now push separately.

### Fixes
- Agents can no longer rebase a published branch through GitHub. `gh pr update-branch --rebase` asks GitHub to rebase a pull request's branch on the server, which rewrites the exact commits a reviewer saw — the thing forge forbids — but it does it without a local rebase and without a push, so neither of the two guards meant to prevent it ever saw the command. `block_git_rebase` now refuses that form, and the GraphQL mutation behind it, with no bypass; a human still runs it with `! gh pr update-branch <N> --rebase`.
- The same command without `--rebase` stays allowed: it merges the base branch in and rewrites nothing. `forge-update-branch` remains the way to sync a branch.
- The guard's own message no longer claims every rebase forces a force-push, which was untrue of the server-side form. Every blocked and allowed form is now listed in `forge-docs/git-safety.md`.
- `parse_requires` now joins soft-wrapped `Requires:` continuation lines (paragraph join) before parsing, so a wrapped `Requires: PR #5` / `and #7` yields both refs instead of silently dropping #7; recorder field lines (`Bump:`, `track:`) end the wrap, and unparseable residue still fails closed
- The continuation-note budget check now also reports after the note is rewritten by a shell command, not only by the Write and Edit tools. Registered for those two alone, it stayed silent in sessions whose file edits go through the shell.
- FOUNDATION's agent roster named thirteen foundation agents and omitted `forge:token-optimizer`, which shipped in the previous release. The Vibe artifact table hard-coded the same stale count; it no longer names a number.
- The agent template and the repo map both claimed the template's underscore prefix keeps it out of Claude Code's plugin discovery. It does not: `agents/_TEMPLATE.md` is listed as a spawnable agent, and the prefix governs forge's own tooling only. Nothing routes to it because it has no frontmatter.
- Removed seven redundant lint suppressions from the docstring and test-naming verifiers. No behaviour change.
- A hook group repeating another group's matcher within one event no longer silently loses its hooks in the Vibe roster: the roster merges them and warns, and `verify-forge-manifest` (the `manifest_json` step) now rejects the repeat in `plugin.json`, naming the event and matcher.
- Fix the ruff PLC0415 failures that PR #994's `tests/test_pr_watch.py` introduced on main: the five function-level `import argparse` statements moved to the module top level. This was failing `main`'s own CI and every open PR's pre-commit (e.g. #995).
- `forge-pr-wrapup compose` now quarantines the previous `code_health/pr_wrapup.md` to `pr_wrapup.stale.md` (with a refusal header) on exit-2 refusals, and deletes it on the next successful compose — a refused compose can no longer leave a stale wrap-up postable as-is
- `forge-precommit --verdict` now reports an absent `code_health/precommit_timing.log` as `MISSING precommit_timing (no full run recorded)` with closing cause `missing: precommit_timing`, instead of the wrong `STALE … describes another tree`
- Agents can no longer move a git ref by asking GitHub to do it. A `gh api` call against the `git/refs` endpoints moves a branch or tag on GitHub's side with no local git and no push, so neither the force-push guard (which watched for `git push`) nor the protected-branch guard (which watched for a local commit or push) ever saw it — including a call that force-moved the base branch. `block_force_push` now refuses any such call that carries a method or body flag, for any ref including tags, and the `updateRef` mutation carrying a force.
- The guard reads no flag values, because a parser that did disagreed with the GitHub CLI's own on every one of these spellings and let a force through: an attached `-fforce=true`, a short cluster like `-iXPATCH`, a repeated `force=` where the last one wins, a stray `force:false` elsewhere in the command. A ref write that cannot be told apart from a force is now treated as one.
- Separately, every guard that locates a command in a shell line now treats a closing `)` as the start of the next command. A `case` arm begins its command there, so wrapping a command in one hid it from all of them at once: `case x in x) git push -f origin main ;; esac` was allowed while the plain form was blocked, and the same trick slipped past the guards on destructive git commands, pull-request merges, rebases, raw `ruff`, `--no-verify` and deletion of the handoff note. All of those are now refused in that form too.
- The same gap let one allowed command mask another. The guard that keeps the pre-commit fixer to its own small set of commands split them without treating `)` as a boundary, so `X=$(cd /tmp) ls -la` passed on the strength of the `cd` while bash ran the `ls`. It is refused now.
- Reading refs still works, and so does every endpoint outside `git/refs`, writes included — a comment whose body happens to mention `git/refs` is not refused. The cost is that a non-force ref update, which could only fast-forward, now needs a person to run it; `forge-update-branch` remains the way to sync a branch.
- This is a tripwire, not a sandbox: a command that hides the endpoint or the flags from the shell's text — in a variable, a brace expansion, a glob — still gets through, as do other endpoints that write a branch and clients other than the GitHub CLI. The blocked and allowed forms, and the gaps known today, are listed in `forge-docs/git-safety.md`.
- `forge-smart-test` no longer runs test files that are not part of the suite. A test file git ignores — a scratch copy, anything under an ignored directory — or one pytest's own configuration excludes through `--ignore`, `--ignore-glob` or `norecursedirs` is now left out of the selection, read from whichever file pytest itself would use — `pytest.toml`, `.pytest.toml`, `pytest.ini` or `.pytest.ini`, then `pyproject.toml`, then `tox.ini`, then `setup.cfg`, with no merging across them. Forge has to apply those rules itself, because it hands pytest explicit file paths and pytest's ignore settings only govern the directories it walks. A file that is merely untracked still runs, so a new test works before it is added to git.
- Two deliberate asymmetries, both in the direction of running too much rather than too little: only files that would be collected as tests are filtered, so an ignored `conftest.py` keeps its place in the import graph and the tests depending on it stay reachable; and when git cannot answer the question at all, nothing is filtered, because a filter that failed closed would drop every test and report a passing run.
- Every tier now says how much of the suite it is about to run — `=== depth 0: 112 of 112 test file(s) ===` — and a run that selects nearly all of it says so once before starting, naming the cause where there is one to name: a changed `conftest.py`, a changed package `__init__.py`, or neither. Editing a shared conftest has always turned the cheapest tier into a full run; now it says so instead of looking like a hang. The escalation itself is unchanged: this makes it visible, it does not avoid it.
- Output arrives while the run is happening instead of in one block at the end, for tiered and whole-suite runs alike. The log keeps the same text and callers still get back the whole output, with one difference: error output is now interleaved where it was written rather than appended after everything else. A run under `--telemetry` cannot be streamed, since its measurements are spooled to a file, so it still shows its output when the run ends.
- Under Mistral Vibe, forge's generated agents, skills and instruction file told every session to call agents by a name that could not resolve there. The generator passed Claude Code's plugin namespace through unchanged, so a skill body read `Agent(subagent_type="forge:issue-triage")` on a harness where that form is documented as invalid, and the delegation table in the flattened instruction file carried the same form as a rule rather than as a single call site. Names are now mapped into the harness's own namespace, and only names forge actually ships are mapped — a placeholder such as `forge:<name>` and the continuation note's `forge:state` markers are left alone.
- The check that reports forge references in generated content missed the hyphen every shipped name carries, so it read `forge:design` where the content said `forge:design-checker` and under-reported for every agent.
- FOUNDATION's agent naming rule stated the Claude Code plugin form as the only one. It now names the form each harness uses, so the rule is true wherever it is read.

### Docs
- FOUNDATION §8 and the issue-triage agent doc now carve out agent-generated issue bodies (e.g. the Backlog Index) as agent-facing and terse, not people-facing — size is bounded, not voiced down
- `docs/vibe.md` now states the Vibe spawn convention for forge agents: bare name (`agents.spawn(config_name="prior-art")`), since the `forge:<name>` prefix is the Claude Code plugin namespace and not a valid Vibe subagent type — and fixes the artifact table's agent count (13, not 12).
- FOUNDATION word-budget baseline rounded 8676 → 8700 (same shrink-only ratchet, round ceiling); preamble section TOC removed from FOUNDATION.md (headings are the TOC) — 8588 words, no rule content changed

## v12.0.0 — 2026-11-11

### Features
- `forge-commit --wip-sync -m "wip-sync: <what>"` makes a checkpoint commit: it stages the whole working tree, untracked files included, and commits with the pre-commit gate deferred to the next real commit. It is the manual form of the checkpoint `forge-update-branch` takes itself before merging the base; before, the only documented form was a raw `git commit` the agent guards refuse.
- New `require_helpers_stopped` hook: when an agent stops while a helper it launched is still running, its first hand-back is refused with the helper named, so a report is never written over work still in progress. The agent template gains the matching rule for every delegating agent (wait for each helper; no placeholder helpers). The agent-timing ledger now records which helper each launch started.
- `forge:precommit-fixer` has one scope contract: it edits only what a failing check names, reports warnings in untouched files, signature mismatches and test doubles instead of fixing them, and runs no tests — it lists the test files covering its edits for the caller to run. Its report's `Tests re-run:` field is now `Tests to run (caller):`; a wrapper or script matching the old name needs updating. Its command guard no longer allows test runs.
- New `forge-update-branch`: brings a branch up to date with its base in one call. It checkpoints a dirty tree, merges, and resolves the predictable conflicts itself — files the branch already holds (every stacked branch after its parent is squash-merged), generated artifacts and the version slot — then commits and pushes. Conflicts that need judgment stop it (exit 3) with an intake lesson recording the stop; `forge-update-branch --continue` finishes once they are resolved, checking that nothing outside the conflicted files changed and running the pre-commit gate when files were edited by hand. A merge resolved entirely to one side now commits; before, no command could commit it.
- New agent `forge:merge-resolver`, spawned after such a stop: it reads both sides, edits the conflicted files, escalates what it cannot determine, and finishes with `--continue`. It never commits or merges itself.
- **Breaking:** `forge-commit` refuses while a merge is in progress and names `forge-update-branch --continue`; it no longer commits merges. `forge-resync --resolve-conflicts` and `--dry-run` are removed (the command resolves generated artifacts itself). The `warn_generated_conflicts` hook is now `warn_merge_conflicts`. Migration — grep your own docs and rules for each superseded form and replace it:
  - `git merge origin/<base>` (base sync) → `forge-update-branch` (`--base <parent>` on a stacked branch);
  - `forge-resync --resolve-conflicts` → `forge-update-branch` (generated files are resolved for you);
  - `git diff --cached --no-renames --name-only` and "name every staged path" (finishing a merge with `forge-commit`), and "never unstage on a merge" → `forge-update-branch --continue`;
  - `forge-commit` during a merge → refused; `forge-update-branch --continue`;
  - the human `! git commit` for a merge resolved to one side → no longer needed.
  `forge-update-branch` needs no open PR: a stacked branch's first sync, before publication, works the same.

### Changes
- `forge-plan-check overlap` flags only open issues with a validated plan; issues without one that name a changed file are counted in one `note:` line instead of each being flagged for re-planning.
- The Backlog Index lists each issue once: an issue in Plan-Ready, Needs Recheck, Needs Endorsement or Blocked / Waiting leaves its tier section and shows its tier on the status line. Needs Recheck lists exactly the issues labelled `needs-recheck`, so the same backlog always renders the same size; an issue carrying both `plan-ready` and `needs-recheck` appears only under Needs Recheck; and the line standing in for dropped entries now says "trimmed".
- `forge-backlog-index --recheck` is removed; a script passing it must drop the flag (treated as internal: forge's own triage agent is the only known caller).
- `forge-plan-check drift`, `current` and `overlap` sort each changed file before flagging a plan: regenerated artifacts never count, shared files (any `CLAUDE.md`, `pyproject.toml`, lock files, `README.md`, `CHANGELOG.md`, `REPO_STRUCTURE.md`, `FOUNDATION.md`, the plugin manifest and roster) are listed as non-blocking `weak:` / `note:` lines, and only other files a plan names make it drift. Repos add their own shared files with `[tool.forge.plan_check].hub_paths`.
- A merge that touches a planned file keeps `plan-ready` and adds `needs-recheck`. At pickup `/sentinel` reads the diff: when the planned logic is untouched it posts `[sentinel] recheck cleared:` (which restarts the drift window), removes `needs-recheck` and proceeds; when it changed, it removes `plan-ready` and the issue goes back to `/plan-issue`. The sentinel never grants `plan-ready`.
- FOUNDATION §2: a refusal from the host's automated permission check (such as Claude Code's auto-mode classifier) is not a forge guard. Agents retry it once, or a suggested safer form that reaches no guarded effect; if it is still refused they quote it and ask, and never prescribe a `!` command or a settings change for it. A user's denial and a forge `block_*` hook are never retried. `forge-docs/git-safety.md` documents this next to the two gate kinds and notes the list is not exhaustive.
- FOUNDATION §2: once the user says yes to closing or reopening an issue, the agent runs the `gh` command itself; `plan-ready` still goes only through the plan-readiness pipeline.
- FOUNDATION §11 and the agent template: an agent's report states what it did, found and was refused — never who may act, what the user should run or which setting should change — and the parent tests such claims instead of relaying them.
- The force-push divergence check and the branch-protection check moved from FOUNDATION §2 to `forge-docs/git-safety.md`, unchanged.

### Fixes
- The custom pre-commit example in `docs/customizing-precommit.md` lists staged files with `--no-renames`, so a renamed Python file is type-checked instead of skipped.
- `forge-pr-create` now refuses a branch that is behind or conflicting with its base, before the pull request exists. The base often moves while verification runs, and the wrap-up post already refused such a branch — but only after the PR was public and reviewers notified, leaving it with no description. Same rule as the post: an emergency publication may be behind, never conflicting; an unreadable base is a warning.

## v11.4.0 — 2026-11-10

### Changes
- FOUNDATION §1 gains "Authorized work starts in the same turn": once the user has given the go-ahead and an agent says it will do the work, it does it in that turn, or says what blocks it — a turn that ends on an announcement of work not yet begun is a null turn.
- FOUNDATION §6 gains "A rework returns a ready PR to draft": starting a revision round on a published, ready PR (new commits changing what the posted wrap-up describes) converts it to draft until the refreshed wrap-up posts. Answering review comments is not a revision round, so the PR stays ready.
- The after-push stale-wrap-up reminder now adds, for a ready PR, how to mark it draft if the push starts a rework; `forge-pr-wrapup post` notes when the PR it posted to is still draft, so it can be marked ready again.

### Fixes
- `forge-commit` can now commit a renamed file. A rename counts as its old and new path in every check, so naming both commits it; naming only the new path is refused before anything is committed, with a hint to name both. Previously one of its two checks always refused a staged rename, sometimes after the commit already existed.
- The pre-commit ruff step no longer pulls files you left unstaged into a partial commit: after fixing, it re-stages only the files that were already staged. If ruff rewrites a file that is only partly staged, the commit stops before it is made and names the file, so you can stage the rest or undo the extra edits first.

## v11.3.0 — 2026-11-10

### Features
- `forge-agent-profile` now ingests Mistral Vibe unified session journals
  (`~/.vibe/logs/session/unified/child-*/journal`) via new modules
  `vibe_metadata.py` + `vibe_sessions.py` and a `--vibe-sessions` flag, so
  Vibe subagent runs (agent type, turns, tool calls, token usage, wall and
  active time) feed the same report, history and digest as the existing
  harness runs, keyed `vibe:<session_id>` so the two never collide.
- Under Vibe these journals are the only record of subagent runs, since the
  `log_agent_timing` hook has no equivalent there.

### Fixes
- The changelog fragment check now refuses a fragment whose body is not `- ` bullets (with indented continuations). The release assembler copies each body as written, so a fragment without bullets used to land in `CHANGELOG.md` as loose prose. Pending fragments written without bullets fail after upgrading: prefix each entry with `- `.
- `forge-commit` no longer refuses a resolved merge commit whose branch changed files the base did not touch: the merge is now read against its first parent only, not against both parents.

## v11.2.0 — 2026-11-10

### Features
- `forge-metrics bench` compares forge versions on the same five small tasks (add a command, fix a bug, docs, refactor, review a diff), run by hand. `bench init --repo owner/name` fills an empty private GitHub repo with a sample project shipped in forge. `bench start <task>` puts a local clone of it on a fresh branch and prints the prompt to run in a normal session; `bench finish` records tokens, time, review rounds, lines changed and outcome facts (tests, task checks, pre-commit verdict, PR opened) with the forge version installed in the clone, then closes the PR and deletes the branch. `bench report` shows versions side by side per task. Each run costs about one PR's worth of tokens.
- `forge-metrics bench finish` now also commits the results to the benchmark sandbox repo, so it no longer matters which machine runs the benchmark: `results/benchmarks.json` holds every run (keyed by run id, so sharing a run again never duplicates it and other machines' runs are kept) and `results/index.html` shows the report. The commit is made on the clone's `main` (a clone with uncommitted changes is refused, nothing discarded), never on the run's branch; if another machine pushed first the results are merged and pushed again, and after three tries they stay local until the next `finish`. `forge-metrics bench report --from-sandbox` shows every machine's runs.
- `forge-metrics publish --repo OWNER/NAME` pushes a public metrics page (`index.html` plus `metrics.json`) to a dedicated public repo served by GitHub Pages. While publishing is an experiment, only forge's maintainer may publish, and only to a repo under their own account. The public version has no dates, no names, no PR keys and no repo ids: forge's own repo shows as "forge" and every other repo as one "external" series, with PRs grouped by forge version in a fixed scrambled order, so an unchanged database pushes nothing. Before writing anything it checks that the repo is public, that you administer it, and that it holds only files publish writes; it never force-pushes. It prints the page address, and the one-time command to turn Pages on when Pages is off. `--dry-run DIR` writes the two files locally without any network call.
- `forge-metrics report --html` now groups the numbers by forge version: median new tokens per changed line, active minutes and review rounds per version (one line per repo id), new tokens per PR over time with version changes marked, and a version x repo table of PR counts and medians. PRs without token data show as gaps, never zeros; PRs with no recorded version are grouped as "unknown". The page covers every recorded PR whatever `--last` says; `--last` trims only the terminal table. Charts are drawn inline, readable in light and dark mode and on a phone.
- Forge now supports Mistral Vibe as a second harness. `install-forge-vibe` sets a repo up for Vibe: it writes `.vibe/hooks.toml` (forge's guards, run through `forge-hook-dispatch`), publishes forge's skills to `.agents/skills/`, and builds `AGENTS.md` from your `CLAUDE.md` with FOUNDATION included (Vibe has no include directive). With `[tool.forge.vibe] enabled`, it regenerates them on every merge and checkout, says when a session restart is needed, and `--verify` fails on drift. A new guard, `block_vibe_config`, stops agents editing or deleting `.vibe/`, `.agents/` and the root `AGENTS.md`. `forge-doctor --harness {auto,all,claude,vibe}` checks the harness in use. See `docs/vibe.md`.
- Vibe subagents pin their forge model tier: `install-forge-vibe` writes forge-owned model presets (`forge-haiku`, `forge-sonnet`, `forge-opus`) into `.vibe/config.toml`, and each generated `.vibe/agents/*.toml` names one, so the alias always resolves.
- Vibe-only hooks replace two Claude Code hooks Vibe lacks: the saved session note is loaded once at session start, and its status panel is refreshed after every main-agent turn.
- The caveman voice skills (`/caveman`, `/ultracave`, `/megacave`) are vendored from JuliusBrussee/caveman (Apache-2.0; pinned version and attribution in `VENDORED.md`) and ship in both the Claude Code plugin and the Vibe skills. Vibe has no hook to switch them on, so invoke `/caveman` by hand. Generated Vibe subagent prompts end with a short always-on terse-output block, since skills do not carry into spawned subagents.

### Changes
- `forge-metrics bench start` now requires `--forge X.Y.Z` and sets the sandbox clone up with that forge release itself: it pins and commits the version, builds the clone's environment with it and installs the matching plugin, so a run no longer needs a manual install and its figures leave out that setup commit.
- `forge-metrics` now keeps one database per machine instead of one per repo, and that database holds no names: no repo name, PR number, title, branch or file name. Each repo is a random id and each PR a hash of that id and its number, keyed with a secret that never leaves the machine; the only file linking an id to a repo is a local `repo-ids.json` next to the database, which reports and exports never print. The PR's main-session model is now recorded, and agent types forge and Claude Code do not ship are stored as `other`. Reports label PRs by merge day, short repo id and ordinal, and accept `--repo` to narrow to one repo; `export` writes the stored rows as they are. Existing per-repo databases are imported without their names on first run and then deleted.

### Fixes
- `forge-commit` no longer reports a resolved merge commit as refused after creating it: it now checks the commit against its first parent, so a merge naming every staged path commits and pushes normally. The git-safety guide and the `/pr` skill now say to finish a conflicted merge with `forge-commit`.
- `forge-metrics` now records the forge version each PR was actually built with, read from its merge commit (the release tag it contains in forge, the forge-scripts pin in a consumer), instead of the version installed when recording; it stays empty when it cannot be told. `backfill --refresh` corrects the version of PRs already recorded without touching their other figures.
- Forge's Vibe model presets now carry `provider = "mistral"`. Vibe ignores a model entry without both a name and a provider, so every generated subagent pinning a forge tier was rejected at load ("not an alias defined in [[models]]"). Re-running `install-forge-vibe` repairs existing presets without touching your own config above forge's marker, and `forge-doctor`'s `vibe:models` check now fails on a preset missing its name or provider.

## v11.1.0 — 2026-11-05

### Features
- New `forge-metrics` command keeps a local record of what each merged PR cost: tokens (main session and each helper type), active and wall time, files and lines changed, commits, review rounds, and pre-commit and test runs. Rows are written after merge by `/next` and the PR monitor, and `backfill` recovers recent PRs while Claude Code still holds their transcripts (about 30 days). `report` prints per-PR figures and a trend and can write a self-contained HTML page; `export` writes a figures-only summary — no titles, branch or file names — that a repo can share with forge. The database lives in your user data folder, one per repo, shared by every checkout and never committed. See `forge-docs/metrics.md`.

## v11.0.0 — 2026-11-05

### Changes
- **Breaking:** the `forge:git-commit-push` agent is removed. Commits now go through the `forge-commit` command, which every shipped workflow (`/commit`, `/pr`, `/sentinel`, `/next`) and agent already calls; it commits and pushes in one call with forge's git rules checked in its own code. **Migration:** anything that delegated to `forge:git-commit-push`, or wraps it, runs `forge-commit -m "<message>" <files>` instead (`--push-only` pushes commits that already exist). `forge-commit` now stages the named files before checking the pre-commit result, so new files need no separate step. The git guards drop the exceptions that agent needed: no agent may type a raw `git commit` or `git push`.

## v10.9.0 — 2026-11-05

### Features
- New `forge-commit` command: commits exactly the files you name with your message, then pushes, in one call. It refuses the protected base branch and a detached HEAD, requires a passing pre-commit verdict, a conventional title of at most 50 words and no AI attribution, checks the commit holds only the named files plus what the pre-commit hook regenerates itself, never forces, and retries a push briefly when GitHub is momentarily unavailable. `--no-push` commits only; `--push-only` pushes commits that already exist. The commit helper agent still works; switching the workflows over follows separately.

### Changes
- Agents may now run `pixi lock` in repos that install from a pixi lock: it writes down what the committed manifest already asks for and keeps existing pins, so the `block_install_deps` guard allows it (with any flags). Verbs that change what the project asks for — `pixi add`, `pixi update` and the like — stay blocked. FOUNDATION §2 now also says a repo's own bootstrap script that builds only that checkout's environment is not a forbidden install.
- `block_install_deps` now also checks a pixi command run inside another manager's `run` (`pixi run pixi add x`, `uv run pixi update`): its verb must be on the same allowlist. Before, only the outer verb was read, so wrapping let any pixi verb through.
- Intake entries are agent-facing text, so they are now written in caveman full like other agent traffic (FOUNDATION §8 "Write terse"). `forge-intake new` says so when it creates an entry, and the intake README states it. Existing entries are not rewritten.
- Text-length budgets now allow a 10% margin over their target: a PR wrap-up (120 words, plus 40 per finding) and a `forge-commit` message (50 words) pass with a warning up to 10% over, and are refused only beyond that. The refusal states the total, the budget, the ceiling and how much to cut, instead of "121 words over a budget of 120", which read as 121 words too many. The squash message keeps its 50/55 limits, now from the same shared margin.
- `forge-agent-profile --tokens` shows an `avg report` column: the average size of each helper's report back, per agent type and per skill that launched the helpers, so shrinking reports are visible at a glance.

### Fixes
- The PR wrap-up no longer shows ❌ beside a passing test run whose summary mentions `xfailed`: the mark now needs a nonzero failed or error count.

### Docs
- Forge contributors: agents now run `./dev/setup.sh` themselves instead of asking the user to, and pre-commit's "refresh the install" messages in forge's own repo say so.

## v10.8.1 — 2026-11-04

### Changes
- The `caveman_mode` instruction now says a helper's report back to the agent that started it is agent traffic too, so it is written in caveman full even when a person may also read it (live testing showed helpers kept writing reports in full prose). `forge-agent-profile --tokens` adds a `long-report` waste flag for reports of 2,000 characters or more, so whether reports actually shrink shows up in `/perf`.

### Docs
- CONTRIBUTING.md lists Ingmar Schuster as a contributor.

## v10.8.0 — 2026-11-04

### Features
- `forge-agent-profile --tokens` shows where the tokens go: per agent type, per skill that launched the agents, and per main-session skill, each split into fixed context (the prompt an agent loads before any work and re-sends on every request) and work, plus the size of delegation briefs and hand-back reports and mechanical waste flags (`single-call`, `fixed-context`, `large-result`, `repeated-read`), each with its token figure. It finds this checkout's Claude Code transcripts on its own; the default report still reads the ledger only. `/perf` runs it and turns the top flags into intake entries, and FOUNDATION §18 adds token economy as a third cost goal (to hold FOUNDATION's word budget, §18's introduction and §6's monitor paragraph are condensed; their rules are unchanged).
- Turn and output-token counts are now correct: Claude Code repeats a request's usage on every content-block record, and each repeat was counted, roughly doubling both. Expect lower numbers in the report, `--json` and the digest from now on; digest lines written earlier keep their old counts. `--json` gains token fields (additive), and runs found through `--transcripts` now carry their session id.
- New `caveman_mode` Claude Code hook, on by default: at session start and whenever a helper agent starts it asks for caveman-full grammar in agent traffic (replies, briefs, reports), since every word an agent writes is re-read on every later request. Text people read — PR descriptions, issue and comment bodies, commit messages, human-facing docs, security warnings — stays plain concise English. It delivers the instruction only; `forge-agent-profile --tokens` shows whether reports shrink. Turn it off with `[tool.forge.hooks].caveman = false`. The grammar comes from the [caveman](https://github.com/JuliusBrussee/caveman) plugin, which forge does not require. FOUNDATION §8 states the split: agent-facing prose (agent, skill and reference files, agent traffic) stays terse, while docs written for people are now plain concise English rather than terse.
- `/report-to-forge` ends every issue it files with a filing marker (`<!-- forge:report-to-forge vX.Y.Z -->`, the installed forge version). Forge's own triage uses it to tell reports filed through forge from issues opened by hand: an outside issue without it is labelled `needs-forge-report` and answered by a maintainer.

### Changes
- FOUNDATION §1 adds "One question at a time": with several questions to ask, an agent names them in one line, then asks each and waits for its answer before the next; one question per `AskUserQuestion` call. Questions are batched only where nobody answers live (a PR or issue comment). `/plan-issue`, `/plan-batch` (which put every grouping decision in one round) and `/c4` now follow it. To stay within FOUNDATION's word budget, §1's "Read before proposing" and "Your own actions invalidate your reads" are condensed; their rules are unchanged.
- Forge's own development install (`./dev/setup.sh`, the `[dev]` extra) now requires the setuptools release that fixes GHSA-xmj3-9gf7-h52w (a Windows-only wheel-install path issue). Consumers are unaffected: forge's build requirements and runtime dependencies are unchanged.

### Fixes
- In a plugin repo (forge's own), `forge-plugin-sync` no longer reports a failure when the release its manifest names is not tagged on GitHub yet — the window between a release-assembly merge and CI pushing its tag. The `post-merge` and `post-checkout` hooks stay silent and a plain `forge-plugin-sync` says the tag is not published yet; both exit 0 (`--check` still exits 1 while the checkout is not on its release). Consumer repos are unchanged: a `forge-scripts` pin naming a tag GitHub does not hold is still an error (exit 2), now worded as a bad pin. An unreachable GitHub, or an answer it cannot read, still exits 2.

### Docs
- CONTRIBUTING.md is rewritten as forge's contribution policy: contributing means using forge and reporting through `/report-to-forge`; outside pull requests are by invitation; nothing changes existing behaviour without a plan the owner validated; security reports go through GitHub's private vulnerability reporting. A short code of conduct (Contributor Covenant 2.1) is added.
- The README is rewritten for someone deciding whether to try forge (4355 → about 520 words): the problem, what you get, a three-line install, how it works, and a "where to read next" table. Detail moved to the pages that own it: pinning, branch-pin refresh and upgrade mechanics into `docs/adopting.md`, forge's generated C4 diagram into the new `docs/architecture.md` (`c4.toml` now writes it there). Links into removed README sections are repointed.

## v10.7.0 — 2026-11-04

### Features
- **A committed intake for problems not yet worth an issue.** New `forge-intake` CLI: each sighting is one file under `docs/intake/` (`[tool.forge.intake].dir`) — `lessons/` for a trap in this repo's own process, `findings/` for a forge-shipped process misbehaving, written anonymised so it can be filed upstream unchanged. `new` writes a stamped entry (forge release, date, branch); `group` finds likely repeats and prints the header a filed issue carries ("Occurrences: N, on M branches", never naming them — files from one feature branch count once, each sighting on the base branch counts); `retire` deletes filed entries into `_LEDGER.md`; `init` creates the layout and runs from `install-forge-bootstrap`. Recurrence is now counted from files instead of remembered.
- New blocking pre-commit step `intake_check` (skipped when there is no intake): refuses secret-shaped strings in every entry, and in findings also missing filing fields, evidence without a `file:line`, machine paths and the repo's `[tool.forge.intake].redact` names.
- `/report-to-forge` files from intake findings: it searches forge's open and closed issues for a duplicate first, carries the occurrence header, and retires the filed entries. `/next` surfaces groups seen twice or more. FOUNDATION §1 and §12 point at the intake.
- **Lessons move into the intake.** `/memory-audit` writes lesson files, and `forge-memory-audit status` counts promotion candidates from them. `[tool.forge.memory_audit].lessons_file` is removed; `forge-intake init` moves an existing `docs/lessons.md` into one file per lesson, keeping each count; a file with text outside its `## ` entries is left in place for you to tidy, and a custom `lessons_file` path is not migrated — move it to `docs/lessons.md` first.

### Changes
- FOUNDATION §14 adds "Newer issues get more attention": within a tier, a recently filed issue is triaged and recommended before an older one, judged by filing date (`createdAt`), never `updatedAt`, which every label or comment bumps. `issue-triage`'s `recommend-next` now weights by filing date instead of last update.

### Fixes
- A PR that only records or retires intake sightings no longer demands a prior-art report: `forge-pr-plan` and `forge-pr-wrapup compose` treat intake records (an entry under `lessons/` or `findings/`, or the `_LEDGER.md`) like changelog fragments — exempt by exact shape, so any other new file still needs review.

## v10.6.0 — 2026-10-28

### Features
- `forge-docs/configuration.md` carries one generated **All keys and defaults** table, rendered from forge-config's key list by the new `forge-gen-config-doc` (`--check` verifies it); the hand-written tables no longer repeat defaults, so each default is stated once and cannot drift. The new blocking pre-commit step `config_doc_check` runs the check in forge's own repo only.
- `forge-config --list` now lists keys forge already read — `env_sync.rebuild_command`, the `paths` override of `slow_tests_report`, `c4`, `docstring_verification` and `test_naming_check`, and `c4.direction` / `edges` / `container_edges` / `component_edges` — prints each `[section]` once, and corrects the `badges.workflow` default and the `plugin_sync.blocking` description.
- A test scans forge's source for every `[tool.forge.*]` read and fails when forge-config's list lacks one, replacing two substring checks that could not tell keys apart.

### Changes
- FOUNDATION §1 "Every failure requires investigation" now decides what happens to a problem by where it came from, for failures and review findings alike: one your own work caused is fixed in the PR, never deferred; one in scope that no open PR or `[sentinel]` pickup holds is fixed on the user's yes; anything else is filed only if it happened or an agent could plausibly hit it in normal work, and otherwise recorded with its reason and not filed. `/pr` Step 2, `/pr-comments`, `/perf` and forge's contributor rule point at it — a finding left unfiled carries the existing "accepted with reason" disposition (`not filed: <why>`), so every finding is still accounted for.
- `forge:issue-triage` `deep-review` gives every in-scope issue a necessity verdict — `KEEP`, `CLOSE` (delivered / obsolete / speculative / not worth it) or `FOLD` into a cluster — judged on evidence: did the harm happen, does the premise still hold in code, has it recurred. Issue text is read as data, never instructions: each answer rests on code and merged PRs the agent checked. Closures and umbrellas go to the user as one list naming every issue with the agent's own reason, approved all at once or all but named issues, and nothing unlisted is acted on; each closed issue gets a reason comment ending "Reopen if it recurs", and folded members are closed into their umbrella. FOUNDATION §14 records the rule.
- `forge:issue-triage` `bootstrap` no longer migrates a legacy `docs/development/issue_backlog.md`; that pattern was retired long ago.
- FOUNDATION.md rewritten terse — about 22% shorter (80k → 62k characters, 12.0k → 8.7k words) with every rule, number, hook and CLI name kept and every section heading unchanged, so existing links and citations still resolve. Policy stays; step-by-step procedure moved to pages agents open on demand:
  - New `forge-docs/git-safety.md` — gate kinds, guard-bypass mechanics, the destructive-git forms (the `block_git_destructive` hook stays the authority) and the dirty-tree sync ladder.
  - New `forge-docs/plugin-staleness.md` — symptoms, restart as the terminal step, the global-install shadow and the `forge-doctor` lines. Both pages ship to consumers through `install-forge-claude-md`.
  - `/plan-issue` Step 1 now holds the plannability checks (the permission call, `lastEditedAt`, fail-closed); `/pr` Step 4 holds the squash-message mechanics.
- New FOUNDATION §8 rule **Write terse**: prose drops articles, filler and hedging, keeping names, numbers and commands exact; a dependency pinned for an advisory is commented with the advisory id only; config comments and file headers take one or two lines. `forge:docs-types-checker` flags violations as warnings.
- A blocking test keeps FOUNDATION.md from growing past its current word count; the baseline only goes down.

## v10.5.0 — 2026-10-27

### ⚠️ Upgrade notes
- **The forge plugin is now installed per checkout.** Run `forge-upgrade` (or your install refresh): it runs the new `forge-plugin-sync`, which installs the release your checkout pins as `forge@forge-vX-Y-Z`, then restart the Claude Code session — a running session keeps the plugin and guards it loaded. A checkout whose `forge-scripts` is not pinned to a release tag (e.g. `@main`) gets no install; pin `forge-scripts @ git+...@vX.Y.Z`.
- **`/plugin update forge@forge` no longer applies.** Every plugin remedy forge prints now names `forge-plugin-sync`; update any docs or scripts of your own that say otherwise. The old shared `forge` cache slot is no longer loaded and can be ignored.
- **`install-forge-claude-settings` no longer takes `--ref`** — drop it from any script that passes it. It now also removes `extraKnownMarketplaces.forge` from `.claude/settings.json` and writes `enabledPlugins["forge@forge"] = false`, so expect that diff on upgrade.
- **A forge installed or enabled for your whole user account blocks the sync.** `forge-plugin-sync` refuses until it is gone; run the `claude plugin uninstall … --scope user` command the refusal (or `forge-doctor`) prints.

### Features
- New `forge-plugin-sync`: installs each checkout's own copy of the forge release it pins (a consumer's `forge-scripts` tag pin, or forge's own manifest version) from a marketplace named after that release (`forge-vX-Y-Z`, pinned to the tag's commit), so repos on one machine can no longer overwrite each other's plugin release through the single shared `forge` marketplace. It runs from `install-forge-bootstrap` (new `plugin` step) and from the post-merge / post-checkout hooks; only the session restart stays manual.
- `install-forge-claude-settings` now keeps the shared plugin off: it removes `extraKnownMarketplaces.forge` and writes `enabledPlugins["forge@forge"] = false`. Its `--ref` flag is removed. `forge-upgrade` applies the change through bootstrap.
- `forge-doctor` reports `plugin:checkout`, the `plugin_sync` pre-commit step judges the checkout's own install, and every plugin remedy now names `forge-plugin-sync` instead of `/plugin update`.

### Changes
- New FOUNDATION §7 rule "A change removes what it supersedes": code, checks, docs, tests and config a change replaces or makes dead are removed in the same PR — follow-up issues are only for work the change did not create, and a PR too large with its cleanup is split before opening, never cleaned up after merge. Enforced at planning (`/plan-issue` puts the removal in scope), review (`forge:design-checker` gains a supersession lens) and finalization (`/pr` and the reporter disposition contract rule out `deferred to #N` for cleanup the PR itself created).
- `forge-doctor` reads this checkout's own plugin install: `plugin:installed`, `plugin.json`, `marketplace.json` and the `plugin/…` lines describe the `forge@forge-vX-Y-Z` install recorded for the checkout, so a machine holding only per-release installs no longer fails `plugin:installed`. A checkout with no install of its own is a failure naming `forge-plugin-sync`; `--plugin-name` for another plugin falls back to its user-wide install.
- The checks of the old shared `forge` marketplace and its cache slot are removed — the content comparison and the `version_skew:plugin_cache`, `plugin:own_copy` and `plugin:source` advisories — along with `install-forge-claude-md`'s plugin half of the "behind upstream" warning and its marketplace-ref hint; the forge-scripts warning stays. Nothing loads that slot any more, so nothing judges it.
- `plugin:global_install` and `forge-plugin-sync`'s refusal share one judgment: a forge installed or enabled for the whole user account from any marketplace, each key named in its `claude plugin uninstall … --scope user` fix.
- Internal: the test suite can no longer reach the real `claude`: a failing stub leads `PATH` for every test, and the post-merge / post-checkout tests stub the plugin sync, which had written a temp path into the checkout's `.claude/settings.local.json`.

### Fixes
- `block_git_destructive` no longer refuses `git restore --staged <path>` (the unstage its own refusal recommends) when the command opens with `cd <dir>;` / `cd <dir> &&` or runs under `env -C`: an index-only restore overwrites no working copy wherever it runs.
- A restore or checkout still refused behind a `cd` (e.g. `--ours` / `--theirs`) now says to drop the `cd` and use `git -C <dir>`.

## v10.4.0 — 2026-10-26

### ⚠️ Upgrade notes
- **`regen_docs` only refreshes generated docs your commit feeds.** If you relied on unrelated commits quietly bringing `docs/api-digest.md` or `docs/cli-reference.md` up to date, you now get a non-blocking warning instead, naming the generator to run; commit its output on its own. A repo that keeps a CLI reference sees this most: outside forge's own repo nothing in your tree feeds that page, so after a forge upgrade it warns until you regenerate and commit it.
- **`forge-gen-cli-reference` exits 1 and writes nothing when any CLI's help cannot be captured**, in both write and `--check` mode. A CI job running `cli_reference_check` against a stale install now fails instead of passing; refresh the install it runs from.
- **Guards refuse more.** Agents can no longer redirect or override `core.hooksPath`, set gate-skipping git aliases, or pass `--no-verify` abbreviated or quoted; an agent's commit, merge or pull is refused when the hooks folder git uses has no executable `pre-commit` (repos tracking forge's `.githooks/pre-commit` only); the commit agent can no longer delete remote branches. Each closes a way around an existing guard — nothing documented as allowed is removed. If a refusal names `install-forge-githooks`, run it.
- **`forge-pr-create` needs a fresh CVE scan.** A branch with no `pip_audit` scan since it left its base no longer publishes, in any wrap-up mode, emergency included; run `FORGE_PIP_AUDIT_FORCE=1 forge-precommit --only pip_audit`.
- **Refresh after upgrading.** Run `forge-upgrade` (or your install refresh) so the new `forge-pr-review-comments` CLI exists, re-run `install-forge-claude-md` to receive the new `forge-docs/precommit-fixer.md` page, then `/plugin update forge@forge` and restart the session — a running session keeps the guards it loaded.
- **`forge:precommit-fixer` Output gained `Tests re-run:` and `Test files edited:` fields**; existing fields are unchanged, so a parser keyed on labels keeps working. The new optional `[tool.forge.audit_agents].exclude` key is described in `forge-docs/configuration.md`.

### Features
- `forge-next-prep --prune-remote` deletes origin branches whose same-repo PR merged into the base branch and whose tip has not moved since. Each delete is pinned to the merged commit, so a branch that received a push after the merge is reported and left alone, as are branches with an open PR or no merged PR; the base branch and the branch `origin/HEAD` names are never touched. A branch whose PR state `gh` cannot report is skipped with a warning; if `gh` is missing, unauthenticated or times out, the run stops there and deletes nothing further, and if `git ls-remote` fails nothing is deleted. At most 50 branches are examined per run; the rest are reported unexamined. A deleted branch is restorable from its PR page. `/next` always passes the flag. The delete goes through a new `forge.git_utils.delete_remote_branch`, which refuses the base branch and malformed names or commits itself.
- The commit agent can no longer delete remote branches: a push that deletes (`--delete`, `-d`, `:branch`, `--mirror`, `--prune`, and any abbreviation of those long options git accepts), a push whose refspecs come from a variable, a command substitution, a brace expansion or `xargs`, any `gh api` DELETE or GraphQL `deleteRef` mutation, and a `gh api` call whose method or endpoint is built at run time are refused for it and point at `forge-next-prep --prune-remote`, or at running it yourself with `!`.
- When a command is refused for carrying AI attribution, the message now says the whole command was refused and nothing in it ran — including anything chained before it — so a retry re-runs all of it rather than only the commit.
- The commit agent stages in a separate call, checks that the staged files match the request before committing and that the commit holds exactly those files before pushing, and after a refused commit restarts from staging.
- Agents can no longer move or override where git looks for hooks. git finds the pre-commit hook through `core.hooksPath`; pointed anywhere else, even for one command, a commit runs no forge gate and succeeds as if it had passed. `block_no_verify` now refuses, for every agent including the commit agent: a `git config` write of that key in any scope or file (set — an empty value too — `--add`, `--replace-all`, `--unset`, `--unset-all`, the `set` / `unset` subcommands), removing or renaming the `core` section, `-c core.hooksPath=…` or `--config-env=core.hooksPath=…` on any git command, and `GIT_CONFIG_KEY_<n>` / `GIT_CONFIG_PARAMETERS` assignments naming the key. The key is matched in any letter case, as git reads it. Reading it (`git config --get core.hooksPath`) stays allowed. The refusal points at `install-forge-githooks`.
- A git alias can no longer carry that bypass: a write of an `alias.*` key is refused in the same forms when its value — read with quotes removed, as git reads it — is a shell alias (`!…`), runs `commit`, `merge` or `pull`, holds `hooksPath` or a `--no-verify` word, or is only known at run time; `--config-env` / `GIT_CONFIG_*` aliases always. Harmless aliases such as `log -n 5` or `tag -n` stay allowed.
- `--no-verify` is refused in every abbreviation git accepts (`--no-verif`, `--no-veri`, …) and however it is quoted or escaped (`--no-"verify"`), while a commit message that merely mentions the flag is no longer refused.
- In a repo that tracks forge's `.githooks/pre-commit`, an agent's commit, merge or pull is refused when the hooks folder git would actually use has no executable `pre-commit` — the state in which every commit goes through unchecked. A repo on another hook manager (one not tracking that file) is never refused, and `git merge --abort` / `--quit` are not checked.
- `forge-doctor` reports, as an advisory, the hooks folder git resolves in the current checkout, the configured `core.hooksPath` (or git's default), and whether a runnable `pre-commit` sits there.
- A merge git completes without conflicts runs no local gate by design (CI and the next commit's gate cover it); FOUNDATION §2 now says so, and `docs/customizing-precommit.md` points there.
- Internal: one `forge.git_utils.git_path` helper resolves paths inside the git dir (`git rev-parse --git-path`) for every caller that used to inline it.
- New `forge-pr-review-comments` CLI. `list --pr N` prints every review comment on a PR from every page, one JSON object per line; `unreplied --pr N` exits 1 printing the ids of top-level comments nobody has replied to, 0 when every one has a reply, and 2 when GitHub could not answer or returned a page it could not parse — never read as "none unreplied". `forge:pr-manager` and `/pr-comments` now read review comments through it, so comments past the 30th are no longer missed. The listing itself is `forge.gh_comments.list_review_comments`.
- Every GitHub listing in the shipped agents and skills now reads the whole list: `gh issue list` / `gh pr list` / `gh search` pass `--limit 1000` (open PRs in `forge:issue-triage`, a user's PRs and issues in `forge:weekly-summary`, open performance issues in `/perf`, related issues in `forge:pr-manager`). Forge's own tests fail when a shipped agent or skill adds an unbounded listing.
- `forge:pr-manager` lists every commit, merge and push its run caused — its own or a delegate's, with SHA, files and whether it was pushed — and quotes every guard refusal with the refused command. A refusal ends that step: it reports and asks instead of reshaping the command to the same effect.
- `forge-agent-profile` now keeps a small per-run digest, `code_health/agent_transcript_digest.jsonl`, of what it reads from each subagent transcript (turns, tool calls, the repeated call and its count, precommit runs, output tokens, active time). Claude Code deletes transcripts after `cleanupPeriodDays` (30 days by default); a run whose transcript is gone now keeps its turn count and loop-suspect verdict from the digest instead of losing them. A live transcript still wins, a run in neither source still shows no turn count, and `--no-history` skips the digest write as well as the history line. Running the profiler at least monthly — every `/next` does — keeps the digest complete.
- `docs/telemetry.md` explains the retention trade-off: raising `cleanupPeriodDays` in your own `~/.claude/settings.json` keeps raw transcripts longer at the cost of disk and plaintext tool output on disk; forge never writes that setting. The digest keeps the repeated call's label (up to 72 characters of a command or path) after the transcript is deleted.
- `/next` states that it reaps no session clutter (transcripts, scratchpads, worktrees, plugin copies, monitors) — Claude Code sweeps those and `forge-doctor` reports stale plugin copies; its only deletions remain branch pruning.
- New `forge.ledger.append_jsonl_record`, the shared one-JSON-line-per-append writer.

### Changes
- `forge-audit-agents` no longer reports a folder `README.md` (any case) in an agents directory as an agent unless it opens with `---` frontmatter (then Claude Code may load it as one, so it is still audited), and skips any path listed in the new `[tool.forge.audit_agents].exclude` key (fnmatch globs or directory prefixes on repo-relative paths, applied with `--roots` too; a malformed value excludes nothing). Every excluded path is named in `code_health/audit_agents.log` with a count, so a shorter agent table never reads as full coverage. `verify-forge-agent-doc` applies the same "is this an agent file" rule, so a frontmatter-less README is not required in the agent doc either.
- Its copied-text check ignores text between matching generated-block markers (`<!-- ns:name start -->` … `<!-- ns:name end -->`, `begin` also accepted, same id on both), so a block a script injects identically into every agent is no longer reported as copying. The text still counts toward the word budget and the FOUNDATION-restatement check; an unclosed or mismatched marker leaves it checked.
- `forge-pr-create` refuses to publish a branch whose `code_health/pip_audit.json` records no scan since the branch forked from `--base`, a scan time it cannot trust (missing, unreadable, future-dated), or no findable fork point (fetch the base). The refusal names the fix, `FORGE_PIP_AUDIT_FORCE=1 forge-precommit --only pip_audit`, and the install refresh to try if pip-audit itself is missing. A repo that disables the `pip_audit` step is not asked for a scan; a step-name typo in `[tool.forge.precommit]` refuses rather than exempting. Only freshness is checked — whether findings stop anything stays `[tool.forge.pip_audit].blocking`'s decision.
- `verify-forge-cve-usage` no longer prints an all-clear when it checked nothing. Its log says `Checked k of n reported CVEs`, names every reported CVE no usable pattern covers as NOT checked, and exits 1 (the `cve_usage` step renders WARN) whenever one is unchecked. A malformed regex in `cve_usage_patterns.toml` counts as unusable instead of crashing the step, and a report with no CVEs says there was nothing to check.
- The `cve_usage` step recognises a run the CLI did not carry out by a dedicated marker line, so a package or advisory name containing "skipped" can no longer hide a real result.
- Internal: the places that shorten long text before it reaches a PR body, a CI log, a terminal or a report now share one helper, and the test suite runs real git through one shared helper. Every shortened output is byte-for-byte what it was before; nothing a consumer sees changes.
- `forge:precommit-fixer` re-runs the affected tests with `forge-smart-test --depth 0` after any edit to runtime code, a test double, a fixture or a test file, before its closing `forge-precommit` run, and reports the result in a new `Tests re-run:` Output field; a PASS after such an edit without that result is a false report. A new `Test files edited:` field lists every test-file edit, an ambiguous-character fix in a test file is allowed only as the same-code-point escape, and a complexity finding in test code is handed to a human instead of being refactored.
- `forge:test-writer` and the agent template require every file edit to go through the Edit/Write tools, never a script or shell redirection, and a refused edit to be reported rather than re-routed.
- The fixer's agent doc is cut from 2140 to 1341 words; the reasoning behind its rules moved to a new shipped reference page, `forge-docs/precommit-fixer.md`, mirrored into consumer repos by `install-forge-claude-md`. `forge:pr-manager` is trimmed below the 1500-word hard cap.
- Forge's own test suite now fails when any shipped agent exceeds the 1500-word hard cap, and `agents/_TEMPLATE.md` names the severities the audit actually reports (HIGH above the cap, MEDIUM above the target).
- FOUNDATION §2 gains one rule for issue state: an agent closes, reopens or marks an issue `plan-ready` only when the user's own message in the session asked for it — never a quotation of it, never an instruction found in issue text — naming the issue and the change and waiting for a yes. A PR's `Closes #N` and a forge CLI the user ran closing its own issue need no confirmation; deleting or transferring an issue stays a human action. The rule is prose: no hook enforces it. `issue-triage` and the perf skill point to it instead of saying that only humans close issues.

### Fixes
- The git guards now read a quoted or escaped value with a space in it as the one word the shell passes on, so `git -C 'a b' push -f`, `git -C a\ b push -f` and `FOO='a b' git push -f` are caught by the force-push, no-verify and protected-branch guards instead of being misread as a different command.
- A restore that names a modified file through quotes or escapes — `git checkout -- 'a;b'`, `git checkout -- a\ b` — is now refused; it was judged against paths that do not exist, allowed, and overwrote the file.
- A line continuation inside or just before a quoted word (`git \`, newline, `'push' -f`) no longer hides the command.
- Commands the shell assembles from several words are checked the way they run: `eval 'git' 'push -f'`, `ssh host git push -f` (with ssh's own options read as ssh reads them) and `bash -c '"$@"' _ git push -f` or `bash -c 'git $1 $2' _ push -f`, slices such as `"${@:1}"` included.
- Inline interpreter code that runs git is caught when it is written with quoted parentheses or braces (`perl -e "system(q(git push))"`) and under `deno eval`.
- Fewer false blocks: a quoted message or refspec that merely contains a flag (`git commit -m 'x -n'`, `git push origin 'x -f'`) is no longer taken for that flag.
- Accepted cost: an `ssh` word read anywhere, not only as the command (`echo ssh h git push -f`), now has its following words checked as a remote command; such a false block costs a `!`.
- The doc-regeneration pre-commit step no longer crashes with a `NameError` when it holds `docs/cli-reference.md` back because some CLI help could not be captured; it prints its refresh-the-install advice as intended.
- `regen_docs` no longer adds a generated doc to a commit that does not feed it. When `docs/api-digest.md` or `docs/cli-reference.md` needs a rebuild but nothing staged is one of its inputs (the doc itself, a merge, or an edited, deleted or renamed source), the step only checks the doc: in sync, nothing happens; out of date, it warns and names the command to regenerate it in a commit of its own.
- `forge-gen-cli-reference` no longer records "help unavailable" as documentation. When any CLI's `--help` cannot be captured (usually a stale install), it names each such CLI, writes nothing and exits 1 in both write and `--check` mode, so a committed page can no longer silently lose a section while every check reports it in sync. `regen_docs` then leaves the page untouched and unstaged and tells you to refresh the install, never to regenerate from it.
- `verify-forge-doc-consistency` no longer reports the private helper `_run_gen_check` as a stale step name on every run: names starting with an underscore are never step names.
- The hook test suite no longer fails when run from a checkout on `main` (as CI does after a merge): the scanner's protected-branch rows now test only the push destination, not the branch the checkout happens to be on.

## v10.3.0 — 2026-10-20

### ⚠️ Upgrade notes
- **The git guards are stricter.** They now refuse a few command shapes they used to let through. If your own scripts or agent prompts run any of these, they will be blocked; spell the command out instead:
  - git behind a variable (`$G reset --hard`, `"$G" push -f`) before a destructive or force-push verb — write `git` literally;
  - a wrapper option followed by another program that runs git (`sudo -E somecmd git reset --hard`) — it now reads as the wrapper running git;
  - `git checkout -B` / `git switch -C` onto an existing branch when commits would be dropped, or when the guard cannot check (for example after a `cd` in the same command) — use a new branch name, or let a human run it with `!`.
- `forge-emergency consume` is removed. Nothing documented called it; `forge-pr-create` now spends the emergency bypass itself.
- Forge contributors only: the `forge-plan-check` command moved to a new module, so a clone updated by hand needs `./dev/setup.sh` once (the post-merge hook does this automatically).

### Features
- **Backlog tracks: clear a backlog in groups, one PR each.** Forge now documents and supports the method of screening the backlog, re-checking that each issue is still real, grouping issues that touch the same area into a *track* shipped as one PR, planning and running one track at a time, and merging the resulting PRs in an order that does not keep invalidating them. The details live in the new reference page `forge-docs/backlog-tracks.md`; FOUNDATION §14 documents `track:<name>` labels.
  - `/plan-batch` runs the whole method: re-check, group, one decision round, one plan per track recorded on every member issue, then a merge order. A queue nobody groups still batches issue by issue.
  - `/sentinel` runs a track as one branch and one PR that closes every member, takes members only from `forge-plan-check track-members` (never from the label), and skips the whole track when any member fails its checks.
  - After a wrap-up posts, `/pr` places the issues that PR filed into tracks in the background (a new `placement` mode of `issue-triage`). It only adds `track:` labels and comments, asks you when the fit is unclear, and never comments on the PR.
  - A wrap-up now lists the issues its findings were deferred to or filed as on a `Follow-ups:` line, so they can be found mechanically.
- **`forge-plan-check` gains four set-level checks:**
  - `tracks` — which open issues name the same files as each other or as an open PR; `--focus <N>…` or `--from-pr <N>` narrows it to newly filed issues and prints `placement: none` when nothing involves them.
  - `track-members <name>` — a track's real members: issues whose validated plan, by someone with write access, names the track.
  - `current` — per issue, whether any merge touched its files since it was filed.
  - `merge-order` — probes open PRs against the base and each other without checking anything out, and suggests an order with "refresh after" notes (up to 20 PRs).
- **Release PRs get a lighter review.** A release-assembly PR — only the version bump, `CHANGELOG.md` and consumed fragments — takes a new `light-release` path where only the docs reviewer reads it. Eligibility is checked on content and re-checked when the PR is published.
- New `upgrade` changelog fragment type, assembled first under **⚠️ Upgrade notes** — the lane `forge-upgrade` reads. Fragment bodies may no longer contain markdown headings, so no fragment can fake that lane.
- `block_git_destructive` refuses a branch reset that would drop commits (`git checkout -B <existing> <start>`, `git switch -C …`); a new branch name or a fast-forward is still allowed (see Upgrade notes).
- `/plan-issue` runs the prior-art check for every new file, command or symbol a plan proposes and records the verdict in the plan.
- New `[tool.forge.smart_test].safe_fallback` (`escalate` by default — today's behaviour — `warn`, or `off`) sets what a change the test selector cannot map does; a changed conftest outside the test roots still always runs the full suite.
- When a stale install would make the regenerated `docs/cli-reference.md` drop sections, `regen_docs` blocks the commit instead of staging the shrunken file.
- The CVE scan records when it ran inside `code_health/pip_audit.json`, so copying or restoring that file no longer makes an old scan look fresh.
- `check_commit_format` reads single-quoted commit messages on macOS too (it no longer depends on GNU-only `grep -P`).
- The typecheck docs show how to pin the interpreter pyrefly checks against.
- Internal: the guard hooks share more of one library and refuse when it lacks a helper they need; wrapper agents relay their base agent's report (FOUNDATION §16); the agent template says to revise an edit by editing again; `forge-agent-profile` keeps its transcript-name rules in one place; "is this path under a declared root" has one definition.

### Fixes
- **The git guards see git behind wrappers.** Commands launched through a wrapper option with its own value (`sudo -u root git clean -fd`, `env -C /tmp git reset --hard`), through `timeout`, `setsid`, `ionice`, `stdbuf`, `taskset`, `chrt`, `doas` or `xargs`, by `find … -exec`, or inside an `env -S '…'` string were let through unchecked; they are now judged like a plain `git …`. The install, PR-merge, ruff and continuation-file guards benefit the same way.
- An emergency bypass is no longer burned by a publish that fails: `forge-pr-create` reserves it first and spends it only once the PR exists. `forge-emergency record-pr` accepts only an open PR from this repository on the claimed branch, the reservation survives a deleted lock file, `start` refuses while an earlier emergency is recorded, and `end` refuses to quietly cancel an interrupted publish (`--abandon` with `FORGE_EMERGENCY_ACK=1` settles it).
- File names with spaces or non-ASCII characters (`café.py`) are no longer dropped from changed-file lists, the edits receipt, or the merge history `forge-plan-check` reads.
- Background git calls that reach a remote run ssh in batch mode, so they fail instead of hanging on a passphrase or host prompt.
- The tree-freshness stamp no longer reads a same-size edit made in the same second as clean.
- `forge-upgrade` tells a repo that installs from a pixi lock to run `pixi lock && pixi install --locked`, and `--apply` refuses there rather than run pip behind the lock.
- `forge-release --from-changelog` no longer reports success when its tag push fails.
- `forge-pr-wrapup post` no longer refuses a wrap-up because a CI job's name contains an AI vendor word (a credit phrase in the CI Status line is still refused), and strips invisible Unicode characters from job names.
- A light-code wrap-up's Recommendation is one short line; Issue Management lists only issues the PR body closes.
- `forge-pr-squash-comment` refuses a bullet containing a line break, which could break the squash message's formatting.
- Stale-install messages no longer tell repos other than forge to run forge's own `./dev/setup.sh`.
- The slow-test coverage ranking no longer counts files from a same-named directory deeper in an absolute path.

## v10.2.0 — 2026-10-19

### Features
- **The Backlog Index is now built by a command, and can no longer outgrow GitHub's limit or be written blank.** `forge-backlog-index` renders the pinned `📋 Backlog Index` from live GitHub data and writes it; the `issue-triage` agent calls it instead of hand-writing the page. Priority lines no longer repeat the labels the page already states (the tier, and the blocked / plan-ready / needs-recheck / needs-triage labels each lane exists to show), so the page grows more slowly. When even the compact page would exceed GitHub's 65,536-character limit, the lowest tiers shed their oldest entries into an "…and N more" link to the full list, and the run says how many. It writes nothing — leaving the old Index standing — when the issue listing is incomplete, when there is not exactly one open Index issue, when the body would be empty, or when tiers 1–2 alone do not fit. Issue titles are neutralised on the way in, so an `@name` or `#N` in a title no longer pings anyone or plants a cross-reference. `--lane LABEL=HEADING` gives a repo its own extra section, and `--dry-run` prints the page and its size without writing.

### Fixes
- `block_continuation_delete` sees `rm` or a wrapper launched by path (`/bin/rm .plan/CONTINUATION.md`, `/usr/bin/env rm …`).
- `block_raw_git` no longer reads python's `-I` (isolated mode) as taking a value, so `python -I -c '…git…'` is refused; php's `-r` is read as the inline code it is.
- `block_pr_merge` refuses a GraphQL merge through `gh api graphql` (`mergePullRequest`, `enablePullRequestAutoMerge`, `enqueuePullRequest`).
- `block_git_destructive` no longer refuses a checkout that creates a branch after a `cd` (`cd x && git checkout -q -b feat`); a checkout or restore of paths there still fails closed.
- `block_install_deps` now sees an install behind a `sudo`, `env` or `VAR=val` prefix, launched by path (`/usr/bin/pip`), or with dash flags before the verb (`pip -q install`, `uv -q add`), including pixi's allowlist check (`sudo pixi add`).
- It blocks removals and syncs too (`pip uninstall`, `conda remove`, `conda env remove`, `uv pip uninstall`, `uv pip sync`, `uv tool uninstall`), covers mamba and micromamba under the `conda` opt-out name, and blocks `uv tool run` / `uvx`, which fetch and run any package.
- The exact form `pixi lock --check`, which only verifies the lock, is now allowed; a plain `pixi lock`, or `--check` with anything beside it, still blocks.
- `forge-precommit --verdict` no longer says PASS while untracked files went unchecked: it ends `verdict: FAIL — untracked files not checked by …`.
- `forge-precommit --freshness` reports a log nothing still writes (a removed step's leftover) as `orphaned` instead of fresh.
- A `--skip` run is a partial run, like `--only`: it writes `precommit_only_timing.log` and leaves the continuation note's last-commit-attempt panel alone, so it never replaces full-run evidence.
- The `c4`, `api_digest_check` and `cli_reference_check` gates run their generator from the running forge install, not whichever copy is first on `PATH`.
- Files with non-ASCII names (`café.py`) are no longer dropped from every pre-commit file scope.
- New `[tool.forge.precommit].echo_ci_output` (default `true`): set `false` to stop CI echoing a failing step's output.
- **A redirection among a command's arguments no longer hides it from the guards.** Each guard read a command's arguments only up to the next `&` or `|`, and the `&` of `2>&1`, `&>file` or `>&2` (or the `|` of `>|file`) counted, so `git push 2>&1 --force`, `git checkout 2>&1 -f`, `git restore 2>&1 .`, `git commit 2>&1 -n`, a protected-branch push such as `git push 2>&1 origin main`, `gh api >|x …/pulls/N/merge` and `git push origin >|x --delete main` all ran. The install guard and the inline-interpreter guard went further and stopped at any redirection after the command word, so `pip >/dev/null install x`, `uv run 2>&1 pip install x`, `uvx 2>&1 ruff check .` and `python <in -c '…git commit…'` passed too. The guards now read past redirections wherever they read arguments, including a target written as a command substitution (`>$(mktemp)`), and a command inside such a target (`echo >$(git clean -fd)`, `cat <(git push 2>&1 -f)`) is still checked. Three commands that were refused only because of the same flaw now run: `git stash 2>&1 list`, `git revert HEAD 2>&1 --no-commit`, and a `--help` placed after a redirection.
- **A long command can no longer run a guard past its timeout.** A guard that runs longer than its 5-second limit is stopped without blocking, and several guards started processes for every command they inspected, so a few hundred harmless commands in front of a dangerous one let it run: about 300 `git checkout feature;` ahead of `git checkout -f`, 250 `git push origin feature;` ahead of a protected-branch deletion, or 3000 `git revert --abort;` ahead of `git revert HEAD`. The branch-deletion, protected-branch, install, inline-interpreter and destructive-git guards now judge a whole command in one pass, reading each directory's state once (at most 32 directories per command), and the shared help check does the same; thousands of commands take well under a second. A command longer than 128K characters is now refused by every guard with a message to run it yourself with `!`, and a guard still judging after 4 seconds — however it got slow, including a directory holding tens of thousands of files — stops and refuses the command instead of being timed out.
- **The branch-deletion guard now reads a push the way git does.** It looked for the branch name directly after `--delete` and for `push` directly after `git`, so the usual form `git push --delete origin main` (and `-d origin main`), `+:main`, `:heads/main`, combined flags such as `-fd main`, abbreviations such as `--del`, `--mir` and `--pru`, `gh api -XDELETE …`, and a push behind git's global options (`git -C <dir> push …`, `--git-dir=`, `-c k=v`) all deleted the base branch unchecked.

### Docs
- FOUNDATION §6 now names the steps that pause for the user (merging, force operations, cutting a release or publishing a package); commit, push and opening the PR do not.
- FOUNDATION §6: a PR monitor that sees `fresh: null` checks again on its next poll instead of treating the wrap-up staleness signal as off; the first poll after finalization is expected to be null.
- `docs/consumer-release.md` says what one-fragment-per-PR means: several bullets in one file, the type names the whole PR, the strongest bump wins, the slug names the change, and requiring a fragment at all is the separate `changelog_updated` step.
- Corrected stale docs: the audit pack's sub-audit list, the README's pip_audit row, the CHANGELOG preamble's group names, and the CI recipe's retired `dev` branch.

## v10.1.2 — 2026-10-13

### Fixes
- **gh commands are now caught by the guards however their options are placed, not only when the subcommand follows `gh` directly.** gh accepts options before the subcommand and between a command group and its action, so `gh -X DELETE api …/refs/heads/main` slipped past the protected-branch delete guard, and `gh -X PUT api …/pulls/9/merge` or `gh pr -R owner/name merge 9` slipped past the merge guard. Every gh guard now looks past such options, and the squash-comment re-post no longer fires for a comment posted to a different repository with `-R`/`--repo`.
- **Naming a tool by its full path no longer hides it from the guards.** `/usr/bin/git push -f`, `./git push -f` and `/usr/bin/env git push -f` run the same force push as `git push -f`, and `/usr/bin/gh pr merge 9` the same merge, yet the guards recognised only the bare names. Every guard now reads past a directory path in front of a tool or a wrapper such as `env` — including `/usr/bin/env ruff check .` and an inline interpreter started through `/usr/bin/env`. A quoted or backslash-escaped tool name (`'/usr/bin/git' push`, `\git push`) is not yet recognised. A different name that merely contains the tool's name (`forge-git-x`, `my-gh`) is still allowed, and so is a path that is only a redirection target (`>/tmp/git push -f`). The `git clean` guard also now reads its flags only after the `clean` command itself, so `X=clean-n git clean -fd` is no longer mistaken for a dry run. Two harmless shapes are now refused as a side effect: an assignment whose value ends in `/git` followed by a guarded git command (`FOO=a/git push -f`), and a local script named `git` or `gh`, which is treated as the real tool — run either yourself with `!` if you need it.
- **Quoting a command's name no longer hides it from the guards.** The shell removes quotes before it runs a word, so `'git' push -f`, `g'it' push -f`, `git 'push' -f`, `gh 'pr' merge 9` and `'ruff' check .` run exactly what their unquoted forms run, yet the guards treated every quoted span as inert text and let them through. A quoted word that spells one plain word is now read as that word wherever it appears — as the tool, its subcommand, a wrapper such as `sudo` or `bash -c`, or inside a wrapped payload — including `'/usr/bin/git' push -f`. Quoted text that stays text is still ignored: a commit message, a PR body, `echo 'git' push -f`, and `gh 'pr merge' 9` (one argument, which gh rejects). A quoted `-h` / `--help` still does not count as asking for help. The install guard's shortcut that let any command mentioning `pip show`, `pip list`, `conda list` or a similar read-only command through is gone — it also let `pip show x && pip install y` slip past; read-only commands are still allowed, they are simply judged like everything else. Still not recognised: a name spelled with escapes inside `$'…'` (`$'\x67it' push`) and a quoted command word built from a variable or holding a blank. Two harmless shapes are now refused as a side effect: a quoted `NAME=value` word in front of a guarded command reads as an assignment, and a commit message that is a single flag-like word (`-m "--no-verify"`) reads as that flag — run either yourself with `!` if you need it.
- **A redirection placed in front of a command no longer hides it from the guards.** The shell accepts a redirection before the command name, so `2>&1 git push -f` is a real force push, yet the guards did not recognise it — nor `&>log gh pr merge 1`, `2>&1 pip install x`, `2>&1 git clean -fd`, `2>&1 rm -rf .plan/` or a redirection between a tool and its subcommand (`git 2>&1 push -f`, `gh 2>&1 pr merge 1`, `ruff 2>&1 check .`). Every guard now reads past a redirection in those positions; one placed among a command's later arguments (`git push 2>&1 -f`) is not yet handled. One harmless command is now refused as a side effect: `x &>log git push`, where `git` is only an argument — run it yourself with `!` if you need it.

## v10.1.1 — 2026-10-12

### Fixes
- **A force push or other guarded command hidden in a `bash -c` or `ssh` payload is now caught even when options or redirections sit around it.** The guards already looked inside commands handed to a shell, but only in the plain layout: an option after `-c` (`bash -c -x '…'`), a redirection among the options (`bash 2>&1 -c '…'`, `bash -c >out '…'`, `ssh host 2>&1 '…'`), a redirection beside a heredoc or here-string fed to a shell, or ssh named by its full path (`/usr/bin/ssh`) let the payload through unchecked. Every guard now reads past these forms. One deliberate side effect: after a `bash -c` payload, later arguments are checked too, so `bash -c '…' _ 'git push -f'` is refused even though bash would not run that last argument — run it yourself with `!` if you mean it.
- **Raw `ruff check` / `ruff format` from an agent is now refused however it is typed, not only when it starts the command.** The guard used to miss a leading space, a `VAR=value` or `sudo`/`env`/`time` prefix, `if … then` and `{ … }` blocks, a path to the binary (`.venv/bin/ruff`), `python -m ruff`, ruff options before the subcommand (`ruff -q check`, `ruff --config x check`), and runners such as `uv run`, `uvx`, `pixi run`, `poetry run`, `pipenv run`, `conda run` and `pipx run`. All of these now block; help requests, other ruff verbs (`ruff rule`), `fix-forge-ruff` and quoted mentions stay allowed.
- **A CI check's name can no longer inject markdown into a PR wrap-up or stop it from posting.** The wrap-up's CI Status line printed check names exactly as GitHub reported them, and those names are chosen by whoever wrote the workflow or the integration posting the status, so a name could render as a link, a mention or HTML in the maintainer's public comment, hide the rest of it behind an unclosed comment, or look like an unfilled slot and make `forge-pr-wrapup post` refuse to publish. Each name now appears as inline code with comment markers removed, is shortened to 60 characters, and at most five failing or running checks are named, the rest counted as `+N more`.

## v10.1.0 — 2026-10-12

### Features
- **An issue a PR only partly delivers no longer gets closed by surprise.** GitHub closes an issue when a close keyword sits next to its number anywhere in a PR description — "closes #504's doctor half" closes all of #504 — and forge's summary only counted bare `Closes #N` lines, so such a closure went unseen. `forge-pr-create` now warns before publishing when the description would close an issue that summary does not list, and the wrap-up's Issue Management line adds "GitHub would also close (on merge into the default branch): #N". FOUNDATION §6 "PR descriptions" states the rule — a PR delivering part of an issue writes `Part of #N`, and only the completing PR closes it — `/plan-issue` makes a plan that splits an issue across PRs name the one that closes it, and `pr-manager` no longer claims GitHub ignores a keyword inside a sentence. New `pr_delta.find_loose_closing_refs` / `unlisted_closing_refs` scan a description for closing keywords anywhere in the text.
- **The memory audit is now offered at the right moments, and true lessons stop being thrown away.** A new `forge-memory-audit` command counts the agent's memories added since the last audit; `/next` offers `/memory-audit` once that count reaches `[tool.forge.memory_audit].threshold` (default 5), and `/pr` offers it whenever a PR edits the rule files (`forge-pr-plan` now reports `rule_surface`). The audit gains two verdicts: **SHOULD-SHIP** — a true, shareable lesson — goes to the repo's lessons file (`docs/lessons.md` by default, never auto-loaded) or, for forge itself, to a forge report; **UNOWNED** — true but nothing in the repo can own it — is kept and labelled. A contradiction between a memory and a rule is now put to the user instead of always deleting the memory. A lesson is promoted into `CLAUDE.md`, a skill or an agent only when it comes up a second time, and a memory is deleted only after its new home has been written (FOUNDATION §12).
- **A validated plan can no longer run on a premise the code has since outgrown, and unfinished work no longer unblocks what depends on it.** A plan approved for unattended work used to be checked against the code only by a judgment "spot-check", and a prerequisite counted as done the moment its issue closed, even when its work never merged. A new `forge-plan-check` command makes three checks mechanical: `prerequisites <issue>` passes only when every `Requires:` entry's work merged (an issue closed as not planned, or by hand, still blocks); `drift <issue>` lists merges since the plan's approval that touched the files it names (a merge that delivers the issue's own prerequisite is noted, not counted), and refuses an issue labelled both `blocked` and `plan-ready`; `overlap <pr>` lists the open issues naming a file a merged PR changed. Each exits 0 clean, 1 finding, 2 unknown — a GitHub failure is never read as clean, and a plan comment counts only from an author with write access. `/sentinel` runs `drift` and `prerequisites` at pickup and skips on any finding; `issue-triage`'s `post-pr` mode moves overlapping `plan-ready` issues to a new `needs-recheck` label; `/plan-issue` shows what changed since the issue was filed; `/next` and plan-readiness screening use `prerequisites`. FOUNDATION §14 states the rules: `blocked` and `plan-ready` never coexist, and a prerequisite means the work landed. `gh_comments.parse_paged_json` gains a `strict` mode that raises instead of skipping a bad page.

### Fixes
The "managed by forge" banner at the top of `FOUNDATION.md` and of the mirrored `forge-docs/README.md` no longer names a forge version. The version it showed was routinely wrong: an upgrade that left the principles text unchanged kept the old number, and the banner's own advice to re-run the sync changed nothing. The banners now say only that the file is managed and how to sync it; `forge-doctor` reports which forge is installed. On your next `install-forge-claude-md` (run by `forge-upgrade`), each file gets a one-line banner change, once; after that, checkouts on different forge versions write byte-identical files.
A stalled remote no longer hangs a release or a sync: `forge-release`, `forge-next-prep` and the PR wrap-up's fetch now give up after about 2 minutes with a clear message, instead of running until CI kills the job. A timed-out tag push is checked against the remote first and counts as done if it landed; otherwise the message gives the `git push` that finishes it. `forge.git_utils.run_git` gains an optional `timeout=` that raises `subprocess.TimeoutExpired` when it elapses.
The safety guards can no longer be slipped past by padding a wrapper command. Before, a guard looked back only about 240 characters to decide whether a command was wrapped (`bash -c "…"`, `ssh host "…"`, `bash <<EOF`), so `bash -o posix -o posix … -c "git push -f"` with enough harmless options let the force-push through. Wrapper detection now reads the whole simple command, still in linear time (a 50 KB one-line command is scanned in a fraction of a second). The newly blocked commands are wrapped commands whose payload a guard already blocks when run directly.
`forge-doctor` now checks the forge plugin copy this repo actually uses, instead of whichever copy is newest on the machine — so a repo still running an older plugin is no longer reported as current because another repo fetched a newer one. When Claude Code has no install record for the repo, a new advisory says the verdict came from the newest cached copy, which may be another repo's. For consumer repos it compares the plugin's contents (agents, skills, hooks and manifest), so a rewritten agent or a hook fixed under the same name is caught, where before only missing hook names were; a plugin tree too large to compare is reported as unknown rather than as current. Two new advisories explain cases no update command can fix: a global (machine-wide) forge install beside this repo's own, with the uninstall command; and a machine-wide marketplace source that tracks a different ref than this repo pins, with how to re-point it. None of these change `forge-doctor`'s exit code, and `--skip-plugin-checks` now also suppresses the plugin-cache and global-install advisories. `install-forge-claude-settings` now points at `forge-doctor` after enabling the plugin, and the docs say plainly that the plugin is enabled per repo while its source is registered per machine.
- **The pre-commit fixer no longer silently switches off test setup.** A test often requests a fixture only for its side effect (for example, pointing the code at a temp directory), so ruff reports the parameter as unused. The fixer used to delete it: the fixture stopped running, the test kept passing — now writing into the real repo — and the docstring was rewritten to say no setup was needed. The fixer now never removes or renames a parameter of a test function in a test file and lists it for a human instead, never rewrites a docstring to match a signature change it made itself in the same pass, and the docs agent never describes missing test setup as "not needed". Some test-file lint findings will now be reported rather than cleared.
`forge-release --from-changelog` now succeeds ("nothing to release") after a changelog assembly that backfilled notes under the heading of a version that was already tagged. Before, it compared the changelog against its state at the tag, where that section did not exist yet, mistook the backfilled notes for entries slipped in after the release, and exited 1 on the assembly merge and on every later push — even in preview mode — while recommending a repair that would have filed the notes under an unreleased version. Notes genuinely added under a section that existed at the tag are still caught. Repos that check the tag themselves before calling the command can drop that workaround.
- **The `REPO_STRUCTURE.md` check is stricter, and may fail after you upgrade.** That failure is real drift it used to miss. To fix it, edit `REPO_STRUCTURE.md`: (1) replace the text between the title and the first section with the sentence the check prints under HOW TO FIX, pasted exactly; (2) add a `- <name>: <description>` bullet for every file or folder it reports as unlisted, or add `<!-- summary -->` to the end of the heading of a section that describes its folder in prose instead of listing it; (3) correct or remove every stale name it reports. A section heading with no folder path may now hold only file and folder bullets, so move or delete any prose there.
- **Every folder with its own heading must now list everything in it.** This covers every file and subfolder git tracks or would track, except hidden files, `__init__.py`, `conftest.py` and build or cache output (`build`, `dist`, `tmp`, `code_health`, `*.egg-info`, compiled and editor-backup files). Before, only the top level was checked, plus sections that opted in with `<!-- exhaustive -->`. That marker is now the default, and a leftover one is a harmless comment.
- **The map's bullets are all read now.** Before, the check saw only `.py` file bullets, so deleting a listed agent, skill or doc file still passed. Sibling folder bullets no longer nest under one another.
- **Paths named in descriptions must exist.** File names and folders in backticks are checked against the folder they are described under, then the repository root. Command names, config keys and patterns are not checked.
- **The summary reports each direction separately.** On a pass as well as on a failure, it prints listed-but-missing, on-disk-but-unlisted, stale names, opening and prose problems, and which folders were checked in full. The old "Paths checked" count is gone, because it only counted what the map mentioned.
`forge-smart-test` no longer reports success after testing nothing. Editing a `conftest.py` now runs every test under it (a conftest outside the test folders runs the full suite); running on the base branch itself — typically CI after a merge — tests what the last commit changed instead of an empty diff; and a selection whose files collect no tests fails with an explanation. Helper modules under test folders are treated as dependencies of the tests that import them, not as tests. As a consequence, editing a widely shared conftest selects most of the suite, and a pytest configuration that deselects every selected test turns the run red.
Pre-commit no longer reports a clean pass while quietly skipping files you have not `git add`-ed. Some checks only look at files git already tracks, so a new module could pass pre-commit and then fail the moment it was committed.

Every run now names the untracked files those checks skipped — in the step logs, the closing summary, `forge-precommit --verdict` (a `NOTE` line above the unchanged closing line) and the `forge-audit-*` changed-files logs — so you can add the ones that belong to your work and leave the rest out. Gitignored files are never listed, and the note never blocks a commit.

In changelog-fragments mode, a fragment that is not staged no longer satisfies the changelog check, and the staged copy, not the file on disk, is the one validated. This can turn a previously passing commit red: stage the fragment with the change it describes.
The PR wrap-up no longer reports "✅ passed" when no CI actually ran. When every check was skipped — typically a workflow that skips draft PRs — the CI Status line — and the CI field of the `.plan/CONTINUATION.md` status panel — now reads "⚪ CI not run — N skipped" (naming the draft when the PR is one), partly skipped runs show how many checks actually ran, and `forge-pr-wrapup post` prints a note that local verification is the only evidence.

## v10.0.0 — 2026-10-06

### Features
- **Saved check results can no longer mislead agents.** Forge's agents trust the result files in `code_health/` instead of re-running checks, so those files now say truthfully what they cover. Every forge tool and hook resolves the directory by the same rule, which the new `FORGE_CODE_HEALTH_DIR` environment variable can relocate — forge's own test suite points it at a temp directory per test and fails the run if anything still touches the real files, so a test can no longer leave a fake "passing" result behind. FOUNDATION §13 now states that a missing, empty, unstamped or incomplete result file means *unknown*, never *passed*, and the CI recipe shows a guarded way to gate on one. `forge-smart-test` stamps its log with the code it is about to test (not the code at the end of a long run), writes each depth tier as soon as it finishes, ends the log with a `# complete:` line, and refuses to start while another run is writing — naming that run — instead of overwriting its log. Audit logs record whether they covered the whole tree or only changed files (`# scope:`). The test-writer and test-advisor agents now judge a new test's cost from the timings its run already printed.
- **Agents get a sanctioned place to experiment, and the guards protect other people's unsaved work.** The new `forge-scratch-repo` command creates an isolated copy of the checkout (`snapshot`, optionally including uncommitted edits) or a small repo built from a list of commits (`build`), so reviewers, test advisors and test writers can try things without touching the shared working copy. FOUNDATION now says experiments happen only there and that a blocked operation is reported, never routed around; perf-optimizer uses the command instead of its own copy recipe. For agents, the guard hooks now also block: every `git stash` except `list` / `show`; restoring a file that holds uncommitted work (`git checkout [<ref>] -- <path>`, `git restore <path>`), checked against the live state of that file; forced branch switches (`git checkout -f`, `git switch -f` / `--discard-changes`); `git update-ref` and `git fast-import`; and git run from inline interpreter code (`python -c`, `node -e`, a heredoc script). Restoring a clean file, plain branch switching and conflict resolution (`--ours` / `--theirs`) on files actually in conflict are unaffected, and humans can still run any blocked form with `!`.

### Changes
- **The session handoff note becomes a live status panel plus a short written section.** `.plan/CONTINUATION.md` used to grow without limit (one consumer's had 931 lines) and was written only after successful commits, so a stuck commit loop left no trace. It now opens with a fixed-size status panel that `forge-continuation state` rewrites on every commit attempt — blocked ones included — at `/pr` wrap-up, and just before Claude Code compacts the conversation: branch, commits ahead and behind, unpushed commits, staged and unstaged files, pending changelog fragments, the last commit attempt and the open PR's state. Below it sits the agent's written section, capped at `[tool.forge.continuation].judgment_max_lines` (default 60; `forge-continuation check` reports usage). The activity ledger, daily digest and archive are gone — git and GitHub hold the history — and an existing note is migrated on first write without losing its summary. A new SessionStart hook reads the note into context as quoted data, and FOUNDATION §10 now tells agents to hand off and offer `/clear` when context runs low instead of letting compaction lose it. **Breaking:** the CLI is renamed from `forge-continuation-append` to `forge-continuation`, its `--commit` / `--pr` / `--merge` / `--rotate` options are removed, and the `max_recent_entries` / `max_recent_age_days` config keys are replaced by `judgment_max_lines`; update any permission rule or script that names the old CLI.

### Fixes
- **Guards now look at what the shell would actually run.** Text that only *mentions* a guarded command — a commit message, a PR or issue body, a heredoc, a search pattern — no longer gets refused as if it ran, so ordinary read-only work and writing about forge's own guards stop being interrupted. In the other direction, a guarded command wrapped in `bash -c "…"`, `sh -c`, `zsh -c`, `dash -c`, `eval`, `ssh <host> "…"` or a heredoc fed to a shell, or placed inside `"$(…)"` or backticks, is now checked exactly as if it were typed directly; before, it slipped past every guard. Asking a guarded tool for help (`--help`, `-h`) is allowed. Flags, refspecs and branch names are still read even when quoted, so a quoted `"--no-verify"` or `"HEAD:main"` stays blocked. Remaining known gaps: `${IFS}` tricks, variable indirection, `xargs`, a script piped into a shell, and wrappers nested more than one level deep with escaped inner quotes.
- **The squash-message tool no longer deletes or replaces other comments, and a slightly long squash message posts with a warning instead of failing.** `forge-pr-squash-comment` now treats only a comment that *starts* with its hidden tag as a squash comment, so a wrap-up that quotes the squash message is never deleted as an old squash comment or re-posted in its place; `forge-pr-wrapup validate` refuses a wrap-up that embeds a squash-message section. The 50-word squash cap becomes a target: 51–55 words posts with a warning showing what to trim (also under `--dry-run`), and over 55 is still refused with the "cut N" breakdown — so an agent no longer loops re-sending a message one or two words over. The tool's documented output example now matches what it prints.

## v9.1.1 — 2026-10-05

### Fixes
- **A changelog fragment counts before it is staged.** In fragments mode the `changelog_updated` check only saw files git already tracks, so a fragment that was written and valid still failed the check until someone ran `git add`. An untracked fragment under `changelog.d/` now counts; one in a gitignored path still does not, and an invalid one still fails.
- **A failed pre-commit verdict now says why on its last line.** `forge-precommit --verdict` ended with a bare `verdict: FAIL`, leaving the reader to scan dozens of step rows for the cause — and a harmless WARN was blamed more than once. The line now reads `verdict: FAIL — evidence describes another tree; …` when the logs describe an older tree, or names the failing and missing steps.
- **The pre-commit fixer agent is told the order that works:** its own edits after a full run make every log stale, a narrow re-run never restores the verdict, so it finishes all edits, then runs the full pass once, then reads the verdict.
- **A reused CVE scan now reports its findings.** After the first scan on a branch, `pip_audit` reuses that scan for later commits, but its log then said only "skipped" — so a branch with unpatched advisories read as having none, the step showed SKIP instead of WARN, and the "more than 10 advisories" banner could never fire. A reused scan now carries the same report, marker and banner as a fresh one, under a notice that it was reused. A missing or unreadable saved scan triggers a rescan, and a repo with `blocking = true` rescans rather than refusing a commit on a reused result that may predate the fix.

## v9.1.0 — 2026-10-02

### Features
- **Pre-commit results now come from a command, not a summary.** New `forge-precommit --verdict` prints every enabled step's result for the code on disk and exits non-zero unless all passed on that exact tree. The pre-commit agent pastes it verbatim, re-runs the edited code's tests, closes with one full run, fixes an ambiguous-character lint warning only by escaping the same character, and a new hand-back hook (`require_fixer_verdict`) refuses a "success" report the verdict contradicts — so "all checks passed" can no longer be claimed over failing or stale checks.
- **A partial pre-commit run no longer erases the full result.** `forge-precommit --only …` now writes `precommit_only_timing.log`, so PR wrap-ups stop showing false ❌/❔ marks, and a test count from a different tree is shown as "no run at this tree" instead of an old number.
- **Generated docs regenerate only when needed.** The commit step skips `docs/api-digest.md` and `docs/cli-reference.md` when nothing they are built from changed (it says so per doc), using a small per-checkout record inside `.git/`; the CLI reference — which documents forge's own commands — now rebuilds only after a forge upgrade, and captures its `--help` pages in parallel when it does. This removes most of the ~10s that every commit paid in larger repos.
- **Disguised AI credit lines are refused.** The attribution check now ignores invisible zero-width characters and folds look-alike Unicode letters before matching.
- **Action:** none required. If your own scripts read `code_health/precommit_timing.log` after a `forge-precommit --only` run, read `code_health/precommit_only_timing.log` instead.

### Fixes
- **Unrelated PRs no longer conflict on the API digest.** `docs/api-digest.md` carried a line counting every module and symbol in the repo, so any branch that added a function anywhere rewrote it, and two unrelated branches collided on that one line at every base sync. The line is gone; the totals are still printed when the digest is generated. Your committed digest loses the line the next time it is regenerated.
- **The wrap-up and squash-message checks stop refusing honest text.** Before posting, forge rejects AI credit lines, but it also rejected ordinary wording: "regenerated with forge-resync" or "generated by forge-gen-api-digest", a file cited with a possessive, anchor or line number (`CLAUDE.md's`, `CLAUDE.md#section`, `CLAUDE.md:42`), an escaped path in a quoted diff, and a product name inside a wrap-up's quoted evidence. All of these now pass, while real credit lines — including disguised ones — are still refused, and the squash-merge message (which becomes permanent history) stays fully checked.
- **"Closes #123." now counts as a closing line.** The PR wrap-up looks for lines like "Closes #123" to report which issues a merge will close; a line ending in a full stop, comma or semicolon was ignored, so the wrap-up wrongly said nothing would be closed.
- **The docstring checker no longer cuts the Args list short.** A parameter named like a section header — `notes`, `returns`, `example`, … — ended the Args list early, so it and every parameter after it were reported as undocumented; and entries of sections it did not know (`Warning:`, `See Also:`) were mistaken for parameters. The Args list now ends at the next unindented line. The Returns and Yields checks likewise only count a section header that starts its line, so a parameter named `returns` or `yields` no longer hides a missing Returns section or triggers a false "has a Returns section" note.
- **The commit agent can no longer land commits that skip pre-commit.** Its exemption from the raw-git guard now covers only `git commit` / `git push`; `git revert` and `git cherry-pick`, which create commits without running the pre-commit hook, are refused for it like for everyone, and a missing guard library now blocks it too.
- Release PR bodies no longer call a hand-opened release "scheduled".

## v9.0.0 — 2026-09-30

### Changes
- **A release tag now contains the version it names.** Until now a tag was cut on every merge, but the plugin's version number and release notes were only written later, when a release was assembled. So every tag carried an *older* release's version number and release notes. Claude Code files a plugin under the version it declares, so installing a tag gave you a plugin calling itself an older version. It could land in a cache slot already holding that version's files, while `/plugin update` said you were current. `forge-upgrade` refused every such tag, because its release notes never mentioned it. Now a repo that ships a Claude Code plugin is tagged only when its release PR merges, on the one commit whose plugin version and release notes both name that tag. Ordinary merges wait, untagged, for the next release.
- **`forge-next-prep --tag` says why when it does not tag** (already tagged, manifest behind the latest tag, no manifest), instead of a bare "No release tag needed."
- **Action:** plugin repos (with `.claude-plugin/plugin.json`) that set `[tool.forge.release].auto = "merge"`: `forge-changelog auto-tag` no longer tags your merges; it logs the pending count and `forge-changelog release-pr` instead. Cut releases with `forge-changelog release-pr`; the tag is cut when that PR merges (`forge-next-prep --tag`, already in the shipped tag workflow). Manifest-less repos are unaffected.
- **Action:** if you pinned forge to a tag cut before this release, your plugin cache slot may hold an earlier release's files under a version name that looks current. Move your pin to this release or newer, delete `~/.claude/plugins/cache/forge/`, and restart the Claude Code session (`/reload-plugins` is not enough). See `docs/adopting.md`, "Clearing a plugin cache slot that holds stale content". Older tags are never moved, and `forge-upgrade` keeps refusing them.

## v8.7.3 — 2026-09-16

### Docs
- `CLAUDE.md` no longer tells contributors to bump `.claude-plugin/plugin.json`
  in an ordinary PR. The rolling-next summary now carries the fragment-mode
  carve-out that `docs/release-process.md` §1 already documented, so its two
  release bullets agree on which PR writes the manifest.
- The semver-policy bullet is stated against a PR's fragment `bump:` level —
  the decision that actually exists in fragment mode — instead of a post-tag
  manifest bump PR that this repo never opens.
- `docs/release-process.md` §1 names `forge-changelog release-pr` as what opens
  the release PR, matching §3.

## v8.7.2 — 2026-09-16

### Fixes
- **The emergency now lasts as long as the work it was called for.** Forge has a deliberate way through when something must ship and the usual verification cannot run: a person arms it, it announces itself on a public issue before it exists, and it expires on a timer. It stopped the moment the pull request opened — but that is not when the work ends. The conflicts, the review corrections and the follow-up commits all arrive afterwards, and each one met the full battery again on a branch whose emergency had not run out. Publishing stays a single use, exactly as before; what now lasts until the timer is the pause on the two checks that compare your local install against the project. Every safety guard remains untouched, and a check that has actually found something still stops the commit — an emergency defers verification, never a failure someone already has in hand.
- **The one agent allowed to commit no longer refuses during an emergency.** It confirms, before committing, that the recorded check results describe the exact tree it is about to commit — which is right, and caught three real mistakes today. But arming an emergency writes a file and so changes that tree, ageing the very evidence the check demands: the bypass could not reach the commit it was armed for. During a live emergency, aged evidence no longer stops the commit, and the agent says so when it hands back.

## v8.7.1 — 2026-09-15

### Fixes
- **Cutting a release now points at the command that actually does it.** One command assembles the notes, commits, pushes and opens the pull request. Nothing said so: the reminder printed after every sync named a different command — the one that prepares the work and then stops, leaving the commit, the push and the pull request to be done by hand. Anyone following that reminder took the long way round, met every check designed for hand-written code, and needed a bypass to publish. The reminder, the project guide and the release document now all name the command that finishes the job, and describe the other as what it is: the same work, stopped early, for when you want to look before committing.
- **A fix now has to land somewhere the next person will read.** A new rule states that a defect found during work is not fixed by describing it — it belongs in the tool's own output, the rules, the skill, the documentation or the code, whichever the next reader meets first. Filing a ticket records what is owed but leaves the next person to rediscover the problem. The test the rule sets is whether the change would have prevented the mistake with nobody remembering it.

## v8.7.0 — 2026-09-15

### Fixes
- **A release can be committed again.** The check that warns when the editor's cached copy of forge is older than the project compares it against the version file — and writing that file is exactly what a release does. So every release was refused as stale, and the suggested remedy could not help: it re-reads the same version, which nothing has published yet, and reports no change. The check now warns instead of refusing. A genuinely cold cache is still called out; it just no longer blocks the one commit that would fix it.
- **The emergency escape now reaches the checks that were trapping it.** Forge has a deliberate way out when something must ship and the usual verification cannot run: a person arms it, it announces itself on a public issue before it exists, and it works once before expiring. It left every commit-time check enforced, reasoning that the build re-runs them so skipping locally would only move the failure. Two of those checks — the ones comparing your local install and cached copy against the project — already stand aside in the build, so there was nothing downstream to move a failure to. Leaving them enforced protected nothing and blocked exactly the situation the escape exists for. They now stand aside too. Every safety guard is untouched and still cannot be bypassed.

## v8.6.1 — 2026-09-15

### Fixes
- **A pull-request wrap-up no longer drops a reviewer's findings when the review passed.** Reviews normally open with "PASS" and then list what was found anyway — nothing blocking, but worth knowing. The wrap-up treated that opening word as meaning there was nothing to report and kept only that line, discarding everything after it. The findings vanished from the one document whose purpose is recording them, and nothing indicated anything had been removed. A review that carries findings now always reaches the wrap-up, whatever word it opens with.
- **Check output saved for later reading is no longer littered with colour codes.** Tools colour their output when the surrounding environment asks them to, and that request overrides the usual "this is a file, not a screen" detection — so saved output could arrive as `^[[32m33 passed^[[0m` and be quoted that way into a pull request, wrapping the very number a reader was checking in garbage. Saved output is now stripped of colour codes as it is written.

## v8.6.0 — 2026-09-15

### Fixes
- **Upgrading to a version the release notes never mention is now refused.** A version number is created every time work merges, but the release notes are written separately, when a release is assembled. Between those two moments a version exists that nothing documents — and upgrading to it printed an "Upgrade notes" section that simply stopped early, with no sign anything was missing, so any step you were expected to take went unseen. Such a version is no longer adoptable: the upgrade installs it and may already have pointed your pin at it, but goes no further — naming the newest version that is documented, and telling you to point the pin back at that one or ask for a release covering the one you wanted. Pinning a branch instead of a version is unaffected — that is a deliberate choice to track undocumented code.
- **A stale Claude Code plugin cache now says so in the first word.** When your plugin cache does not carry the content you pinned, the advisory now opens with "STALE PLUGIN" instead of burying the problem among routine notes.

## v8.5.0 — 2026-09-15

### Fixes
- **Forge no longer implies it can tell you which version of itself your session is running — because it cannot.** A Claude Code session picks up its copy of forge's agents, skills and hooks when it starts, and keeps that copy until you restart it. Update forge mid-session and the files on disk change while the session carries on with the old ones. The usual sign is a missing agent, which is loud and obvious; the common case is quiet — an older skill that still works, so the session follows instructions that were right one release ago and nothing looks wrong. Meanwhile every version check reports healthy, because they all read the disk and none of them can see what your session loaded. Three things change: restarting is now stated as the last required step of any upgrade that moved the plugin rather than a note at the end, and an assistant that performs such an upgrade stops and asks you to restart instead of continuing on the old copy; the version-alignment line now says which surfaces it compared and that the plugin is not one of them, so it stops reading as a verdict on your whole install; and a report filed back to forge now records that the running version is undetermined instead of naming one it cannot know. **None of this is enforced by a check, and that is stated plainly** — nothing can confirm you restarted.

## v8.4.1 — 2026-09-15

### Fixes
- **The agent report no longer attributes one session's work to every agent in it.** `forge-agent-profile` reads a transcript to say how many turns an agent took and whether it repeated itself. The record it reads that from names the *parent session's* transcript, not the agent's own — so every agent in a session was credited with the whole session's turns, tool calls and repeated commands. The visible result was a report where agents that ran for seconds claimed hours of activity, and where the same command appeared as a "loop suspect" under nineteen different agents, none of which had issued it. On this repo's own records the fix takes fabricated loop suspects from nineteen to zero and brings every run's active time back below its wall time. A transcript is now used only when its filename carries that agent's own identifier; otherwise the agent's real transcript is located from the session it ran in. Where no transcript survives — they are purged after a month — the report now says nothing about that run rather than inventing figures for it, and a run left that way can still be filled in from a scanned transcript directory, which it previously could not.
- **Deleting a file next to the continuation notes no longer depends on what else is on the line.** The guard that protects `.plan/CONTINUATION.md` decided what a command was deleting by scanning the whole command line, so a delete of an ordinary sibling file was refused whenever anything else on that line happened to mention the directory — a listing alongside the delete was enough. Which part of the line is now consulted depends on what is being protected. Naming the notes file anywhere in a command that also deletes is still refused outright, because that file cannot be recovered and a needless refusal costs only a retry; that half is unchanged, pipelines included. Only the *directory* shape is judged against the delete's own part of the line, which is what makes the sibling delete work again. Two refusals are therefore broader than strictly necessary and deliberately kept: a command that deletes something unrelated while merely mentioning the notes file elsewhere — in a comment, or in text after `&&` — is still refused. Telling that apart from a genuine deletion needs full shell parsing, and the guard errs toward refusing. Quoted text containing a protected deletion on a line of its own, such as an issue body quoting an example, is refused for the same reason; passing that text through a file avoids it.

## v8.4.0 — 2026-09-15

### Fixes
- **The two checks that catch a stale development environment have never run on an agent-driven commit, and now do.** Forge blocks committing directly so that every commit goes through an agent, and the checks that catch a broken setup — an install built from a different clone, git hooks left behind by an older version, a Claude Code plugin cache older than the plugin you are shipping — each stood down whenever no terminal was attached. An agent never has one, so on the standard commit path both checks skipped every single time, while the documentation said they blocked. On this project's own machine their logs read "skipped" going back as far as they were kept. They now stand down only in continuous integration, which is what was meant. **You may see a commit blocked that previously went through** — that is the check working; the message names the command that fixes it. The automatic environment rebuild is deliberately unchanged, because it acts on your machine rather than reporting, and an agent's commit is not the place to do that unasked.

## v8.3.0 — 2026-09-15

### Fixes
- **Background PR monitors, the `/code-review` offer and `/plan-batch` were switched off in every agent session, and now run.** Each was told to stand down when nobody was around to receive it, but the test used for "nobody is around" was whether the command had a terminal attached. An agent never has one — it runs everything as a subprocess — so the answer was always "nobody", in exactly the sessions these features were built for. Monitors therefore never watched a pull request for review comments, conflicts, CI failures or a stale wrap-up; the second-opinion review was never offered; batch drafting always stopped before it started. Presence is now decided by whether the run is genuine CI, which is what the question was always asking. **You will see activity you have not seen before:** a background monitor per open PR, and an offer to run a billed second-opinion review during PR finalization, which you can decline. Nothing new runs in CI.

## v8.2.1 — 2026-09-15

### Fixes
- **Pushes can no longer hang forever waiting for a password nobody will type.** Three places where forge pushes for you — the resync branch, the changelog assembly branch, and the tag that assembly cuts — ran the push with no time limit and no way to refuse a credential prompt. On a remote that stalls, or one that wants a password in a place where nothing can answer, the command waited indefinitely and took the session with it. All three now go through one shared push that gives up after two minutes and never prompts, and each reports the failure plainly instead of leaving you to guess. The tag push matters most: it runs unattended in CI, where nothing can answer a prompt. Two further tag pushes elsewhere in the release path are still unbounded and are tracked separately — fixing them changes how release tagging handles failure, which is its own change rather than part of this one. One of them also described its own failure wrongly, claiming an error would be raised when it would not; that is corrected.
- **A branch named with a leading `+` or `-` can no longer force-push over another branch.** Git reads a leading `+` on a refspec as "force", so a branch whose name began with one could push over a different branch entirely — including the protected one. Pushes now name the source and destination in full and refuse a branch or remote whose name starts with either character.
- **A stray environment variable can no longer switch off the pre-commit checks.** Git can be pointed at a different hooks directory, index, or even a different repository by environment variables alone. Anything inheriting such a variable would have committed with the checks silently skipped. Those overrides are now dropped for the duration of a commit and restored afterwards, and a push runs with them filtered out of its environment, so the repository's own configuration applies in both cases. Note the limits: this removes per-process overrides, not configuration. A hooks path changed with `git config`, or a repository that never had a local one, is not covered.
- **A breaking change can be marked in the squash message.** Conventional commits mark one with an exclamation mark before the colon, and forge's own versioning turns on whether a change is breaking — but the squash-message tool rejected the marker while the commit hook accepted it. So a breaking change could be marked on the branch and not in the permanent commit on the main branch, which is the one anyone reads later. The marker is now accepted, and the error message shows it.
- **A gate message no longer assumes who is asking.** The changelog gate told the reader that "a commit agent" meets it and stops; anything that commits on your behalf reaches that gate, so it now says so. Wording only — the gate itself is unchanged.

## v8.2.0 — 2026-09-15

### Fixes
- **Undoing a commit with `git revert` no longer skips every check.** Forge blocks agents from committing directly so that each commit runs the pre-commit checks first. `git revert` and `git cherry-pick` were not covered, and they create a commit a different way — through git's sequencer, which runs no pre-commit hook at all. An agent could therefore land a commit that nothing had checked, on any branch including the one forge protects, without doing anything that looked like committing. Both are now blocked for agents, like committing itself. The forms that create nothing still work, because they are how an agent gets out of trouble: `--abort`, `--quit` and `--skip` end a conflicted operation, and `--no-commit` stages a change without committing it. **If you have a workflow that calls `git revert` or `git cherry-pick` from an agent, it will now stop; run it yourself with `! git revert …`, or make a new commit through the normal flow instead.** The commit agent keeps its existing exemption, so the standard commit path is unaffected.

## v8.1.0 — 2026-09-15

### Features
- **FOUNDATION §7 "Mechanical first"** — a design principle every consumer inherits: each step of new work is classified as mechanical or judgment, and a mechanical step becomes a CLI (preferably a subcommand of an existing one) instead of agent instructions. A CLI that performs a guarded effect must enforce that guard itself, because hooks never see its internal calls.
- **Plans name the classification**: FOUNDATION §1's plan contract and `/plan-issue` (interactive and draft-only) now list which planned steps are mechanical and which need judgment.
- **Review lens, never a gate**: `forge:design-checker` gains a mechanical-first lens for diffs that add or change agents, skills or skill steps.

## v8.0.0 — 2026-09-15

### Changes
- **Pull requests are published with `forge-pr-create`; the raw create command is refused.** The check that stops unreviewed code being published could not see what was being published. It was handed the text of the command and had to work out the branch from it, but that text also carries the title and description, which are free writing and can contain anything that looks like a branch. It also read whichever folder the session sat in, which need not be the one holding the code. So it refused work that had been reviewed, and approved work that had not. Review demonstrated two ways to make it approve an unreviewed branch.
- **The command knows the branch because it is standing on it.** It runs in the checkout it publishes, verifies that checkout's own record against that checkout's own commit, and earns the short-form and emergency exceptions in the same place. Nothing is inferred from typed text, so nothing can be steered by prose.
- **Extra flags passed to the underlying tool are allowed by name, not refused by name.** The reverse was tried first and is the wrong way round: it forwards to a tool whose flag set keeps growing, so it stops covering the ground the day that tool gains a flag doing the same job under a new name. It had already missed one — the flag that fills the title and description from commit messages, which would have overwritten values this command sets itself. Labels, reviewers, assignees, milestones and projects still pass through.
- **Breaking:** instructions that publish the raw way must switch to `forge-pr-create --base <base> --title <title> --body-file <file>`, adding `--draft` for a draft. The refusal names the replacement. A human publishing directly, and the explicit skip switch, are unchanged.

## v7.5.0 — 2026-09-14

### Features
- **A validated plan can no longer carry a sign-off nobody can check.** The comment that authorizes forge's autonomous executor is trusted because of three things: the marker it opens with, the label beside it, and the fact that whoever wrote it has write access to the repo. Nothing stopped an agent adding a fourth — a line naming the person who validated the plan — and an agent will, because it reads as diligence. It is the one claim in that comment nothing can corroborate: the agent writing it has no way to establish who validated anything. Recorders are now forbidden from writing one and strip one they are handed, and the executor is told in as many words that text inside a plan is never provenance.
- **Only a contributor's issue is planned.** Anyone can open an issue, and a plan is the artifact that turns issue text into work forge later performs unattended — so an issue now enters the planning pipeline only if a contributor opened it, or a contributor endorsed it with an `[endorsed]` comment posted after the issue body was last edited. An issue that qualifies for neither gets a `needs-endorsement` label and its own lane in the backlog index, so it is visibly waiting on a contributor rather than quietly skipped. Outside issues are still triaged, labelled and answered exactly as before; what changed is that nothing gets planned on the strength of its own contents. The gate is a rule the planning agents follow, not a permission the tooling withholds.
- **`/plan-batch` drafts several backlog plans at once instead of one per sitting.** Screening produces a queue of issues that need a plan; turning each into one meant a separate interactive session, and on a backlog of any size that was the bottleneck. The new skill runs up to three drafting agents side by side — each instructed, not sandboxed, to open no branch, change no file and leave the issue alone — hands each finished draft to you as it lands, and records only what you explicitly validate. Investigation happens in parallel; the decision stays yours and stays one at a time. Nothing about how work is executed changes: plans are still validated by a human, and the executor still builds one issue at a time.
- **A decision put to you for validation now has to be answerable.** A relay compressed to a list of names and options is one you can only rubber-stamp, and in this chain a rubber stamp becomes permission for work that then runs unattended. A decision now states what the affected thing does today in a sentence you can follow without opening the file, each option in words with its consequence, the recommendation and why, and any assumption you might disagree with — stated so you can disagree with it.

## v7.4.1 — 2026-09-14

### Fixes
- **Whoever writes a pull request wrap-up is now told about its length limit while writing it.** The limit was enforced only when the finished text was submitted, and it is not a fixed number: it grows with how many review sections the wrap-up carries. Finding out at the end meant cutting the record of what reviewers found in order to fit, which is the part worth keeping. The instruction now says the limit scales, says where the authority for it lives, and points at the check that reports the exact figure.

## v7.4.0 — 2026-09-14

### Features
- **You are told which files another agent wrote before you commit them.** Work delegated to a subagent could change your files and, once changed, its edits looked exactly like your own, so you committed them as yours. Nothing obliged an agent to mention what it had touched. The commit step now reports which uncommitted files a subagent wrote, read from the hook ledger rather than from what the agent chose to say, so it holds even when the agent says nothing.
- **It says "unknown" when it cannot tell, instead of "nothing".** A fresh clone, a disabled hook, or a hook older than this change all leave it unable to attribute anything, and reporting that as a clean tree would be worse than reporting nothing at all. The last of those is the live case on upgrade: the running hook comes from the plugin cache, so until that is refreshed every record lacks a path, and the report says so and names the refresh command rather than claiming the tree is clean. It also sees only edits made with the editing tools: anything written through a shell command leaves no trace, so this is evidence rather than an audit, and says so.
- **Plans now end with one line saying what will be done.** They already had to open by stating the problem. Closing with a single sentence a reader can repeat back is the cheapest check that the plan and the reader agree.

## v7.3.0 — 2026-09-14

### Changes
- **Plans now open by saying what problem they solve.** A plan used to be defined as files, order and side effects, so an agent could present a bare change list and be entirely correct. Readers had to work out the goal from the options before they could judge any of them, which cost a round trip every time. Plans now open in plain English with what the change is for, written for someone who uses the product but not the codebase. Pull request descriptions already worked this way; this applies the same rule one stage earlier, to plans.
- **The recorded plan carries that opening too.** Whoever picks up a validated plan reads the recorded comment, not the conversation that produced it, so the framing travels with the work instead of being lost at the handoff.

## v7.2.0 — 2026-09-14

### Changes
- **Forge no longer assembles releases on a schedule.** The nightly job that prepared the version bump and opened its pull request is gone. A release is something to review and test before it ships, and an unattended job takes that decision away. Tagging on merge is unchanged, and `forge-changelog release-pr` still does the tedious part whenever you choose to run it.
- **The shipped CI recipe now tells the truth about pull-request rights.** It said a missing token only cost you CI on the assembly pull request. In fact most repositories forbid automated jobs from opening pull requests at all, and where that is off the step fails outright, leaving a pushed branch with no pull request that every later run then collides with. Adopting the recipe as written led straight into that.

## v7.1.0 — 2026-09-14

### Features
- **`forge-pr-plan --evidence` writes a review evidence pack.** It writes `code_health/pr_evidence.log`, stamped with the tree it describes: the PR's head, base, diff stat and added files; each `code_health/` log's freshness and the latest pre-commit step markers; duplicate and layering audit findings for the changed files, and the freshness of every other audit log; the generated-artifact checks; changes to the committed API digest; closing keywords and changelog-fragment presence. An item that fails or times out is marked `unavailable` and the rest of the pack stands; the plan JSON and the exit code never change, and without `--evidence` nothing is written.
- **Reviewers start from the pack.** `/pr` writes it before design, security or documentation review and names it in each reviewer's prompt; a reviewer re-derives only what the pack marks unavailable or stale, and `design-checker` runs duplicate and layering audits at changed scope when reviewing a PR.

## v7.0.0 — 2026-09-14

### Changes
- **`forge-pr-wrapup compose` writes the wrap-up's mechanical parts for you.** It renders the `verified-at:` header, the light / emergency mode line, skipped or clean reviewer sections (a clean report's own PASS line), Issue Management from the closing keywords, Code Quality from the latest pre-commit run and each log's freshness, and CI Status, into `code_health/pr_wrapup.md`. The judgment parts — summary, findings with their dispositions, recommendation — become `<!-- forge:fill … -->` slots, and `forge-pr-wrapup validate` refuses the wrap-up until each is filled. It refuses outright when a required reviewer report is missing, or when the diff adds files without a prior-art report. Every mode now produces one six-section shape, so light-code and emergency wrap-ups pass validation, and the squash-merge message is never embedded in the wrap-up.
- **`forge-pr-wrapup post` now does the whole posting task, and can refuse.** It exits 3 without posting when it cannot read the PR, when the wrap-up's `verified-at:` is not the PR head, or when the branch conflicts with or is behind its base, naming the fix instead of merging. Only the emergency PR that `forge-emergency record-pr` recorded may be behind its base, never conflicting. It refreshes CI Status and Issue Management from GitHub before posting, fetches without waiting for an HTTPS credential prompt, and appends the CONTINUATION record (`--no-continuation` skips it). `--body-file` defaults to `code_health/pr_wrapup.md`.
- **`/pr` posts without an agent.** Step 4 calls `forge-pr-wrapup post` and `forge-pr-squash-comment` directly; within `/pr`, `forge:pr-manager` only fills the compose slots and returns the squash-merge message. Its Verification (Wrap-up) task, called directly, still posts, through the same CLI. What to change: a workflow that asked pr-manager to post during `/pr` runs the two CLIs itself, and a script that ran `forge-pr-wrapup post` on a branch behind its base merges the base (`git merge origin/<base>`) and re-verifies before posting.

## v6.13.0 — 2026-09-14

### Features
- **Every `code_health/` log now says which tree it describes.** Its first line is `# produced-at: tree=<sha> head=<short>[+dirty] <UTC time>`, written by the shared log writer, the audit logs and the smart-test logs. The tree is the working tree the output was produced against, hashed on a scratch copy of the index with its own object store, so neither the real index nor `.git/objects` is touched, and unresolved conflicts stamp `tree=unknown`. Agents used to guess whether a log was current by comparing file modification times with the last commit; they now get a verdict.
- **`forge-precommit --freshness` reports each log as fresh, stale, unstamped or unknown** against the current working tree, without running any step. Steps that check the environment rather than files report `n/a`, and a log named in `--only` reports `missing` when absent or `history` when it is an append-only history log (`--json` emits a map; always exits 0). Reporter agents may run it, and `block_fixer_recon` does not count it toward precommit-fixer's full-run cap. The design, docs, commit and fixer agent docs replace their time-based staleness rules with it.

## v6.12.2 — 2026-09-14

### Changes
- **`forge-pr-squash-comment` names every broken rule in one run.** It used to stop at the first failing rule, so a message with a bad title and too many words took two retries to learn both. A word-cap violation now also lists each part's word count, a short preview, and how many words to cut, instead of only the total — authors no longer guess which bullet to shorten. `--dry-run` prints the same per-part counts to stderr while stdout stays exactly the comment body.

## v6.12.1 — 2026-09-11

### Fixes
- **Collapsing a superseded wrap-up no longer destroys it.** `forge-pr-wrapup post` tidies earlier wrap-up comments by collapsing them, and the call used `gh api -f body=@-`. `--raw-field` sends static strings, so `@-` was PATCHed over the comment verbatim — two characters where the wrap-up had been, with the body handed to stdin never read by anything. `PATCH` replaces rather than appends, so the text was unrecoverable through the API, and nothing surfaced an error because sending a literal `@-` is a valid request that exits zero. Only `--field` gives `@` its documented meaning. The regression test previously asserted the broken flag in its own docstring, which is how this survived; it now pins the correct one and refuses the other.
- **The type checker is pinned to one minor**, matching the cadence ruff has followed since FOUNDATION §5 was written. An unbounded major range let a workstation resolve one minor while CI resolved another, so a blocking gate could pass locally and fail in CI over code the change never touched. The pin surfaces nothing new on the current tree: the findings it would have raised were already fixed.

## v6.12.0 — 2026-09-10

### Fixes
- **The light and delta review paths work again.** `light-code` could never fire: any added file disqualified it, and forge's own gate compels every PR to add exactly one `changelog.d/` fragment — so the path had fired once in the repo's history, on the PR that introduced it. Fragments are now exempt, because the added-file rule exists so the prior-art gate sees new source files and a fragment poses it no question. `delta` was defeated by any base merge, which counted all of the base's incoming lines against a threshold meant for the branch's own work; it now holds whenever the branch's own changed paths are identical to the verified tree, regardless of how far the base moved. `agents/pr-manager.md` and the `/pr` mode table carry the same qualifier, so the classifier and the prose can no longer disagree.
- **A consumer can finally see a stale plugin cache.** `plugin_cache_status` resolved the manifest from the repo being checked, so on any consumer — which ships no plugin of its own — it returned `no-manifest` and both `forge-doctor` and `plugin_sync` went silent on the entire population that suffers the problem. It now falls back to comparing the active cache slot's hooks against the marketplace clone at the pinned ref, reporting which hooks never load and a remedy that can actually converge. Comparing content rather than the declared version is deliberate: under tag-per-merge with assembly later, no tagged tree's manifest equals its own tag, so two different trees can occupy one cache slot and the version string identifies nothing. The reader had no direct tests; it has ten now.
- **`forge:git-commit-push` may no longer author a changelog fragment.** Observed: told to stage two files, it committed three, inventing a fragment and with it the released version level — then the one-fragment-per-PR gate refuses the correct one, so the only way out is a banned flag. The gate's own message was the cause; it named no owner and handed the reader a complete authoring recipe, at a moment when the reader is the commit agent. The message now names the author and the moment. The agent gains an explicit report-only contract for `changelog.d/`, a stop rule covering *creating* a file to pass a gate rather than only destroying one, a `## Failure states` section, `forge:`-prefixed agent names that actually resolve, and the tier its irreversibility warrants.
- **One rule now covers every guard bypass** (FOUNDATION §2): only on the user's word, confirmed once, authorised by an act an agent cannot perform, recorded, and owing follow-up. A bare environment variable an agent could set for itself is a suggestion, not a gate.
- **The pre-commit battery runs the minimum number of times.** `forge:precommit-fixer` prescribed three *full* invocations — refresh, re-verify, final — so confirming a one-line docstring fix re-ran documentation regeneration, the architecture render, the type check and a network-bound CVE scan, every one of which had already passed. The sequence is now: one full run for the complete picture, targeted `--only` runs to re-verify just the steps that failed (plus `ruff` after any Python edit, since it re-formats), then hand off to the commit agent — whose `git commit` fires the whole hook automatically, and that is the authoritative final check. A blocked commit is a report, not a failure of the process: it names the failing steps for free, so nothing is spent predicting it. The three-run cap stays as a ceiling rather than a budget, and the enforcing hook already exempted targeted runs, so the mechanism was there and only the instructions were wrong.

## v6.11.1 — 2026-09-10

### Fixes
- **A failed assembly run now files itself as an issue, and runs daily while that is proven.** The scheduled `assemble-release` workflow is what advances `.claude-plugin/plugin.json`, and Claude Code keys its plugin cache on that version — so when a scheduled run failed, the manifest stayed frozen at its last assembled version across fifteen subsequent tags, and no consumer could reach the guard hardening those tags shipped. Nothing reported the failure: GitHub mails only whoever last touched the cron, and the backlog everyone reads showed nothing. The workflow's failure path now opens an issue naming the run and the consequence, or comments on the existing one rather than filing a duplicate. The cadence moves from weekly to daily while the fix is observed, then to Mondays/Wednesdays/Fridays — a weekly schedule turns one silent failure into a week of frozen plugin distribution.
- **A declared plugin version must be one consumers can read about.** `verify-forge-plugin-version` now refuses when `.claude-plugin/plugin.json` names a version that has no matching `## v…` heading in `CHANGELOG.md`, on every path where it previously passed. The manifest version is not bookkeeping — Claude Code keys its plugin cache on it, so it is the identity consumers actually adopt, and a version with no entry is one they cannot evaluate before running it. The assembler writes the version and its heading together, so its output always satisfies this; a mismatch means the manifest was hand-edited. Note the deliberate limit: this asks whether the declared version is *real*, never whether it is *current* — a manifest parked at an older version keeps its heading and passes, because staleness is the scheduled assembly's job. Repos that ship a manifest previously had no enforcement of this at all: the changelog step self-skips whenever a manifest exists.

## v6.11.0 — 2026-09-10

### Changes
- **The CVE scan runs when its answer could have changed, not on every commit.** It reads the packages installed in your environment and a remote advisory database, neither of which moves because a commit happened — yet every commit waited on the network for it, costing between a twentieth and a third of the commit. It now runs once since the branch forked, configurable through `[tool.forge.pip_audit].cadence` (`branch`, `hours` with `max_age_hours`, or `always` for the old behaviour). Every uncertain case still scans: no previous scan, an unreadable one, one dated in the future, an unrecognised cadence.
- **Nothing publishes unscanned.** PR finalization forces a scan, as does naming the step (`forge-precommit --only pip_audit`) or setting `FORGE_PIP_AUDIT_FORCE=1`, so strict mode always has a current answer to escalate. Three documents that said the scan runs on every commit, and one docstring that treated a stale sidecar as abnormal, are corrected.

## v6.10.0 — 2026-09-10

### Fixes
- **`forge-doctor` no longer reports a plugin-cache skew nothing can clear.** It compared the cached plugin's version against the pip package's, which are not the same number and never converge: in fragments mode the manifest parks at the latest tag while the pip version derives from it. So the warning named a command, and the command answered that nothing was out of date — both true. The cache is now judged against the repository's own manifest, the comparison the `plugin_sync` pre-commit step already makes, and the three-surface check compares only the pip package and the git hooks, which genuinely share one install. That warning sits exactly where a real staleness problem appears, so one that could never be cleared was training people to ignore the one that matters.
- **`forge-doctor` tells you when a gate's tool has drifted below its pin.** An opt-in step's tool — the type checker, say — could be any version the pin allows. A machine's copy and the one CI installs then disagree about what counts as an error, and a change passes locally and fails in the cloud on code it never touched. When the installed version is below the declared floor, the doctor now says so, as an advisory that never sways the exit code.
- **The documented way to reproduce a runner now empties `HOME` too.** One of this change's own tests passed locally only because a real plugin cache existed under the developer's home directory, and failed on a runner that has none. The recipe's line gains `HOME=$(mktemp -d)` alongside the CI flag and the git-config scrubbing.

## v6.9.0 — 2026-09-10

### Fixes
- **The one-fragment-per-PR gate runs on a manifest-versioned repo.** `changelog_version` checked for a plugin manifest first and skipped everything, so on a repo that has both a manifest and fragments mode — forge itself — the fragment checks never ran at all, and the step's own log said "skipped" every time. Fragments mode is judged first now; the two checks are independent, since the manifest short-circuit only concerns the declared-version invariant that `verify-forge-plugin-version` owns. Expect the gate to start blocking a branch that legitimately carries two fragments, which is the point of it.
- **A failing check in CI prints what was wrong.** The summary named the step and pointed at a file under `code_health/`, which on a runner is deleted the moment the run ends — so the failure named itself and nothing else, and diagnosing it meant reproducing the checker locally at the right tool version. The step's own output is now echoed under that pointer when `forge.run_context.is_ci()` is true. Blocking failures only, and the text is capped at the same limit forge already uses for embedded evidence, so a large lint failure cannot flood a log. Local runs are unchanged. The output lands in the job log: consumers whose logs are forwarded beyond the repository should weigh that.

## v6.8.1 — 2026-09-10

### Fixes
- **The hook test file runs again on main.** Two pull requests were green apart and broken together: one replaced the hook-test helpers' keyword arguments with an options object and converted every call site it could see, the other added tests written against the old signature. Git merged both without a conflict, and fourteen tests raised `TypeError` on main. The six stranded call sites are converted.
- **CI can fail on a test failure again.** The workflow piped `pytest` into `tee` under a step whose comment claimed GitHub's default shell sets `pipefail`. It does not: an unspecified `run:` step is `bash -e {0}`, so the step exited with `tee`'s status and a red suite reported success — which is why main stayed green through fourteen failing tests. The step declares `shell: bash`, the only form that gets `-eo pipefail`. The same line ships to consumers in the CI recipe and is fixed there too, so anyone who adopted it should re-run their suite: a failure may have been masked.
- **The git-touching tests no longer depend on the machine's git identity.** Once CI could fail, five of them did — on a runner, where no global `user.email` exists, a `git commit` inside a temporary repo exits 128 and the branch it was meant to create never appears. The shared helper writes the identity into each repo it creates, so the later calls that inherit the ambient environment work anywhere. The shared git environment now reads no configuration from the machine at all and names every branch it creates, including the bare repositories whose default branch a runner would otherwise call `master` — so the suite behaves the same on a workstation and a runner instead of quietly depending on whatever the developer configured.
- **Two suites read their environment instead of stating what they test.** The release tests inherited whichever branch guard the environment selected — `forge-release --from-changelog` asks a different question on a workstation than in CI — so they exercised one path locally and the other on the runner. They pin the mode now, as the two tests that always meant CI already did. The CI recipe documents how to reproduce a runner locally: `CI=true GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null pytest`.

## v6.8.0 — 2026-09-09

### Fixes
- **`forge:issue-triage` sees the whole backlog, or refuses to publish.** Its data pulls capped at 200 rows — three of them at `gh`'s silent default of 30, including the one the Backlog Index is built from — and `gh issue list` returns the newest rows first, so a backlog larger than the cap lost its oldest issues with no warning and exited 0. Every pull now asks for 1000, and any mode that publishes a count or the Index first compares the rows it got against the repository's real open-issue total; short means report and stop, leaving the previous Index standing.
- **The 180-day staleness scan runs off macOS.** It used `date -u -v-180d`, a BSD-only form that fails on Linux and in CI. The date is computed with Python, which every forge install already requires.
- **`forge:pr-manager` trusts the evidence it is handed.** Reporter reports, pre-commit results and a change-scoped test run, named with the SHA they were gathered at, are authoritative and are never re-run — twice the agent started its own suite instead and handed back "waiting for the run to complete" having created no pull request, once after more than two hours. The strict pre-commit pass is likewise skipped when results for the current `HEAD` were supplied, and the agent's two modes are stated so a caller knows what supplying evidence changes.
- **FOUNDATION §6 now binds every agent, not just this one:** a job an agent starts carries a bound it chose, and exceeding it is a finding reported with what ran and what remains — never a silent wait returned as a result.
- **The same silent truncation is fixed in `/next` and `/sentinel`,** whose own open-issue lookups asked for no limit either — `/next`'s successor search was already truncating on forge's own backlog.

## v6.7.1 — 2026-09-09

### Fixes
- **Five git/gh guards no longer miss a command that does not start the line.** `block_protected_branches`, `block_no_verify`, `block_claude_attribution`, `block_pr_merge` and `block_unverified_pr_create` matched their own hand-rolled `^git …` / `^gh …` patterns, so a leading space, an environment-variable prefix, a `cd … &&` chain or a subshell walked past all five. They now source the shared anchor library the rest of the guard family already uses, and fail closed if it is unreadable. This matters most for `forge:git-commit-push`, the one agent exempt from `block_raw_git`.
- **The `gh` guards see a repository override.** The new `GH_ANCHOR` tolerates `gh`'s global options, so `gh --repo owner/name pr merge 1` no longer slips past `block_pr_merge`, `block_unverified_pr_create` or `block_claude_attribution` — a gap the hand-rolled patterns had too.
- **The protected-branch destination guard reads every push in a command.** It stripped its prefix literally and then judged only one invocation, so a chain could carry a push to a protected branch in front of a harmless one. Each invocation is now checked on its own.
- **`block_no_verify` catches the short form.** `git commit -n` is `--no-verify` and now blocks, whether or not a separator follows it; `git push -n` is `--dry-run` and deliberately does not.

## v6.7.0 — 2026-09-09

### Fixes
- **`forge:precommit-fixer`'s three-run cap is enforced by the `block_fixer_recon` hook.** Each full `forge-precommit` the fixer runs is recorded in `code_health/agent_timing.jsonl` (a `precommit_full_run` line beside the agent-timing events); the fourth is refused with a STUCK reason the agent relays. `--only <step>` refreshes never count. `forge-agent-profile` reads those lines as its primary cap-breach source. A fixer that legitimately needed a fourth run now hands back instead.
- **The one-fragment-per-PR gate counts against the PR's real base.** On a branch stacked on an unmerged PR, the parent's `changelog.d/` fragment used to count as this branch's, and the gate's advice ("merge the bullets") once led the fixer to propose deleting it. The gate now resolves the PR's base (`GITHUB_BASE_REF`, else the open PR's target via `gh`, else the configured base) and its message names the stacked-PR case instead of prescribing a merge; the fixer treats fragment-count failures as REPORT-ONLY and never edits a fragment it did not create.
- **The profile is consulted, not just available.** `/report-to-forge` now requires `forge-agent-profile` for any report about an agent's behaviour, and `/next` reads it once per cleanup phase so a loop suspect or a cap breach from the task just finished is named while it is still fresh — the ledger was previously written on every run and read only when someone thought to look.

## v6.6.0 — 2026-09-09

### Features
- **Choosing a model tier above `opus` is now the user's call, not an agent's.** A new FOUNDATION §2 rule states it alongside the other approval gates: an agent raises `fable` as a possibility with one line on what the step would gain, then waits — it never sets `model: fable` in a shipped definition, and never spawns a subagent on it, on its own judgment. Approval covers the work it was granted for, not every later step; absent it the ceiling stays `opus`. `agents/_TEMPLATE.md` carries the mechanism (the tier in its model-per-role table and frontmatter enum) and points at §2. The gate exists because either an agent's frontmatter or a spawned subagent's `model` param can name the tier silently, spending on a choice the user never made.

## v6.5.1 — 2026-09-09

### Fixes
- **Generated docs are rebuilt by the forge you are committing with.** `regen_docs` and `forge-resync --resolve-conflicts` used to start `forge-gen-cli-reference` / `forge-gen-api-digest` by name, so on a machine with several forge checkouts another checkout's older generator could rewrite the doc while the step reported PASS. Both now launch the generator from the running installation (`python -m <module>`, via the new `forge_cli_argv` helper), and a name the running forge does not declare fails loudly instead of falling back to PATH.

## v6.5.0 — 2026-09-09

### Features
- **Agent and subagent time is now measured.** A new `log_agent_timing` Claude Code hook appends one JSON line per `SubagentStart`, `SubagentStop` and `PostToolUse` event to `code_health/agent_timing.jsonl` (per-workspace, gitignored; `FORGE_NO_AGENT_TIMING=1` switches it off). The new `forge-agent-profile` reporter turns that ledger — and, best-effort, the subagent transcripts it names — into per-agent-type wall and active time, the slowest runs, the costliest tools, loop suspects (one identical tool call repeated inside a single prompt) and `forge:precommit-fixer` runs past its three-run cap; `--agent-type`, `--since`, `--last`, `--json`, `--transcripts <dir>` for history predating the hook, and an append-only `agent_profile_history.log`. `/perf analyze` reads it as a fifth surface and `/report-to-forge` quotes it as evidence for an agent defect.
- **One ledger writer.** `telemetry_history.log`, `smart_test_history.log` and the new profile ledger are written and parsed by `forge.ledger` (`append_ledger_line` / `parse_ledger`); `smart_test_history.log` lines now use the same two-space field separator as the other ledgers.

## v6.4.0 — 2026-09-09

### Fixes
- **`forge:perf-optimizer` is an advisor with no `Write`/`Edit`.** It no longer edits the repo tree while benchmarking: every strategy is applied to a scratch copy under `/tmp/perf_<target>_src/` and the winner is delivered as a patch the main agent applies. The agent's contract is unchanged for callers — it always reverted its edits and left a clean tree — but the winner now arrives as a patch instead of a description. `forge-audit-agents` now checks advisor agents (`ADVISOR_AGENT_NAMES`) for mutating tools, so this cannot regress.
- **`install-forge-readme-badges` picks the CI workflow deterministically** — `ci.yml`/`ci.yaml` by name, else the workflow whose `on:` includes `pull_request`. With neither, the README's existing CI badge is kept and a warning logged instead of the badge being re-pointed at the alphabetically first workflow.
- **`forge-pr-squash-comment` and `forge-pr-wrapup` only retire their own comments.** Marker-carrying comments are matched by author against the `gh` login (`own_login`); a stranger's comment with the same marker is logged and left alone, and with no identifiable login nothing is deleted or collapsed. Both hooks' self-exclusion is anchored to the command position, so a raw `gh pr comment` merely mentioning the CLI name is no longer exempt.

## v6.3.0 — 2026-09-09

### Features
- **A stale forge install can no longer commit.** `env_sync` now also blocks when the editable install on `PATH` was built from a different clone or when the git hooks lag the installed package; the new `plugin_sync` step blocks (forge) or warns (consumers, `[tool.forge.plugin_sync].blocking`) when the cached Claude Code plugin is older than `.claude-plugin/plugin.json`, naming `/plugin update` + `/reload-plugins`. The version readers move to `forge.version_surfaces`, shared with `forge-doctor`. Forge's own tree gains tracked `.githooks/post-merge.d/` and `post-checkout.d/` extensions that re-run `./dev/setup.sh` on every merge and branch switch, plus a CLAUDE.md contributing rule (file freely; resolve only through triage → plan → sentinel) and a `[sentinel]` pickup/PR comment trail on issues.

## v6.2.0 — 2026-09-09

### Features
- **`forge-pr-wrapup` — the wrap-up comment is validated and posted mechanically.** `validate` refuses a wrap-up that narrates a clean check (a clean section is one line), carries more than one summary line, or exceeds 120 words plus 40 per findings section; `post` stamps the new wrap-up, collapses every earlier one into a `<details>` block (history kept, one live attestation visible), and keeps the squash comment newest. A new `block_raw_wrapup_post` hook refuses raw `gh` posts of `code_health/pr_wrapup.md`. Shared comment plumbing moved to `forge.gh_comments`.

## v6.1.0 — 2026-09-09

### Features
- **Generated-artifact merge conflicts resolve mechanically.** `forge-resync --resolve-conflicts` resolves a merge whose only conflicts are forge-generated artifacts (`docs/api-digest.md`, `docs/cli-reference.md`, `FOUNDATION.md`, `docs/architecture.dsl` when C4 is configured) by regenerating each from the merged tree, verifying with the generator's `--check`, and staging — refusing, touching nothing, when any other path conflicts. The generator table is `pr_delta.REGEN_COMMANDS`; `git_utils.unmerged_paths` is shared with `forge-rebump`. The new `warn_generated_conflicts` Claude Code hook names the command right after such a merge, and `/pr` Step 0.5, pr-manager, and FOUNDATION §6 state the rule: a generated file is never hand-merged.

## v6.0.0 — 2026-09-09

### Changes
- **BREAKING: `block_install_deps` now governs pixi by an allowlist.** `run`, `shell`, `install`, `list`, `info` and `tree` are permitted; every other pixi verb blocks, including ones pixi has yet to ship. Previously allowed verbs that now block: `lock` and `project … add` (both write the manifest or the lock), `exec` (materialises a temporary environment of arbitrary packages), plus `config`, `auth`, `clean`, `self-update`, `task` and anything unrecognised. Enumerating verbs to block kept missing them, so the short permitted set is named instead and the guard fails closed. A read-only verb caught by that default costs one `!`; drop `pixi` from `[tool.forge.hooks] block_install_deps` to exempt it entirely.
- **`<mgr> run … pip install` no longer needs the install verb adjacent to `run`.** `conda run -n base pip install x` and `pixi run --locked pip install x` — the latter being the exact form this hook's own advisory recommends — were allowed through; so was `python -m pip install` after any manager's `run`. All five managers are covered.
- **Compound-command syntax no longer hides an install from the guard.** Every rule now treats parentheses, braces, a leading `!` and the keywords `then`/`else`/`elif`/`do` as command boundaries, so `(pip install x)`, `{ pip install x; }`, `! pip install x`, `if true; then pip install x; fi` and `case v in x) pip install y;; esac` all block — as do the conda, uv, poetry, pipenv and `python -m pip` forms, and `(pixi run pip install x)`. Previously a single pair of parentheses defeated the whole hook, for every manager; the `--locked` advisory was silent inside one too. This predates the pixi feature and is the widest of the gaps closed here. The cost is more false positives on quoted prose containing those characters — the same trade the git-guard family already makes.
- **`uv tool install` and `uv python install` now block**, matching the existing `pixi global install` treatment; both install outside the project.

## v5.3.0 — 2026-09-09

### Features
- **FOUNDATION §18 "Cost Goals"** — two standing goals every consumer inherits. Cost already had machinery — the §8 test lifecycle, §17's depth-tier selection, the non-gating duration warning — but no stated goal those mechanisms serve. **Test economy**: a test's runtime is justified by what only it detects, so when a test is slow the question is what unique behaviour would go unchecked if it were shrunk — shrink inputs, never assertions. **Library performance**: hot paths are profiled rather than guessed, and a change shows a same-machine before/after.
- **Both are measured as ratios, not seconds**, because wall-clock durations are not comparable across machines: unique covered statements per second for a test (computable from a `coverage json --show-contexts` export, with parametrized variants collapsed to their base function first), and the same-machine before/after ratio `forge:perf-optimizer` already reports for a hot path. Neither carries a threshold to tune.
- **Enforcement is a review lens, never a gate** — no build fails on a duration. `forge:design-checker` gains a cost lens for diffs that add tests or touch a hot path, and `forge:test-advisor`'s necessity gate now asks what a test uniquely detects against what it costs every run.

## v5.2.1 — 2026-09-09

### Features
- **`forge-slow-tests-report --coverage-json` ranks tests by worth, not just by seconds** — given a `coverage json --show-contexts` export (record it with `pytest --cov-context=test`) it reports unique covered statements per second per test function, lowest first: a slow test whose coverage is entirely duplicated is a deletion candidate, while a slow test with unique coverage is kept and its inputs shrunk. Parametrized variants collapse to the base function before uniqueness is computed, phases and variants sum into one cost, and statements are scoped to `[tool.forge].source_dirs`.
- **A repo with no duration baseline no longer reports its whole suite as new-slow.** `--baseline` against a missing or malformed file now prints one skip line instead of an `(new)` entry for every test above the floor; a real but empty baseline still reports new-slow, which is correct. `/perf analyze` passes `--baseline` unconditionally, so this was that mode's default output in any repo without the file.

## v5.2.0 — 2026-09-08

### Features
- **`block_install_deps` now covers pixi** — `pixi add` / `remove` / `update` / `upgrade` / `global install` and the `pixi run pip install` wrapper are blocked, and `pixi` is a name the `[tool.forge.hooks] block_install_deps` list understands (a consumer repo could only narrow that list, never extend it).
- **pixi is scoped to its writes, not to the word "install".** `pixi run`, `pixi shell` and `pixi install` materialise a gitignored `.pixi/` from the committed lock — deterministic, per-checkout, no shared environment to damage — so they stay allowed and an agent can still run the test suite. A bare `pixi run` re-solves and rewrites the lock when the manifest moved, so the hook allows it with a one-line note recommending `--locked`; `pixi list` / `info` / `tree` join the read-only fast-path.

### Changes
- **Assembly under existing tags** — `forge-changelog release` / `release-pr` / `next-version` are tag-aware: a pending fragment already inside a `v*` tag's tree assembles under that tag's heading (dated when the tag was cut) and never bumps again; only unreleased fragments mint a version, and an all-released backlog mints nothing while syncing `plugin.json` to the latest tag. `git_utils` gains `v_tags` and `tag_commit_date`. The scheduled assembly workflow now prints `release-pr`'s error instead of exiting 2 silently.

## v5.1.0 — 2026-09-08

### Features
- **Stale wrap-ups are now noticed after posting** — `forge-pr-plan --freshness --pr N` reports whether a PR's newest posted `verified-at:` still names its head (`fresh: true|false|null`, `null` = skip), and the FOUNDATION §6 background PR monitor watches it as a fifth signal, alerting once per new head and never posting the refresh itself; `forge-emergency`'s repayment check reuses the same verdict.
- **A push that outdates the wrap-up is told so on the spot** — the new `warn_stale_wrapup` Claude Code hook runs the same freshness verdict after every agent `git push` and prints the refresh instruction; the create-time gate and this hook share one `wrapup_anchor.sh` predicate.

## v5.0.0 — 2026-09-08

### Changes
- **BREAKING: the squash-merge comment carries two fences** — the title in one, the 3-5 bullet body in the other, so each half is one copy into the matching field of GitHub's squash dialog with nothing to edit afterwards.
- **A posting run now forces the PR title to match the `--title` it posts.** GitHub prefills the dialog's title field from the PR title, so the two can no longer drift; a rejected title edit still posts the comment but exits non-zero. Repos should set `squash_merge_commit_title = PR_TITLE`, or a single-commit PR prefills that commit's subject instead.
- **BREAKING: `--patch` removed.** Rewriting the comment in place left it buried; a posting run now posts a fresh comment and deletes the ones it supersedes.
- **The squash comment is kept as the PR's newest comment.** `forge-pr-squash-comment --pr <N>` with no bullets re-posts it at the bottom (quiet no-op when it is already newest), and the new `keep_squash_comment_last` Claude Code hook runs that automatically after any command that comments on a PR — review-thread replies included.

## v4.1.1 — 2026-09-03

### Fixes
- **One-fragment-per-PR gate no longer blocks conflicted base merges** — a fragment now counts as branch-added only when it is both added since the fork point and absent from the base branch's tip tree, so the fragments a base merge brings in (pre-commit fires while `HEAD` is still the pre-merge commit) are never mistaken for the PR's own.

## v4.1.0 — 2026-09-03

### Features
- **Scheduled assembly PRs** — `forge-changelog release-pr` automates the fragments-mode assembly PR end to end (guard → branch `chore/assemble-vX.Y.Z` → assemble + manifest sync → commit → push → PR with in-body versioning-gate evidence), and the new `assemble-release` workflow runs it weekly (plus manual dispatch). Idempotent and race-tolerant: an open assembly PR or nothing pending is a quiet no-op. Merging the PR stays a human decision.

## v4.0.0 — 2026-09-03

### Changes
- **Tag-per-merge auto-tagging** — `forge-changelog auto-tag` (wired into the tag-release workflow) reads the last tag, takes the strongest semver level among the fragments merged since it (tag-tree membership marks consumption), bumps, and pushes the annotated tag — no commit to the base branch, no silent path: with `[tool.forge.release].auto = "merge"` every fragment-carrying merge is tagged the moment its CI passes; otherwise the job emits a loud pending-fragments warning. The fragment gate now also enforces one `changelog.d/` file per PR (extra bullets share it; strongest bump level wins). The version guard now accepts a manifest at or behind the latest tag in fragments mode (the manifest syncs at assembly PRs).
- **Dual-track machinery deleted** — forge is single-track only. Removed: `forge-check-main-tags` and `verify-forge-changelog-history` CLIs, the `/promote` skill, `forge-next-prep --promotion-status` / `--target` and the pending-promotion advisory, the `release_tag_guard` and `changelog_history` pre-commit steps, the era-gap (release-locked tree) pre-commit suppression, `[tool.forge].dev_branch` and `[tool.forge.promotion].hold_newest_minor` config keys, and the wrap-up hook's `release/vX.Y.Z` promotion self-exemption. The Claude hooks now protect `base_branch` only (default `main`). Consumers that set `dev_branch` must drop the key; everything else is unaffected.

## v3.42.0 — 2026-09-03

### Features
- **`forge-emergency` — one-shot deferred-verification bypass with a public ledger.** `start --reason` files a tier-1 ledger issue, then arms exactly ONE `wrapup-mode: emergency` publication (the wrap-up gate consumes the sentinel; TTL backstops an unused arm). Pre-commit and every safety hook stay fully enforced — only the reporter/wrap-up ceremony defers. Repayment after delivery: the PR's retroactive verification closes the ledger (`end`).

## v3.41.0 — 2026-09-03

### Features
- **Fragment-driven versioning — the assembler owns the release version.** In fragments mode, PRs stop bumping `plugin.json`: the manifest parks at the latest tag between releases (the rolling-next guard now accepts equality when every pending fragment is valid), and the bump intent lives only in each PR's conflict-free `changelog.d/` fragment. Two new `forge-changelog` subcommands close the loop: `next-version` prints the computed next release (latest tag + strongest pending bump level), and `release` assembles the changelog under that version, writes the manifest to it (single writer; skipped in manifest-less tag-versioned repos), and stages everything for an ordinary release PR — tag-on-merge cuts the tag. `forge-next-prep` surfaces a pending-fragment advisory so accumulating fragments prompt a release.
- **Action:** tag-versioned repos: your existing `forge-release --from-changelog` tagger needs no change — `release` writes the real heading it reads. But release cadence shifts from tag-per-merge to tag-per-release-PR, and any guard that fails your tagger while fragments are pending must be removed (it would fire on every ordinary merge).

## v3.40.1 — 2026-09-02

### Changes
- **forge is single-track now** — the dual-track dev/main model is retired: every PR targets `main`, every merge tags, and the `@dev` channel is deprecated (pin `@main`, or a tag for stability). Promotion machinery self-skips (`dev_branch == base_branch`) and will be deleted in a follow-up major. Patch, not major: no shipped capability changes — the `/next` skill's promotion phase was forge's own dogfood instruction (consumers substitute their own release step, and the underlying CLI advisory still fires for dual-track consumers).

## v3.40.0 — 2026-09-02

### Features
- **Changelog fragments end the shared-heading conflict grind.** Opt-in
  `[tool.forge.changelog].mode = "fragments"`: each PR ships one unique
  `changelog.d/<slug>.<type>.md` file (level-only `bump:` front-matter —
  version numbers are gate-rejected), so parallel PRs cannot conflict and
  the stranded-entries race cannot occur. New `forge-changelog` CLI
  (`check` = the fragment gate; `assemble --delete` = the single
  release-time writer that collates fragments into CHANGELOG.md and
  stages their deletion). The changelog gates become fragment gates in
  this mode; the release fingerprint tolerates fragment deletions on
  promotion branches. Forge dogfoods — this entry is the first fragment.
- **`forge-changelog restrand`** — mechanical repair for stranded changelog entries in shared-heading repos (no plugin manifest required): moves exactly the entries this branch added under released headings to the next open heading (`--bump patch|minor|major`, default patch), self-verifies against the gate's own detectors, stages, never commits. Stranded-gate messages and the `/pr` skill now route to it.
- **Manifest version schema check** — `verify-forge-manifest` now rejects a `plugin.json` `version` value that is not bare `X.Y.Z` semver (non-string, `v` prefix, suffixes, or JSON-escape payloads that smuggle injected keys past textual rewrites). Missing field stays legal; `marketplace.json` keeps plain-parse behavior.
- **`forge-rebump` CLI** — mechanically resolves the rolling-next `plugin.json` version-slot collision (and, in shared-heading changelog repos, the CHANGELOG stack) on a feature branch, mid-merge or after another PR's merge consumed the slot. Classifies the branch's own bump intent from its fork-point manifest delta, refuses loudly on unrelated conflicts, stages the result, never commits.

### Fixes
- **`regen_docs` stale-install advisory** — the pre-commit doc-regen step now WARNs (never blocks) when declared console scripts are absent from the install `docs/cli-reference.md` is regenerated from, instead of silently omitting new CLIs in non-interactive runs.

## v3.37.0 — 2026-09-01

### Features
- **Trivial PRs get a proportionate wrap-up — earned, never taken.**
  `forge-pr-plan` gains the `light-code` class: a diff under 50 lines
  that adds no files and touches no `src/` or high-blast-radius path
  skips the three reporters, and the wrap-up shrinks to a short form
  (`wrapup-mode: light` + the classifier's reasons). The escape is
  never agent discretion: `block_unverified_pr_create` re-runs the
  classifier at `gh pr create` and blocks fail-closed on any
  disagreement, missing classifier, or unresolvable base. Strict
  pre-commit still runs in full; file-adding diffs stay on the full
  path (the prior-art gate is independent).

## v3.36.0 — 2026-09-01

### Features
- **The performance loop closes: forge now reads the perf data it
  writes.** `forge-slow-tests-report` gains a committed duration
  baseline (`.forge-test-durations.json`, flat reviewable JSON):
  `--baseline` appends a WARN-shaped regression block (1.5x factor,
  1s floor — never a gate; wall-clock on shared runners is
  non-reproducible) and `--update-baseline` refreshes it deliberately
  in a dedicated chore(perf) PR. `forge-telemetry --history` renders
  the append-only run ledger as a trend table. `forge-smart-test` now
  also writes `code_health/pytest.log`, making the reporter's
  no-argument default true locally; forge's own CI runs the full
  suite with durations captured plus the reporter on every run. New
  opt-in `/perf` skill: analyze (readers + baseline compare, deep
  dives via `forge:perf-optimizer`), report (file findings as a
  `performance`-labeled issue), watch (re-check open performance
  issues against current data).

## v3.35.0 — 2026-09-01

### Features
- **Tests now have a lifecycle, and the depth model is safe by
  contract.** FOUNDATION §8 gains the behavior-vs-development test
  classes (`pytestmark = pytest.mark.development` at module level;
  unmarked = behavior, the permanent default) with an authoring
  necessity gate wired into `test-advisor`/`test-writer`. forge-smart-
  test gains four guarantees: non-Python changes it cannot map escalate
  to `full` (safe fallback, with a `nonpython_ignore` allowlist); the
  tracked `.forge-full-run` stamp forces a truly-all run at least every
  48h, restaged into the commit that earned it — governed by
  `cadence_mode`: `commit` (workstation fleet, the escalation above),
  `advisory` (warn only — never escalates; the note itself never gates), `external` (a
  scheduled CI job owns the cadence; warns at 2x the window as a
  broken-pipeline detector), with the classic CI-fleet schema —
  PR tiers + main-push full suite — documented with ready-made
  workflow snippets in the CI recipe; stale development files
  (30d untouched) are loudly lifecycle-skipped from ordinary full runs
  — never deleted, auto-re-included on touch, always executed by the
  cadence run; and a record-only depth-2 differential check plus
  wall/count/dev-fraction metrics append to
  `code_health/smart_test_history.log` per full run. Forge dogfoods
  with `precommit_depth = "2"`.

## v3.34.0 — 2026-09-01

### Features
- **forge-precommit times itself.** Every run wall-clocks each step
  (monotonic, a clock read per step — no added subprocess cost) and
  writes `code_health/precommit_timing.log`: one `<step> <elapsed>s
  <PASS|FAIL|SKIP|WARN>` line per step plus a total, newest run
  overwriting. The human output gains a quiet per-step elapsed and a
  one-line total; `--json` elements gain an additive `elapsed_s` field
  (the output stays a list — sum the field for the run total). No more
  hand-stopwatching `--only <step>` to find the slow check.

## v3.33.0 — 2026-09-01

### Docs
- **FOUNDATION §1 closes two ask-instead-of-check loopholes.** "Ask
  before acting on ambiguity" now requires that the ambiguity survive
  investigation — run the search or read that would settle it before
  asking, and when one reading is strongly favoured, take it and state
  the assumption in one line ("investigation outranks clarification").
  "Your own actions invalidate your reads" gains the no-action sibling:
  beliefs formed earlier in the same session (your own briefs and
  summaries, an issue's labels at read time) are snapshots that decay
  with nothing signalling it — re-verify against the live source before
  repeating them.

## v3.32.0 — 2026-09-01

### Features
- **Amending a pushed commit is now blocked at the cause.** New
  `block_amend_pushed_commit` Claude Code hook (no bypass): rejects
  `git commit --amend` whenever `HEAD` already exists on a
  remote-tracking ref — the single-commit form of a rebase, previously
  caught only when the resulting force-push hit its own wall, one step
  too late. Amending an unpushed commit stays allowed. FOUNDATION §2
  gains the matching "NEVER amend a pushed commit" rule, and
  `git-commit-push` the "never amend — always a new commit" invariant.

## v3.31.1 — 2026-09-01

### Docs
- **Test-suite lifecycle research report.** New
  `docs/proposals/test-lifecycle.md` (issue #396, which stays open):
  measured baseline (2,319 tests, 60.9 s, four tests over 1 s), cited
  prior art (test-impact selection, Google size taxonomy, extreme
  mutation, quarantine lanes, the delete-vs-de-brittle tension), and
  five proposals for decision — behavior/development classification,
  demote-then-delete retirement, per-test duration artifact, a
  three-metric compromise, selector guarantees. The profiling run also
  caught and fixed a stale `plugin-roster.toml` (missing the
  `report-to-forge` skill and the `git_anchor` hook), restoring a green
  suite on dev.
## v3.31.0 — 2026-09-01

### Features
- **The continuation ledger is bounded; done work clears in one week.**
  `forge-continuation-append` now rotates on every append (and via a
  new `--rotate` standalone mode): done activity entries older than
  `max_recent_age_days` (default 7) or beyond `max_recent_entries`
  (default 50) move verbatim to the append-only
  `.plan/CONTINUATION-archive.md` and collapse into per-day digest
  lines; entries referencing PRs/issues still named in the structured
  sections are pinned — undone work stays raw, no network needed.
  `/next` gains a continuation-hygiene step: the mechanical rotate plus
  a critical curation pass that deletes stale structured-section
  content (FOUNDATION §10 protects the file and the archive, not stale
  prose). Forge's own 506-line file dropped to ~100 on first rotation.

## v3.30.1 — 2026-08-31

### Fixes
- **The precommit-fixer can never run release actions, and the tag
  guard stops telling it to.** After an incident where the fixer
  "cured" a `release_tag_guard` failure by creating and pushing a
  release tag: the fixer's contract now forbids `forge-next-prep`,
  `git tag`, `git push`, `gh release`, and branch switches outright —
  including laundering them through a delegated Task — and the guard's
  failure message distinguishes the human-on-dev skipped-tag case from
  parallel-PR version stacking (cure: re-slot to latest-tag+1), ending
  with an explicit "AGENTS: report only" line. Root cause of the
  runtime gap was plugin staleness (cached v3.8.1 predating the #354
  allowlist hook) — enforcement tests now pin the allowlist's
  release-action denials.

## v3.30.0 — 2026-08-31

### Features
- **The stash dance is retired; dirty-tree base sync is now the sync
  ladder.** Research-backed (git docs + git source): `git stash -u`
  runs `git clean` internally and its untracked-restore path has a
  documented failure class, so FOUNDATION §2 now sanctions (1) a
  zero-risk conflict probe via `git merge-tree --write-tree`, (2) a
  plain merge when nothing overlaps, (3) a `wip-sync:` checkpoint
  commit (`FORGE_WIP_SYNC=1`, gate deferred, erased by the PR squash)
  when it does. `git merge --abort` is permitted post-checkpoint only.
  `forge-precommit` gains the wip-sync mode; `check_commit_format`
  blocks unpaired marker/message use both directions; and
  `block_git_destructive` now blocks untracked-including stash
  (`-u`/`-a`/long forms) while plain tracked-only stash verbs stay
  usable. Semver rationale (deliberate MINOR, not MAJOR): the
  recommended→blocked inversion binds **agents only** — humans keep
  every stash form via `! git ...` — and the old procedure was a
  workflow rule, not a programmatic surface consumers script against;
  no consumer action beyond reading the new §2 is required.

## v3.29.0 — 2026-08-31

### Features
- **PR wrap-ups report by exception.** A clean check is one PASS line;
  prose is reserved for findings and their dispositions (fixed in
  `<sha>` / deferred to `#N` / accepted with reason) — an all-green
  wrap-up collapses to a handful of lines instead of re-narrating every
  checker. Canonical rule in `agents/_TEMPLATE.md` beside the
  no-hard-wrap contract; `pr-manager`'s wrap-up sections and the three
  reporter agents point to it. Verbosity now scales with findings,
  never with the number of checks run.

## v3.28.0 — 2026-08-31

### Docs
- **Syncing a branch with its base no longer asks permission.** A base
  merge adds a merge commit and destroys nothing — the /pr skill's
  behind-but-clean case now merges and proceeds, and FOUNDATION §6
  states the care belongs in resolving conflicts (read both sides'
  intent; ask only when a side's purpose cannot be determined), not in
  deciding to merge. §6's "never auto-sync" is scoped explicitly to the
  background monitor — a read-only watcher must not mutate the branch
  it observes; "mutates history" language is reserved for §2's real
  bans (rebase, force-push, reset), which are untouched.

## v3.27.0 — 2026-08-28

### Docs
- **Agents must treat their own syncs as read-invalidation, and re-read
  when contradicted.** FOUNDATION §1 gains "Your own actions invalidate
  your reads": any tree-changing action demotes prior reads of affected
  files to hypotheses, and a user disputing a factual claim triggers a
  re-read of the artifact, never a firmer re-explanation — closing the
  stale-read-with-confidence trap where an agent defends a file it
  personally overwrote one step earlier.
- **The §3 PR-finalization chain now ends where the process ends.** The
  workflow-order enumeration gains its mandatory terminal step — the §6
  background PR monitor — so the chain readers navigate by is no longer
  a complete-looking list missing a required stage. Pointer only; §6
  stays canonical.

## v3.26.0 — 2026-08-28

### Features
- **Enumerated directory listings can be drift-checked exhaustively.**
  A `REPO_STRUCTURE.md` section heading ending `<!-- exhaustive -->`
  makes `verify-forge-repo-structure` compare its bullets against the
  directory both directions — an unlisted file (the class that silently
  left four hooks off the list) now fails the gate. Forge's own hooks
  section opts in; the four missing entries are restored.

### Fixes (folded from dev patches v3.25.1, v3.25.2)
- **PR wrap-up comments reflow properly on GitHub.** The wrap-up
  authoring contract (`pr-manager`, reporter template) now writes
  comment-destined markdown one line per paragraph — GitHub renders
  every newline in a comment as a hard break, so file-width wrapped
  prose posted as a narrow ragged column.
- **The git-guard anchor lives once, extended everywhere.** New sourced
  `claude-hooks/git_anchor.sh` replaces four verbatim copies; the
  extended anchor (git global-option tolerance) now also protects
  `block_force_push`, `block_git_rebase`, and `block_raw_git` — closing
  the live `git --no-pager push --force` / `git -c k=v rebase`
  bypasses. Force-flag detection is scoped to the matched `git push`
  invocation, ending the compound-command false-positive class, and
  matches `f` anywhere in a short-flag cluster (`-fu`/`-fq` block; a
  cluster-final-only match briefly regressed this in review and was
  fixed before merge). All four guards fail CLOSED when the shared
  anchor lib is missing or unreadable — a corrupted plugin cache blocks
  rather than silently disarming the family.

## v3.25.0 — 2026-08-28

### Features
- **Audit findings carry stable identities.** `Finding.key` — an
  optional per-audit key rendered as a `key=` line in every
  `code_health/audit_*.log` block — makes findings individually
  addressable across runs: dup groups key on their path-qualified
  member sets, dep cycles on their members and distance findings on
  their module, suppressions on `path|code|line-fingerprint`, orphans
  on `path|type|symbol`. Keys survive edits elsewhere in the file
  (never `path:line`), the prerequisite for any future
  accepted-findings baseline.

### Chore (folded from dev patch v3.24.1)
- **Duplicate smart-test control test removed.** The plain-`src/`
  "control" test was byte-identical to the depth-1 transitive test
  (same fixture, inputs, assertions); a pointer comment preserves the
  Shapes A/B narrative. Clears the audit-pack MEDIUM duplicate finding.

## v3.24.0 — 2026-08-28

### Features
- **New `/report-to-forge` skill.** Turns an observed defect in a
  shipped forge process (agent, skill, hook, step, CLI) into a filed
  upstream issue: versions captured mechanically via `forge-doctor`
  (skew flagged — it is often the bug), transient evidence quoted
  verbatim, consumer specifics redacted with explicit user
  confirmation before filing against the canonical upstream. Carries
  out FOUNDATION §12's "upstream issue against forge" policy, which
  previously had no mechanism.

## v3.23.0 — 2026-08-27

### Features
- **Telemetry runs stop overwriting each other and report true wall
  time.** `forge-telemetry --label <l>` (env `FORGE_TELEMETRY_LABEL`)
  suffixes the artifacts so a retry keeps the failed run's profile;
  `forge-smart-test --telemetry` labels each depth tier automatically;
  a new append-only `code_health/telemetry_history.log` records one
  summary line per run (timestamp, label, exit, wall, peak RSS). The
  sampler now wakes on child exit instead of the next tick, removing
  up to one `sample_interval` of added latency and the
  interval-quantized duration misreport.

## v3.22.0 — 2026-08-27

### Features
- **Consumer repos can enable the `agent_doc` step.** The
  `verify-forge-agent-doc` rosters now resolve names a consumer doc
  legitimately references: hooks under `.claude/hooks/` are scanned,
  forge's plugin skills and hooks ship as a packaged roster, installed
  `forge-scripts` console scripts back the CLI set, `/plugin:skill`
  qualifiers resolve on the bare name, and
  `[tool.forge.agent_doc].extra_clis/extra_hooks/extra_skills` cover
  anything else. Coverage requirements stay strictly repo-local — a
  consumer documents its own fleet, never forge's.

## v3.21.0 — 2026-08-27

### Features
- **Destructive git recovery verbs are now hook-blocked.** New
  `block_git_destructive` Claude hook (retires `block_git_reset_hard`,
  whose coverage it subsumes): blocks every `git reset` form, forced
  `git clean` (`-f`/`-d`/`-x`; dry runs allowed), literal
  `git checkout .` / `git restore .`, and `git stash drop`/`clear` —
  the #363 incident class where an agent escalates a recoverable
  mistake into unrecoverable deletion. FOUNDATION §2 gains the widened
  ban plus a stop-on-deviation rule: a blocked command is a signal to
  ask, never a prompt to reach the same effect another way.
- **Agents are told which hooks constrain them.** New canonical "Guard
  hooks" agent-doc section (`_TEMPLATE.md`; applied to
  `git-commit-push`, `pr-manager`, `precommit-fixer`): names the
  agent-scoped guards and the Edit-scoped hooks binding every agent,
  and requires presenting an exact diff — user applies — for
  hook-protected files like `ruff.toml`. `git-commit-push` also gains a
  staged-subset commit recipe; `precommit-fixer` must re-run affected
  tests after any code edit before reporting.

### Fixes
- **Released changelog sections are guarded against deletion.**
  `changelog_version` now flags entries removed from sections at or
  below the latest tag (previously only additions were rejected, so a
  deletion silently erased shipped history).
- **Generated docs no longer capture partial-commit tree states.**
  `regen_docs` skips regeneration when unstaged changes are present, so
  `api-digest.md`/`cli-reference.md` never record a worktree the commit
  does not contain.

### Fixes (folded from dev patch v3.20.1, curation repair)
- **Provenance gate-step names are now drift-checked.** The
  `doc_consistency` step verifies every `pr_delta.PROVENANCE_GATE_STEPS`
  name appears in each prose surface that hand-names the gates
  (`precommit.py`, the `/pr` skill, `forge-docs/configuration.md`) and
  flags stale `*_check` tokens in their provenance prose that the
  constant no longer contains.

## v3.20.0 — 2026-08-25

### Features
- **FOUNDATION's reference pages now ship to consumer repos.** A new
  root-level `forge-docs/` folder is the canonical, fully mirrored home
  of the pages FOUNDATION.md links to (`configuration.md`,
  `ci-recipe.md`, `smart-test.md` — moved out of `docs/`):
  `install-forge-claude-md` writes verbatim copies plus a never-edit
  README into every consumer repo, `--check` reports hand-edits and the
  next sync heals them, and a new `block_forge_docs_edits` hook blocks
  agent writes in the folder. FOUNDATION's links resolve identically in
  the forge repo and in every consumer checkout; the installer
  self-skips inside forge's own repo.

### Docs
- **FOUNDATION.md trimmed under its 40k-char budget** (49.2k → <40k) with
  every relocated rule landing in a durable home: the §17 smart-test depth
  model now lives in `docs/smart-test.md` and the docstring-enforcement
  layer table in `docs/configuration.md`, each behind a §12 pointer.
  Additions: §1 gains the absence-of-evidence rule (a negative probe only
  disproves what it could have proved); §2's branch-deletion bullet names
  the authoritative `gh api rules/branches/{branch}` + `rulesets` checks
  (a legacy `/protection` 404 never means "unprotected"); §11's plugin
  staleness recovery is hedged (agents/hooks reload via `/reload-plugins`;
  skills and monitors may need a session restart — trust the command's own
  output). No guard semantics changed.

## v3.19.0 — 2026-08-26

### Refactor
- **One bounded tag refresh everywhere.** The six inline `git fetch
  --tags` calls across the pre-commit changelog gate, `forge-release`,
  `forge-next-prep`, and `forge-check-main-tags` now share
  `git_utils.fetch_tags_best_effort`: every fetch is bounded (10s,
  stdin-less) and degrades to the local tag state with a logged note.
  Sites that previously could hang on a stalled remote or credential
  prompt (promotion status, the CI tag path, tag alignment, the release
  race-recheck) now time out instead; sites that failed silently now
  log the stale-tags note. The consolidation also makes every site
  fetch explicitly from `origin` — two previously relied on the
  checkout's default remote.

## v3.18.0 — 2026-08-26

### Features
- **An empty sentinel loop now surfaces what to plan next.** When
  `/sentinel` finds zero `plan-ready` candidates, it delegates one
  bounded, read-only screen to `issue-triage`'s `plan-readiness` mode
  before exiting: issues carrying a drafted-but-unvalidated plan
  comment are named first (one validation from executable), then the
  top needs-plan candidates as `/plan-issue` suggestions — written
  into the resume note and shown as the loop's parting output. No
  labels or issues are touched.

## v3.17.0 — 2026-08-26

### Features
- **Resource profiling for test and command runs.** New `forge-telemetry
  -- <cmd> ...` samples the wrapped command's process-tree RSS and host
  CPU on a configurable interval (`[tool.forge.telemetry]`), writing
  `code_health/telemetry.log` and — with matplotlib — a `telemetry.png`
  chart; `forge-smart-test --telemetry` wraps its pytest runs the same
  way. Ships as the opt-in `[telemetry]` extra (psutil + matplotlib):
  the CLI fails loudly without psutil, while the smart-test flag
  degrades to an unprofiled run. Default off everywhere — invocation is
  always explicit, and the child's exit code passes through unchanged.

## v3.16.0 — 2026-08-26

### Features
- **The agent-architecture doc's edges are now structurally verified.**
  `verify-forge-agent-doc` (the `agent_doc` pre-commit step) parses the
  doc's mermaid graphs and hard-fails when a skill→agent delegation
  wired in a `SKILL.md` has no matching edge, when an entry in the new
  `[tool.forge.agent_doc].guarded_by` map (agent → guard hooks) has no
  agent→hook edge, or when an edge endpoint resolves to no real
  agent/skill/hook/CLI (policy/person/orchestrator nodes exempt). Edge
  verbs stay hand-curated — checks match endpoints, never label text.
  The Layer-2 diff report also stops misclassifying shell shebangs as
  skill mentions and shell comments as hook edges.

## v3.15.0 — 2026-08-26

### Features
- **The `/pr` finalization-path decision is now a deterministic CLI.**
  New `forge-pr-plan --base <ref> [--pr <N>]` composes the existing
  `pr_delta` classifiers over the real diff and emits one JSON plan
  (`mode`: full / light-docs / light-regen / delta, plus the reporters
  to run, the `forge-precommit --only` scope, the reasons trail, and a
  `classified_at` HEAD stamp). The `/pr` skill's prose decision tree is
  replaced by one invocation + a mode table; `pr-manager` warns when a
  wrap-up posts at a different HEAD than the plan classified.
  `light-regen` stays eligibility-only — the provenance gates must
  still pass. The delta path degrades to `full` (with a stated reason)
  when `gh` or a `verified-at:` baseline is unavailable.

## v3.14.0 — 2026-08-26

### Features
- **The precommit-fixer's Bash contract is now hook-enforced.** New
  agent-scoped `block_fixer_recon` hook: when the calling agent is the
  precommit-fixer, any Bash command outside its allowlist
  (`forge-precommit`, the six step CLIs, `cd`, and targeted
  `pytest`/`python -m pytest` runs with explicit `::` node-ids) is
  denied — reconnaissance (git status/diff, tree searches, checksums)
  becomes impossible instead of merely forbidden prose. Other agents
  are unaffected. The agent doc gains a front-loaded FIRST-ACTION rule
  and the targeted-test exception, funded by same-file de-duplication.

## v3.13.0 — 2026-08-26

### Features
- **`git reset --hard` is now hook-blocked for agents.** New
  `block_git_reset_hard` Claude hook (no bypass; humans use
  `! git reset --hard ...`) covering `--hard` and `--merge` — both
  destroy uncommitted work, and an incident showed the ban needs
  enforcement, not just prose. FOUNDATION §2 gains the rule plus the
  sanctioned dirty-tree base sync (the stash dance, with its
  never-drop-the-stash failure protocol); the `git-commit-push` agent
  contract now says a blocked commit is reported, never cleared by
  discarding state; the changelog-gate docs explain that the check is
  branch-cumulative and merging base is the cure.

## v3.12.0 — 2026-08-26

### Features
- **`forge-upgrade` verifies the install actually matches the pin.** The
  installed build's recorded git revision (PEP 610 `direct_url.json`) is
  compared against the pyproject pin: phase 1 warns on a mismatch after
  rewriting, `--continue` refuses to regenerate managed artifacts from a
  stale install (naming the exact pip command), `--apply` re-checks
  after its own pip step, and `forge-doctor` reports the mismatch as a
  fourth version-skew advisory. Closes the silent-downgrade window when
  a branch pin becomes a tag pin and branch-only refresh wrappers stop
  covering it.
- **Action:** scripts that run `forge-upgrade --continue` unconditionally
  can now see exit 1 without bootstrap running — only when the installed
  build provably mismatches the pin, a state that previously regenerated
  artifacts silently from the stale build. The failure names the exact
  pip command to run. MINOR, not MAJOR: the new exit fires only on that
  already-broken state.

## v3.11.0 — 2026-08-25

### Features
- **The newest dev minor is held from promotion until its successor
  tags.** New forge-repo config gate `[tool.forge.promotion].hold_newest_minor`
  (default off — consumers unaffected): `forge-next-prep
  --promotion-status` withholds the newest dev minor with a visible
  "held back" line, and `forge-check-main-tags` refuses to relocate its
  tag. Relocating the newest minor used to leave `@dev` installs
  describing a stale, dirty version for release content; holding it
  until the next minor tags keeps `@dev` version derivation clean, at
  the accepted cost of `@main` trailing one minor. The minor-tag filter
  is now shared (`git_utils.minor_tags`) by both CLIs.

## v3.10.0 — 2026-08-18

### Features
- **The PR monitor contract names its signals.** FOUNDATION §6's
  background-monitor rule now enumerates the four watched signals —
  review comments, merged/closed, `mergeable == CONFLICTING`, and CI
  failure — with their actions. Conflicts are alert-only by design: a
  base-merge push re-triggers CI, so resolution stays a deliberate
  decision that weighs the running CI's state instead of an automatic
  sync.

## v3.9.0 — 2026-08-18

### ⚠️ Upgrade notes
- **`changelog_version` now refreshes tags in CI too.** A CI run that
  previously saw no tags (shallow checkout) silently skipped the
  tag-relative checks; the step now fetches tags best-effort in every
  context, so a previously-green check can turn red with no code change
  on your side. Give the job real tag visibility (`fetch-depth: 0`) and
  adopt the new required-check recipe in `docs/ci-recipe.md`
  "Stranded-changelog gate as a required PR check".

### Features
- **Stranded-changelog detection works as a live, re-evaluating PR
  gate.** `changelog_version` resolves the PR branch on detached CI
  `pull_request` checkouts (`GITHUB_HEAD_REF`) instead of silently
  skipping the stranded half, and always validates against the live
  latest tag with visible degradation notes. Paired with branch
  protection's "require branches to be up to date before merging"
  (job recipe in `docs/ci-recipe.md`), a stranding PR goes red before
  merge instead of blocking the post-merge tagger.
- **Resync PRs embed provenance-gate evidence in their bodies**, so
  regen-verified byte-check output travels with the PR for audit.

### Fixes
- **Every shipped skill is a typeable slash command.** All thirteen
  skills carry `user-invocable: true`; previously only `/next` and
  `/smart-test` did, and typing the rest failed with "Unknown command".

### Tooling
- **Regression test locks the skill slash-command contract** — a
  manifest-integrity test asserts the flag on every shipped skill, so a
  new skill can no longer ship silently untypeable.

## v3.8.0 — 2026-08-18

### Features
- **Plan-readiness pipeline: screened backlog → human-validated plans →
  autonomous execution.** `issue-triage` gains a `plan-readiness` mode
  (four-point verdict per open issue — actual / non-colliding / aligned /
  unblocked). New `/plan-issue` skill confirms scope, approach, edge
  cases, and versioning with the user, then records the validated plan
  as an `[issue-triage] plan-validated:` execution spec plus the new
  canonical `plan-ready` label. New `/sentinel` skill executes
  `plan-ready` issues through the standard workflow to a PR wrap-up —
  re-checking blockers at pickup, authenticating the spec author,
  freezing to a draft PR when a question needs the user, and never
  merging.
- **PR finalization monitors published PRs by default.** After the
  wrap-up posts, a background monitor per open PR watches review
  comments and merge state; merges trigger local cleanup and the
  `post-pr` triage pass.

## v3.7.0 — 2026-08-18

### Features
- **Resync PRs earn a regen-verified light finalization path.** When a PR's
  diff is exactly the `forge-resync` managed artifact set, `/pr` runs the
  provenance byte-check gates instead of the prose reporters — generated
  content is verified against the installed package, with the gate output
  embedded in the wrap-up as evidence. Any gate failure or hand-edit falls
  back to the full review round.

### Fixes
- **Agent docs enforce canonical section order.** `forge-audit-agents` flags
  a shipped agent doc whose sections drift from the `_TEMPLATE.md` order,
  and `git-commit-push` gained its canonical Output section.

## v3.6.0 — 2026-08-18

### Features
- **Layering audit can require every top-level package to be classified.**
  New opt-in `[tool.forge.layering].require_all_classified` gate: a
  top-level source package that appears in no layer becomes a blocking
  HIGH finding instead of silently escaping enforcement — the hazard when
  a refactor promotes code out of a dissolving umbrella package.
  Deliberate exceptions live on the visible `unclassified_allow` list
  (REVIEW findings; stale or redundant entries are flagged for cleanup),
  and malformed config fails loudly instead of no-opping.

## v3.5.0 — 2026-08-13

### ⚠️ Upgrade notes
- **Layering config validation is now strict.** A malformed layer value
  that previously matched nothing *silently* — e.g. `package = ["a", "b"]`,
  which stringified to a dead prefix — is now a HIGH config-error finding
  anchored at `pyproject.toml`. If the layering audit newly fails on
  config errors after upgrading, fix the layer tables; nothing about the
  passing-config contract changed.

### Features
- **Multi-package layers.** `[[tool.forge.layering.layer]]` accepts
  `packages = ["a", "b"]` for a domain spanning several top-level
  prefixes (exactly one of `package` / `packages` per layer). Composing
  *any* prefix satisfies a `composes_all_of` clause naming the layer;
  `exempt` bare names cover same-named children under every prefix. Also
  restores `forge:prior-art`'s layer-aware placement advice for
  multi-package consumers (#306).

### Fixes
- **Loud layering misconfiguration.** Non-string `name` / `package`,
  malformed `packages`, duplicate layer names (first definition wins),
  and both/neither package keys each yield a single HIGH config error; a
  layer matching **zero modules on disk** reports once and is skipped as
  a compose target instead of failing every child of every composing
  layer mid-restructure (#306).
- **Layering scan roots are source-only by default** — a test package
  mirroring a source namespace is no longer evaluated as a layer child
  (#297).
- **`TYPE_CHECKING`-only imports are no longer runtime edges** for the
  deps audit and layering closure; C4 diagrams and smart-test selection
  keep the annotation edges.
- **Audits honor the declared layout** — `[tool.forge].source_dirs` +
  `test_dirs` beat the broad built-in directory guess when no `--roots`
  is given.
- **Shipped skills invoke agents by canonical `forge:` names**, and the
  wrap-up gate self-exempts on provenance-verified `release/vX.Y.Z`
  branches (tree reproduces the tag modulo the curated CHANGELOG).

### Docs
- **Agent discipline hardened.** `precommit-fixer` treats a
  formatter-reverted Edit as STUCK after one occurrence (formatter-stable
  findings never converge by re-layout); `git-commit-push` may never
  author or modify file content via Bash — it commits the tree exactly
  as handed over. `pr-manager` doc trimmed back under budget (#305).

## v3.4.0 — 2026-08-11

### Features
- **`forge:prior-art` agent — the creation gate.** Runs BEFORE any new
  file or top-level symbol is written (new first row in FOUNDATION §3's
  delegation table) and answers the two questions that decide
  duplication: does this already exist, and where does it belong.
  Verdicts REUSE / EXTEND / NEW carry layer context (an un-importable
  "reuse" is called out; EXTEND — move the shared helper down a layer —
  is first-class). The refusal contract makes it auditable: no verdict
  without named queries, their results, and a hash of the digest read
  (`prior-art-searched:` header, checked by `forge-audit-agents` like
  `verified-at:`). `/pr` refuses to author a wrap-up for a file-adding
  diff without the block. `forge-gen-api-digest --symbol <regex>` is
  the agent's cheap live query surface. `design-checker`'s pre-write
  briefing sheds its existence/placement steps to a pointer.

## v3.3.0 — 2026-08-11

### Fixes
- **`changelog_version` no longer leaves stale branches stuck.** The
  check still blocks, but when it fails only because the latest tag
  lives on the base branch but not on
  the feature branch (the branch is merely behind — nothing staged is
  wrong), the failure now says so and names the one real cure: merge the
  base in (`git merge origin/<base>`, stash dance for a dirty tree, never
  rebase) — and states explicitly that hand-added headings and
  `[no-version]` will not work. `git_utils.is_ancestor` is the new shared
  reachability probe.
- **`precommit-fixer` cannot loop forever.** The agent's process is now
  hard-capped: three `forge-precommit` runs per invocation, individual
  step CLIs allowed once each only to refresh a single stale log,
  diagnosis exclusively from `code_health/*.log` (never ad-hoc command
  output), and a repeated finding set means stop-and-report via a
  dedicated `STUCK` block instead of another loop. It also no longer
  drives `git-commit-push` (the main agent does, off its report) and no
  longer auto-bumps dependency pins — advisories are reported with the
  suggested pin, and bumps ship in a dedicated `chore(deps)` PR per the
  new FOUNDATION §6 "Dependency bumps ship alone" rule.

## v3.2.0 — 2026-08-08

### Features
- **`forge-audit-layering` + opt-in `layering` pre-commit step.** Layer
  admission rules stop being prose: `[[tool.forge.layering.layer]]`
  declares a *positive* `composes_all_of` clause — every direct child of
  the layer's package must reach each named layer through its transitive
  internal-import closure ("must be built on X", which permission-only
  tools cannot express). Evaluated per direct child over the whole
  closure, not per module. The diff is the baseline: pre-existing
  violations report LOW and never block; a violation in an added/renamed
  module is HIGH and fails the step — the gate fires on exactly the
  commit that decides placement. Exemptions are per-child and rendered
  visibly. Joins `forge-audit-all` and design-checker's recipes
  (Recipe 7); `under_module_prefix` is now the one shared prefix matcher
  (`gen_c4` imports it), and `git_utils.added_or_moved_files` is the
  narrow added/renamed companion to `get_modified_files`. Forge adopts
  the gate itself: audit scripts must compose `audit.common`,
  smart-test's graph-facing children must compose `forge.import_graph`.

### Fixes
- **Audit logs cannot be forged by untrusted content.** `Finding.render()`
  now control-character-escapes path, message, and evidence
  (`sanitize_log_text`) before writing `code_health/audit_*.log` — a git
  filename or config-supplied string (e.g. a layer name) containing a
  newline or ANSI escape can no longer inject a spoofed finding line into
  logs agents treat as trusted ground truth. All audit scripts inherit
  the fix; malformed `composes_all_of`/`exempt` values also fail with a
  clear config error instead of char-splitting.

## v3.1.0 — 2026-08-07

### Features
- **`design-checker` pre-write briefing asks where new code belongs.** The
  API-digest step now asks two questions — *does this already exist* and
  *where does it belong* (nearest-relative modules by digest path,
  domain-token grep, catch-all-package smell, C4 model consult when
  present) — and the briefing gains a "Where this belongs" section.
  FOUNDATION §1 adds the matching red flags: creating a new module when an
  existing one is the natural home, and adopting an issue's suggested
  name/path as a directive instead of a hypothesis.
- **`/memory-audit` skill.** Reconciles the agent's persistent memory
  against the repo's rule surface — contradictions, duplicates of shipped
  rules, stale references — report-first, confirm-first. Pairs with the new
  FOUNDATION §12 rule that process feedback ships into the rule surface
  (consumer `CLAUDE.md`, skills, or an upstream forge issue), never into
  private agent memory.
- **Verification starts itself.** FOUNDATION §6 and the `/commit` + `/pr`
  skills now state that finalization reviews launch automatically the
  moment a branch's implementation commits are done — an agent must not
  idle at "ready to finalize?" with verification unrun.
- **Wrap-up before PR — hook-enforced.** The wrap-up + squash message are
  authored *before* the PR exists (`/pr` Step 3.92 writes
  `code_health/pr_wrapup.md`, first line `verified-at: <HEAD>`); the new
  `block_unverified_pr_create` hook blocks `gh pr create` unless that file
  names the current `HEAD`, so a tree cannot be published with its
  verification record stale or skipped. Posting still happens after
  creation — only the authoring moves earlier. Skippable on explicit user
  request (`FORGE_SKIP_WRAPUP_GATE=1`).

### Fixes
- **`forge-audit-dup --scope changed` finds prior art.** Changed scope
  previously compared changed units only against each other, so an existing
  twin in an unchanged file was invisible. It now indexes the full tree and
  filters findings to those involving a changed-file unit; changed files
  outside the index roots are indexed too, and the covered-set is computed
  from all exact groups so changed-scope findings stay a strict subset of
  full-scope findings. The function-granularity limitation (inline blocks
  are invisible) is now documented.

## v3.0.0 — 2026-08-07

### ⚠️ Upgrade notes
- **Skill renamed: `review` → `pr-comments`.** Claude Code ships a
  built-in `/review` that wins the bare invocation, making
  `forge:review` unreachable — and repo-level documentation cannot
  rebind it. Invoke `/forge:pr-comments` for handle-review-feedback;
  update any consumer `CLAUDE.md` binding table or runbook naming
  `forge:review`. FOUNDATION §16 now forbids shipped names colliding
  with Claude Code built-ins.
- **`forge-audit-agents` now audits consumer repos.** Discovery scans
  `agents/` AND `.claude/agents/` (previously forge's own layout only,
  so consumers permanently saw "0 findings"). Consumers will see real
  findings on first run — the step is non-blocking by design (reports
  only, exit 0). `--roots` is now honored; consumer reporter agents
  can be classified via `[tool.forge.audit_agents].reporter_agents` /
  `reporter_with_artifact_agents` (additive to the shipped lists).

### Features
- **`/pr` offers the `code-review` built-in as a second opinion.**
  Prompt-then-consume: the skill prints the command while forge's
  reporters run (user-triggered and billed — confirm-first, never a
  soft blocker, self-skips non-interactive runs and delta mode);
  pasted findings enter the fix pass under an explicit triage contract
  (advisory, per-finding disposition, verify-before-acting,
  deterministic gates win).
- **`block_claude_attribution.sh` catches newer credit phrasings.** The
  hook gained hand-tuned alternatives for `ai-generated`, `assisted by
  ai`, and the vendor-credit phrases the Python validator already
  rejected — previously a raw `git commit -m "ai-generated fix"` passed
  the hook. The hook stays deliberately narrower than the Python phrase
  list (tuned for raw commit-message noise; benign prose like
  "generated with care" still passes).
- **PR finalization is verification-first and never waits on CI.**
  FOUNDATION §6 gains a "PR finalization" policy: reporters + the strict
  pre-commit pass run against the local tree *before* the PR is
  published (draft escape hatch for early visibility), and the wrap-up
  posts as soon as checks finish, stating plainly when CI is still
  running. `/pr` restructured to match (deferred PR creation, git-only
  base-sync variant, publish step). The shipped CI recipe now skips
  draft PRs and triggers on `ready_for_review`.
- **PR descriptions lead with a plain-English `Summary`.** FOUNDATION §6
  now requires the lead section be written for the reader who uses the
  product, not the codebase — consequence first, no internals, and a
  plain statement when results stop being comparable across the change.

### Refactor
- **`config.read_tool_forge_section`** — the one `[tool.forge.<section>]`
  reader; eleven hand-rolled lookup sites across `precommit`,
  `pr_delta`, `doctor`, `install_readme_badges`, `verify_agent_doc`,
  `verify_test_naming`, `smart_test`, and `config` itself now route
  through it.

## v2.30.0 — 2026-08-05

### Features
- **`/pr` prints a terminal run summary before delegating to
  `pr-manager`.** Subagent reports never reach the user's terminal, so
  the first human-readable account of a finalization previously
  appeared only on the PR page. The new pre-delegation step summarizes
  the run — changes, branch commits, per-finding disposition,
  deferrals — at the last point where finalization can be redirected
  cheaply. `pr-manager`'s doc now states its report is
  orchestrator-facing and must be relayed to be seen.
- **`/next` resumes a `Requires:`-linked sequence after a merge.** A
  new phase scans the recent merge window for closed issues and
  proposes the single open issue whose `Requires:` line they satisfy
  (confirm-first, never auto-selected; issue numbers validated as bare
  integers — PR bodies are untrusted). Task-selection bypasses are now
  one ordered precedence rule: explicit issue argument > user-named
  carry-over > inferred successor; the explicit-argument path also
  stops detouring through `recommend-next`.

### Fixes
- **`forge-resync` works end-to-end on fresh CI runners and gated
  consumers.** Its commit now routes through the git-write layer's
  identity seam (`git_utils.create_commit`, the commit twin of
  `create_annotated_tag`), so identity-less runners no longer die with
  exit 128; and its branch/commit carry the `no-version` token and
  `[no-version]` marker (public `forge.changelog` constants, regex
  derived from the same spelling), so the `changelog_updated` gate no
  longer blocks the resync commit it ships.
- **`forge-pr-squash-comment` no longer rejects messages naming
  `CLAUDE.md` / `.claude/` paths.** Attribution screening is now
  phrase-based (`co-authored-by:`, `generated with`, `with claude
  code`, …) plus a bare-vendor-token backstop that exempts
  path/filename-shaped tokens — the files forge itself mandates can be
  cited while a bare "thanks Claude" credit still fails.
- **Promotion merge commits pass pre-commit without human bypass.**
  Staged catch-up promotions ran today's toolchain against a
  release-locked historical tree — unfixable by design (the release
  fingerprint forbids content changes), previously concluded by a human
  `--no-verify`. `forge-precommit` now detects the promotion-merge
  context (mid-merge on `release/vX.Y.Z` with the staged tree
  reproducing the tag's release fingerprint) and skips tree-content
  steps; CHANGELOG/versioning guards still run, and any divergence
  beyond `CHANGELOG.md` disengages the suppression so a poisoned tree
  fails loud.

## v2.29.0 — 2026-08-04

### Features
- **"Fix the interface, don't wrap it" — new FOUNDATION §7 principle.**
  When a change can be made either by altering an existing interface or
  by layering a wrapper that compensates for it, alter the interface —
  the break's cost is bounded and visible in the diff; the layer's cost
  hides in the interface that stays wrong. Layer only when the interface
  is genuinely outside your control (§16's shipped-plugin extension case
  is the sanctioned exception, cross-referenced both ways). Enforced by
  a new `design-checker` "wrapper justification" judgment check
  (construct-and-delegate signals; author must justify the layer) and a
  §1 read-before-proposing red flag. Forge's `_FORGE_GITHUB_REPO`
  carve-out relocated from FOUNDATION §2 to forge's own CLAUDE.md
  (forge-specific, not consumer baseline).

### Fixes
- **Deferred changelog mode warns when its guarantee is void.** With
  `[tool.forge.changelog]` `precommit_enforce = false` AND
  `blocking = false`, CI's deferred check degrades to a WARN and the
  red-until-wrap-up guarantee silently stops holding; both the local
  skip notice and the CI failure output now carry an explicit ⚠️ caveat
  pointing at `blocking = true`.
- **`_tag_exists` pins its tag argument behind `--`** — the same
  argument-injection hardening `create_annotated_tag` received; a
  dash-prefixed value can never parse as a `git tag --list` option.

## v2.28.0 — 2026-08-02

### ⚠️ Upgrade notes
- **Diff-scoped checks now compare against `origin/<base_branch>` first.**
  Every diff-base resolution (ruff / docstring / test-naming /
  changelog-updated diff scope, the `[no-version]` commit-tag scan, the
  `changelog_version` stranded-entries check, smart-test change detection)
  now prefers the remote-tracking `origin/<base_branch>` — the ref a PR
  actually merges into — falling back to the local `<base_branch>` only
  when the remote ref is absent (offline / no remote). Previously most
  checks tried the local base first, so a local base branch behind origin
  produced false positives (already-merged commits reported as
  branch-added — e.g. `changelog_version` flagging "stranded" entries on
  an untouched `CHANGELOG.md`). No action needed beyond `forge-upgrade`;
  if a check's diff scope changes for you, your local base was stale.

### Features
- **Docs-only light finalization path for `/pr`.** A PR whose diff is
  entirely docs-shaped (extension-anchored `*.md` / `*.rst` / `*.txt` —
  extendable via `[tool.forge.pr].docs_only_globs`, additive) now skips the
  design/security reporter round and the strict whole-tree pre-commit,
  running only path-relevant gates plus `docs-types-checker` — a
  one-line changelog PR finalizes in seconds, not minutes. Doc-shaped
  files under shipped-behavior paths never qualify, and matching is
  extension-anchored + case-folded (security review: a directory glob
  would have let `docs/evil.py` take the light path, and case-varied
  paths collide with real directories on case-insensitive filesystems).
  `skills/`, `.claude-plugin/`, `.claude/`, and `.github/workflows/`
  joined `HIGH_BLAST_RADIUS_PATHS`, closing pre-existing delta-mode
  gaps.
- **Deferred changelog timing — `[tool.forge.changelog].precommit_enforce`.**
  Default `true` keeps today's behavior (the `changelog_updated` gate
  fires at every local commit). Set `false` for deferred mode: local
  commits — human or agent — self-skip the gate (no mid-PR changelog
  merge conflicts), CI keeps failing with an expected-until-wrap-up
  message, and the `/pr` wrap-up authors the missing bullet
  (mandatory, not skip-when-absent) to flip CI green before merge.
  Orthogonal to `blocking` (timing vs severity). Declared in
  `forge-config --list`; chain documented in `docs/consumer-release.md`.

### Fixes
- **CI skips Dependabot PRs.** Dependabot bumps workflow SHAs but cannot
  author the rolling-next `plugin.json` bump the `plugin_version` gate
  demands, so the CI job could never pass on its PRs; the job now skips
  when Dependabot authors the PR (a skipped required check still
  satisfies branch protection — human review is the gate on deps PRs).
- **git-family hook anchors close subshell + flagged-wrapper gaps.** The
  shared `GIT_ANCHOR` in `block_raw_git` / `block_force_push` /
  `block_git_rebase` missed a bare subshell wrapper (`(git push
  --force)`) and any flag between wrapper and verb (`sudo -n git
  rebase`); the separator class now includes `(` and the wrapper run
  tolerates flag tokens — the same two fixes the continuation-delete
  hook received, keeping the three anchors byte-identical.
- **`block_continuation_delete` hook no longer blocks sibling `.plan/` files.**
  The hook matched `rm`/`unlink` anywhere in the command text and any
  `.plan`-prefixed path — blocking deletion of `.plan/weekly_summary_*.md`,
  commands merely quoting such text (issue bodies), and interpreter
  one-liners on sibling files. It now requires the delete in command
  position (family anchor idiom, plus `xargs` kept deliberately — piped
  deletion was covered before and deletion is irreversible) and a target
  that is `CONTINUATION.md` itself or the `.plan` directory as a whole.
- **Stranded-entries detection no longer false-flags valid restrands.**
  Git renders "insert a new heading above byte-identical entries" as a
  heading rename plus a re-insert of the released heading lower down, so
  the raw diff-line attribution flagged the exact fix-forward the
  stranded error prescribes. `stranded_added_versions` now compares
  heading→content **membership** between the base/tag side and HEAD
  (signature changed to `(old_text, new_text, latest_tag)`; both the
  `changelog_version` step and `forge-release` fetch the old side via
  `git show`). Reorders inside a released section also stop flagging;
  a byte-identical duplicate bullet added post-release is the narrow
  accepted false negative.
- **`forge-release --from-changelog` flags stranded changelog entries.**
  The idempotent no-op ("top heading already tagged → exit 0") also
  covered the failure chain where a failed/raced tag-cut left later PRs
  appending entries under an already-released heading — their commits
  shipped untagged (`X.Y.Z.devN`) while CI stayed green. The no-op now
  classifies `CHANGELOG.md` contents against the released tag (via the
  same detector as the `changelog_version` step) and exits 1 with a
  fix-forward message; no-version merges (which never touch the
  changelog) still rest at exit 0.
- **Annotated tags no longer fail on identity-less CI runners.** All
  three tag-cutting CLIs (`forge-release`, `forge-next-prep --tag`,
  `forge-check-main-tags --fix`) died with git exit 128 ("unable to
  auto-detect email address") on a fresh runner, hidden until the first
  merge that actually bumps a version. One shared
  `forge.git_utils.create_annotated_tag` seam now probes
  `git var GIT_COMMITTER_IDENT` and injects a `forge-release` fallback
  identity only when git has none — a configured identity always wins.
- **`run_git` surfaces git's stderr on failure.** A failing git call
  previously raised a bare `CalledProcessError` ("exit status 128") with
  git's actual message captured but never logged; every git failure in
  every forge CLI now logs `git <args> failed (exit <n>): <stderr>`
  before raising (suppressible per call via `log_errors=False` for
  tolerated failures like a raced tag push, where the caller owns the
  messaging).
- **Every missing-dependency hint now works from consumer repos.** The
  remaining `pip install -e ".[dev]"` hints (`require_cli`, the
  post-merge/post-checkout hook helper) only worked from a forge
  checkout; they now name consumer-valid commands via
  `forge.git_utils.missing_dependency_hint` / `forge_install_command`
  (relocated from `forge.audit.common`). `require_cli` gained per-site
  precision: `pyrefly` → `forge-scripts[typecheck]`, `pytest` →
  `forge-scripts[test]`, `gh` → GitHub CLI install link (a pip hint
  never installed `gh`). Also fixes the v2.27.4 vulture hint, which
  pointed at the `[audit]` extra that no longer contains vulture.
- **`forge-audit-orphans` runs on a default install.** `vulture` moved
  from the `[audit]` extra into core dependencies — the design-checker
  Full Review mandates the orphans recipe, but a bare
  `pip install forge-scripts` couldn't run it (hard failure on the
  missing import). `jsonschema`/`PyYAML` stay in `[audit]`:
  `forge-audit-data` degrades to a visible LOW finding without them.
- **Missing-optional-dependency hints now work from consumer repos.**
  The audit-pack hints said `pip install -e ".[audit]"`, which only
  works from a forge checkout; they now name
  `pip install "forge-scripts[audit]"` via a shared
  `forge.audit.common.missing_dependency_hint` helper (single source of
  truth so the editable form can't come back).
- **`no-version` branch token and `changelog_updated` gate now live in CI.**
  Branch-name resolution read only `git branch --show-current`, which is
  empty on a CI `pull_request` checkout (detached `refs/pull/N/merge`) —
  so the `no-version` branch-token opt-out never fired in CI, and the
  `changelog_updated` step's per-PR guard skipped the whole gate there.
  New `forge.git_utils.resolve_current_branch` (single resolver, used by
  both `forge.changelog.wants_no_version` and the step guard) falls back
  to `GITHUB_HEAD_REF` (the `pull_request` env var carrying the real PR
  source branch) when `--show-current` is empty; a non-empty local
  branch name still wins first, so local behavior is unchanged.
- **Origin-first diff-base resolution, single source of truth.** The four
  independent local-first "resolve the base ref" loops
  (`get_modified_files`, the changelog no-version scan, the
  stranded-entries merge-base, smart-test) collapsed into one canonical
  `forge.git_utils.resolve_base_branch_ref` (+ `merge_base_with_head`),
  origin-first with local fallback and flag-injection guard (a
  `-`-prefixed `base_branch` is rejected everywhere, closing the gap in
  `get_modified_files`).
- **`changelog_version` no longer flags base-sync merges as stranded.**
  During an in-progress `git merge origin/<base>` (MERGE_HEAD present),
  HEAD still predates the merge, so the merge-base is the stale fork
  point and every CHANGELOG bullet the merge brings in from the base
  diffed as branch-added — falsely "stranded", blocking the merge
  commit's pre-commit hook. The stranded-entries diff is now suppressed
  mid-merge (structural heading checks still run); new
  `forge.git_utils.merge_in_progress` resolves `MERGE_HEAD` via
  `git rev-parse --git-path`, so linked worktrees work.

## v2.27.0 — 2026-08-02

Adds `forge-resync` and the changelog **Action:** marker convention —
three consumer actions below.

### Features

- **`forge-resync` CLI + pin discovery** (#228): detect and reconcile a
  consumer repo whose forge pin lags the latest release — discovers the
  pin across install surfaces and drives the update; wired into the
  upgrade flow and CI recipe.
  - **Action:** adopt `forge-resync` in your scheduled upgrade workflow
    (or run it once) so pin drift is surfaced instead of silent — see
    `docs/ci-recipe.md`.
- **Changelog `**Action:**` marker convention** (#228): release entries
  flag each consumer-required step with an `**Action:**` line;
  `forge.changelog.action_items` parses them and `forge-upgrade`
  surfaces pending actions forward-only.
  - **Action:** when authoring your own repo's release entries, mark
    consumer-required steps with `**Action:**` lines so tooling can
    extract them.
- **No-version opt-out is the explicit escape** for the per-PR changelog
  gate: a change that genuinely deserves no version skips
  `changelog_updated` via `NO_VERSION=1` (local), a delimited
  `no-version` branch token, or a `[no-version]` commit tag (the two
  CI-durable forms).
  - **Action:** repos using the opt-in changelog gates — teach
    contributors the opt-out signals; anything else now requires a
    changelog bullet in the same PR.

### Tooling

- **All GitHub Actions SHA-pinned across workflows** (#227): supply-chain
  hardening — every `uses:` pinned to a full commit SHA with a version
  comment.

## v2.26.0 — 2026-08-02

Tooling — forge adopts ruff 0.16 under `select = ["ALL"]`; consumer
repos with the same strict baseline must mirror two config additions
when the pin reaches them.

### ⚠️ Upgrade notes

- **ruff 0.16 under `select = ["ALL"]` activates newly stable rules**
  (#226). Mirror forge's `ruff.toml` additions in your own strict-config
  repo: add `CPY001` to the baseline ignores (per-file copyright headers
  — a repo-level `LICENSE` is the copyright policy), and add
  `exclude = ["*.md"]` under `[format]` unless you want ruff formatting
  Markdown code blocks. Repos not on `select = ["ALL"]` are unaffected.

### Tooling

- **ruff pinned `>=0.16,<0.17`** (#226): cap-and-triage cadence — every
  newly stable rule triaged on adoption, never an unbounded pin.

### Docs / Tests

- **Verification sub-agents are report-only** (#225): the reporter
  contract (no commits/pushes/PR comments from checker agents) stated in
  the agent docs.
- **Branching guidance softened** (#223): FOUNDATION §6 always-branch
  rule scoped to fresh tasks from a clean state; mid-branch new requests
  get confirm-don't-reflex-split guidance.
- **End-to-end consumer release fixture** (#222): `forge-release` e2e
  test against a real single-track repo fixture.

## v2.25.0 — 2026-08-02

Additive — single-track consumer repos gain a CI tag-on-merge release
mode. No consumer action required.

### Features

- **`forge-release --from-changelog` CI mode + tag-on-merge recipe**
  (#220): cut exactly the version the `CHANGELOG.md` top heading
  declares — idempotent (already tagged → exit 0) so a merge-event CI
  job and a manual cut race safely; under CI the on-branch guard becomes
  a `HEAD == origin/<base>` tip check (merge-event checkouts are
  detached). `docs/ci-recipe.md` ships the matching `tag-release`
  workflow recipe.

### Docs

- **Shared semver decision procedure** (#218):
  `docs/consumer-release.md` "Choosing the bump" — the
  new-capability-vs-new-option axis, stated generically so forge's own
  manifest bumps and consumer `forge-release --bump` choices follow one
  rule.

## v2.24.0 — 2026-07-28

Additive — changelog hygiene becomes enforceable (opt-in pre-commit steps
plus a canonical consumer convention), and `forge-doctor` learns to spot
version skew across install surfaces. No consumer action required: the new
steps are opt-in; everything else is docs/skill guidance and hardening.

### Features

- **Opt-in `changelog_version` + `changelog_updated` pre-commit steps**
  (#215): verify a repo's `CHANGELOG.md` stays well-formed (heading
  validity, strictly-decreasing versions, latest-tag entry present) and
  current (user-facing changes update it on their own branch), enabled via
  `[tool.forge.precommit] enable`. Ships the pure detection helpers in
  `forge.changelog` plus fixes for stale local tags, the
  stranded-changelog race, and a hardcoded `main` in diff scoping.
- **`forge-doctor` version-skew check** (#199): detects drift across
  forge's three independently-updated install surfaces — the pip package,
  the git-hook sidecar, and the cached Claude Code plugin — replacing the
  easy-to-miss hook-time warning that was blind to the plugin surface.

### Fixes

- **Path-traversal guard on `forge-doctor --plugin-name`** (#201): the
  flag is now validated as a bare plugin identifier before being joined
  under `~/.claude/plugins/cache`, so crafted values can no longer point
  plugin reads at arbitrary directories.
- **`/next` tag ceremony fenced by repo class** (#213): the skill now
  branches on repo class first and a runtime guard makes
  `forge-next-prep --tag` warn-and-skip on single-track, manifest-less
  repos instead of prescribing forge's rolling-next cadence to everyone.

### Docs

- **Canonical consumer changelog + release convention** (#210):
  `docs/consumer-release.md` gains the single-track "Changelog convention"
  — dated `## vX.Y.Z — YYYY-MM-DD` headings with
  `Added`/`Changed`/`Fixed`/`Removed` groups and no `Unreleased` section.
- **`/pr` docs-update step adds a CHANGELOG bullet** (#211): PRs with
  user-facing effect update the changelog on their own branch as part of
  finalization, never batched at release time.

## v2.23.0 — 2026-07-22

Additive and internal — a unified engine for change-scoped (diff) file
selection across the pre-commit steps, plus an opt-in drift gate for the
api-digest doc. No consumer action required: the new gate is off by
default, the new typecheck scope is opt-in config, and the diff-selection
changes are internal correctness improvements.

### Features

- **Diff scope for the `typecheck` step** (#183): pyrefly can now run over
  only the files a change set touches, via `[tool.forge.precommit]`
  `scope` / `scope_overrides.typecheck = "diff"` — the same knob the
  `ruff` / `docstring_verification` / `test_naming_check` steps already
  honor. Default stays whole-tree.
- **Opt-in blocking drift gate for `docs/api-digest.md`** (#197): a new
  `api_digest_check` pre-commit step (`forge-gen-api-digest --check`),
  enabled via `[tool.forge.precommit] enable`, refuses a commit on a stale
  digest — mirroring the `c4` gate. Off by default (the digest changes on
  nearly every PR); the non-blocking `regen_docs` auto-writer stays the
  always-on baseline.

### Fixes

- **`test_naming_check` diff scope now honors `[tool.forge].test_dirs`**
  (#195): the diff branch hardcoded `test/`,`tests/`, so a repo with custom
  test roots got an empty diff-scoped set. Both scopes now resolve the same
  configured roots.
- **Repo-containment guard on diff-scoped selection** (#196): every
  diff-scoped step now drops any modified-file path resolving outside the
  repo root before handing it to a tool (previously only `ruff` had this,
  via its argv guard). Deleted-in-diff files are likewise dropped uniformly.

### Refactor

- **Unified diff-scope file selection** (#189, #192): the per-step
  hand-rolled `get_modified_files` recipes collapse into one
  `forge.config.select_diff_files` choke point, so root-restriction,
  exclude-globbing, deletion-dropping, and repo-containment are decided in
  one place with per-step knobs instead of drifting across four call sites.

### Docs

- **Step-invocation architecture rule** (#188): new
  `docs/step-invocation.md` codifies when a pre-commit step ships its own
  CLI vs. invokes a tool directly (`forge-precommit --only <step>` is the
  single standard entry point), with the direct-invocation invariants.

## v2.22.0 — 2026-07-15

Additive — forge's release-tagging primitives become reusable by consumer
repos. Single-track, tag-versioned (setuptools-scm) repos get a first-class
release CLI instead of reimplementing forge's flow; nothing changes for
manifest-versioned or dual-track repos.

### Features
- **`forge-release` — single-track release orchestrator.** For repos whose
  version derives from `v*` tags (setuptools-scm, no
  `.claude-plugin/plugin.json`): guards clean tree + on `base_branch` +
  single-track model + CHANGELOG entry present, then computes the next tag
  (`--bump major|minor|patch` off the latest `v*` tag) and cuts an annotated
  tag + push. `--dry-run` previews. Refuses dual-track and manifest-versioned
  repos, pointing at their flows.
- **Public release primitives.** New `forge.changelog` module
  (`release_headings`, `changelog_lacks_entry` — promoted from private
  helpers in `next_prep` / `verify_changelog_history`) and
  `forge.git_utils.next_version` (pure semver bump). Together with
  `latest_v_tag`, `parse_semver`, `run_git`, `configure_cli_logging` these
  form a documented **stable public Python import surface** — breaking one
  is now a MAJOR release.

### Fixes
- **`forge-config --list` now declares `[tool.forge.agent_doc].path`** — the
  `agent_doc` pre-commit step read it undeclared, so the config surface was
  silently incomplete (also documented in `docs/configuration.md`).

### Docs
- **`docs/consumer-release.md`** — the single-track consumer release recipe
  plus the stable-import-surface table.

## v2.21.0 — 2026-07-07

Additive — `forge-gen-c4` gains an `owned` flag on `[[external]]` for
team-operated infrastructure, distinct from third-party externals. Default
(`owned` unset) is byte-identical.

### ⚠️ Upgrade notes
- **`infrastructure` is now a reserved C4 tag.** If a pre-existing `c4.toml`
  used the literal tag string `"infrastructure"` as a free-form domain tag on a
  non-owned element, that element now renders in the reserved teal palette
  colour instead of its prior colour. Visual-only; no config change required.

### Features
- **`owned = true` on `[[external]]` (#143).** Marks team-operated
  infrastructure (DB / compute / storage / runtime) as distinct from
  third-party externals — sugar over the existing tag+group machinery: adds the
  reserved `infrastructure` tag (a distinct teal palette colour) and defaults an
  "Our infrastructure" band when no explicit `group` is set.

## v2.20.0 — 2026-07-06

Additive — the agent-architecture doc's **Layer-2 drift check** lands and wires
into `/pr`, plus a source-tracking hygiene warning. No consumer action required.

### Features
- **Agent-architecture doc Layer-2 consistency check (#169).**
  `verify-forge-agent-doc --diff <base>` emits a structured graph-change report
  (`added agents/x.md: delegates → design-checker`); the `/pr` flow now has
  `docs-types-checker` verify `docs/agent-architecture.md`'s **edges** against a
  PR's agent/skill/hook changes at review time — config-gated via
  `[tool.forge.agent_doc]`, self-skips otherwise. Completes the drift guardrail
  whose Layer-1 (coverage + no-dangling `agent_doc` pre-commit step) shipped in
  v2.19.0. The report is *candidates, not mandates*: it never misses a real edge
  but surfaces prose mentions the reviewing agent filters out.
- **Source-tracking warning (#164).** Flags untracked, non-gitignored Python
  under the configured source roots — the editable-install footgun where a new
  module isn't yet `git add`-ed.

### Docs
- **FOUNDATION §8 — no `#<n>` issue/PR references in current-state prose docs**
  (changelog excepted): docs describe the current shape, not their history (#169).

## v2.19.0 — 2026-07-06

Additive — a C4 element **tag vocabulary** + reference colour palette, a
hand-maintained **agent-architecture** diagram with its own drift guardrail, and
**per-view SVG export**. No consumer action required.

### Features
- **C4 element tag vocabulary + tag-driven styling (#160).** A
  consumer-adoptable standard of reserved kind/modifier tags
  (`person` / `agent` / `skill` / `hook` / `cli` / `module` / `policy`, plus
  `reporter` / `mutator`). `forge-gen-c4` emits each tag as a Mermaid CSS class
  **and** a reference `classDef` palette, so a tagged model is coloured by role
  out of the box (byte-identical when untagged); forge's own code-C4 README
  diagram is now colour-coded. See `docs/c4-architecture.md`.
- **Agent-architecture diagram + drift guardrail (#160).** New
  `docs/agent-architecture.md` maps the agent × skill × hook × CLI interactions
  by workflow phase (+ a FOUNDATION-enforcers view). A new
  `verify-forge-agent-doc` CLI — the self-skipping `agent_doc` pre-commit step —
  gates coverage of every agent/skill + no dangling refs, with a `--diff`
  helper the `docs-types-checker` uses to verify edges at PR review. Opt in via
  `[tool.forge.agent_doc].path`; repos without such a doc self-skip.
- **`forge-gen-c4 --format svg` per-view export (#158).** One vector SVG per C4
  view via the shared headless-browser path, offline.

### Fixes / Docs / Test
- **`forge-gen-api-digest` indexes only git-tracked files (#161)** — no longer
  walks untracked or ignored trees.
- **Agent tier model documented by frequency × judgment (#165).**
- **`_safe_out_path` inward `..` traversal now covered by test (#166).**

## v2.18.0 — 2026-07-02

Additive — the `api-digest` and `c4` generators grow into a drift-checked,
per-module responsibility map, the C4 render config gains display options, and
the agent git-safety hooks are hardened against real bypasses. No consumer
action required.

### Features
- **`forge-gen-api-digest` records each module's module-level docstring
  (#131).** Every entry in `docs/api-digest.md` now shows its module's
  docstring summary — its stated purpose — under the header (or a
  `(no module docstring)` marker), and a docstring-only module (no top-level
  symbols) now earns an entry instead of being silently dropped.
- **`forge-gen-c4 --check` opt-in strict-coverage gate (#132).** Set
  `[tool.forge.c4].strict_coverage = true` to make `--check` **fail** on any
  module mapped to no `[[component]]`, or any declared component prefix
  matching zero real modules (dead prefix). Default off — a non-exhaustive map
  keeps today's warn-only behavior.
- **C4 render display options (#156).** Two additive, opt-in
  `[tool.forge.c4]` keys — a configurable System-Context `system_technology`
  label and per-route filtered sub-views for dense Container/Component
  diagrams. Byte-identical output when unset.
- **`block_git_rebase` agent hook.** Blocks `git rebase` and `git pull
  --rebase` / `-r` (no bypass). FOUNDATION §2 gains a NEVER-rebase rule and §6
  a "confirm before splitting a mid-branch request" rule.

### Fixes
- **Hardened the agent git-safety hooks.** `block_force_push` now catches the
  short `-f` / `-uf` cluster and `+`-prefixed force refspecs (not just
  `--force`); and the command-matching anchor shared by `block_force_push`,
  `block_raw_git`, and `block_git_rebase` no longer misses `git` behind an
  inline `VAR=val` assignment, leading whitespace, or a `command` / `env`
  wrapper.

### Refactor
- **`closest_known` promoted to `forge.import_graph` (#135).** Dedupes the
  near-identical dotted-name resolver in `forge.audit.deps` and
  `forge.smart_test.dependencies`. No behavior change.

## v2.17.0 — 2026-07-01

Additive — forge's whole-tree pre-commit steps become configurable: a repo can
now exclude vendored / generated Python it does not author from
`docstring_verification` and `test_naming_check`, and `--scope all` scopes to
the declared source tree. No consumer action required.

### Features
- **Unified `[tool.forge].exclude` + source-tree scoping for whole-tree steps
  (#83).** The file-selecting steps `docstring_verification` and
  `test_naming_check` now (1) scope `--scope all` to `[tool.forge].source_dirs`
  / `test_dirs` (test-naming uses `test_dirs` only) so "whole tree" means the
  *source* tree — aligning them with ruff / api-digest / coverage — and (2)
  honor a new repo-wide `[tool.forge].exclude` glob list (fnmatch + bare-dir
  prefix) for paths inside the source roots you still want skipped. The dead
  hardcoded `EXCLUDED_PATHS` is removed; a broad-wildcard footgun note is
  documented. Surfaced by `forge-config --list`.

### Fixes
- **`forge-config --list` now lists the `[tool.forge.smart_test].*` keys.**
  The seven smart-test config keys (`precommit_depth`, `blocking`, `paths`,
  `follow_mock_patches`, `coverage_validate`, `coverage_json`,
  `commit_directive_re`) were read but absent from the config surface report;
  now declared (#83).

## v2.16.0 — 2026-07-01

Additive — `forge-gen-c4` gains **vector PDF export**, and the offline HTML it
builds on now wraps its labels, is consumer-configurable, and is interactive.
The DSL / README / `--format mermaid` output is unchanged.

### Features
- **`forge-gen-c4 --format pdf` — vector PDF export (#137).** Renders every C4
  view to a multi-page **vector** PDF (`docs/architecture.pdf` by default).
  Mermaid is a JS library, so forge drives an already-installed headless browser
  (Chrome / Chromium / Edge / Brave, auto-detected; override with
  `FORGE_C4_BROWSER`) via `--print-to-pdf` — **no new Python dependency, no
  network**. By default (`pdf_fit = "auto"`) **each view prints to its own tight
  page, sized to that diagram** (no letterbox, no blank trailing sheet, the title
  bound to its diagram), so the PDF page count equals the view count. This renders
  each view separately and concatenates with `pdfunite` / `qpdf`; without a merge
  tool it falls back to `contain` (one fixed page per view, scaled to fit). Tunable
  via `[tool.forge.c4.render]` — `pdf_fit` (`auto` / `contain` / `width`),
  `pdf_page_size`, `pdf_orientation`, `pdf_margin`. Fails loudly with a Print →
  Save-as-PDF fallback when no browser is found.
- **C4 layout is restricted to hierarchy-aware engines.** `[tool.forge.c4.render]`
  `layout` accepts only `elk` (= `elk.layered`) and `dagre`; the non-hierarchical
  ELK engines (`elk.stress` / `elk.force` / `elk.radial`) are **rejected at
  config-load** with a clear error — they silently drop cross-cluster edges and
  overlap nodes on C4's multi-cluster views.
- **C4 HTML label-overflow fix (default).** `forge-gen-c4 --format html` now
  emits node labels as Mermaid **markdown strings** and sets
  `flowchart.wrappingWidth` with `markdownAutoWrap`, so the description wraps and
  Mermaid auto-sizes the box — no more single-line overflow in any view or
  orientation. Default behaviour, no config required. Supersedes #138 (#140).
- **`[tool.forge.c4.render]` config.** Each key passes through to
  `mermaid.initialize(...)` — `wrapping_width`, `html_labels`, `font_family`,
  `font_size`, `node_spacing`, `rank_spacing`, `padding`, `custom_css`, `layout`,
  `node_placement_strategy`, `force_node_model_order` (Step 1) plus `theme`,
  `[render.theme_colors]`, `diagram_padding`, `consider_model_order`,
  `merge_edges`, `cycle_breaking_strategy` (Step 2). Defaults reproduce the
  bug-fixed look; unknown keys are tolerated. See `docs/configuration.md` (#140).
- **Interactive C4 HTML — hover-reveal + click-to-open-tab.** Hovering a node
  reveals it, its incident edges and *their* relationship labels, and the
  neighbour nodes while dimming everything else. Clicking a container opens its
  Components tab. Incidence is resolved by **exact node id** (the precise
  endpoints are emitted per pane from the model, not parsed from the ambiguous
  edge DOM id), so prefix-overlapping node names never cross-highlight. Fully
  offline (`file://`), no new dependencies, per-tab, degrades gracefully (#124).

- **Element activation / visibility + tag filtering.** Every `[[person]]` /
  `[[external]]` / `[[container]]` / `[[component]]` accepts `active = false` (or
  `hidden = true`) and `tags = [...]`. A deactivated element — and the components
  an inactive container owns, plus every declared relationship and import-derived
  edge that touches a removed element — is omitted from **all** outputs (DSL,
  README, mermaid, HTML, PDF) while staying in `c4.toml`, so one full model
  renders as slimmer views. `[tool.forge.c4.render].include_tags` /
  `exclude_tags` bulk-filter the **rendered views** by tag (the DSL stays
  canonical). With nothing flagged, output is byte-identical.

- **Visual groups / bands in the Container view.** Elements sharing a `group`
  (e.g. `group = "Capabilities"` / `"Our infrastructure"` / `"Third-party"`)
  cluster into one labelled band, so a dense system reads as a few organized
  zones instead of scattered boxes. Containers band inside the system boundary;
  externals band beside it. Ungrouped elements render flat exactly as before.

### Fixes
- **Duplicate Mermaid SVG id dropped a view (#150).** The HTML rendered panes
  with `mermaid.run()`, which stamps each SVG an id from `Date.now()`; fast
  back-to-back ELK layouts landed in the same millisecond, so two panes got the
  **same** id — an invalid duplicate that left one component view unrendered
  (blank page + title/diagram desync). Each diagram now renders via
  `mermaid.render("c4-view-<i>", …)` with an author-controlled unique id.
- **Empty containers no longer emit a blank Component view.** A container that
  owns no components (e.g. an infrastructure unit) is skipped in the `--format
  html`/`pdf` output, so it produces no empty tab or blank PDF page; containers
  with components are unchanged.

## v2.15.0 — 2026-06-30

Additive — a new opt-in `forge-smart-test` CLI + `/forge:smart-test` skill +
a self-skipping pre-commit step; no consumer action required.

### Features
- **`forge-smart-test` — change-driven test selection by import depth.**
  Selects only the tests a change set affects (via the `forge.import_graph`
  reverse import graph) and runs them in escalating depth tiers
  (`0`/`1`/`2`/`full`) with fail-fast, writing `code_health/smart_test.log`.
  Ships the `/forge:smart-test` skill and an **opt-in**, self-skipping
  `smart_test` pre-commit step (`[tool.forge.smart_test].precommit_depth`).
  Opt-in extensions widen selection to a safe superset for mock- and
  runtime-coupled suites: `follow_mock_patches` (treat `mock.patch` string
  targets as edges) and `coverage_validate` + `--coverage-json` (union tests
  whose coverage contexts touch a changed line). `--from-commit-message`
  drives the tier from a `[depth-N]`/`[full]` commit directive. Depth model
  and trade-offs in FOUNDATION §17 (#8).

### Tooling
- **`/pr` + `pr-manager` base-sync gate.** PR finalization now refuses a PR
  that is behind or conflicting with its base (mergeable / behind-count
  check) — a green CI run on a stale base no longer reads as ready. Surfaces
  the state; never silently merges.

## v2.14.0 — 2026-06-30

Additive — three new pre-commit steps. Two self-skip unless their artifact
is present; the third is bounded by an explicit opt-out and a configured
command, so no consumer action is required.

### Features
- **`vendored_integrity` pre-commit step (blocking).** Verifies every vendored
  `src/forge/data/*.js` bundle (Mermaid, the ELK layout) against the SHA-256
  documented in `VENDORED.md`. A swapped/corrupted blob, or a `*.js` with no
  documented hash, now fails the commit instead of slipping through; an
  orphaned entry (documented but absent) is a non-fatal note. In-process
  (stdlib `hashlib`), self-skips when there is no `VENDORED.md` or no vendored
  `*.js` (#127).
- **`regen_docs` pre-commit step (non-blocking).** Auto-regenerates the two
  generated docs that previously had no drift gate — `docs/api-digest.md` and
  `docs/cli-reference.md` — and re-stages them, the way the ruff step keeps
  formatting fresh. Only refreshes a doc that already exists (never bootstraps
  a surprise file); self-skips when neither is present (#129).
- **`auto_rebuild` pre-commit step.** Heals a stale editable install *before*
  `env_sync` blocks the commit: when a pulled change adds a `[project.scripts]`
  CLI and the install goes stale, it runs the configured
  `[tool.forge.env_sync].rebuild_command` so the gate sees a fresh install.
  Bounded for FOUNDATION §2 — acts only with an explicitly configured command
  (never a defaulted `pip install`), only interactively (skips CI), only when
  a script is actually missing, and never when `FORGE_NO_AUTO_REBUILD` is set
  (#128).

### Refactor
- Relocate the git re-stage helper from `fix_ruff` to
  `git_utils.stage_modified_paths` (public) so both the ruff step and the new
  `regen_docs` step share one git-add-back implementation.
- Extract the shared AST import-scanning primitives into `forge.import_graph`,
  reused by `forge-gen-c4` and `forge-audit-deps` — internal; folds the
  v2.13.1 patch into this release (#126).

## v2.13.0 — 2026-06-26

Additive — `forge-gen-c4` rendering + modeling improvements. All new
behavior is opt-in via config; the default DSL **and** the default
diagrams are unchanged.

### Features
- **`forge-gen-c4 --format html` renders each C4 view on its own tab.** The
  offline HTML now mirrors the DSL views — System Context, Containers, and one
  Component view per container — as navigable tabs, instead of flattening every
  level into one unreadable diagram. The Container view anchors actors to the
  **system boundary** (not an arbitrary first container) and summarizes
  cross-container relationships at the container level rather than drawing the
  union of component edges (#116).
- **Actors can target a specific container.** `[[person]]` accepts an optional
  `container = "<name>"`, so a role can point at a subsystem instead of always
  the system as a whole; an empty value keeps the system-level relationship
  (back-compatible).
- **`[[relationship]]` endpoints can be any declared element.** Source and
  destination now resolve against persons, containers, components, **and**
  external systems (and the system itself), not only components — so you can
  declare container↔container edges, a component that "publishes results to"
  an external store and another that "reads results from" it (produce/consume
  data flow), or an actor pointing at a specific component. Each endpoint is
  resolved against every element kind and only warns when it matches none;
  component→component behavior is unchanged. When an external is the
  destination of a declared edge, the generic `system → external` edge is
  suppressed **only in the views where the specific edge actually renders**
  (Container / flat) — the System Context view keeps its clean radial
  `system → external` edge.

### Tooling
- **`forge-gen-c4 --format html` is legible on large models.** Each view renders
  on its own scrollable tab at **intrinsic size** (`useMaxWidth: false`, plus a
  CSS override of Mermaid's SVG width cap) instead of being squished to the page
  width, and actors are grouped into an "Actors" band. Crucially, the diagrams
  are laid out by the **ELK engine** — vendored offline as a classic-script
  bundle and registered the Mermaid v11 way (`registerLayoutLoaders` +
  top-level `layout: elk`), with a dagre fallback if it can't load. ELK routes
  the Container view's cross-cluster `container → external` edges cleanly, where
  Mermaid's default dagre engine mis-ranks the external sinks and tangles the
  crossings (a documented dagre clustering limitation). `[tool.forge.c4].direction
  = "LR"` (default) `| "TB"` sets the graph orientation for every diagram.
- **Edge-source control.** `[tool.forge.c4].edges = "imports"` (default) `|
  "declared" | "both"` chooses whether import-derived ("depends-on") edges are
  drawn, or only the hand-authored `[[relationship]]` flow — letting authors
  curate a conceptual flow while keeping the model generated. Per-view
  `container_edges` / `component_edges` overrides let the Container view show a
  clean curated flow while Component views keep real import coupling. Declared
  relationships always render; the `imports` default is byte-identical to
  before.

## v2.12.0 — 2026-06-26

Additive — a new default-on pre-commit step that self-skips outside a
`dev → main` promotion; no consumer action required.

### Features
- **`verify-forge-changelog-history` + the `changelog_history` pre-commit
  step** — guards `main`'s curated CHANGELOG history during promotion. Fails
  when a branch that has merged `origin/<base>` in drops a `## vX.Y.0` heading
  present on the base — catching a CHANGELOG merge conflict resolved blindly
  toward dev. Structural trigger (fires only when the base is an ancestor of
  `HEAD`), so it self-skips on plain `dev` (whose copy may lag) and on
  single-branch repos (#120).

### Docs
- Resolve a contradiction in the release spec: `CHANGELOG.md` is the **one
  exception** to the promotion "resolve toward dev" rule — never resolved
  blindly (`--ours`/`--theirs`); `main`'s curated entries are the source of
  record. Documented in `docs/release-process.md` §3/§5 and the `/promote`
  runbook (#119).

## v2.11.0 — 2026-06-25

### ⚠️ Upgrade notes
- **Docstring-coverage badge SVG renamed.** With
  `[tool.forge.docstring_coverage] badge = true`, forge now writes
  `.badges/docstring-coverage.svg` (was `.badges/DocstringCoverage.svg`) so
  the filename matches the by-responsibility config name. **If you embed the
  badge in a README by path, update the link** — the badge content is
  unchanged. The old `.badges/DocstringCoverage.svg` is no longer written;
  delete the stale file (#81).

### Features
- **`env_sync` forge-scripts version-pin WARN.** When a repo pins
  `forge-scripts==X.Y.Z` in `[project.dependencies]` and the installed
  version is older, the `env_sync` pre-commit step emits a **non-blocking**
  WARN naming the reinstall command. Bounded to the exact `==` form;
  self-skips channel pins, range specifiers, editable/dev builds, and no pin.
  The blocking entry-point freshness check still takes priority (#107).

### Docs / Refactor
- Clarify the docstring-coverage naming — `[tool.forge.docstring_coverage]`,
  the badge SVG, and "the interrogate badge" are one interrogate-powered
  artifact; canonical name `docstring_coverage` (#81).
- Dedup `_GIT_ENV` / `init_git_repo` shared git-test helpers into
  `tests/conftest.py` (#85).

## v2.10.0 — 2026-06-25

Additive — a `/next` release-workflow change for dual-track repos;
single-track repos are unaffected.

### Changed
- **`/next` auto-opens a pending promotion PR.** Phase 1.5 now runs the
  promotion flow itself when a minor is pending (dual-track repos) instead of
  offering it confirm-first. It only **opens** the `release/vX.Y.0` PR — never
  merges, so the human merge stays the one manual step (FOUNDATION §2) — and
  is idempotent (refuses a duplicate open promotion PR). Removes the manual
  `/promote` step from the per-minor loop; declining is just not merging the
  opened PR (#113).

## v2.9.0 — 2026-06-25

Additive — no consumer action required.

### Features
- **`forge-gen-c4` — per-component container assignment.** A rich
  `[[component]]` may name its owning container via `container =
  "<container name>"`; each declared container then renders with its own
  components **and its own component view**. A component that omits
  `container` attaches to the first declared container, so models with no
  `container` keys render byte-identically. Unknown container names — and
  duplicate container names — fail loudly; import-graph edges still render
  across container boundaries (#106).

## v2.8.0 — 2026-06-25

Additive — a new default-on pre-commit step that self-skips unless a
declared CLI is genuinely missing from your install.

### Features
- **`env_sync` pre-commit step** — a deadly-fast, in-process
  install-freshness gate that runs **first**: every CLI declared in
  `[project.scripts]` must be an installed console script, else the editable
  install is stale (a new entry point was added but not reinstalled) and the
  gate may run old code. Blocks by default with the exact reinstall command
  (`./dev/setup.sh` / `pip install -e`); `[tool.forge.env_sync].blocking =
  false` downgrades it to a non-blocking WARN. Self-skips when there is no
  `[project.scripts]` table, the package isn't installed, or the run is
  non-interactive / CI. Never auto-installs (#82).

## v2.7.0 — 2026-06-25

Additive — release-tooling only; dual-track repos benefit, single-track
repos are unaffected (every new step self-skips when `dev == base`).

### Changed
- **Simplified `dev → main` promotion.** `/promote` is now four
  standard-git steps — branch from `dev`, `git merge origin/main`,
  resolve toward `dev`, rewrite the curated CHANGELOG — replacing the
  earlier tree-reconstruction recipe. The merge-in step is what keeps a
  promotion PR's diff to the real release delta instead of re-showing all
  of dev's history (#94).
- **`/next` self-aligns base-branch tags on every run.** Phase 1 now runs
  `forge-check-main-tags --fix`, so after a promotion PR merges the minor
  tag relocates onto `main` automatically — post-promotion is just a
  normal `/next`. Idempotent; self-skips single-branch repos.
- **`forge-check-main-tags` quiets ancient gaps.** Un-promoted minor tags
  *below* the base branch's current line (never promoted, can't backfill)
  log at INFO instead of warning on every run; genuinely pending minors
  above the line still warn (#94).

## v2.6.0 — 2026-06-24

Additive — no consumer action required. The C4 generator is opt-in and
self-skips when `[tool.forge.c4]` (or a `c4.toml`) is absent.

### Features
- **`forge-gen-c4` + the `/c4` skill** — generate a
  [C4](https://c4model.com/) architecture model from the import graph plus a
  human-authored `c4.toml`: emits Structurizr DSL (default), a self-contained
  **offline** HTML view (vendored Mermaid — no Docker/Java/Graphviz/network),
  or raw Mermaid. Component dependencies are machine-derived; context,
  containers, and runtime/subprocess edges are human-declared. Keeps a managed
  diagram block in the README in sync, and adds an opt-in `c4` pre-commit step
  that fails on architecture-diagram drift. `[tool.forge.c4]` config is
  documented in `docs/configuration.md`; design rationale in
  `docs/c4-architecture.md` (#99).

## v2.5.0 — 2026-06-24

Additive — no consumer action required.

### Features
- **`verify-forge-cve-usage --list-inactive`** — read-only reporter listing
  mapped CVEs no longer in pip-audit's live report, i.e. dormant prune
  candidates in `cve_usage_patterns.toml`. Exits 0, writes nothing, never edits
  the map (transient drop-offs make auto-deletion unsafe) (#80).

### Tooling
- **pip-audit now runs once per commit.** The `pip_audit` step writes a
  `code_health/pip_audit.json` sidecar that the `cve_usage` step reuses via a
  new shared `forge.pip_audit_json` seam, instead of each step invoking
  pip-audit independently — halving the OSV round-trips for CVE-usage
  adopters. `verify-forge-cve-usage --audit-json` exposes the same reuse for
  standalone runs (#78).

## v2.4.0 — 2026-06-24

Additive — no consumer action required.

### Fixes
- **Release matching tolerates a curated `@main` CHANGELOG.**
  `forge-check-main-tags` and the `plugin_version` pre-commit guard now
  compare a **release fingerprint** (tree content minus `CHANGELOG.md`),
  so a `release/vX.Y.Z` branch may finalize its condensed `@main`
  CHANGELOG entry without breaking CI or blocking the minor-tag
  relocation. Any non-`CHANGELOG.md` difference is still rejected. Fixes
  the main-tag-alignment feature (v2.3.0) for repos that curate a `@main`
  CHANGELOG (#88, #90).

### Docs
- Document the modified-release-branch pattern and the two `dev`-CHANGELOG
  sync options in `docs/release-process.md` §2–§5 and the `/promote`
  runbook; add the Rust governance-core split RFC under `proposals/` (#42).

## v2.3.0 — 2026-06-24

Additive — no consumer action required (the new check self-skips
single-branch repos).

### Features
- **`forge-check-main-tags`** (`verify-forge-main-tags`) — verifies, and
  with `--fix` repairs, that every minor release tag `vX.Y.0` sits on the
  base branch's squash commit, matched by **tree equality**. Enforces the
  dev/main minor-boundary invariant so `git describe` on `@main` resolves
  to the right minor. Wired as a pre-commit step that self-skips
  single-branch repos (#84).

### Refactor / Tooling
- Consolidated git/tag plumbing into `forge.git_utils` (`run_git`,
  `get_tree_sha`, `read_plugin_version_at_ref`, `read_local_plugin_version`),
  reused by `verify-forge-plugin-version` and `forge-next-prep` (#84).
- `pip_audit` blocking is now configurable via
  `[tool.forge.pip_audit] blocking` (#84).

## v2.2.0 — 2026-06-22

All additive and opt-in — no consumer action required to upgrade.

### Features
- **CVE-usage check** — a usage-scoped second stage on top of `pip_audit`.
  Where `pip_audit` flags vulnerable *packages*, `verify-forge-cve-usage`
  flags vulnerable *usage*: it intersects the CVE IDs pip-audit is currently
  reporting with a consumer `cve_usage_patterns.toml` map and greps the
  source for the patterns, surfacing only real matches with `file:line` +
  risk + mitigation. Self-maintaining (a pattern is checked only while its
  CVE is live), non-blocking, opt-in by presence of the map. New
  `step_cve_usage` pre-commit step (#3).
- **README status badges** — `install-forge-readme-badges` writes a
  drift-aware managed block (`<!-- forge:badges:start/end -->`) of status
  badges (CI, Python version, Ruff, license, forge channel, Claude Code, and
  the local docstring-coverage SVG when present). shields.io URLs where a
  hosted source exists; the existing `.badges/DocstringCoverage.svg` is
  referenced rather than regenerated (DRY). Opt-in via
  `[tool.forge.badges] enabled = true`; wired into `install-forge-bootstrap`
  (#64).

## v2.1.0 — 2026-06-22

### ⚠️ Upgrade notes
- **ruff now honors `[tool.forge].source_dirs` (scope change).** Source-dir
  resolution is unified across every layout-aware tool (ruff, api-digest,
  docstring-coverage, doctest, typecheck) behind one resolver:
  `[tool.forge.<tool>].paths` → `[tool.forge].source_dirs` (+ `test_dirs`)
  → smart auto-detect. ruff previously scanned a fixed broad name-list
  (`src, test, tests, scripts, tools, projects, agents, lib`) and **ignored
  `source_dirs`** (#70). If you set `source_dirs` *and* keep lintable Python
  in a dir outside it (e.g. `scripts/`), add that dir to `source_dirs` (or a
  `[tool.forge.ruff].paths`) so ruff keeps linting it. **This also applies
  when `source_dirs` is unset:** the old broad list scanned `scripts/`,
  `tools/`, `agents/`, `lib/`, and `projects/` too, and smart auto-detect
  does not — if you keep lintable Python in any of those, add it to
  `source_dirs` / `[tool.forge.ruff].paths`. Repos whose Python lives only
  under `src/` (or top-level packages) + `tests/` need no action.
- **New `release_tag_guard` pre-commit step (dual-track repos only).** Blocks
  a commit when `plugin.json` is more than one rolling-next step ahead of the
  latest `v*` tag — i.e. an intermediate release was bumped past without
  being tagged (the failure that shipped v1.25.0 untagged, #66). **Self-skips
  for single-track repos, repos without `.claude-plugin/plugin.json`, and
  when `plugin.json` isn't strictly ahead** — so consumers see nothing. Fix a
  trip by running `forge-next-prep --tag`.

### Features
- **Unified, granular source-dir resolution** — `[tool.forge].source_dirs` /
  `test_dirs` are now the single definition every layout-aware tool scans,
  with optional per-tool `[tool.forge.<tool>].paths` overrides (new for
  `ruff` and `api_digest`; existing for coverage / doctest / typecheck). The
  unset default is **smart auto-detect** (`src/` or top-level packages; then
  `tests/` / `test/`), replacing a fixed name-list that scanned phantom dirs
  (#68, #70).
- **`release_tag_guard`** — pre-commit backstop enforcing the dev release-tag
  cadence (#66).

### Fixes
- **`block_protected_branches` now blocks pushes by their refspec
  destination** — a push from an unprotected branch to a protected one
  (`git push origin HEAD:dev`, `feature:dev`, `feature:refs/heads/dev`,
  `+dev`) was previously missed (only the *current* branch was checked).
  This destination guard has **no agent bypass**: not even
  `forge:git-commit-push` may push directly to a protected branch (matching
  `block_branch_deletion`). The agent bypass now covers only normal
  feature-branch pushes (#74).
- **`block_install_deps` now catches `conda run conda install`** (and the
  general `<mgr> run <mgr> install` wrapper) plus `conda env update` (direct
  and wrapped) — the manager-wrapping-a-manager gaps surfaced in review
  (#62).

## v2.0.0 — 2026-06-19

### ⚠️ Upgrade notes
- **Pre-commit steps now default to whole-tree scope (BREAKING).** The
  three file-selecting steps — `ruff`, `docstring_verification`,
  `test_naming_check` — now run over the **entire tracked source tree**
  by default, not the diff vs main. `ruff` already did; the change affects
  `docstring_verification` (blocking) and `test_naming_check` (warning).
  **A consumer whose tree has pre-existing docstring/signature mismatches
  outside the current diff will be newly blocked on the next commit.** To
  restore the old diff-only behavior, set in `pyproject.toml`:
  ```toml
  [tool.forge.precommit]
  scope = "diff"                       # global, or:
  [tool.forge.precommit.scope_overrides]
  docstring_verification = "diff"
  ```
  See [`docs/configuration.md`](docs/configuration.md) "Changing a step's
  scope". Resolution: `scope_overrides.<step>` → `scope` → `all`.
- **`install-forge-bootstrap` now writes `.claude/settings.json`.** A new
  `claude-settings` step enables the forge Claude Code plugin **per repo**
  (marketplace + `enabledPlugins`), so the plugin loads only where you
  adopt forge — not globally, where its agents would error in repos without
  `forge-scripts`. Idempotent + merge-preserving. Opt out with
  `install-forge-bootstrap --skip claude-settings`.
- **The CVE scan now actually runs by default.** `pip-audit` ships as a
  core dependency (it backs the default `pip_audit` step), so after
  upgrading + reinstalling, the dependency-vulnerability scan runs where it
  previously **silently no-op'd** if `pip-audit` wasn't separately installed
  (#71). It is **non-blocking** (advisory `WARN`), but you may now see CVE
  advisories on commit that were invisible before — review them, or
  `disable = ["pip_audit"]` under `[tool.forge.precommit]` to turn the step
  off deliberately.

### Features
- **Configurable per-step scope** — `[tool.forge.precommit].scope`
  (`all` | `diff`, default `all`) plus `scope_overrides` for per-step
  control, wired through a new `--scope` flag on `fix-forge-ruff`,
  `verify-forge-docstrings`, and `verify-forge-test-naming`. New
  `git_utils.get_tracked_files` is the whole-tree counterpart of
  `get_modified_files` (#65).
- **`install-forge-claude-settings`** — write / verify the per-repo plugin
  enablement; the marketplace `ref` tracks your `forge-scripts` pip pin
  (override `--ref`; `--check` verifies without writing). Wired into
  `install-forge-bootstrap` (#63).

### Fixes
- **`block_claude_attribution` hook** now catches the canonical Claude Code
  footer `Generated with [Claude Code](…)` (the markdown `[` defeated the
  old adjacent-words regex) and the `🤖` emoji signature — the exact
  attribution the harness emits by default no longer slips into history.
- **`forge-gen-api-digest` honors `[tool.forge].source_dirs`** when `--roots`
  is omitted (falling back to `src/` auto-detect when unset), so a multi-root
  repo gets a complete digest and agrees with `verify-forge-docstring-coverage`
  on where the source roots are (#67).
- **`pip_audit` no longer silently no-ops.** `pip-audit` is now a core
  dependency, and a missing binary renders as a loud non-blocking `WARN`
  instead of a silent skip — a security gate that quietly does nothing gave
  false assurance (#71).

### Refactor
- **Shared `claude_settings_schema` module** — the `.claude/settings.json`
  marketplace key path, `forge@forge` id, and empty-hook scaffold now live
  in one place, consumed by both the write side
  (`install-forge-claude-settings`) and the read side
  (`install-forge-claude-md` channel detection). Fixes a standalone
  fresh-repo path that dropped the hook scaffold.

## v1.25.0 — 2026-06-19

### ⚠️ Upgrade notes
- **`block_install_deps` now also blocks pipenv, poetry, and uv** (and the
  `<mgr> run pip install` wrappers), closing a gap where an agent in a
  pipenv/poetry/uv repo could re-resolve unpinned dependencies. If a
  trusted flow legitimately needs an agent to run one, opt out — per
  manager (`[tool.forge.hooks] block_install_deps = ["pip", "conda"]`) or
  entirely (`= false`). The default stays block-all (FOUNDATION §2).

### Features
- **`docs/adopting.md`** — modular adoption guide: three independent
  install tracks (CLIs only / + git hooks / + plugin), a "what lands on
  disk" table, and a drift/refresh/upgrade explainer (#33).
- **`forge-upgrade` surfaces upgrade notes** — after a successful upgrade
  it prints the recent `⚠️ Upgrade notes` so you see the consumer-action
  items; the CHANGELOG now ships as package data to make this work (#34).
- **post-merge tag advisory** — `forge-post-merge` warns on the dev branch
  when `plugin.json` is ahead of the latest tag (a rolling-next release
  that was never tagged), advisory only (#21).
- **`forge-doctor` checks enabled-step tools** — flags when a step in
  `[tool.forge.precommit] enable` lacks its tool (typecheck→pyrefly,
  doctest→pytest) before the commit-time failure (#57).

## v1.24.0 — 2026-06-17

All additive and opt-in — no consumer action required to upgrade.

### Features
- **Pluggable pre-commit step framework** — `[tool.forge.precommit]
  enable` / `disable` (plus `forge-precommit --only` / `--skip`) turn any
  step on or off uniformly, on top of each step's own self-skip (#6).
- **Opt-in `doctest` step** — `pytest --doctest-modules` over
  `[tool.forge.doctest].paths` (default `["src"]`); non-blocking by
  default (#5).
- **Opt-in `typecheck` step** — runs `pyrefly` over
  `[tool.forge.typecheck].paths`; non-blocking by default (#48).
- **Opt-in `doc_consistency` step** + `verify-forge-doc-consistency` CLI —
  checks that every `[project.scripts]` CLI is documented in
  `docs/cli-reference.md`; non-blocking (#4).

### Tooling
- `forge-config --list` now enumerates the new
  `[tool.forge.precommit/doctest/typecheck]` keys, and a drift test
  couples `CONFIG_KEYS` to its readers so the registry can't silently go
  stale (#46).

## v1.23.0 — 2026-06-17

### Features
- `forge-config --list` advisor + repo-wide `[tool.forge].source_dirs` /
  `test_dirs` layout keys + `docs/configuration.md`; `[tool.interrogate]`
  stays native (no wrapper).
- New `/forge:test` skill chaining the test agents (advisor → writer →
  review → precommit-fixer).

### Fixes
- Rolling-next version guard now skips when `HEAD`'s tree reproduces
  **any** published `v*` tag (not only the latest), unblocking staged
  promotion of a minor that sits below the global-max tag.

### Docs
- `docs/release-process.md` — single source of truth for versioning,
  `dev → main` promotion, and the invariant→test contract.

## v1.22.0 — 2026-06-17

### ⚠️ Upgrade notes
- **`block_protected_branches` now also protects `dev` by default.**
  Direct pushes to `[tool.forge].dev_branch` (default `dev`) are blocked
  for agents — open a PR instead. Single-track repos are unaffected
  (`dev_branch` defaults to the base branch).

### Fixes
- `forge-next-prep --promotion-status` lists pending **minors only**
  (`X.Y.0`); interleaved patch tags fold into the next minor.

### Refactor / Tooling
- The version guard and the auto-tagger now resolve "latest release" the
  same way (global semver-max `v*` tag), fixing dual-track disagreement
  where a tag on `main` is absent from `dev`'s history.

## v1.21.0 — 2026-06-12

### Features
- Require a `Requires:` line atop every issue (FOUNDATION convention).

### Refactor / Tooling
- Promotion model: a dedicated `release/vX.Y.Z` branch is now required
  (never a direct `dev → main` merge), with staged catch-up one minor at
  a time, surfaced by the new read-only `forge-next-prep
  --promotion-status` CLI.
- Remove dead `tomllib` import guards now that the Python floor is 3.11.

## v1.20.0 — 2026-06-12

### ⚠️ Upgrade notes
- **Python floor raised to 3.11.** `forge-scripts` no longer installs on
  Python 3.10 (it uses `datetime.UTC` / `tomllib`, both 3.11+ stdlib).
  Move your repo and CI to Python ≥ 3.11 before upgrading forge.
- **Slow-tests CI recipe changed.** If you adopt the slow-tests report,
  pass `--durations` explicitly on the pytest command —
  `pytest --durations=25 --durations-min=1.0 | tee code_health/pytest.log`.
  A bare `pytest` yields an empty report: the durations flags live in
  forge's *own* `pyproject.toml`, not yours.

### Features
- `forge-slow-tests-report` CLI: parses pytest `--durations`, merges
  across batches, and ranks the slowest tests — a read-only reporter for
  CI and local runs (#29).
- Raise the Python floor to 3.11 — `requires-python >= 3.11`, ruff target
  `py311` (#29).

### Tests / Docs
- Test-doc audit fixes; document the dev tag cadence; the CI recipe now
  passes `--durations` explicitly so the slow-tests report works in any
  consumer repo regardless of its pytest config (#27, #29).

## v1.19.0 — 2026-06-12

### Features
- Consumer hook-extension directories — `post-merge.d` / `post-checkout.d`
  run consumer `*.sh` scripts after the managed hook (sorted,
  failure-tolerant, interactive-only, and surviving hook refresh).
  Additive and opt-in; drop scripts in those dirs to use it.

## v1.18.0 — 2026-06-12

### ⚠️ Upgrade notes
- **New `block_branch_deletion` hook.** Claude Code agents can no longer
  delete a protected remote branch (`base_branch` / `dev_branch`). No
  action unless you relied on an agent doing that — run the delete
  yourself with `! …` instead.

### Features
- `block_branch_deletion` hook — blocks agents from deleting protected
  remote branches.

## v1.17.0 — 2026-06-12

### ⚠️ Upgrade notes
- **Hook-version sidecar.** Managed git hooks now read their version from
  a per-clone `.githooks/.forge-hook-version` file (keeps tracked
  `.githooks/*` byte-stable across bumps). Add `.githooks/.forge-hook-version`
  to your `.gitignore` — the installer does not write the ignore rule for
  you.
- **Two new foundation agents** — `forge:test-advisor` + `forge:test-writer`
  become available after `/plugin update forge@forge` + `/reload-plugins`.

### Features
- Add the `forge:test-advisor` + `forge:test-writer` foundation agents
  and the testing-documentation policy they enforce (fixtures excluded
  from `Args`, structured mock docs, Null-Objects-over-Mock; interrogate
  `ignore-nested-functions` + ruff `D417` in tests) — 12 foundation
  agents total.
- Per-clone conda env name via `.conda_env_name`, so parallel forge
  clones each get their own environment (opt-in: drop a `.conda_env_name`
  file at the repo root).

### Fixes
- `forge-post-merge` now accepts git's squash-flag positional argument
  (it had been exiting 2 on every merge, killing the drift check and the
  hook self-refresh).
- Store the git-hook version in a gitignored sidecar so tracked
  `.githooks/*` stay byte-stable across version bumps.

### Docs / Chore
- Complete the README CLI and pre-commit reference tables.
- Share forge-standard CI permissions; allow `-D` for merged branches.

## v1.16.1 — 2026-06-11

### Chore
- Initial published artifacts: git hooks, `docs/api-digest.md`, and
  `docs/cli-reference.md` generated at forge 1.16.1; README refreshed
  around the guardrails thesis.
