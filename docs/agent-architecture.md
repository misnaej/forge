# Forge agent architecture

> **Maintained by hand, guarded by a check.** Nodes (agents / skills / hooks /
> CLIs) are discovered from the repo; edges, phases, and enforcer badges are
> hand-curated and source-verified. Two layers keep it honest: the `agent_doc`
> pre-commit step gates node **coverage + no dangling refs** plus the
> **edge structure** (wired skill→agent delegations, the configured
> guard-hook map, and endpoint resolution) on every commit,
> and at PR review `docs-types-checker` runs `verify-forge-agent-doc --diff
> <base>` to surface the **edge** changes a PR made so they get reconciled
> here. Still eyeball it when `agents/`, `skills/`, or `claude-hooks/` change.

How forge's AI **subagents** interact with the **skills** that invoke them,
the **hooks** that guard them, and the deterministic **CLIs** they drive —
all orchestrated by the **main agent** the developer talks to. The fleet is
sliced into workflow-phase subviews so each stays readable.

> Auto-derived nodes (agents/skills/hooks/CLIs discovered from the repo) +
> hand-curated, source-verified edges. Regenerate alongside the README's link.

## How to read these diagrams

- **Node kind (colour):** 🟨 person · 🟦 main agent · 🟪 AI agent · 🟧 skill ·
  🟥 hook · 🟩 CLI · ⬜ policy (FOUNDATION §)
- **Agent border:** *dashed* = **reporter** (read-only, no `Write`/`Edit`) ·
  *thick* = **mutator** (writes files or git/GitHub state)
- **Badge:** ⚖️ = **FOUNDATION-enforcer** — an agent whose primary job is to
  *verify or remediate* compliance with a rule (not merely follow it)
- **Edge:** `──▶` solid = a wired call / delegation ·
  `╌╌▶` dotted = a **FOUNDATION guideline** the main agent is told to follow
  (e.g. §3 "review before editing") but which **no skill actually wires**

## ⚖️ FOUNDATION-enforcers (cross-cutting)

The agents whose job is compliance, and the rules they enforce.

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  agent_design_checker["⚖️ forge-agent-design-checker<br/>AI agent"]
  design_checker["⚖️ forge-design-checker<br/>AI agent"]
  docs_types_checker["⚖️ forge-docs-types-checker<br/>AI agent"]
  documentation_rules["⚖️ forge-documentation-rules<br/>AI agent"]
  issue_triage["⚖️ forge-issue-triage<br/>AI agent"]
  precommit_fixer["⚖️ forge-precommit-fixer<br/>AI agent"]
  security_checker["⚖️ forge-security-checker<br/>AI agent"]
  test_advisor["⚖️ forge-test-advisor<br/>AI agent"]
  test_writer["⚖️ forge-test-writer<br/>AI agent"]
  docs_security_md(["docs/security.md<br/>[policy]"])
  _14_issue_schema(["§14 issue schema<br/>[policy]"])
  _4_pre_commit_gate(["§4 pre-commit gate<br/>[policy]"])
  _5_ruff(["§5 ruff<br/>[policy]"])
  _5_ruff___complexity(["§5 ruff & complexity<br/>[policy]"])
  _7_design_principles(["§7 design principles<br/>[policy]"])
  _8_docs_standards(["§8 docs standards<br/>[policy]"])
  _8_testing_standards(["testing standards<br/>(test-writer owns)<br/>[policy]"])
  design_checker -->|enforces| _7_design_principles
  design_checker -->|enforces| _5_ruff___complexity
  precommit_fixer -->|enforces| _4_pre_commit_gate
  precommit_fixer -->|enforces| _5_ruff
  docs_types_checker -->|enforces| _8_docs_standards
  documentation_rules -->|enforces| _8_docs_standards
  test_writer -->|owns| _8_testing_standards
  test_advisor -->|reviews against| _8_testing_standards
  security_checker -->|enforces| docs_security_md
  issue_triage -->|enforces| _14_issue_schema
  class design_checker agent
  class design_checker reporter
  class docs_types_checker agent
  class docs_types_checker mutator
  class documentation_rules agent
  class documentation_rules reporter
  class issue_triage agent
  class issue_triage mutator
  class precommit_fixer agent
  class precommit_fixer mutator
  class security_checker agent
  class security_checker reporter
  class test_advisor agent
  class test_advisor reporter
  class test_writer agent
  class test_writer mutator
  class docs_security_md policy
  class _14_issue_schema policy
  class _4_pre_commit_gate policy
  class _5_ruff policy
  class _5_ruff___complexity policy
  class _7_design_principles policy
  class _8_docs_standards policy
  class _8_testing_standards policy
```

## Design & Development

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  hk_block_force_push[/"block_force_push<br/>hook"/]
  hk_block_no_verify[/"block_no_verify<br/>hook"/]
  hk_block_git_destructive[/"block_git_destructive<br/>hook"/]
  hk_block_amend_pushed_commit[/"block_amend_pushed_commit<br/>hook"/]
  hk_block_fixer_recon[/"block_fixer_recon<br/>hook"/]
  hk_require_fixer_verdict[/"require_fixer_verdict<br/>hook"/]
  sk_commit(["/forge-commit<br/>skill"])
  design_checker["⚖️ forge-design-checker<br/>AI agent"]
  docs_types_checker["⚖️ forge-docs-types-checker<br/>AI agent"]
  documentation_rules["⚖️ forge-documentation-rules<br/>AI agent"]
  sk_fix(["/forge-fix<br/>skill"])
  cli_forge_precommit[("forge-precommit<br/>CLI")]
  cli_forge_smart_test[("forge-smart-test<br/>CLI")]
  cli_forge_commit[("forge-commit<br/>CLI")]
  cli_forge_update_branch[("forge-update-branch<br/>CLI")]
  merge_resolver["forge-merge-resolver<br/>AI agent"]
  knowledge_search["forge-knowledge-search<br/>AI agent"]
  perf_optimizer["forge-perf-optimizer<br/>AI agent"]
  token_optimizer["forge-token-optimizer<br/>AI agent"]
  prior_art["forge-prior-art<br/>AI agent"]
  precommit_fixer["⚖️ forge-precommit-fixer<br/>AI agent"]
  sk_smart_test(["/forge-smart-test<br/>skill"])
  sk_perf(["/forge-perf<br/>skill"])
  cli_forge_slow_tests_report[("forge-slow-tests-report<br/>CLI")]
  cli_forge_telemetry[("forge-telemetry<br/>CLI")]
  cli_forge_agent_profile[("forge-agent-profile<br/>CLI")]
  sk_test(["/forge-test<br/>skill"])
  test_advisor["⚖️ forge-test-advisor<br/>AI agent"]
  test_writer["forge-test-writer<br/>AI agent"]
  main_agent -->|runs| sk_commit
  main_agent -->|runs| sk_fix
  main_agent -->|runs| sk_smart_test
  main_agent -->|runs| sk_perf
  sk_perf -->|invokes| cli_forge_slow_tests_report
  sk_perf -->|invokes| cli_forge_telemetry
  sk_perf -->|invokes| cli_forge_agent_profile
  sk_perf -.->|delegates deep dives| perf_optimizer
  sk_perf -.->|delegates token drain reports| token_optimizer
  main_agent -->|runs| sk_test
  main_agent -. §3 pre-write review .-> design_checker
  main_agent -. writing docs .-> documentation_rules
  main_agent -. §3 before creating files .-> prior_art
  precommit_fixer -->|delegates| docs_types_checker
  precommit_fixer -->|delegates| design_checker
  design_checker -->|delegates| knowledge_search
  perf_optimizer -->|delegates| design_checker
  sk_commit -->|invokes| precommit_fixer
  sk_commit -->|invokes| cli_forge_commit
  main_agent -->|base sync| cli_forge_update_branch
  main_agent -. on a conflict stop .-> merge_resolver
  merge_resolver -->|--continue| cli_forge_update_branch
  sk_fix -->|invokes| precommit_fixer
  sk_test -->|invokes| test_advisor
  sk_test -->|invokes| test_writer
  sk_test -->|invokes| precommit_fixer
  sk_test -->|chains| sk_commit
  precommit_fixer -->|invokes| cli_forge_precommit
  sk_smart_test -->|invokes| cli_forge_smart_test
  precommit_fixer -.->|guarded by| hk_block_fixer_recon
  precommit_fixer -.->|guarded by| hk_require_fixer_verdict
  class human person
  class main_agent orchestrator
  class hk_block_force_push hook
  class hk_block_no_verify hook
  class hk_block_git_destructive hook
  class hk_block_amend_pushed_commit hook
  class hk_block_fixer_recon hook
  class hk_require_fixer_verdict hook
  class sk_commit skill
  class design_checker agent
  class design_checker reporter
  class docs_types_checker agent
  class docs_types_checker mutator
  class documentation_rules agent
  class documentation_rules reporter
  class sk_fix skill
  class cli_forge_precommit cli
  class cli_forge_smart_test cli
  class cli_forge_commit cli
  class cli_forge_update_branch cli
  class merge_resolver agent
  class merge_resolver mutator
  class knowledge_search agent
  class knowledge_search reporter
  class perf_optimizer agent
  class perf_optimizer mutator
  class token_optimizer agent
  class token_optimizer reporter
  class prior_art agent
  class prior_art reporter
  class precommit_fixer agent
  class precommit_fixer mutator
  class sk_smart_test skill
  class sk_perf skill
  class cli_forge_slow_tests_report cli
  class cli_forge_telemetry cli
  class cli_forge_agent_profile cli
  class sk_test skill
  class test_advisor agent
  class test_advisor reporter
  class test_writer agent
  class test_writer mutator
```

## Review

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  hk_block_pr_merge[/"block_pr_merge<br/>hook"/]
  hk_block_unverified_pr_create[/"block_unverified_pr_create<br/>hook"/]
  design_checker["⚖️ forge-design-checker<br/>AI agent"]
  docs_types_checker["⚖️ forge-docs-types-checker<br/>AI agent"]
  cli_forge_pr_plan[("forge-pr-plan<br/>CLI")]
  cli_forge_pr_squash_comment[("forge-pr-squash-comment<br/>CLI")]
  cli_forge_pr_wrapup[("forge-pr-wrapup<br/>CLI")]
  cli_forge_emergency[("forge-emergency<br/>CLI")]
  cli_forge_changelog[("forge-changelog<br/>CLI")]
  sk_pr(["/forge-pr<br/>skill"])
  prior_art["forge-prior-art<br/>AI agent"]
  pr_manager["forge-pr-manager<br/>AI agent"]
  precommit_fixer["⚖️ forge-precommit-fixer<br/>AI agent"]
  sk_pr_comments(["/forge-pr-comments<br/>skill"])
  security_checker["⚖️ forge-security-checker<br/>AI agent"]
  issue_triage["⚖️ forge-issue-triage<br/>AI agent"]
  main_agent -->|runs| sk_pr
  main_agent -->|runs| sk_pr_comments
  pr_manager -->|delegates| design_checker
  pr_manager -->|delegates| security_checker
  pr_manager -->|delegates| docs_types_checker
  pr_manager -->|delegates| precommit_fixer
  precommit_fixer -->|delegates| docs_types_checker
  precommit_fixer -->|delegates| design_checker
  sk_pr -->|invokes| cli_forge_pr_plan
  sk_pr -->|invokes, Step 0.9 emergency short-circuit| cli_forge_emergency
  sk_pr -->|invokes restrand, on stranded entries| cli_forge_changelog
  sk_pr -->|invokes compose + post, Steps 3.92 and 4| cli_forge_pr_wrapup
  sk_pr -->|invokes, Step 4| cli_forge_pr_squash_comment
  sk_pr -->|invokes| design_checker
  sk_pr -->|invokes| security_checker
  sk_pr -->|invokes| docs_types_checker
  sk_pr -->|invokes| precommit_fixer
  sk_pr -->|invokes| pr_manager
  sk_pr -->|post-pr triage via| issue_triage
  sk_pr_comments -->|invokes| pr_manager
  pr_manager -->|invokes| cli_forge_pr_squash_comment
  pr_manager -->|invokes, composes + posts the wrap-up| cli_forge_pr_wrapup
  pr_manager -.->|guarded by| hk_block_pr_merge
  pr_manager -.->|guarded by| hk_block_unverified_pr_create
  sk_pr -.->|guarded by| hk_block_unverified_pr_create
  sk_pr -.->|retroactive prior-art check, file-adding diffs| prior_art
  class human person
  class main_agent orchestrator
  class hk_block_pr_merge hook
  class hk_block_unverified_pr_create hook
  class prior_art agent
  class prior_art reporter
  class design_checker agent
  class design_checker reporter
  class docs_types_checker agent
  class docs_types_checker mutator
  class cli_forge_pr_plan cli
  class cli_forge_pr_squash_comment cli
  class cli_forge_pr_wrapup cli
  class cli_forge_emergency cli
  class cli_forge_changelog cli
  class sk_pr skill
  class pr_manager agent
  class pr_manager mutator
  class precommit_fixer agent
  class precommit_fixer mutator
  class sk_pr_comments skill
  class security_checker agent
  class security_checker reporter
  class issue_triage agent
  class issue_triage mutator
```

## Release

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  cli_forge_next_prep[("forge-next-prep<br/>CLI")]
  cli_forge_changelog[("forge-changelog<br/>CLI")]
  sk_next(["/forge-next<br/>skill"])
  sk_post_pr(["/forge-post-pr<br/>skill"])
  main_agent -->|runs| sk_next
  main_agent -->|runs post-merge| sk_post_pr
  sk_next -->|invokes| cli_forge_next_prep
  sk_post_pr -->|invokes| cli_forge_next_prep
  main_agent -->|invokes| cli_forge_changelog
  class human person
  class main_agent orchestrator
  class cli_forge_next_prep cli
  class cli_forge_changelog cli
  class sk_next skill
  class sk_post_pr skill
```

## Backlog

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  cli_install_forge_labels[("install-forge-labels<br/>CLI")]
  issue_triage["⚖️ forge-issue-triage<br/>AI agent"]
  issue_triage_forge["⚖️ issue-triage-forge<br/>AI agent"]
  sk_next(["/forge-next<br/>skill"])
  sk_post_pr(["/forge-post-pr<br/>skill"])
  sk_triage(["/forge-triage<br/>skill"])
  sk_plan_issue(["/forge-plan-issue<br/>skill"])
  sk_plan_batch(["/forge-plan-batch<br/>skill"])
  sk_sentinel(["/forge-sentinel<br/>skill"])
  sk_pr(["/forge-pr<br/>skill"])
  main_agent -->|runs| sk_next
  main_agent -->|runs post-merge| sk_post_pr
  main_agent -->|runs| sk_triage
  main_agent -->|runs| sk_plan_issue
  main_agent -->|runs| sk_plan_batch
  main_agent -->|runs| sk_sentinel
  issue_triage_forge -->|delegates| issue_triage
  sk_next -->|invokes| issue_triage
  sk_post_pr -->|invokes post-pr mode| issue_triage
  sk_triage -->|invokes| issue_triage
  sk_plan_issue -->|records validated plan via| issue_triage
  sk_plan_batch -->|screens the queue via| issue_triage
  sk_plan_batch -->|drafts via draft-only mode of| sk_plan_issue
  sk_sentinel -->|executes plan-ready issues via| sk_pr
  sk_sentinel -->|empty-loop screen via| issue_triage
  issue_triage -->|invokes| cli_install_forge_labels
  class human person
  class main_agent orchestrator
  class cli_install_forge_labels cli
  class issue_triage agent
  class issue_triage mutator
  class issue_triage_forge agent
  class issue_triage_forge mutator
  class sk_next skill
  class sk_post_pr skill
  class sk_triage skill
  class sk_plan_issue skill
  class sk_plan_batch skill
  class sk_sentinel skill
  class sk_pr skill
```

## Docs & Reporting

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  sk_c4(["/forge-c4<br/>skill"])
  cli_forge_gen_c4[("forge-gen-c4<br/>CLI")]
  main_agent -->|runs| sk_c4
  sk_c4 -->|invokes| cli_forge_gen_c4
  class human person
  class main_agent orchestrator
  class sk_c4 skill
  class cli_forge_gen_c4 cli
```

## Maintenance

```mermaid
graph LR
  classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef skill fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef hook fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef policy fill:#f1f5f9,stroke:#64748b,color:#334155
  classDef orchestrator fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px
  classDef reporter stroke-dasharray:5 3
  classDef mutator stroke-width:3px
  human(["Developer<br/>person"])
  main_agent{{"Main agent<br/>orchestrator"}}
  human -->|drives| main_agent
  sk_memory_audit(["/forge-memory-audit<br/>skill"])
  main_agent -->|runs| sk_memory_audit
  sk_report_to_forge(["/forge-report-to-forge<br/>skill"])
  cli_forge_agent_profile[("forge-agent-profile<br/>CLI")]
  sk_terse(["/forge-terse<br/>skill"])
  sk_terse_max(["/forge-terse-max<br/>skill"])
  main_agent -->|runs| sk_report_to_forge
  main_agent -->|runs| sk_terse
  main_agent -->|runs| sk_terse_max
  sk_report_to_forge -->|invokes| cli_forge_agent_profile
  class human person
  class main_agent orchestrator
  class sk_memory_audit skill
  class sk_report_to_forge skill
  class sk_terse skill
  class sk_terse_max skill
  class cli_forge_agent_profile cli
```

`/forge-report-to-forge` turns an observed defect in a shipped forge process
into a filed upstream issue: versions captured via `forge-doctor`,
evidence preserved verbatim, consumer specifics redacted with explicit
user confirmation before `gh issue create` targets the canonical
upstream. User-invoked only — no proactive detection. For an agent or
skill defect it also quotes the `forge-agent-profile` summary for that
agent as timing evidence.

The `/forge-terse` and `/forge-terse-max` skills are vendored from
JuliusBrussee/caveman v4.0.1 (Apache-2.0, attribution in
`src/forge/data/VENDORED.md`). They set a terse output voice for the
session; in Claude Code the `caveman_mode` hook activates them
automatically, in Mistral Vibe the user invokes the skill manually.
