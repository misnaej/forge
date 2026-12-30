# Repo Structure

Checked on every commit by `verify-forge-repo-structure`: every listed file and folder exists; every backticked file path in a description (a known file type, or ending in `/`) exists; and every folder with its own heading lists all its files and subfolders that git does not ignore, except hidden ones, `__init__.py`, `conftest.py` and build or cache output (`build`, `dist`, `tmp`, `code_health`, `*.egg-info`, compiled and editor-backup files), unless the heading is marked `<!-- summary -->`.

## Forge Package (`src/forge/`)

1. **CLI Modules**
   - precommit.py: `forge-precommit` — pre-commit dispatcher; most steps shell out to their own SRP CLI, a few (env_sync, pip_audit) run in-process for speed / single-invocation sharing; every full run wall-clocks each step and writes `code_health/precommit_timing.log` (per-step elapsed + total, `elapsed_s` in `--json`; a `--only` run writes `code_health/precommit_only_timing.log`); `--verdict` reports whether every enabled step passed on the current tree
   - regen_docs.py: when `regen_docs` must rebuild the generated docs — input fingerprints from index blob shas + the installed forge, compared with a per-clone record under `.git/forge/` of the last successful build
   - next_prep.py: `forge-next-prep` — refresh main, prune stale branches; used by `/forge-next` skill
   - emergency_state.py: dependency-free reader for the `forge-emergency` sentinel (fails closed: absent, unreadable or corrupt means "not armed"), split out so pre-commit gates can check it without importing the CLI's PR-planning surface
   - emergency.py: `forge-emergency` — one-shot deferred-verification bypass (start/status/record-pr/end): ledger issue first, gitignored sentinel, `forge-pr-create` claims the single allowed `wrapup-mode: emergency` publication and spends it once the PR exists, retroactive verification closes the ledger after delivery; pre-commit and §2 hooks never relieved
   - release.py: `forge-release` — single-track release orchestrator for tag-versioned (setuptools-scm) consumer repos: guards (clean tree, on base branch, single-track model, CHANGELOG entry) → annotated tag + push (exempt in `cli_wiring_exempt.toml`)
   - update_branch.py: `forge-update-branch` — bring a branch up to date with its base: checkpoint a dirty tree, merge, resolve files the branch already holds, generated artifacts and the version slot, stop (exit 3, intake lesson) on conflicts needing judgment; `--continue` checks and commits the merge (gated only when files were hand-edited) — never pushes; publish via `forge-commit`
   - commit.py: `forge-commit` — commits exactly the named files with the caller's message, locally by default (`--push` / `--push-only` push through the verdict and publication-evidence gates); enforces in code the guards hooks cannot see in a CLI (protected/detached branch, passing pre-commit verdict, publication evidence — wrap-up naming HEAD / open PR / armed emergency, conventional message with an advisory 45-word target, without AI attribution, index and commit equal to the named files, no force, bounded retry on transient push failures); refuses while a merge is in progress (`forge-update-branch --continue` owns merges)
   - continuation.py: `forge-continuation` — `state [--with-pr] [--attempt …]` rewrites `.plan/CONTINUATION.md`'s generated status panel (PR mergeability, CI and wrap-up freshness read from GitHub with `--with-pr`, otherwise carried forward with their as-of SHA); `check` reports the written section's line/item usage against `judgment_max_lines`/`judgment_max_items`, landed-work refs, and dangling/orphan `Detail:` pointers; `clean [--days N] [--yes]` deletes old unreferenced detail files; called by `forge-pr-wrapup post` and the PreCompact hook
   - continuation_state.py: the status panel's format, git-only fields and byte-preserving rewrite (sanitised values, fixed size, legacy-ledger migration, gitignore and CI guards) — split from `continuation.py` so `forge-precommit` records every commit attempt in-process without importing the GitHub readers, whose modules import `forge.precommit`
   - pr_create.py: `forge-pr-create` — publishes a pull request from the checkout holding the branch, so the branch is where the process stands rather than inferred from command text; verifies that checkout's wrap-up against its own HEAD, re-runs the classifier for a `wrapup-mode: light` wrap-up and consumes the sentinel for an `emergency` one, refuses (in every mode) a branch with no CVE scan since it left its base, and forwards only an allowlist of extra flags so nothing it sets itself can be overridden
   - pr_draft.py: `forge-pr-draft` — returns a ready PR to draft on rework (`gh pr ready --undo`, no evidence gate: withdrawing a readiness claim verifies nothing)
   - pr_wrapup.py: `forge-pr-wrapup` — `compose` renders `code_health/pr_wrapup.md` with fill-in slots for the judgment parts; `validate` refuses unfilled slots and enforces the report-by-exception rule (one line per clean section, one summary line, no AI attribution; a findings-scaled word budget only warns); `post` refuses a stale head or a branch that conflicts with or is behind its base (exit 3), refreshes CI Status and Issue Management, posts with a marker (collapsing earlier wrap-ups, keeping the squash comment newest) and refreshes the CONTINUATION status panel
   - pr_wrapup_compose.py: pure wrap-up rendering for `forge-pr-wrapup compose` — header and mode line, per-mode reporter sections, Code Quality by exception, CI rollup summary, closing-keyword line, and the `<!-- forge:fill … -->` slots
   - gh_comments.py: shared GitHub comment plumbing for the PR-comment CLIs — paginated marker listing, the full review-comment listing, post, delete, edit, and the FOUNDATION §2 attribution gate
   - pr_review_comments.py: `forge-pr-review-comments` — `list` prints every review comment on a PR from every page, one JSON object per line; `unreplied` exits 1 printing the ids of top-level comments without a reply, 0 when every one has one, 2 when GitHub could not answer
   - pr_squash_comment.py: `forge-pr-squash-comment` — validates + posts the squash-merge message (title and body in separate fences), forces the PR title to match, and keeps that comment the PR's newest; canonical `CONVENTIONAL_COMMIT_TYPES` source
   - changelog_fragments.py: `forge-changelog` — changelog fragments (changelog.d/): per-PR `<slug>.<type>.md` files with level-only `bump:` front-matter, validated by the fragment gate and assembled into CHANGELOG.md once at release (single writer; zero merge conflicts by construction); `next-version` prints the computed next release, tag-aware (fragments already in a tag's tree assemble under that tag; only unreleased ones mint: latest tag + their max level) and `release` assembles per tag then under the minted version, writes plugin.json (when present), and stages everything (never commits); `restrand` subcommand mechanically repairs stranded entries in shared-heading repos (no manifest needed; stages, never commits); `auto-tag` cuts and pushes the tag-per-merge release tag in CI (fragments not in latest tag's tree -> max level -> next tag)
   - pr_delta.py: the finalization-path classification primitives — every threshold, glob, and predicate (delta, docs-only, regen-only, light-code) consumed by `forge-pr-plan`, the pr-manager agent, and the wrap-up publish hook — plus the closing-keyword finder and fence stripper the wrap-up CLIs share
   - pr_plan.py: `forge-pr-plan` — deterministic finalization-path classifier for the `/forge-pr` skill; composes the pr_delta primitives over the real diff and emits the JSON plan (mode/reporters/precommit_scope/reasons); `--freshness --pr N` is the read-only wrap-up-staleness verdict the FOUNDATION §6 monitor polls (and forge-emergency's repayment check reuses), with `--repo` and a structured `cause` field; `--evidence` also writes the review evidence pack
   - pr_ready.py: `forge-pr-ready` — refuses `gh pr ready` unless the PR's wrap-up comment names the current HEAD and its squash-merge comment is posted (exit 2 on refusal)
   - pr_watch.py: `forge-pr-watch` — `await --pr N` polls after an arming check (five signals parseable) and exits on the first event a session must hear (merge, close, CI failure, conflict, review comment, approval), so the exit delivers it; `digest` reads the alert logs; `stack` lists open PRs in dependency order; `await` self-skips in CI
   - pr_watch_comments.py: which PR comments and approvals may end a `forge-pr-watch` wait — forge's own, `[tool.forge.pr].watch_ignore_authors`, and how the exit line describes a comment or approval
   - pr_watch_log.py: the alert log and comment cursor behind `forge-pr-watch` — alert prefix and stamp, flattening, the per-PR monitor log path, append and read, and the seen-comment cursor load and save
   - plan_staleness.py: the single-plan checks behind `forge-plan-check` — mechanical premise and prerequisite checks for validated plans (FOUNDATION §14): `prerequisites` (every `Requires:` entry's work merged), `drift` (base-branch merges touching the plan's files since approval), `overlap` (open issues naming a merged PR's files); exit 0 clean / 1 finding / 2 unknown
   - plan_tracks.py: the set checks behind `forge-plan-check` — `tracks` (open issues sharing files with each other and with open PRs, existing `track:*` labels, per-file sharing), `current` (each issue's drift since filing, base history listed once), `claimed` (open issues whose taken-up marker is still in execution, same trust rule as `claim`), `merge-order` (`git merge-tree` probes of open PRs against the base and each other, capped, with a suggested order and refresh-after notes)
   - plan_check_cli.py: `forge-plan-check` — the thin argparse dispatcher over plan_staleness and plan_tracks (the only module importing both)
   - backlog_index.py: `forge-backlog-index` — renders the pinned 📋 Backlog Index body from live GitHub state (tiers, status lanes, trimming to the body limit) and writes it only when every guard passes; `--dry-run` prints the body and writes nothing
   - plan_staleness_gh.py: GitHub reads for `forge-plan-check` — the issue / comment / prerequisite-status / merged-PR / open-PR records and `GhSource`, the fail-closed `gh api` adapter behind plan_staleness's `GitHubSource` Protocol
   - pr_evidence.py: the review evidence pack `forge-pr-plan --evidence` writes to `code_health/pr_evidence.log` — PR identity and diff, log freshness and pre-commit step markers, dup findings at changed scope plus other audit logs' freshness, generated-artifact checks, api-digest changes, closing keywords and fragment presence; each item rendered `unavailable` on failure, the audits and generated-artifact checks under a timeout
   - slow_tests_report.py: `forge-slow-tests-report` — parses pytest `--durations` sections from a log (or stdin), merges across batches, prints the slowest tests; `--baseline`/`--update-baseline` compare against the committed `.forge-test-durations.json` (WARN-shaped, never gates; absent or malformed baseline = one skip line, not a wall of new-slow); `--coverage-json` ranks test functions by unique covered statements per second from a `coverage json --show-contexts` export; wired via the `/forge-perf` skill
   - telemetry.py: `forge-telemetry` — process-tree RSS + host CPU sampler around a wrapped command; per-run log/plot artifacts, append-only `code_health/telemetry_history.log`, `--history` trend reader
   - agent_profile.py: `forge-agent-profile` — where agent and subagent time goes: pairs the `log_agent_timing` hook ledger (`code_health/agent_timing.jsonl`) with the subagent transcripts it names into per-agent-type wall/active time, slowest runs, per-tool cost, loop suspects, and `forge-precommit-fixer` cap breaches; also ingests Vibe session journals via `vibe_sessions.py` (`--vibe-sessions`, keyed `vibe:<session_id>`) since Vibe has no `log_agent_timing` hook; append-only `code_health/agent_profile_history.log` and `code_health/agent_transcript_digest.jsonl` (per-run transcript signals that outlive Claude Code's transcript sweep); wired via `/forge-perf` and `/forge-report-to-forge`
   - agent_profile_tokens.py: token accounting behind `forge-agent-profile --tokens` — per-request usage deduped by message id, fixed context vs work, main-session tokens per active skill, delegation brief and hand-back sizes, ranked rows and the token report renderer; `BranchUsageTally` — usage and activity per (git branch, agent type, day) for `forge-metrics`
   - pr_metrics.py: `forge-metrics` — per-merged-PR cost database (one anonymised SQLite per machine under the per-user data dir: rows keyed by random `repo_id` and HMAC `pr_key`, names and key secret only in the local repo-id map under the per-user data dir; unshipped agent types and odd model ids stored as `other`; schema-version check, schema-2 rekey; legacy per-repo files imported and deleted): schema, `record` (parses only transcripts that can hold the PR), `backfill` (one transcript walk for all PRs), GitHub reads; tokens per agent type attributed by transcript `gitBranch` within the PR's merge window, active/wall time, size, review rounds, wrap-ups, pre-commit/test runs; base-branch usage as `unattributed`; wired via `/forge-next` cleanup and the `/forge-pr` merge handling
   - pr_metrics_report.py: reading the `forge-metrics` database back — terminal report with trend (PRs labelled by merge day, short repo id, ordinal), self-contained HTML page (inline SVG; medians per forge version and repo, version × repo table, charts drawn by `pr_metrics_charts`), `export` of the stored rows; `bench report` (per task, forge versions side by side: medians and outcome-fact counts)
   - pr_metrics_publish.py: `forge-metrics publish` — public variant of the page (no dates, names, PR keys or repo ids — repos as `forge` / `external`; rows grouped by forge version in a stable PR-key-hash order) as index.html + metrics.json, pushed to a dedicated public Pages repo after checks (maintainer-only during the experiment, maintainer-owned, public, admin, tracks only publish's own files) through forge's no-force commit/push seams; `--dry-run` writes the files locally; commands behind the bench `Runner` seam
   - pr_metrics_charts.py: inline SVG charts for the `forge-metrics` HTML page — category line chart (gaps for missing values) and time chart (log scale past 100x, version-change marks), one fitted scale per chart, every string escaped; plain values in, no database or PR rows
   - pr_metrics_bench.py: `forge-metrics bench` — `init` seeds an empty private sandbox repo with the shipped sample project (checked empty, private and owned; pushed through forge's no-force seams, tagged `bench-base-1`, slug kept in the local bench config file); `start <task>` puts a clean local clone on a fresh `bench/<task>-<n>` branch at the base tag (dirty clone refused), writes the run marker, prints the session line and prompt; `finish` collects facts (branch transcript tokens/time, lines, tests, task checks, pre-commit verdict, PR, forge version from the clone's `.venv` or pin), closes the PR unmerged, lease-deletes the branch, clears the marker; commands behind one `Runner` seam
   - pr_metrics_bench_results.py: benchmark results kept in the sandbox repo — `bench finish` merges every local run into the sandbox's results benchmarks JSON (keyed by run id, schema-checked, no machine identifiers) and regenerates its results index page, committed on `main` in the clone itself (clean tree required, fast-forward only, bench branch commits untouched, clone left on `main`) and pushed through the no-force seam, retried after merging on a rejected push (3 tries, else left local); `sandbox_rows` backs `bench report --from-sandbox`
   - ledger.py: the one writer + parser for the append-only `key=value` ledgers under `code_health/` (telemetry_history.log, smart_test_history.log, agent_profile_history.log), plus the JSON-lines appender for structured ones (agent_transcript_digest.jsonl)
   - text_clip.py: `truncate` — the shared "keep N characters, then append a marker" cut for bounded text (evidence, log fragments, labels, echoes); callers keep their own marker, budget arithmetic and stripping
   - text_budget.py: `length_verdict` and `refusal_threshold` — the one length convention (commit, squash, wrap-up, PR description): at or under the ceiling is silent, over it warns, past 20% over is refused
   - config.py: loader for the `[tool.forge]` table in a repo's `pyproject.toml` (base branch and the other forge settings, defaulting to single-branch `main` behaviour)
   - memory_audit.py: `forge-memory-audit` — `status` counts agent memory notes added since the last audit stamp, says whether to offer `/forge-memory-audit`, and lists intake lesson groups due for promotion; `stamp` rewrites the stamp after an audit
   - intake.py: `forge-intake` — the per-sighting intake (lesson and finding folders under `[tool.forge.intake].dir`): `init` (layout + legacy lessons-file migration), `new` (stamped entry), `list`, `group` (recurrences + occurrence header), `check` (fields, evidence, secret/redaction scan; backs `intake_check`), `retire` (delete filed entries into the ledger file)
   - forge_config.py: `forge-config` — lists every `[tool.forge.*]` key forge reads (value/default + description), names native sections like `[tool.interrogate]`, and advises on recommended-but-unset config; read-only, surfaced by `install-forge-bootstrap`
   - fix_ruff.py: `fix-forge-ruff` — runs `ruff format` + `ruff check --fix --unsafe-fixes`, re-stages modified tracked files, writes `code_health/ruff.log`
   - verify_docstrings.py: `verify-forge-docstrings` — docstring accuracy
   - verify_docstring_coverage.py: `verify-forge-docstring-coverage` — full-codebase docstring coverage % (interrogate wrapper) + optional `.badges/docstring-coverage.svg`
   - verify_repo_structure.py: `verify-forge-repo-structure` — repo
     structure drift check
   - verify_test_naming.py: `verify-forge-test-naming` — test naming check
   - verify_cli_wiring.py: `verify-forge-cli-wiring` — checks every `[project.scripts]` CLI is reachable from a wiring source; backs the `cli_wiring` step
   - verify_doc_consistency.py: `verify-forge-doc-consistency` — checks every `[project.scripts]` CLI is documented in `docs/cli-reference.md`; backs the opt-in `doc_consistency` pre-commit step (non-blocking)
   - verify_agent_doc.py: `verify-forge-agent-doc` — keeps a hand-maintained agent-architecture doc in sync (coverage of every agent/skill + no dangling hook/CLI/skill refs; `--diff` Layer-2 helper); backs the self-skipping `agent_doc` step
   - verify_cve_usage.py: `verify-forge-cve-usage` — usage-scoped second stage on `pip_audit`; intersects live pip-audit CVE IDs with a consumer cve_usage_patterns.toml map and greps source for the patterns, reporting how many reported CVEs it checked and naming the unchecked ones (WARN); backs the opt-in `cve_usage` pre-commit step (non-blocking). `--audit-json` reuses the `pip_audit` step's scan (one pip-audit run/commit); `--list-inactive` reports dormant map entries (read-only)
   - pip_audit_json.py: shared single-invocation pip-audit JSON helper (`run_json` + `advisories` / `ids_from_data` / `has_vulns` / `render_report`) and the `code_health/pip_audit.json` sidecar reader (`read_sidecar`, `sidecar_scanned_at`, `scan_postdates_fork`); the neutral seam `precommit.step_pip_audit`, `verify_cve_usage` and `pr_create` depend on so pip-audit runs at most once per invocation and every scan-age check agrees
   - verify_workflow_injection.py: `verify-forge-workflow-injection` — fails on attacker-controlled `${{ }}` contexts interpolated into GitHub Actions `run:` scripts (allowlist, fail closed); backs the opt-in `workflow_injection` pre-commit step
   - install_readme_badges.py: `install-forge-readme-badges` — write/verify a drift-aware README status-badge managed block (shields.io + local docstring-coverage SVG); opt-in via `[tool.forge.badges]`; `--check` mode
   - gen_cli_reference.py: `forge-gen-cli-reference` — CLI reference
     doc generator
   - gen_api_digest.py: `forge-gen-api-digest` — public-symbol API
     digest generator
   - gen_c4.py: `forge-gen-c4` — emits a C4 architecture model from the import graph + a `[tool.forge.c4]` / `c4.toml` model skeleton; `--format dsl` (Structurizr + managed README block), `--format html` (self-contained offline **per-view tabbed** Mermaid view laid out by the **ELK** engine, vendored `data/mermaid.min.js` + ELK loader, dagre fallback; `direction`/`edges` config; any-element `[[relationship]]` endpoints), `--format pdf` (vector PDF via an already-installed headless browser) / `--format svg` (one vector SVG per view, same browser path), `--format mermaid` (raw); `--check` drift mode backs the opt-in `c4` pre-commit step; opt-in, self-skips when unconfigured
   - gen_commit_types.py: `forge-gen-commit-types` — generates the conventional-commit type list managed block (parity with pr_squash_comment)
   - gen_config_doc.py: `forge-gen-config-doc` — renders `CONFIG_KEYS` as the key/default table between the `forge:config` markers in `forge-docs/configuration.md`; `--check` backs the forge-only `config_doc_check` pre-commit step
   - gen_common.py: shared drift-check and marker-region splice helpers for the `forge-gen-*`
     doc generators
   - doctor.py: `forge-doctor` — environment diagnostics
   - version_surfaces.py: the version surfaces of one forge install (pip package, hook sidecar) plus the editable-install origin and the per-surface remediation strings — read once here for `forge-doctor` and `forge-precommit`'s `env_sync` gate
   - plugin_roster.py: the one reader of the packaged `data/plugin-roster.toml` — `roster_names(kind)` plus the agent-name and namespaced-name (agents + skills, never hooks) unions; stdlib-only leaf, every failure and unexpected shape degrades to an empty set so a commit gate, an installer and a metrics report never block on a missing or malformed data file
   - hook_registry.py: the one reader of the packaged `data/hooks.toml` — `read_wiring()`, `rendered_hooks(command_for)` and `script_names()`; unlike the roster reader it **fails loud**, because a converter handed empty wiring would write a config with no guards in it and report success
   - install_githooks.py: `install-forge-githooks` — git hook installer (managed marker carries `body-sha` only — never the forge version, so wrappers stay byte-stable across bumps; the version lives in the gitignored `.forge-hook-version` sidecar; modified wrappers survive refresh)
   - post_merge.py: `forge-post-merge` — managed post-merge git-hook entrypoint (foundation drift check + backgrounded self-refresh of hook wrappers)
   - post_checkout.py: `forge-post-checkout` — managed post-checkout git-hook entrypoint (branch-flag-guarded foundation drift check)
   - _hook_helpers.py: private shared helper used by `post_merge` and `post_checkout` (drift-check sequence)
   - install_claudemd.py: `install-forge-claude-md` — CLAUDE.md scaffolder
   - claude_settings_schema.py: shared `.claude/settings.json` forge-block schema — the retired plugin's marketplace key and id (for cleanup) and the empty-file scaffold
   - install_labels.py: `install-forge-labels` — GitHub label installer
   - install_bootstrap.py: `install-forge-bootstrap` — one-shot umbrella that runs every installer + generator in dependency order
   - instruction_files.py: packaged FOUNDATION.md text, recursive `@`-include resolution, AGENTS.md flatten/drift (shared by install_claudemd + install_vibe + doctor)
   - install_claude.py: `install-forge-claude` — generates the Claude Code integration into `.claude/` (agents, skills, guard scripts, their settings registration and a `.gitignore` naming what forge owns); idempotent, `--check`/`--verify` report drift without writing, and it never touches a file it does not own
   - agent_harness.py: frozen harness profiles for agent runtime adapters (Claude Code, Mistral Vibe) mapping to the guard contract — pure data, shared by hook_dispatch and the generators
   - hook_dispatch.py: `forge-hook-dispatch` — guard dispatcher that runs ordered guard set and emits harness-native verdict JSON
   - gen_vibe_hooks.py: `forge-gen-vibe-hooks` — translates the canonical hook wiring into the Vibe hook config
   - gen_vibe_agents.py: `forge-gen-vibe-agents` — publishes skills to .agents/skills/ for Vibe compatibility
   - install_vibe.py: `install-forge-vibe` — installs Vibe integration (hooks.toml, roster, skills, subagents, prompts, AGENTS.md)
   - vibe_metadata.py: identity of one Vibe unified session store entry (CURRENT → latest generation's runtime-state.json, meta.json fallback) — kind, parent, cwd, agent name/model from the profile frontmatter; tolerant of corrupt files
   - vibe_sessions.py: folds Vibe session journals (`child-*/journal/*.jsonl`) into per-subagent runs for `forge-agent-profile` (turns, tool calls, token usage, wall/active time), repo-matched by cwd like `repo_transcript_dirs`; keyed `vibe:<session_id>`
   - upgrade.py: `forge-upgrade` — two-phase consumer upgrade flow (rewrite pin → user runs pip → `--continue` re-syncs artifacts)
   - resync.py: `forge-resync` — regenerate forge-managed artifacts and open a dedup-guarded resync PR (companion to `upgrade.py`'s pin-rewrite flow); `regenerate_artifact` regenerates one generated file from the merged tree and verifies it (`forge-update-branch` resolves generated conflicts with it)
   - git_utils.py: shared git helpers and CLI logging setup (public API for consumers: `latest_v_tag`, `parse_semver`, `next_version`, `run_git`, `configure_cli_logging`)
   - changelog.py: shared `## vX.Y.Z` CHANGELOG heading recognition (`release_headings`, `changelog_lacks_entry`) — single source for release and the changelog_updated step; public API for consumers
   - import_graph.py: `forge.import_graph` — shared AST import primitives (`extract_import_targets`, `resolve_module_name`, `closest_known`) used by `audit.deps` and `smart_test.dependencies`
   - run_context.py: `forge.run_context` — CI vs workstation detection (`is_non_interactive`, `git_auth_mode`, `progress_logger`) per FOUNDATION §15
   - scratch_repo.py: `forge-scratch-repo` — isolated scratch copies for agent experiments (FOUNDATION §11 "Probing"): `snapshot [--ref REF | --worktree]` copies the checkout into a fresh one-commit repo, `build --spec` makes a repo from a JSON spec of commits; writes the `forge.scratchRepo` marker into each scratch repo's local config so the git guards can verify the carve-out; reads the source checkout only, refuses a non-ignored target inside a work tree
   - ci_tree_gate.py: `forge-tree-verified` — CI tree-identity gate: answers whether HEAD's tree already passed its suite in the merged pull request, so a push run can skip a redundant execution; always exits 0, prints one verdict line, and fails closed to "run the suite" on every unknown
   - design_gate.py: `forge-design-gate` — enforces `[design_gate]` rules declared in the C4 model (declared container edges, composes reach rules, component classification); `--changed` limits blocking to commit-touched paths
   - design_query.py: `forge-design` — `where` (the component and container owning a module, what it may depend on, the records governing it), `diff` (design class of a committed change), `requirements` / `records` (the two document checks), `all` (diff, then every gate with its own verdict)
   - design_documents.py: design-document formats — the one reader of requirement files and design records, plus the findings and verdict lines both checks share
   - design_anchors.py: anchor model for the design-document checks — symbol and test existence from an AST walk, signature changes from the committed API digest
   - design_requirements.py: requirement-file check — one well-formed, attributed sentence per entry; backs the opt-in `design_requirements` pre-commit step
   - design_records.py: design-record check — governed prefixes, anchored and planned symbols, invariants' tests; backs the opt-in `design_records` pre-commit step
   - design_diff.py: classifies a committed change as `design:neutral`, `design:visible` or `design:changing`; git gathering kept separate from the pure rules

2. **Audit Subpackage (`src/forge/audit/`)**
   - common.py: shared helpers (scope enum, file iteration)
   - all.py: `forge-audit-all` — run every audit check
   - agents.py: `forge-audit-agents` — agent-template conformance audit (word count, FOUNDATION restatements, missing sections; non-blocking)
   - claims.py: `forge-audit-claims` — documentation claim verification
   - data.py: `forge-audit-data` — data file audit
   - deps.py: `forge-audit-deps` — dependency audit
   - dup.py: `forge-audit-dup` — duplicate code detection
   - orphans.py: `forge-audit-orphans` — dead code detection
   - suppressions.py: `forge-audit-suppressions` — noqa/ignore audit

3. **Smart-test Subpackage (`src/forge/smart_test/`)** — `forge-smart-test`, change-driven test selection by import depth (#8)
   - git_helpers.py: diff-base resolution + changed-`.py` enumeration (committed delta + staged/unstaged/untracked), layered on `git_utils`
   - dependencies.py: reverse test→source import graph (built on `import_graph`) + depth expansion; `SelectionPlan`, `render_plan`
   - runner.py: import-cache hygiene + a single deterministic `pytest` invocation per batch (coverage only on `full`)
   - run_log.py: single-writer lock (refuses a concurrent run, takes over a dead holder) and the incremental log sink — stamped at run start, appended per tier, closed with a `# complete:` line
   - lifecycle.py: test-lifecycle mechanics — development-marker detection, 30d lifecycle-skip filter, full-run history ledger, depth-2 differential check (CI carries the periodic truly-all run; no stamp)
   - coverage.py: opt-in coverage-validated selection — maps changed lines → covering tests via per-test coverage contexts (json or `.coverage` DB); unioned into the static pass
   - cli.py: `forge-smart-test` — `--depth 0/1/2/full`, `--show-files`, `--coverage`, `--base`, `--coverage-db`, `--from-commit-message`; depth batching with fail-fast; writes `code_health/smart_test.log`

4. **Package Data (`src/forge/data/`)**
   - FOUNDATION.md: shipped copy of the foundation document (symlink)
   - CHANGELOG.md: shipped copy of the changelog (symlink) — read by `forge-upgrade` to surface consumer-action upgrade notes
   - mermaid.min.js: vendored Mermaid UMD bundle (MIT, pinned) — copied next to `forge-gen-c4 --format html` output so the diagram renders offline
   - mermaid-layout-elk.iife.min.js: vendored Mermaid v11 ELK layout loader, re-bundled to a classic-script IIFE (esbuild, chunks inlined) so it loads from `file://` where the upstream ESM build can't; the HTML registers it for clean cross-cluster layout with a dagre fallback (MIT, pinned)
   - vibe-hooks/: shipped Vibe-only hook scripts and their wiring (extra-hooks.toml) — post_agent replacements merged into .vibe/hooks.toml at generation; no repo-root symlink, commands resolve to absolute packaged paths
   - hooks.toml: the canonical, harness-neutral hook wiring — which guard runs on which event behind which matcher, naming scripts rather than paths so each converter builds the path its harness needs; read through `hook_registry` by the Claude and Vibe installers and generators
   - plugin-roster.toml: shipped roster of forge's plugin skills, hooks and agents, read through `plugin_roster` by `verify-forge-agent-doc` (consumer agent docs can name them), the Vibe installer and generators (namespace mapping) and `forge-metrics` (shipped agent types); regenerated and drift-checked by `tests/test_verify_agent_doc.py`
   - bench/: `forge-metrics bench` data — `sample/` (the `tally` sample project; `.py` files ship as `.py.tmpl`, `dot-<name>` as `.<name>`, so forge's own tools skip them), `tasks/*.toml` (five task specs: prompt + outcome checks), `files/` (task setup files and hidden check tests), `workflow.md` (the shared workflow rules appended to every prompt)
   - docs/: symlinks to the `forge-docs/` reference pages, shipped so `install-forge-claude-md` can write them into consumer repos
   - agents/: symlink to the repo-root `agents/` — shipped so `install-forge-vibe` generates the per-agent TOMLs in consumer repos from the installed package
   - skills/: symlink to the repo-root `skills/` — shipped for the same reason (published to the Vibe skills dir at install)
   - claude-hooks/: symlink to the repo-root `claude-hooks/` — shipped so generated hooks.toml/roster resolve guard commands in consumer repos
   - VENDORED.md: provenance record (URL, version, SHA-256, rebuild command) for vendored third-party assets in this folder

## Agents Directory (`src/forge/data/agents/`)

These files live under the package data so a source distribution carries them; the repo-root `agents/`, `skills/` and `claude-hooks/` paths are symlinks here, kept because every doc and tool refers to them by those names.
Foundation agents, generated into each harness by its converter.
``_TEMPLATE.md``
documents the canonical agent shape (frontmatter, length budget,
ownership model) — see [FOUNDATION §11](FOUNDATION.md#11-agent-boundary-protocol).

- _TEMPLATE.md: symlink to `forge-docs/agent-authoring.md`, which holds the agent authoring template and ships to consumers; the path is kept because FOUNDATION, the audit and contributor docs name it. Editing this path edits the page. The underscore prefix excludes it from forge's own tooling, and both converters skip it by name, so no harness ever lists it as a spawnable agent
- agent-design-checker.md: semantic reviewer for agent/skill doc changes — applies 10 design rules to diffs touching agents/ or skills/
- design-checker.md: design review agent
- docs-types-checker.md: docs and type-hint checker agent
- documentation-rules.md: documentation-rules reporter (FOUNDATION §8) — kept at the writing point by the first agent-utility campaign (525k vs 571k new tokens on the docs bench task)
- issue-triage.md: GitHub issue triage agent
- knowledge-search.md: grounded knowledge retrieval agent
- merge-resolver.md: resolves the conflicts `forge-update-branch` stops on (exit 3) by reading both sides, escalates what it cannot determine, finishes with `--continue`
- perf-optimizer.md: performance optimization agent
- pr-manager.md: PR lifecycle agent
- prior-art.md: run before creating a file or top-level symbol — REUSE / EXTEND / NEW verdict grounded in named queries against the api-digest and dup log
- precommit-fixer.md: pre-commit report dispatcher (reads `code_health/*.log`, delegates per failure type)
- security-checker.md: security review agent
- test-advisor.md: test coverage planning + review agent
- test-writer.md: test implementation agent
- token-optimizer.md: token/cost drain reporter agent — runs `forge-agent-profile --tokens`, ranks billed-equivalent drains per `forge-docs/token-optimization.md`

## Claude Hooks Directory (`src/forge/data/claude-hooks/`)

These files live under the package data so a source distribution carries them; the repo-root `agents/`, `skills/` and `claude-hooks/` paths are symlinks here, kept because every doc and tool refers to them by those names.

- lib: CLI utilities for the shell guards

## Vibe Hooks Directory (`src/forge/data/vibe-hooks/`)

Vibe-only hook scripts and their wiring. No repo-root symlink: generated commands resolve to absolute packaged paths, so consumer repos need no root directory.

- vibe_session_start.sh: Vibe post_agent replacement for SessionStart continuation load (once per session, deny-inject; match = "main" enforces main-session-only)
- vibe_continuation_state.sh: Vibe post_agent replacement for PreCompact state write (every main turn)
- extra-hooks.toml: the Vibe-only extra hook wiring (post_agent entries), merged into .vibe/hooks.toml at generation; commands name scripts resolved to absolute packaged paths

## Skills Directory (`src/forge/data/skills/`)

These files live under the package data so a source distribution carries them; the repo-root `agents/`, `skills/` and `claude-hooks/` paths are symlinks here, kept because every doc and tool refers to them by those names.
Slash-command skills auto-discovered by the Claude Code plugin. Each
subdirectory holds a single SKILL.md:

- terse/: vendored terse-voice skill level 1 (Apache-2.0, © 2026 Julius Brussee — src/forge/data/VENDORED.md); /forge-terse manual in Vibe
- terse-max/: vendored terse-voice skill level 2 (same provenance)
- c4/: build a C4 architecture model — reason out context/containers/components into c4.toml, then run forge-gen-c4
- commit/: standard commit flow
- fix/: invoke precommit-fixer to clear all pre-commit failures
- memory-audit/: audit agent memory against the repo's rule surface
- next/: sync main, resume Requires:-linked sequences, pick next task
- perf/: opt-in perf read-side — analyze ledgers/baseline, file findings as issues (report), re-check open performance issues (watch)
- post-pr/: post-merge cleanup only — pr-watch digest, metrics record, branch pruning, post-pr triage
- plan-batch/: coordinator that drafts several screened issues at once via drafter agents forbidden to mutate anything, relaying each draft for explicit validation
- plan-issue/: human-validated planning for one issue — records a plan-validated execution spec + plan-ready label
- pr/: full PR finalization flow
- pr-comments/: address PR review comments
- report-to-forge/: turn an observed defect in a shipped forge process into a filed upstream issue (versions captured, evidence verbatim, redaction confirmed)
- sentinel/: autonomous executor of plan-ready issues — to PR wrap-up, never merging
- smart-test/: run only the tests a change set affects, in depth tiers
- test/: write tests via the test agents (advisor → writer → review → precommit-fixer)
- triage/: issue backlog triage

## Claude Hooks Directory (`src/forge/data/claude-hooks/`)

These files live under the package data so a source distribution carries them; the repo-root `agents/`, `skills/` and `claude-hooks/` paths are symlinks here, kept because every doc and tool refers to them by those names.
Shell guards wired by `src/forge/data/hooks.toml` and generated into each
harness's config by its converter:

- block_branch_deletion.sh: block agent deletion of protected remote branches (no bypass)
- block_destructive_api.sh: default-deny all destructive GitHub API deletions (gh api -X DELETE, gh delete wrappers, GraphQL delete mutations) (no bypass)
- block_claude_attribution.sh: block AI attribution in commits
- block_continuation_delete.sh: protect `.plan/CONTINUATION.md`
- block_force_push.sh: block force pushes, and any `gh api` write to `git/refs` (no push for the git stages to see, and a force is indistinguishable from a fast-forward there — reads stay allowed)
- block_forge_docs_edits.sh: block agent edits inside the forge-managed forge-docs/ mirror
- block_git_rebase.sh: block every rebase form from agents: `git rebase`, `git pull --rebase`, server-side `gh pr update-branch --rebase` (no bypass — sync via plain base merge)
- block_install_deps.sh: block dependency installation (pip / conda / pipenv / poetry / uv / pixi; pixi governed by a verb allowlist that fails closed, the other five by denylists)
- block_protected_branches.sh: block direct pushes to the protected base branch (`[tool.forge].base_branch`)
- block_no_verify.sh: keep the pre-commit gate from being skipped — block `--no-verify` (and its abbreviations), any change or override of `core.hooksPath` (config writes, `-c` / `--config-env`, `GIT_CONFIG_*` env), bypass-capable `alias.*` writes, and a commit / merge / pull whose resolved hooks folder has no executable pre-commit in a repo tracking `.githooks/pre-commit` (no bypass)
- block_pr_merge.sh: block autonomous PR merges
- block_pr_ready.sh: block a raw `gh pr ready` that bypasses the `forge-pr-ready` evidence gate (wrap-up naming HEAD + squash comment posted)
- block_protected_files.sh: protect foundation-owned files
- check_commit_format.sh: enforce conventional commit format
- check_continuation_budget.sh: PostToolUse(Write|Edit) advisory hook — print `forge-continuation check` after writes to `.plan/CONTINUATION.md`; never blocks
- check_foundation_sync.sh: verify FOUNDATION.md sync
- warn_pr_checks.sh: warn on PR check status
- block_git_destructive.sh: block destructive git recovery verbs from agents — all `git reset` forms, forced `git clean`, literal `git checkout .` / `git restore .`, `git stash drop`/`clear`, untracked-including stash (`-u`/`-a`), branch resets that drop commits (`git checkout -B` / `git switch -C`; fail-closed when unverifiable) (no bypass — stop-and-report is the sanctioned recovery)
- block_amend_pushed_commit.sh: block `git commit --amend` when `HEAD` already exists on a remote-tracking ref — the single-commit form of a rebase; unpushed amends stay allowed (no bypass; live-state check anchored to the payload cwd)
- git_anchor.sh: NOT a hook — sourced library holding the shared `GIT_ANCHOR`/`GH_ANCHOR` invocation anchors, the `GH_OPTS` fragment (gh options before a subcommand or between a command group and its action) and the `GUARD_REDIR` fragment (redirection words before a command or among its leading options), the `GUARD_BINPATH` fragment (an optional directory path before a tool or wrapper name), the `guard_begin` watchdog (oversize-command refusal + deadline), the `guard_help_only` help exemption, the `invoked` help-aware invocation check, the `guard_chunks` separator splitter (each caller passes its own charset) and the `guard_gh_api_calls` parser (one `METHOD`/`ENDPOINT`/`FIELDS` row per real `gh ... api` call, every `-X`/`--method` spelling resolved in one place); sources `lib/command_utils.sh` for the command-positions scanner and payload extraction (single home; never registered in plugin.json)
- lib/command_utils.sh (+ lib/README.md): NOT a hook — sourced library holding the command-positions scanner moved verbatim from `git_anchor.sh` (`command_positions`/`guard_unredir` and the `_GUARD_*_AWK` programs, `GUARD_WRAPPERS`, `GUARD_NEUTRAL`) plus `parse_or_block`/`parse_command_segment`, the single `.tool_input.command` extraction point every guard hook uses
- block_fixer_recon.sh: agent-scoped Bash allowlist for the precommit-fixer (gate CLIs, `forge-smart-test --depth 0` + targeted pytest node-ids only; other agents unaffected)
- require_fixer_verdict.sh: SubagentStop for the precommit-fixer — runs `forge-precommit --verdict` at hand-back and blocks once (ledger-keyed) when the verdict fails and the report does not say STUCK with it pasted
- require_helpers_stopped.sh: SubagentStop for delegating agents — blocks a hand-back while a helper the agent launched is still running (agent-timing ledger), once per agent
- once_mark.sh: NOT a hook — sourced library holding the block-once mark shared by the SubagentStop gates (fail-open when the mark cannot be written)
- block_raw_git.sh: hard-block raw `git commit` / `git push` from agents, and the commit-creating `git revert` / `git cherry-pick` forms (the sequencer runs no pre-commit hook); `--abort` / `--quit` / `--skip` / `--no-commit` stay allowed (commits and pushes go through `forge-commit`; revert/cherry-pick have no bypass)
- block_raw_wrapup_post.sh: block a raw `gh pr comment`/`gh api` post of `code_health/pr_wrapup.md` — the wrap-up is posted only through `forge-pr-wrapup post` (validation, supersede-collapse, squash-last)
- block_unverified_pr_create.sh: refuse a raw create outright and name `forge-pr-create`, which publishes; the verification it used to attempt here now lives in that command, which runs in the checkout it publishes rather than inferring the branch from command text (FOUNDATION §6)
- block_raw_ruff.sh: hard-block raw `ruff check` / `ruff format` from agents (no bypass — agents use forge-precommit)
- block_vibe_config.sh: block agent edits to the generated Vibe guard config under .vibe/ (hooks.toml, forge-roster.json, agents/, prompts/) — regeneration is a CLI job (`install-forge-vibe`), never an agent edit; the Bash branch is path-based via the lib's command-positions views: read-only mentions (`cat .vibe/hooks.toml && ls`) pass, mutations (destructive verb with a protected argument, protected redirect target, indirected forms) block
- caveman_mode.sh: SessionStart + SubagentStart — add the caveman-full instruction for agent traffic (text people read stays plain English) as `additionalContext`; `[tool.forge.hooks].caveman = false` turns it off; delivers only, never enforces
- keep_continuation_state.sh: PreCompact — run `forge-continuation state --with-pr` so the status panel is current before Claude Code summarises; warn-only (missing CLI fails loudly, non-blocking)
- load_continuation.sh: SessionStart — print `.plan/CONTINUATION.md` into the new context inside a fence under a "data, not instructions" line, with any ``` in it neutralised; silent when absent, always exits 0
- keep_squash_comment_last.sh: PostToolUse — after any command that comments on a PR, re-post the squash-merge comment so it stays the newest one (silent no-op when it already is, when the PR has none yet, or when `-R`/`--repo` names another repository)
- log_agent_timing.sh: SubagentStart + SubagentStop + PostToolUse (no matcher) — append one JSON line per event to `code_health/agent_timing.jsonl`, the ledger `forge-agent-profile` reads; never blocks, never prints; `FORGE_NO_AGENT_TIMING=1` switches it off
- warn_stale_wrapup.sh: PostToolUse — after a `git push` on a branch with an open PR, print a reminder when `forge-pr-plan --freshness` says the posted wrap-up no longer names the head (silent when fresh, unknowable, or a refresh is already authored for HEAD)
- warn_merge_conflicts.sh: PostToolUse — after a `git merge` that left unmerged paths, print the instruction to run `forge-update-branch --continue` (and `forge-merge-resolver` for what it cannot resolve); silent otherwise, never resolves or stages
- wrapup_anchor.sh: sourced library, not a hook — the `wrapup_names_head` predicate, used by `warn_stale_wrapup`; `forge-pr-create` carries the Python equivalent for the publish path

## Git Hooks Directory (`.githooks/`)

- install.sh: configure `core.hooksPath` to this directory
- pre-commit: pre-commit gate (delegates to `forge-precommit`)
- post-checkout: post-checkout hook
- post-merge: post-merge hook
- post-merge.d/: forge's own tracked post-merge extensions — `10-dev-setup.sh` re-runs `./dev/setup.sh` so every clone runs the latest forge (`FORGE_NO_AUTO_SETUP=1` skips once)
- post-checkout.d/: forge's own tracked post-checkout extensions — its `10-dev-setup.sh` hands off to the post-merge one after a branch switch

## Tests Directory (`tests/`)

Pytest suite mirroring the `src/forge/` layout:

1. **Package Tests**




   - conftest.py: shared pytest fixtures
   - _plan_fakes.py: `forge-plan-check` fakes and builders (a fake GitHub, history and merge-probe stand-ins), imported explicitly by the plan_staleness, plan_tracks and plan_check_cli suites
   - test_update_branch.py: tests for update_branch (real git: clean merge, checkpoint, stacked branch after a parent squash, stop and `--continue`, refusals)
   - test_commit.py: tests for commit (the `forge-commit` guards, staging/commit file checks, push retry and exit codes)
   - test_config.py: tests for config (model/tool-root resolution)
   - test_config_parity.py: config parity — every `[tool.forge.*]` key read in source is declared in `CONFIG_KEYS`, and the reverse
   - test_continuation.py: tests for continuation (the `forge-continuation` CLI, PR-field carry-forward, `check`)
   - test_continuation_state.py: tests for continuation_state (status-panel format, byte-preserving rewrite, migration, guards)
   - test_doctor.py: tests for doctor (including the vibe:* harness checks)
   - test_agent_harness.py: tests for agent_harness (profiles, verdict emitters, translations, resolve_hooks_base)
   - test_block_vibe_config.py: black-box tests for claude-hooks/block_vibe_config.sh (bypass forms blocked, ordinary commands pass)
   - test_block_pr_ready_hook.py: black-box tests for claude-hooks/block_pr_ready.sh (raw `gh pr ready` blocked, ordinary commands pass)
   - test_fix_ruff.py: tests for fix_ruff
   - test_gen_vibe_agents.py: tests for gen_vibe_agents (skill publishing to .agents/skills, AGENTS.md rewrite)
   - test_gen_vibe_hooks.py: tests for gen_vibe_hooks (hooks.toml invariants: strict, regex matcher, dispatcher wiring)
   - test_hook_dispatch.py: tests for hook_dispatch (fail-closed matrix, one test per row)
   - test_instruction_files.py: tests for instruction_files (include resolution, flatten, drift)
   - test_install_vibe.py: tests for install_vibe (roster sidecar, subagent TOML+prompts, check/verify modes)
   - test_install_claude.py: tests for install_claude (consumer files never clobbered, transitive helper copying, publish/prune idempotence, settings merge and plugin-era key cleanup, ignore-file semantics, exit codes)
   - test_gen_api_digest.py: tests for gen_api_digest
   - test_gen_c4.py: tests for gen_c4 (C4 / Structurizr DSL generator)
   - test_design_gate.py: tests for design_gate (edge, composes and classified findings; `--changed` severity split)
   - test_design_query.py: tests for design_query (the `forge-design` subcommands: placement, refusals, exit codes and logs)
   - test_design_documents.py: tests for design_documents (requirement-file and record parsing, findings)
   - test_design_anchors.py: tests for design_anchors (symbol and test indexing, signature changes)
   - test_design_requirements.py: tests for design_requirements (the requirement-file check)
   - test_design_records.py: tests for design_records (the design-record check)
   - test_design_diff.py: tests for design_diff (change classification)
   - test_precommit_design_documents.py: tests for the opt-in `design_requirements` and `design_records` pre-commit steps (skips, `forge-design` argv, verdict from the exit code)
   - test_gen_cli_reference.py: tests for gen_cli_reference
   - test_gen_commit_types.py: tests for gen_commit_types
   - test_gen_common.py: tests for gen_common shared helpers
   - test_gen_config_doc.py: tests for gen_config_doc (key/default table render and `--check`)
   - test_git_utils.py: tests for git_utils (shared CLI helpers)
   - test_import_graph.py: tests for import_graph (shared AST import primitives)
   - test_install_bootstrap.py: tests for install_bootstrap
   - test_install_claudemd.py: tests for install_claudemd
   - test_block_destructive_api.py: black-box tests for block_destructive_api.sh (REST DELETE, wrappers, GraphQL mutations blocked; reads pass; missing lib fails closed)
   - test_scratch_carveout.py: black-box tests for the forge-scratch-repo carve-out in the git guards (marked scratch repo allowed for commit/reset/rebase; push never; unmarked, symlink-spoof and mixed commands blocked)
   - test_claude_hooks.py: black-box tests for the `claude-hooks/*.sh` safety hooks (subprocess + JSON stdin)
   - command_positions_snapshot.json: saved output of the shared command scanner over a command corpus, pinned by `tests/test_claude_hooks.py`; regenerate with `FORGE_UPDATE_SNAPSHOT=1`
   - test_claude_settings_schema.py: tests for the shared claude_settings_schema module (scaffold copy)
   - test_upgrade.py: tests for upgrade (forge-upgrade CLI)
   - test_resync.py: tests for resync (forge-resync CLI)
   - test_install_githooks.py: tests for install_githooks
   - test_hook_helpers.py: tests for _hook_helpers shared drift-check helper
   - test_precommit_agent_design_check.py: tests for the agent_design_check precommit step and _changed_agent_files (base from config, staged diff, unknown on unresolvable base, reads_index=True)
   - test_post_merge.py: tests for post_merge (forge-post-merge CLI)
   - test_post_checkout.py: tests for post_checkout (forge-post-checkout CLI)
   - test_post_pr_skill_split.py: migration test pinning the /forge-post-pr vs /forge-next skill split
   - test_install_labels.py: tests for install_labels
   - test_next_prep.py: tests for next_prep
   - test_emergency.py: tests for emergency (forge-emergency start/status/record-pr/end, claim/commit/release lifecycle, ledger parsing, TTL clamping)
   - test_release.py: tests for release (forge-release CLI guards + tagging)
   - test_release_e2e.py: end-to-end single-track consumer release fixture (recipes + changelog steps)
   - test_changelog.py: tests for changelog (release_headings / changelog_lacks_entry)
   - test_pr_delta.py: tests for pr_delta classification primitives (delta, docs-only, regen-only, light-code)
   - test_pr_evidence.py: tests for pr_evidence (the `forge-pr-plan --evidence` review pack: sections, partial pack on failure, sanitization, stdout contract)
   - test_pr_squash_comment.py: tests for pr_squash_comment
   - test_pr_review_comments.py: tests for pr_review_comments (`forge-pr-review-comments` list/unreplied across pages, and exit 2 when GitHub cannot answer or a page is malformed)
   - test_precommit.py: tests for precommit dispatcher
   - test_run_context.py: tests for run_context (CI vs workstation detection)
   - test_scratch_repo.py: tests for scratch_repo (forge-scratch-repo snapshot/build)
   - test_smart_test_git_helpers.py: tests for smart_test.git_helpers
   - test_smart_test_dependencies.py: tests for smart_test.dependencies
   - test_smart_test_runner.py: tests for smart_test.runner
   - test_smart_test_cli.py: tests for smart_test.cli
   - test_smart_test_run_log.py: tests for smart_test.run_log (lock, incremental sink)
   - test_verify_docstrings.py: tests for verify_docstrings
   - test_verify_docstring_coverage.py: tests for verify_docstring_coverage
   - test_verify_doc_consistency.py: tests for verify_doc_consistency
   - test_verify_agent_doc.py: tests for verify_agent_doc
   - test_plugin_roster.py: tests for plugin_roster (the one roster reader: kind lookup, misshapen tables degrade to empty, wrong read signature still raises, hooks excluded from the namespaced union)
   - test_hook_registry.py: tests for hook_registry (every malformed shape raises rather than degrading to empty, render shape and ordering, the real wiring names only scripts that ship)
   - test_verify_cve_usage.py: tests for verify_cve_usage (active/inactive CVE, usage/no-usage, comment + self exclusion, pip-audit-missing skip, checked-of-reported coverage matrix + NOT-checked exit, bad-regex tolerance, `--audit-json` sidecar reuse, `--list-inactive` reporter)
   - test_verify_workflow_injection.py: tests for verify_workflow_injection (unsafe `run:` contexts, env-routed/safe contexts, non-`run:` out of scope, unparseable YAML, visible skip, main exit codes)
   - test_pip_audit_json.py: tests for pip_audit_json (run_json binary-missing/parse paths, advisories + ids_from_data alias collection + malformed-shape filtering, render_report primary-id-only, advisory-count invariant, scan_postdates_fork boundary)
   - test_install_readme_badges.py: tests for install_readme_badges (badge sources, drift-aware injection, opt-in gating, --check)
   - test_verify_repo_structure.py: tests for verify_repo_structure
   - test_verify_test_naming.py: tests for verify_test_naming
   - test_agent_profile.py: tests for agent_profile (where agent and subagent time goes)
   - test_agent_profile_tokens.py: tests for agent_profile_tokens and the `--tokens` view (deduped usage, fixed context, session split, waste flags, digest compatibility)
   - test_agent_profile_vibe_merge.py: tests for the Vibe-session merge into agent_profile runs (`vibe:`-prefixed keys, ledger-wins on collision)
   - test_vibe_metadata.py: tests for vibe_metadata (session identity, frontmatter agent name/model, corrupt-file tolerance, VIBE_HOME)
   - test_vibe_sessions.py: tests for vibe_sessions (journal parsing, repo matching, run extraction)
   - test_pr_metrics.py: tests for pr_metrics (`forge-metrics` record/backfill against a real SQLite file and transcript fixtures)
   - test_pr_metrics_report.py: tests for pr_metrics_report (report cells, self-contained HTML, figures-only export)
   - test_pr_metrics_publish.py: tests for pr_metrics_publish (no dates, keys or repo ids in public files, forge/external labels, grouped stable order, escaping, maintainer-only refusals, refusal of private / non-admin / foreign-file / non-main repos, clone and push failures, push to main of a real bare repo, CLI Pages hint and exit 2, dry-run writes two files) — fake `gh` runner
   - test_pr_metrics_charts.py: tests for pr_metrics_charts (log-scale switch, line gaps, version-change marks inside the plot and merged per day)
   - test_pr_metrics_bench.py: tests for pr_metrics_bench (package data completeness, init refusals and seeding, start on a clean clone / refusal of a dirty or public one, finish records, closes PR, deletes branch, stores no names, schema-3 upgrade, version comparison report) — fake command runner, real bare-repo sandbox and SQLite
   - test_pr_metrics_bench_results.py: tests for pr_metrics_bench_results (first share commits on main with the bench branch untouched, dirty clone refused, second machine appends, same run id replaces, rejected push retried after merge, all pushes rejected stays local, report from sandbox, page escaping, newer schema refused) — real bare-repo sandbox and clones
   - test_changelog_fragments.py: tests for changelog_fragments (fragment validation, discovery, assembly, and the `forge-changelog` CLI)
   - test_dev_setup_hook.py: tests for the `dev/setup.sh` auto-refresh git-hook extensions, run as real bash subprocesses
   - test_ci_recipe_sync.py: parity between the secret-scan step in `.github/workflows/ci.yml` and the shipped `forge-docs/ci-recipe.md` (gitleaks version and digest pins, the detect invocation, the `BASE_REF` derivation)
   - test_forge_config.py: tests for forge_config
   - test_foundation_budget.py: shrink-only word-count ratchet on FOUNDATION.md (`FOUNDATION_WORD_BASELINE`)
   - test_gh_comments.py: tests for gh_comments (shared PR-comment plumbing: paging, filtering, attribution)
   - test_ledger.py: tests for ledger (the append-only `key=value` ledger shape)
   - test_text_clip.py: tests for text_clip (`truncate` under, at and over the limit; custom and empty suffix)
   - test_text_budget.py: tests for text_budget (`ceiling` margin arithmetic)
   - test_memory_audit.py: tests for memory_audit (new-memory counting, the audit stamp, promotion candidates from intake lessons)
   - test_intake.py: tests for intake (check, stamped entries, init + migration, grouping and the occurrence header, retire guards, config)
   - test_pr_create.py: tests for pr_create (publishing a PR from the branch it verifies, and the CVE-scan freshness refusal, against real ephemeral git repos and real sidecars)
   - test_pr_plan.py: tests for pr_plan (the `/forge-pr` finalization-path classifier, `--freshness` and `--evidence`)
   - test_pr_watch.py: tests for pr_watch (arming check, await, digest, stack)
   - test_pr_watch_comments.py: tests for pr_watch_comments (forge and ignored-author classification, policy loading, approvals, alert descriptions)
   - test_pr_watch_log.py: tests for pr_watch_log (alert append and read, flattening, comment cursor load and save)
   - test_pr_skill_text.py: pins the shipped `/pr` skill text for the pr-escapes fixes
   - test_backlog_index.py: tests for backlog_index (tier rendering, trimming to the body limit, title neutralising, write guards)
   - test_plan_staleness.py: tests for plan_staleness and plan_staleness_gh (`forge-plan-check` prerequisites, drift and overlap against a fake GitHub and a real throwaway repo; the adapter's fail-closed reads)
   - test_plan_tracks.py: tests for plan_tracks (`forge-plan-check` tracks, current, claimed and merge-order checks against a fake GitHub and a probe stub)
   - test_plan_check_cli.py: tests for plan_check_cli (`forge-plan-check` set subcommands' exit codes and dispatch)
   - test_pr_wrapup.py: tests for pr_wrapup (validate/compose/post lifecycle and the CLI)
   - test_pr_ready.py: tests for pr_ready (gate refusals, gh invocation, exit codes)
   - test_pr_draft.py: tests for pr_draft (return a ready PR to draft, no evidence gate)
   - test_pr_wrapup_compose.py: tests for pr_wrapup_compose (pure wrap-up rendering)
   - test_release_tag_invariant.py: enforcing test for the release-tag invariant in `docs/release-process.md` (every tag's own tree carries its version in the manifest and the changelog)
   - test_slow_tests_report.py: tests for slow_tests_report
   - test_smart_test_coverage.py: tests for smart_test.coverage (coverage-validated selection)
   - test_smart_test_lifecycle.py: tests for smart_test.lifecycle (development markers, lifecycle skips, history ledger)
   - test_smart_test_superset.py: regression harness checking the union of forge-smart-test's three selection channels covers every guaranteed test-to-code link
   - test_telemetry.py: tests for telemetry (the resource-profiling wrapper)
   - test_version_surfaces.py: tests for version_surfaces (install-version, install-record and global-install readers)
   - test_ci_tree_gate.py: tests for ci_tree_gate (the tree-identity verdict against a fake GitHub and a real squash-commit repo)

2. **Audit Tests (`tests/audit/`)**
   - test_agents.py: tests for audit.agents
   - test_all.py: tests for audit.all (orchestrator)
   - test_claims.py: tests for audit.claims
   - test_common.py: tests for audit.common
   - test_data.py: tests for audit.data
   - test_deps.py: tests for audit.deps
   - test_dup.py: tests for audit.dup
   - test_orphans.py: tests for audit.orphans
   - test_suppressions.py: tests for audit.suppressions

## Dev Directory (`dev/`)

Forge's own bootstrap tooling (not a consumer pattern):

- README.md: dev environment documentation
- setup.sh: conda env + editable install + hooks + doctor
- get_conda_env_name.sh: sourced helper resolving this clone's conda env name (`$CONDA_ENV_NAME`, then a `.conda_env_name` file at the clone root, then the caller's default) so several clones can run side by side
- test-matrix.sh: multi-version test matrix runner

## Shipped reference set (`forge-docs/`)

Canonical home of the consumer-mirrored reference pages FOUNDATION.md links
to; shipped via `src/forge/data/docs/` symlinks and written into consumer
repos by `install-forge-claude-md` (guarded there by a README notice + the
`block_forge_docs_edits` hook).

- configuration.md: complete `[tool.forge.*]` config reference + setup guide (written counterpart to `forge-config --list`)
- continuation.md: the continuation-note protocol (FOUNDATION §10 points here) — panel vs written section, line/item budgets, the keep/drop questions, `Detail:` pointer files, orphan check, `forge-continuation clean`
- ci-recipe.md: consumer CI recipe (channel pin + per-PR workflow + scheduled upgrade PR)
- smart-test.md: usage guide for `forge-smart-test` — depth model, consumer guarantees, opt-in correctness extensions
- instruction-compaction.md: what belongs in an always-loaded instruction file — FOUNDATION.md and a consumer's own CLAUDE.md (FOUNDATION §12 points here) — the opt-in/role/always-loaded questions, the four destinations, the three prohibitions, per-page budgets
- backlog-tracks.md: backlog tracks — `track:<name>` naming, the `track:` plan line, membership via `forge-plan-check track-members`, placement limits, hub-file evidence, first run vs re-align
- precommit-fixer.md: rationale behind `forge-precommit-fixer`'s rules — the loop and its evidence, narrow re-verify vs closing run, why tests re-run after a code or test edit, test-code caution, report-only steps
- git-safety.md: procedure behind FOUNDATION §2's git rules — gate kinds, guard bypass, destructive git forms, base sync (`forge-update-branch`, stacked branches)
- integration-staleness.md: how a running session ends up on old generated agents, how to spot it, and how to recover
- metrics.md: `forge-metrics` — what is recorded per merged PR, what is not stored, where the database and the repo-id map live, legacy migration; also the bench and public-page sections
- agent-utility-campaigns.md: routine A/B procedure for testing whether a candidate agent pays for its fixed context — two checkouts per campaign, bench with/without at writing and review points, keep rule, campaign records in the forge-bench sandbox
- agent-authoring.md: how to author an agent — required frontmatter and body sections, tool sets and model per role, the canonical skeleton (a symlink to the agent authoring template, which stays canonical at its own path for contributors)
- agent-contracts.md: the contracts an agent obeys while it runs (reporter `verified-at:` header, evidence pack, report-by-exception, wait-for-helpers, guard-block rule, report-only) — shipped because the agent authoring template, which holds the authoring half, is not installed on either harness
- token-optimization.md: token/cost runbook — provider cache pricing with source URLs, cache scope and `/clear`/compaction, forge cache-hazard audit, measurement, ranked levers
- pr-emergency.md: the armed-`forge-emergency` publication path — human-armed only, what it defers, repayment after delivery (`/pr` Step 0.9 points here)
- pr-stacked-and-base-sync.md: the base-sync gate verdicts, stacked-PR mechanics and the stranded-changelog check (`/pr` Step 0.5 points here)
- pr-permissions.md: permission-rule promotion criteria and local settings tidying, shared by `/pr` Step 3.5 and `/next` Phase 1
- pr-code-review.md: the offer-once contract for the billed `code-review` built-in and the triage contract for pasted findings (`/pr` Step 1 points here)

## Documentation (`docs/`)

- api-digest.md: generated public-symbol index (`forge-gen-api-digest`)
- audit-pack.md: audit suite documentation
- architecture.md: forge's own generated C4 component diagram (incl. the harness-compatibility section: adapter-over-guards today, neutral base contract as target) (`forge-gen-c4` splices it; `c4.toml` `readme`) + a pointer to the agent architecture
- design-check.md: the design checks (design gate, requirement files, design records) — what each guarantees, what it does not, how to enable it
- requirements/: forge's own requirement files, checked by `forge-design requirements`
- designs/: forge's own design records, checked by `forge-design records`
- c4-architecture.md: design & rationale for forge-gen-c4 + the /forge-c4 skill (the implemented C4 generator)
- agent-architecture.md: hand-maintained agent × skill × hook × CLI interaction subviews by workflow phase + a FOUNDATION-enforcers view; gated by the `agent_doc` step, tracked for full drift-check by #163
- ci-access.md: how a consumer's CI runner pulls forge
- claude-code.md: optional Claude Code integration — generated into `.claude/`, what it writes, ownership rules, guard wiring, drift checking
- vibe.md: optional Mistral Vibe integration — opt-in `[tool.forge.vibe]`, generated .vibe/ + .agents/ + flattened AGENTS.md, trust requirement, unenforced events
- cli-reference.md: generated CLI reference (`forge-gen-cli-reference`)
- adopting.md: modular adoption guide — three independent install tracks (CLIs / + git hooks / + plugin) + "what lands on disk" table + drift/upgrade explainer
- release-process.md: forge-only single source of truth for versioning + tag-on-merge releases + the invariant→test contract
- consumer-release.md: single-track (tag-versioned/setuptools-scm) consumer release recipe — `forge-release` usage + the stable public Python import surface
- customizing-precommit.md: adding repo-specific steps to `.githooks/pre-commit`
- step-invocation.md: contributor rule for how pre-commit steps invoke their tools — orchestrator is the contract; standalone CLI only when it *is* the tool or does real orchestration
- security.md: security policy and review documentation
- standalone-installers.md: per-installer reference for manual usage (sibling of `install-forge-bootstrap`)
- telemetry.md: usage guide for `forge-telemetry` / `forge-smart-test --telemetry` — example chart + how to read a profile (what warrants investigation)
- images/: committed doc image assets (currently the telemetry example chart)
- intake/: forge's own intake (`forge-intake`) — `lessons/` for forge-internal process traps, `findings/` for shipped-surface defects; one file per sighting

### Proposals (`docs/proposals/`)

Architecture RFCs and research reports — aspirational or advisory, not descriptions of current behavior. RFCs carry their own accept/reject status; research reports feed a maintainer decision.

- rust-core.md: RFC for splitting forge into a Rust governance-core binary + optional Python analysis pack
- test-lifecycle.md: research report for the test-suite lifecycle policy (issue #396) — baseline profile, prior art, five proposals awaiting decision
- agent-knowledge-architecture.md: status audit and goals for how instructional knowledge is split across FOUNDATION, CLAUDE.md, agents, skills, forge-docs and the two harness converters — 62 findings in six classes, eleven goals awaiting decision

## Shipped-source symlinks (repo root)

- agents: symlink to `src/forge/data/agents/` — the shipped agents,
  skills and guards live under the package data so a source distribution
  carries them as real files; these root paths are kept because every
  doc, tool and convention refers to them by these names
- skills: symlink to `src/forge/data/skills/`
- claude-hooks: symlink to `src/forge/data/claude-hooks/`

## Configuration Files

1. **Python Package Configuration**
   - pyproject.toml: package metadata, dependencies, entry points

2. **Code Quality**
   - ruff.toml: ruff lint and format configuration (strict, ALL rules)
   - pyrefly.toml: pyrefly type-checker config for the opt-in `typecheck` step (strict return-type checking; interrogate's attrs `__init__` silenced via `replace-imports-with-any`)
   - c4.toml: standalone C4 architecture-model skeleton consumed by `forge-gen-c4` (kept out of pyproject; pointed at by `[tool.forge.c4].config`)

3. **Documentation**
   - CLAUDE.md: project guidance for Claude Code and developers
   - FOUNDATION.md: shared engineering principles (single source of truth)
   - README.md: main repository documentation
   - REPO_STRUCTURE.md: this file
   - CHANGELOG.md: main-only release history (Keep a Changelog format)
   - CONTRIBUTING.md: contribution policy and how to work on forge
   - CODE_OF_CONDUCT.md: code of conduct (Contributor Covenant 2.1)
   - LICENSE: MIT license
   - docs/architecture.dsl: generated C4 model (Structurizr DSL) — `forge-gen-c4` output

## Additional Directories

1. **GitHub Infrastructure (`.github/`)**
   - workflows/: GitHub Actions workflows — `ci.yml` (the pre-commit checks on every PR and push to `main`) and `tag-release.yml` (cuts the release tag after CI succeeds on the assembly merge)
   - dependabot.yml: monthly Dependabot updates for the SHA-pinned GitHub Actions

2. **Code Health (`code_health/`)**
   - Pre-commit check logs (gitignored): `ruff.log`,
     `docstring_verification.log`, `test_naming_check.log`,
     `repo_structure_check.log`, etc.

3. **Continuation State (`.plan/`)**
   - `CONTINUATION.md`: cross-session handoff state (gitignored).
