# CLI Reference

Forge's console-script CLIs are its real public surface. This page documents each CLI's command-line interface, captured from its `--help` output.

> **Generated file — do not edit by hand.** Regenerate with `forge-gen-cli-reference`; check for drift with `forge-gen-cli-reference --check`.

## fix-forge-ruff

```text
usage: fix-forge-ruff [-h] [--scope {all,diff}] [dirs ...]

Run `ruff format` + `ruff check --fix --unsafe-fixes` in-place, re-stage the
files that were already staged (failing if ruff rewrote a partly-staged file),
and write code_health/ruff.log. In CI, report only: `ruff format --check` +
`ruff check --no-fix`, nothing rewritten or re-staged.

positional arguments:
  dirs                Source dirs to fix. If empty, resolve from
                      [tool.forge].source_dirs / smart auto-detect.

options:
  -h, --help          show this help message and exit
  --scope {all,diff}  'all' (whole source tree, the default) or 'diff' (only
                      files modified vs main). 'diff' ignores positional dirs.
```

## forge-agent-profile

```text
usage: forge-agent-profile [-h] [--ledger LEDGER] [--transcripts TRANSCRIPTS]
                           [--vibe-sessions VIBE_SESSIONS]
                           [--agent-type AGENT_TYPE] [--since SINCE]
                           [--last LAST] [--top TOP] [--label LABEL] [--json]
                           [--history] [--edits] [--session SESSION]
                           [--no-history] [--tokens]

Report where agent and subagent time goes, and which files a subagent wrote
(writes only its own code_health/ ledgers, always exits 0).

options:
  -h, --help            show this help message and exit
  --ledger LEDGER       Hook ledger (default: agent_timing.jsonl in the log
                        directory — <repo>/code_health/, or
                        $FORGE_CODE_HEALTH_DIR when set).
  --transcripts TRANSCRIPTS
                        Transcripts directory (~/.claude/projects/<encoded-
                        cwd>) to scan for runs the ledger does not name; it
                        backfills only what Claude Code still keeps.
  --vibe-sessions VIBE_SESSIONS
                        Vibe unified session store to scan for subagent runs
                        the ledger does not name, and — with --tokens — root
                        (main) sessions (default:
                        $VIBE_HOME/logs/session/unified, else
                        ~/.vibe/logs/session/unified, when it exists).
  --agent-type AGENT_TYPE
                        Only runs of this agent type (e.g. forge-precommit-
                        fixer).
  --since SINCE         Only runs starting at or after this ISO-8601 instant.
  --last LAST           Only the N most recent runs.
  --top TOP             Slowest runs to list (default 10).
  --label LABEL         Label for the history line.
  --json                Emit JSON instead of the text report.
  --history             Render the append-only history ledger.
  --edits               Report which uncommitted files a subagent wrote, not
                        the caller.
  --session SESSION     Restrict --edits to one session id (the ledger is
                        shared per clone).
  --no-history          Do not append to the history ledger or refresh the
                        transcript digest.
  --tokens              Rank token use by agent type, launching skill and
                        main-session skill, with waste flags. Reads this
                        checkout's Claude Code transcripts
                        (~/.claude/projects/<encoded path>) unless
                        --transcripts names another directory, and Vibe root
                        sessions from the unified store (--vibe-sessions).
```

## forge-audit-agents

```text
usage: forge-audit-agents [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                          [--output OUTPUT]

Measure forge agents against the canonical template in forge-docs/agent-
authoring.md. Non-blocking initially; promoted after Layer 3 trim PRs.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Accepted for parity with the other forge-audit-* CLIs;
                        this audit reads every file it covers, untracked ones
                        included, at either scope.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
```

## forge-audit-all

```text
usage: forge-audit-all [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                       [--only [{suppressions,agents,dup,deps,orphans,data,claims,layering} ...]]
                       [--output OUTPUT]

Run every forge-audit-* script and aggregate results.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
  --roots [ROOTS ...]
  --only [{suppressions,agents,dup,deps,orphans,data,claims,layering} ...]
                        Run only these sub-audits (default: all).
  --output OUTPUT       Override summary log path (default: audit_summary.log
                        in the log directory — code_health/, or
                        $FORGE_CODE_HEALTH_DIR when set).
```

## forge-audit-claims

```text
usage: forge-audit-claims [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                          [--output OUTPUT] [--no-default-lexicon]

Extract domain claims from docstrings/comments for verification.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
  --no-default-lexicon  Disable the built-in lexicon (use only forge-audit-
                        claims.toml).
```

## forge-audit-data

```text
usage: forge-audit-data [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                        [--output OUTPUT]

Structured-data integrity (CSV alignment + parse checks).

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
```

## forge-audit-deps

```text
usage: forge-audit-deps [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                        [--output OUTPUT]
                        [--distance-threshold DISTANCE_THRESHOLD] [--tree]

Module dependency analysis (cycles + Martin I/A/D metrics). Also renders a
readable dependency tree to code_health/audit_deps_tree.log.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
  --distance-threshold DISTANCE_THRESHOLD
                        Report modules with main-sequence distance above this
                        value (default: 0.7).
  --tree                Print the rendered dependency tree to stdout. The tree
                        is always written to code_health/audit_deps_tree.log
                        regardless of this flag.
```

## forge-audit-dup

```text
usage: forge-audit-dup [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                       [--output OUTPUT] [--min-tokens MIN_TOKENS]
                       [--jaccard-threshold JACCARD_THRESHOLD]
                       [--shingle-size SHINGLE_SIZE]

Detect duplicate / near-duplicate / name-colliding functions. Changed scope
matches changed-file units against a full-tree index, so prior art in
unchanged files is found.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
  --min-tokens MIN_TOKENS
                        Skip functions with fewer normalized tokens (default:
                        30).
  --jaccard-threshold JACCARD_THRESHOLD
                        Minimum Jaccard similarity for near-duplicate report
                        (default: 0.85).
  --shingle-size SHINGLE_SIZE
                        K-gram shingle window (default: 5).
```

## forge-audit-layering

```text
usage: forge-audit-layering [-h] [--scope {full,changed}]
                            [--roots [ROOTS ...]] [--output OUTPUT]

Enforce layer-composition contracts: every direct child of a configured layer
must compose the layers named in its composes_all_of clause. Blocking only for
added/moved modules.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
```

## forge-audit-orphans

```text
usage: forge-audit-orphans [-h] [--scope {full,changed}] [--roots [ROOTS ...]]
                           [--output OUTPUT] [--min-confidence MIN_CONFIDENCE]

Detect unused code via vulture (>= min-confidence).

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
  --min-confidence MIN_CONFIDENCE
                        Minimum vulture confidence (0-100) to report (default:
                        80).
```

## forge-audit-suppressions

```text
usage: forge-audit-suppressions [-h] [--scope {full,changed}]
                                [--roots [ROOTS ...]] [--output OUTPUT]

List lint/type/coverage suppressions and resolve rule names.

options:
  -h, --help            show this help message and exit
  --scope {full,changed}
                        Audit scope. 'full' scans roots; 'changed' limits the
                        report to tracked files modified vs the configured
                        base branch (committed, staged or not); untracked
                        files are never treated as changed, and the log
                        summary names them.
  --roots [ROOTS ...]   Source dirs to scan when --scope=full. Auto-detected
                        if omitted.
  --output OUTPUT       Override log path. Defaults to audit_<name>.log in the
                        log directory (code_health/, or $FORGE_CODE_HEALTH_DIR
                        when set).
```

## forge-backlog-index

```text
usage: forge-backlog-index [-h] [--lane LABEL=HEADING] [--dry-run]
                           [--if-stale-hours H] [--stale-scan]

Render the 📋 Backlog Index from live GitHub data and write it (exit 0 written,
1 refused, 2 GitHub unreadable).

options:
  -h, --help            show this help message and exit
  --lane LABEL=HEADING  Extra section for issues carrying LABEL; they leave
                        the tier sections.
  --dry-run             Print the body and its size; write nothing.
  --if-stale-hours H    Self-skip (exit 0) when the Index was updated less
                        than H hours ago, so a caller on a frequent event
                        refreshes it at most that often.
  --stale-scan          Print stale-scan candidate issue numbers, one per line
                        (print-only; writes nothing), and exit 0 — or 2 when
                        the open-issue listing could not be read.
```

## forge-changelog

```text
usage: forge-changelog [-h]
                       {check,next-version,release,assemble,auto-tag,tag-gaps,release-pr,restrand} ...

Changelog fragments: validate pending entries, assemble them into CHANGELOG.md
at release (single writer). Shared-heading repos: `restrand` repairs stranded
entries mechanically.

positional arguments:
  {check,next-version,release,assemble,auto-tag,tag-gaps,release-pr,restrand}
    check               validate pending changelog.d/ fragments
    next-version        print the computed next release version — latest v*
                        tag + max level over the UNRELEASED fragments;
                        fragments already in a tag's tree assemble under that
                        tag and never bump again
    release             assemble CHANGELOG.md under the computed next version
                        and stage everything — never commits; consumes the
                        pending fragments, so prefer `release-pr` unless you
                        mean to commit it yourself
    assemble            collate fragments into CHANGELOG.md under a version
    auto-tag            tag HEAD from fragments merged since the last tag
                        (tag-per-merge CI seam; pushes the tag only; never
                        tags a repo with a plugin manifest, which is tagged at
                        the assembly merge)
    tag-gaps            report commits that brought changelog fragments but
                        carry no release tag of their own (reads git only, so
                        it catches a lost tag whatever stopped it)
    release-pr          branch, stage, commit and open the assembly PR for the
                        pending fragments (scheduled CI seam; merge stays
                        human)
    restrand            move entries stranded under released headings to the
                        next slot (shared-heading mode; stages, never commits)

options:
  -h, --help            show this help message and exit
```

## forge-commit

```text
usage: forge-commit [-h] [-m MESSAGE] [--push] [--push-only] [--wip-sync]
                    [--base REF]
                    [paths ...]

Commit exactly the named files with forge's guards enforced. Commits are local
by default; --push / --push-only push, gated on publication evidence (never
force, never to a protected branch).

positional arguments:
  paths                 Files to commit (repo-relative).

options:
  -h, --help            show this help message and exit
  -m, --message MESSAGE
                        Commit message (conventional title).
  --push                Push after committing. The push is refused unless
                        publication evidence exists: a wrap-up naming the
                        current HEAD, an open PR for the branch, or an armed
                        forge-emergency.
  --push-only           Push commits that already exist (no new commit),
                        through the same gates.
  --wip-sync            Checkpoint the whole working tree (forge-update-branch
                        takes one itself): no files named, message starts
                        'wip-sync:', gate deferred to the next real commit.
                        Pushes only with --push.
  --base REF            Explicit PR base ref for this commit's pre-commit
                        gate, for a stacked branch before its PR exists:
                        threaded to the hook as FORGE_PR_BASE_REF — below
                        GITHUB_BASE_REF, above the open-PR and configured-base
                        fallbacks. Real commits only.
```

## forge-config

```text
usage: forge-config [-h] [--list]

List the [tool.forge.*] config forge reads in this repo, with current values /
defaults, the native tool sections forge reads, and advice on recommended-but-
unset keys.

options:
  -h, --help  show this help message and exit
  --list      List forge config + advice (the default action).
```

## forge-continuation

```text
usage: forge-continuation [-h] {state,check,clean,reset,handoff} ...

Keep .plan/CONTINUATION.md's generated status panel current and check its
written section's line budget.

positional arguments:
  {state,check,clean,reset,handoff}
    state               Rewrite the status panel; every byte outside it stays
                        identical.
    check               Report the written section's line/item usage against
                        [tool.forge.continuation].judgment_max_lines /
                        judgment_max_items, dangling Detail pointers and
                        orphan detail files, plus lines naming landed work;
                        exit 1 on bad markers.
    clean               Delete .plan/ detail files that no Detail: pointer
                        names and that are older than --days; never touches
                        CONTINUATION.md.
    reset               Replace the written section with a skeleton and
                        regenerate the panel; refuses on live work unless
                        --force.
    handoff             Pre-/clear ritual: refresh the panel with PR state,
                        collapse landed-#N lines to `- PR #N merged`, run
                        check --strict, and print the safe-to-clear verdict or
                        the blockers.

options:
  -h, --help            show this help message and exit
```

## forge-design-gate

```text
usage: forge-design-gate [-h] [--changed]

Enforce [design_gate] rules declared in the C4 model: declared container
edges, composes reach rules, component classification. --changed limits
blocking to commit-touched paths.

options:
  -h, --help  show this help message and exit
  --changed   only findings in added/moved paths refuse; older ones are listed
```

## forge-doctor

```text
usage: forge-doctor [-h] [--json] [--skip-plugin-checks]
                    [--harness {auto,all,claude,vibe}]

Validate a forge install in the current environment.

options:
  -h, --help            show this help message and exit
  --json                Emit JSON instead of human-readable output.
  --skip-plugin-checks  Skip the Claude Code integration check entirely.
                        Useful for consumers who only adopt the pip CLIs.
                        Implies --harness vibe when no --harness is given.
  --harness {auto,all,claude,vibe}
                        Which agent harness registration layer to check:
                        'claude' checks the Claude Code plugin install, 'vibe'
                        checks .vibe/ + .agents/ + trust, 'all' checks both,
                        'auto' (default) checks only the harnesses detected on
                        this system — a harness that is not installed is
                        skipped, never failed. Common checks (CLIs, gh, git
                        hooks) always run.
```

## forge-emergency

```text
usage: forge-emergency [-h] {start,status,record-pr,end} ...

One-shot deferred-verification bypass with a public ledger issue. Arms exactly
one `wrapup-mode: emergency` publication; every safety hook stays fully
enforced, and so does pre-commit apart from the two environment-sync steps
that self-skip in CI.

positional arguments:
  {start,status,record-pr,end}
    start               arm one bypass (files the ledger first)
    status              print armed/claimed/spent/expired state
    record-pr           record the emergency PR number when forge-pr-create
                        could not tell whether its publish created one
    end                 close the ledger once the debt is repaid

options:
  -h, --help            show this help message and exit
```

## forge-gen-api-digest

```text
usage: forge-gen-api-digest [-h] [--roots [ROOTS ...]] [--check]
                            [--symbol REGEX]

Generate docs/api-digest.md indexing top-level functions and classes (public
API and internal helpers).

options:
  -h, --help           show this help message and exit
  --roots [ROOTS ...]  Source dirs to scan. Auto-detected (src/ or packages)
                       if omitted.
  --check              Verify docs/api-digest.md is in sync; do not write.
  --symbol REGEX       Query mode: print digest entries matching REGEX (module
                       path, signature, or summary; case-insensitive) and exit
                       0 on match, 1 on none. Queries live source, not the
                       committed doc.
```

## forge-gen-c4

```text
usage: forge-gen-c4 [-h] [--format {dsl,html,pdf,svg,mermaid}]
                    [--roots [ROOTS ...]] [--check] [--output OUTPUT]

Generate a C4 architecture model from the import graph + a [tool.forge.c4] /
c4.toml model. Emits Structurizr DSL (default), a self-contained offline HTML
view, a vector PDF, per-view SVG files, or raw Mermaid.

options:
  -h, --help            show this help message and exit
  --format {dsl,html,pdf,svg,mermaid}
                        Output: 'dsl' (Structurizr + README block, default),
                        'html' (offline view), 'pdf' (vector PDF via a
                        headless browser), 'svg' (one vector SVG file per
                        view, via a headless browser), or 'mermaid' (raw
                        Mermaid to stdout).
  --roots [ROOTS ...]   Source dirs to scan. Defaults to the repo's configured
                        source roots.
  --check               Verify the committed artifact is in sync; do not
                        write.
  --output OUTPUT       Override the output path. Use '-' to write to stdout.
```

## forge-gen-cli-reference

```text
usage: forge-gen-cli-reference [-h] [--check]

Generate docs/cli-reference.md from forge CLI --help output.

options:
  -h, --help  show this help message and exit
  --check     Verify docs/cli-reference.md is in sync; do not write.
```

## forge-gen-commit-types

```text
usage: forge-gen-commit-types [-h] [--check]

Regenerate the conventional-commit alternation in claude-
hooks/check_commit_format.sh from the canonical CONVENTIONAL_COMMIT_TYPES
tuple in forge.pr_squash_comment.

options:
  -h, --help  show this help message and exit
  --check     Verify the managed block matches the canonical alternation
              without writing. Exit 1 on drift.
```

## forge-gen-config-doc

```text
usage: forge-gen-config-doc [-h] [--check]

Regenerate the key tables in forge-docs/configuration.md from
forge.forge_config.CONFIG_KEYS.

options:
  -h, --help  show this help message and exit
  --check     Verify every region is in sync without writing. Exit 1 on drift.
```

## forge-gen-vibe-agents

```text
usage: forge-gen-vibe-agents [-h] [--check] [--repo-root REPO_ROOT]

Publish skills to .agents/skills/ for Vibe compatibility

options:
  -h, --help            show this help message and exit
  --check               Check mode: don't write, just report what would be
                        done.
  --repo-root REPO_ROOT
                        Repository root directory (default: current
                        directory).
```

## forge-gen-vibe-hooks

```text
usage: forge-gen-vibe-hooks [-h] [--check] [--verify] [--repo-root REPO_ROOT]

Generate Vibe's hook config from forge's canonical wiring

options:
  -h, --help            show this help message and exit
  --check               Check mode: don't write, just report what would be
                        done.
  --verify              Verify existing .vibe/hooks.toml has strict=true on
                        blocking entries.
  --repo-root REPO_ROOT
                        Repository root directory (default: current
                        directory).
```

## forge-hook-dispatch

```text
usage: forge-hook-dispatch [-h] --harness {claude,vibe} --event EVENT
                           [--roster ROSTER] [--matcher MATCHER]

Dispatch hook events to forge guard scripts. Reads harness JSON from stdin,
runs ordered guards, emits verdict to stdout.

options:
  -h, --help            show this help message and exit
  --harness {claude,vibe}
                        Agent harness name (claude or vibe).
  --event EVENT         Event name (e.g., pre_tool, PreToolUse).
  --roster ROSTER       Path to roster sidecar file (default: .vibe/forge-
                        roster.json for vibe).
  --matcher MATCHER     Vibe tool matcher selecting the guard subset (e.g.
                        "re:bash|process_start"); the hooks.toml entry's
                        match. When omitted, the payload's tool_name decides.
```

## forge-intake

```text
usage: forge-intake [-h] {init,new,list,group,check,retire} ...

Record, check, group and retire sightings of problems.

positional arguments:
  {init,new,list,group,check,retire}
    init                create the intake layout; migrate docs/lessons.md
    new                 write a stamped entry
    list                list every entry
    group               show likely recurrences
    check               validate entries (pre-commit step intake_check)
    retire              delete filed entries; record them in the ledger

options:
  -h, --help            show this help message and exit
```

## forge-memory-audit

```text
usage: forge-memory-audit [-h] {status,stamp} ...

Count agent memories added since the last /forge-memory-audit.

positional arguments:
  {status,stamp}
    status        print the new-memory count and whether to offer the audit
    stamp         record the current memories as audited

options:
  -h, --help      show this help message and exit
```

## forge-metrics

```text
usage: forge-metrics [-h] [--db DB] [--transcripts TRANSCRIPTS]
                     {record,backfill,report,export,publish,bench} ...

Per-PR cost metrics (tokens, time, size) in a local database.

positional arguments:
  {record,backfill,report,export,publish,bench}
    record              Record one merged PR (replaces its rows).
    backfill            Record merged PRs not yet recorded.
    report              Print per-PR cost and the trend.
    export              Write the anonymised rows as JSON.
    publish             Push the public page (no names, no dates) to a
                        dedicated Pages repo.
    bench               Run fixed tasks by hand in a sandbox repo to compare
                        forge versions.

options:
  -h, --help            show this help message and exit
  --db DB               Database file (default: one per machine).
  --transcripts TRANSCRIPTS
                        Transcript directory to read instead of every
                        checkout's (repeatable).
```

## forge-next-prep

```text
usage: forge-next-prep [-h] [--no-prune-branches] [--prune-remote] [--no-sync]

Prepare main for the next task: fetch + pull --ff-only, prune stale local
branches. Cuts no tag. Used by the /forge-next skill.

options:
  -h, --help           show this help message and exit
  --no-prune-branches  Skip the stale-branch prune step.
  --prune-remote       Delete origin branches whose same-repo PR merged into
                       the base branch and whose tip is unchanged since
                       (lease-pinned to the merged commit). Branches with an
                       open PR, no merged PR, or a moved tip are reported and
                       left alone. Off by default.
  --no-sync            Skip the fetch/checkout/pull steps and operate on the
                       current HEAD (tags are still fetched for the version
                       comparison). For CI tag jobs that check out the exact
                       validated SHA — syncing to the branch tip would re-
                       introduce the race the pinned checkout exists to
                       prevent.
```

## forge-plan-check

```text
usage: forge-plan-check [-h]
                        {prerequisites,eligible,drift,overlap,tracks,track-members,current,merge-order,track-order,claim,claimed} ...

Mechanical premise and prerequisite checks for a plan, or a set of issues or
PRs (exit 0 clean, 1 finding, 2 unknown or refused).

positional arguments:
  {prerequisites,eligible,drift,overlap,tracks,track-members,current,merge-order,track-order,claim,claimed}
    prerequisites       Have all Requires: entries landed?
    eligible            Is the issue plannable (author write access or
                        endorsed)?
    drift               Merges touching the plan's files since.
    overlap             Open issues naming a merged PR's files.
    tracks              Open issues sharing files with each other and with
                        open PRs.
    track-members       Open issues whose authenticated plan places them in a
                        track.
    current             Merges touching each issue's files since it was filed.
    merge-order         Probe open PRs for conflicts and suggest a merge
                        order.
    track-order         Rank open track: groups by tier, category, size,
                        newest member.
    claim               Collision check over taken-up claims on an issue;
                        --post claims it after a clean check.
    claimed             Open issues whose taken-up claim is still in
                        execution; prints bare issue IDs, one per line, unless
                        --json is given.

options:
  -h, --help            show this help message and exit
```

## forge-post-checkout

```text
usage: forge-post-checkout [-h] [prev_head] [new_head] [branch_flag]

Forge-managed post-checkout git-hook entrypoint. Invoked by the thin
.githooks/post-checkout wrapper. Runs the foundation drift check only when the
HEAD actually moved (branch_flag == '1') and only interactively (FOUNDATION
§15); consumer .d extensions run in any non-CI context.

positional arguments:
  prev_head    prior HEAD (passed by git)
  new_head     new HEAD (passed by git)
  branch_flag  '1' for branch-changing checkouts; '0' for file-level checkouts

options:
  -h, --help   show this help message and exit
```

## forge-post-merge

```text
usage: forge-post-merge [-h] [squash_flag]

Forge-managed post-merge git-hook entrypoint. Invoked by the thin
.githooks/post-merge wrapper. Runs the foundation drift check and backgrounds
a self-refresh of managed hook wrappers (both skipped in any non-interactive
context per FOUNDATION §15); consumer .d extensions run in any non-CI context.

positional arguments:
  squash_flag  squash-merge status flag passed by git (1=squash, 0=otherwise);
               ignored

options:
  -h, --help   show this help message and exit
```

## forge-pr-create

```text
usage: forge-pr-create [-h] --base BASE --title TITLE --body-file BODY_FILE
                       [--draft]
                       ...

Verify the branch being published, then create its pull request.

positional arguments:
  passthrough           Extra gh flags after `--`, passed through untouched.

options:
  -h, --help            show this help message and exit
  --base BASE           Base branch for the PR.
  --title TITLE         PR title.
  --body-file BODY_FILE
                        File holding the PR body.
  --draft               Open it as a draft.
```

## forge-pr-draft

```text
usage: forge-pr-draft [-h] pr

Return PR <N> to draft (gh pr ready --undo). No evidence gate: withdrawing a
readiness claim verifies nothing.

positional arguments:
  pr          Pull request number to draft.

options:
  -h, --help  show this help message and exit
```

## forge-pr-plan

```text
usage: forge-pr-plan [-h] [--base REF] [--pr N] [--freshness]
                     [--repo OWNER/REPO] [--evidence]

options:
  -h, --help         show this help message and exit
  --base REF         Base ref the PR targets (e.g. origin/main); the
                     classified diff is BASE...HEAD. Required unless
                     --freshness.
  --pr N             Existing PR number — enables the delta path (reads the
                     PR's verified-at: comments via gh). Omit when no PR
                     exists yet.
  --freshness        Read-only mode: report whether PR --pr's newest posted
                     wrap-up (verified-at:) still names its current head;
                     emits {fresh, head_oid, latest_verified_at, reason,
                     cause}. Needs --pr; ignores --base.
  --repo OWNER/REPO  Explicit repo slug for gh calls (default: resolved from
                     the checkout's origin remote). Makes --freshness work
                     outside a checkout.
  --evidence         Also write the review evidence pack to
                     code_health/pr_evidence.log after the plan; the plan JSON
                     and exit code do not change, and a pack failure is only
                     logged. Ignored with --freshness.
```

## forge-pr-ready

```text
usage: forge-pr-ready [-h] pr

Refuse unless the PR's wrap-up names HEAD and its squash comment is posted,
then run gh pr ready.

positional arguments:
  pr          Pull request number to ready.

options:
  -h, --help  show this help message and exit
```

## forge-pr-review-comments

```text
usage: forge-pr-review-comments [-h] {list,unreplied} ...

Read every review comment on a PR (all pages) and find the threads nobody has
replied to. Exit 2 means GitHub could not answer — unknown, never 'none
unreplied'.

positional arguments:
  {list,unreplied}
    list            print every review comment, one JSON object per line
    unreplied       print the ids of top-level comments without a reply (exit
                    1 when any, 0 when none)

options:
  -h, --help        show this help message and exit
```

## forge-pr-squash-comment

```text
usage: forge-pr-squash-comment [-h] (--pr PR | --dry-run) [--title TITLE]
                               [--bullet TEXT]

Post the squash-merge body as the PR's newest comment. The title is the PR
title — GitHub prefills it. Rules per FOUNDATION §6.

options:
  -h, --help     show this help message and exit
  --pr PR        PR number to comment on. With --bullet: syncs the PR title,
                 posts the message and prunes older squash comments. Without:
                 re-posts the existing one so it is the newest comment again.
  --dry-run      Print the wrapped body to stdout and the per-part word counts
                 to stderr; do not call gh.
  --title TITLE  Squash title (conventional-commit format). Required with
                 --bullet; the PR title is forced to match it.
  --bullet TEXT  Bullet line, optionally opening with the changelog bullets it
                 covers: '[1,4-6] text'. Repeat up to 5 times; under 3 warns
                 but still posts. Every changelog bullet must be claimed by
                 some bullet or the post is refused; run --dry-run to see them
                 numbered. The claim never appears in the posted message.
```

## forge-pr-watch

```text
usage: forge-pr-watch [-h] {await,digest,stack} ...

Wait for a PR event worth acting on, and report what the waiting already
caught.

positional arguments:
  {await,digest,stack}
    await               Wait for the first event on a PR that a session must
                        hear (merge, close, CI failure, conflict, review
                        comment), print it and exit. Run it as a background
                        job: the exit is the delivery.
    digest              Report what waiting already alerted on, including the
                        events that do not interrupt a session (the log's read
                        end).
    stack               List open PRs in stack (dependency) order with state.

options:
  -h, --help            show this help message and exit
```

## forge-pr-wrapup

```text
usage: forge-pr-wrapup [-h] {compose,validate,post} ...

Compose, validate and post the PR wrap-up comment (FOUNDATION §6).

positional arguments:
  {compose,validate,post}
    compose             write code_health/pr_wrapup.md with slots for the
                        judgment parts
    validate            check a wrap-up body; exit 2 listing violations
    post                validate, refuse a stale/conflicting/behind branch
                        (exit 3), refresh CI Status and Issue Management,
                        post, append the CONTINUATION record

options:
  -h, --help            show this help message and exit
```

## forge-precommit

```text
usage: forge-precommit [-h] [--json] [--skip STEP[,STEP...]]
                       [--only STEP[,STEP...]] [--freshness] [--verdict]
                       [--list-files]

Run the forge pre-commit check sequence: ruff (format + check, self-healing
with --unsafe-fixes on failure; report-only in CI) + docstring verification
(diff vs main) + test-name verification (diff vs main) + repo-structure
verification (REPO_STRUCTURE.md vs the tree) + pip-audit (non-blocking) — when
applicable. Locally, ruff fixes apply automatically on every run and fixed
files are re-staged; in CI ruff only reports. Pytest is not in the default
sequence — run it in CI or wire it into .githooks/pre-commit explicitly. Used
by any repo that adopts forge via install-forge-githooks.

options:
  -h, --help            show this help message and exit
  --json                Emit a JSON summary on stdout instead of human output.
  --skip STEP[,STEP...]
                        Force-skip these steps for this run (repeatable or
                        comma-separated).
  --only STEP[,STEP...]
                        Run exactly these steps (repeatable or comma-
                        separated). With --freshness: report only these log
                        names.
  --freshness           Run no steps: report each code_health/*.log (except
                        the append-only *_history.log files) as fresh, stale,
                        unstamped or unknown against the current working tree,
                        or n/a for a step that checks the environment rather
                        than files, or orphaned when nothing forge runs still
                        writes it. A log named in --only reports missing when
                        absent and history when it is an append-only log.
                        Always exits 0.
  --verdict             Run no steps: print each enabled step's result from
                        the last full run and exit 1 unless every one passed
                        (PASS/WARN/SKIP) and that run and the step logs
                        describe the current tree and no untracked file went
                        unchecked. A NOTE line names those files and the steps
                        that skipped them. Paste its output instead of
                        summarising pre-commit results.
  --list-files          Run no steps and require no tool binaries: print each
                        selected step's file set as '<step>: <path>' lines
                        (steps named in --only, or every step with a file-set
                        selection), i.e. exactly what the step would hand its
                        tool. Steps without a file-set selection print
                        nothing. Always exits 0.
```

## forge-release

```text
usage: forge-release [-h] (--bump {major,minor,patch} | --from-changelog)
                     [--dry-run]

Cut a vX.Y.Z release tag for a single-track, tag-versioned (setuptools-scm)
repo: clean tree + on base branch + CHANGELOG entry present, then annotated
tag + push.

options:
  -h, --help            show this help message and exit
  --bump {major,minor,patch}
                        Semver increment to apply to the latest v* tag.
  --from-changelog      Cut the version the CHANGELOG.md top heading declares.
                        Idempotent (already tagged → exit 0); the tag-on-merge
                        CI mode — see forge-docs/ci-recipe.md.
  --dry-run             Report the tag that would be cut and exit without
                        tagging.
```

## forge-resync

```text
usage: forge-resync [-h]

Regenerate forge-managed artifacts and open a dedup-guarded resync PR when
they drifted.

options:
  -h, --help  show this help message and exit
```

## forge-scratch-repo

```text
usage: forge-scratch-repo [-h] {snapshot,build} ...

Create an isolated scratch copy or scratch repo for experiments (FOUNDATION
§11 'Probing'). Prints the new directory's absolute path.

positional arguments:
  {snapshot,build}
    snapshot        One-commit copy of the current checkout.
    build           Repo built from a JSON spec of commits.

options:
  -h, --help        show this help message and exit
```

## forge-slow-tests-report

```text
usage: forge-slow-tests-report [-h] [--log LOG] [--top TOP] [--out OUT]
                               [--baseline [BASELINE]]
                               [--update-baseline [UPDATE_BASELINE]]
                               [--coverage-json PATH]

Parse pytest --durations sections from a log (or stdin) and print the slowest
tests, merged across all batches.

options:
  -h, --help            show this help message and exit
  --log LOG             Path to the pytest log to parse, or '-' for stdin
                        (default: <code_health>/pytest.log).
  --top TOP             Number of slowest tests to show (default: 25).
  --out OUT             Also write the report to this file (e.g.
                        code_health/slow_tests.log).
  --baseline [BASELINE]
                        Compare against a committed duration baseline and
                        append a WARN-shaped regression block (default path:
                        .forge-test-durations.json).
  --update-baseline [UPDATE_BASELINE]
                        Rewrite the baseline from this run's durations — run
                        deliberately, in a dedicated chore(perf) PR (default
                        path: .forge-test-durations.json).
  --coverage-json PATH  Rank tests by unique covered statements per second,
                        from a `coverage json --show-contexts` export (record
                        it with pytest --cov-context=test).
```

## forge-smart-test

```text
usage: forge-smart-test [-h] [--depth {0,1,2,full}] [--show-files]
                        [--coverage] [--all-tests] [--telemetry] [--base BASE]
                        [--from-commit-message]
                        [--coverage-json COVERAGE_JSON] [--history]
                        [--lifecycle]

Run only the tests a change set affects, in escalating import-depth tiers with
fail-fast. Depth full runs the whole suite with coverage.

options:
  -h, --help            show this help message and exit
  --depth {0,1,2,full}  Selection depth: 0/1/2 import hops, or full (default:
                        1).
  --show-files          Print the selected-test plan and exit without running
                        pytest.
  --coverage            Enable coverage (always on for --depth full).
  --all-tests           With --depth full: run truly everything — disable the
                        lifecycle deselection of stale development-marked
                        files.
  --telemetry           Sample RSS/CPU during the run via forge-telemetry
                        (needs the [telemetry] extra; degrades to an
                        unprofiled run when absent).
  --base BASE           Ref to diff against for change detection (default:
                        auto-detect).
  --from-commit-message
                        Override --depth from a [depth-N]/[full] directive in
                        the branch's commits (base..HEAD, newest first); logs
                        the resolved tier when none is found.
  --coverage-json COVERAGE_JSON
                        Path to a `coverage json --show-contexts` export;
                        unions tests covering a changed line into the
                        selection (enables coverage validation).
  --history             Print the recorded full-run history (wall time, file
                        counts, development fraction, lifecycle skips,
                        differential mismatches) and exit without running
                        tests.
  --lifecycle           Print which test files are development-marked and how
                        long each has gone untouched, and exit without running
                        tests.
```

## forge-telemetry

```text
usage: forge-telemetry [-h] [--label LABEL] [--history]

Sample process-tree RSS + host CPU while a command runs; write
code_health/telemetry.log (+ .png with matplotlib).

options:
  -h, --help     show this help message and exit
  --label LABEL  suffix the artifacts as telemetry_<label>.log/.png so a retry
                 never overwrites the run before it (env:
                 FORGE_TELEMETRY_LABEL; the flag wins)
  --history      print the run-history trend table from
                 code_health/telemetry_history.log and exit (no command, no
                 psutil)
```

## forge-tree-verified

```text
usage: forge-tree-verified [-h] [--check-name CHECK_NAME]
                           [--workflow WORKFLOW] [--github-output] [--json]

Answer whether HEAD's tree already passed its suite in the pull request that
landed it, so CI can skip a redundant run.

options:
  -h, --help            show this help message and exit
  --check-name CHECK_NAME
                        Job that must have concluded success on the PR head
                        (default: $GITHUB_JOB, i.e. this job's own earlier
                        run). An empty or unset name refuses rather than
                        accepting any check. It is matched against the job's
                        DISPLAYED name.
  --workflow WORKFLOW   Repository-relative path of the workflow that job
                        belongs to, e.g. .github/workflows/ci.yml (default:
                        parsed from $GITHUB_WORKFLOW_REF). Refuses when
                        neither is available.
  --github-output       Append verified=true|false to $GITHUB_OUTPUT as well
                        as stdout.
  --json                Print the verdict as JSON instead of the one-line
                        form.
```

## forge-update-branch

```text
usage: forge-update-branch [-h] [--continue] [--base BASE]

Merge the base into the current branch, resolve the predictable conflicts, and
commit the merge (exit 0 done, 1 refused, 3 stopped on conflicts that need
judgment). The branch is not pushed; publish via forge-commit.

options:
  -h, --help   show this help message and exit
  --continue   Finish a merge in progress after resolving its remaining
               conflicts.
  --base BASE  Branch to merge from (default: [tool.forge].base_branch); a
               stacked branch passes its parent.
```

## forge-upgrade

```text
usage: forge-upgrade [-h] [--channel {main,dev} | --to REF] [--continue]
                     [--check] [--apply] [--pip-timeout SECONDS]

Two-phase forge upgrade. Phase 1 (default): rewrite the forge-scripts pin in
pyproject.toml + print the exact install command (pip, or `pixi lock && pixi
install --locked` in a pixi-locked repo). Phase 2 (--continue): after running
it, re-sync managed artifacts via install-forge-bootstrap.

options:
  -h, --help            show this help message and exit
  --channel {main,dev}  Pin to a channel — `main` (slow, minor-only) or `dev`
                        (every patch).
  --to REF              Pin to a specific git ref (e.g. `v1.3.0`).
  --continue            Phase 2: run install-forge-bootstrap to re-sync
                        managed artifacts. Use after the phase-1 install
                        command has been run.
  --check               Dry-run: print what would change without rewriting the
                        pin.
  --apply               One-shot: rewrite the pin + run pip install --force-
                        reinstall + re-sync managed artifacts. For human-run
                        setup scripts only — Claude Code agents are blocked
                        from this flag by block_install_deps (FOUNDATION §2).
                        Refused for a repo that installs from a pixi lock.
  --pip-timeout SECONDS
                        Wall-clock cap on the pip subprocess during --apply.
                        Default: no timeout interactively, 600s in CI
                        (detected via FORGE_NON_INTERACTIVE / CI / stdin TTY).
                        Returns exit 124 on timeout (matches GNU timeout(1)).
```

## install-forge-bootstrap

```text
usage: install-forge-bootstrap [-h] [--check] [--skip SLUG] [--strict]

One-shot consumer onboarding to forge's full capability set. Runs every
install-forge-* installer + every forge-gen-* / forge-audit-* generator in
dependency order. Idempotent.

options:
  -h, --help   show this help message and exit
  --check      Dry-run. Each step that supports --check runs in check mode;
               others just print their intent.
  --skip SLUG  Skip a step by slug. Repeatable. Known slugs: githooks, claude-
               md, claude, labels, intake, readme-badges, api-digest, cli-
               reference, c4, vibe, audit-deps, doctor, config.
  --strict     Abort on the first failed step. Default is continue-on-fail.
```

## install-forge-claude

```text
usage: install-forge-claude [-h] [--check] [--verify]

Generate forge's Claude Code integration into .claude/ — agents, skills, guard
hooks and their settings registration. Generated files are gitignored;
settings.json stays tracked.

options:
  -h, --help  show this help message and exit
  --check     Report what would change without writing; exit 1 on drift.
  --verify    Alias of --check, for symmetry with install-forge-vibe.
```

## install-forge-claude-md

```text
usage: install-forge-claude-md [-h] [--check] [--quiet] [--migrate] [--force]

Sync the forge foundation into this repo. Writes/updates FOUNDATION.md
(managed by forge); scaffolds CLAUDE.md with an `@FOUNDATION.md` include if it
doesn't exist; creates `.claude/hooks/` with a README documenting the
`${CLAUDE_PROJECT_DIR}/.claude/hooks/<name>.sh` path convention; writes a
minimal `.claude/settings.json` if missing. Existing consumer-owned files are
never touched.

options:
  -h, --help  show this help message and exit
  --check     Exit non-zero if FOUNDATION.md drifts from the installed forge
              version. Also warns if CLAUDE.md exists without the
              `@FOUNDATION.md` include.
  --quiet     Suppress 'already in sync' info logs (intended for git hooks).
  --migrate   Convert a v1.1.2-or-earlier inline-block CLAUDE.md to the split
              layout (FOUNDATION.md + @FOUNDATION.md include).
  --force     Overwrite an existing FOUNDATION.md that lacks the forge-managed
              markers. Use sparingly.
```

## install-forge-githooks

```text
usage: install-forge-githooks [-h] [--force] [--refresh] [--quiet]

Install forge's managed git hooks (pre-commit, post-merge, post-checkout) and
set core.hooksPath. Idempotent. Use --force to overwrite user-customized hooks
or an existing core.hooksPath value.

options:
  -h, --help  show this help message and exit
  --force     Overwrite user-customized hook files and any existing
              non-.githooks core.hooksPath value.
  --refresh   Rewrite managed hook files unconditionally (used by the post-
              merge auto-refresh to pick up a new forge version). Does not
              override user-customized hooks — pair with --force for that.
  --quiet     Suppress INFO logs (used by the post-merge auto-refresh).
```

## install-forge-labels

```text
usage: install-forge-labels [-h] [--repo REPO]

Install Forge canonical labels.

options:
  -h, --help   show this help message and exit
  --repo REPO  OWNER/REPO (defaults to current dir's remote)
```

## install-forge-readme-badges

```text
usage: install-forge-readme-badges [-h] [--check]

Write a drift-aware status-badge block into the README. Opt-in via
[tool.forge.badges] enabled = true.

options:
  -h, --help  show this help message and exit
  --check     Verify the block is current without writing (exit 1 on drift).
```

## install-forge-vibe

```text
usage: install-forge-vibe [-h] [--check] [--verify] [--repo-root REPO_ROOT]

Install Mistral Vibe integration for forge. Generates .vibe/hooks.toml,
.vibe/forge-roster.json, publishes skills to .agents/skills/, generates
subagent configs, regenerates AGENTS.md (recursive @-includes), ensures
gitignore entries, writes forge-* [[models]] presets to .vibe/config.toml, and
prints trust requirements plus a session-restart notice when generated
artifacts changed.

options:
  -h, --help            show this help message and exit
  --check               Dry-run: report what would be done without writing.
  --verify              Verify existing Vibe installation; exit 1 on missing
                        or stale artifacts (including AGENTS.md drift vs
                        FOUNDATION.md + CLAUDE.md).
  --repo-root REPO_ROOT
                        Repository root directory (default: current
                        directory).
```

## verify-forge-agent-doc

```text
usage: verify-forge-agent-doc [-h] [--diff BASE]

options:
  -h, --help   show this help message and exit
  --diff BASE  Report graph-relevant mentions changed vs BASE (Layer-2
               helper).
```

## verify-forge-cli-wiring

```text
usage: verify-forge-cli-wiring [-h]

Verify every [project.scripts] entry in pyproject.toml is reachable from at
least one wiring source path (install-forge-bootstrap STEPS, forge.precommit
steps, audit/, git hooks, claude-hooks, dev/, agents/, skills/) or is listed
in cli_wiring_exempt.toml with a reason.

options:
  -h, --help  show this help message and exit
```

## verify-forge-cve-usage

```text
usage: verify-forge-cve-usage [-h] [--audit-json PATH] [--list-inactive]

Second-stage CVE filter: report only CVEs whose vulnerable code path is
actually used, and name every reported CVE no pattern checks. Reads
cve_usage_patterns.toml; does not run when it is absent or pip-audit is
unavailable.

options:
  -h, --help         show this help message and exit
  --audit-json PATH  Read pip-audit findings from this JSON sidecar instead of
                     invoking pip-audit (shares one scan with the pip_audit
                     step).
  --list-inactive    Report mapped CVEs no longer in pip-audit's live report
                     (prune candidates). Read-only, exits 0, never edits the
                     map.
```

## verify-forge-doc-consistency

```text
usage: verify-forge-doc-consistency [-h]

Check that every [project.scripts] CLI is documented in docs/cli-reference.md.
Non-blocking reporter for the doc_consistency pre-commit step.

options:
  -h, --help  show this help message and exit
```

## verify-forge-docstring-coverage

```text
usage: verify-forge-docstring-coverage [-h]

Measure docstring coverage with interrogate. Reads [tool.interrogate] for the
gate and [tool.forge.docstring_coverage].badge for SVG output. Writes
code_health/docstring_coverage.log.

options:
  -h, --help  show this help message and exit
```

## verify-forge-docstrings

```text
usage: verify-forge-docstrings [-h] [--scope {all,diff}] [target]

Verify docstring accuracy against actual code signatures.

positional arguments:
  target              Optional file path to check. Overrides --scope.

options:
  -h, --help          show this help message and exit
  --scope {all,diff}  'all' (every tracked .py file, the default) or 'diff'
                      (files modified vs main). Ignored when a target path is
                      given.
```

## verify-forge-repo-structure

```text
usage: verify-forge-repo-structure [-h] [--verbose]

Verify REPO_STRUCTURE.md is in sync with actual structure.

options:
  -h, --help     show this help message and exit
  --verbose, -v  Show every folder and bullet the parser read.
```

## verify-forge-test-naming

```text
usage: verify-forge-test-naming [-h] [--scope {all,diff}] [target]

Verify test naming standards on auto-detected or given files.

positional arguments:
  target              Optional test file to check. Overrides --scope.

options:
  -h, --help          show this help message and exit
  --scope {all,diff}  'all' (every tracked test file, the default) or 'diff'
                      (test files modified vs main). Ignored when a target is
                      given.
```

## verify-forge-workflow-injection

```text
usage: verify-forge-workflow-injection [-h] [--workflows-dir WORKFLOWS_DIR]

Fail when an attacker-controlled ${{ ... }} context is interpolated into a
GitHub Actions run: script. Exits 1 on findings; visible skip + exit 0 without
.github/workflows.

options:
  -h, --help            show this help message and exit
  --workflows-dir WORKFLOWS_DIR
                        Override the workflows directory (default
                        .github/workflows).
```
