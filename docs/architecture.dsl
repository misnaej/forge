workspace "Forge" "Python CI/CD & code-quality foundation: deterministic CLIs + pre-commit hook + optional Claude Code plugin" {

    model {
        forge_developer = person "Forge developer" "Maintains forge and runs its pre-commit gate"
        consumer_repo = person "Consumer repo" "A repo that adopts forge's governance layer"
        forge = softwareSystem "Forge" "Python CI/CD & code-quality foundation: deterministic CLIs + pre-commit hook + optional Claude Code plugin" {
            commit_gate = container "Commit gate" "What runs at commit time: the dispatcher and every check it shells out to" "Python, run by git hooks" {
                pre_commit_dispatcher = component "Pre-commit dispatcher" "The single quality gate — runs each step by shelling out, reading back exit code + code_health/<step>.log" "Python"
                audit_suite = component "Audit suite" "Deeper code-health audits: dependency graph, duplication, dead code, doc-claim checks, C4 design gate" "Python (AST)"
                verifiers = component "Verifiers" "Single-responsibility pre-commit checks: docstrings, naming, repo structure, wiring, CVE usage" "Python (AST)"
                doc_generators = component "Doc generators" "Generate drift-checked docs: API digest, CLI reference, config tables, this C4 model; verify the agent-architecture doc" "Python"
                git_hook_entrypoints = component "Git-hook entrypoints" "Managed post-merge / post-checkout hooks: foundation drift check + backgrounded self-refresh" "Python"
                smart_test = component "Smart-test" "Change-driven test selection by import depth, with per-run resource profiling: git diff + reverse import graph (+ opt-in mock-patch edges / coverage union) run in depth-tiered pytest batches" "Python (ast) + git/pytest"
            }
            pr_release = container "PR & release" "What an agent or human runs to publish work and cut a release" "Python + git/gh" {
                release_tooling = component "Release tooling" "Rolling-next versioning, changelog fragments, tag-per-merge releases, install-surface and CI tree-gate checks" "Python + git/gh"
                pr_workflow = component "PR workflow" "Publishes and tends a PR: create, wrap-up compose and post, squash message, review comments, watch, evidence and plan freshness" "Python + gh"
                guarded_vcs_surface = component "Guarded VCS surface" "The version-control surface agents are routed through: commit, base-branch sync, checkpoint recovery" "Python"
                emergency_bypass = component "Emergency bypass" "Human-armed ceremony bypass: what was skipped, who armed it, and what verification is still owed afterwards" "Python"
            }
            backlog_planning = container "Backlog & planning" "What runs on demand to triage, plan and measure" "Python + gh" {
                backlog_planning_2 = component "Backlog + planning" "GitHub-native backlog: index curation, intake of sightings, plan readiness, drift and overlap checks, tracks" "Python + gh"
                cost_metrics = component "Cost metrics" "What a session and a PR cost: agent session profiling, token accounting, and the PR metrics and charts built on them" "Python"
                continuation = component "Continuation" "State between sessions: the generated status panel, the written hand-off below it, and the agent-memory audit count" "Python"
            }
            setup_foundation = container "Setup & foundation" "What runs at install and upgrade, plus the library every container imports" "Python" {
                installers = component "Installers" "Install/refresh git hooks, CLAUDE.md, labels, README badges, and Claude settings; bootstrap umbrella" "Python + gh"
                config_shared = component "Config + shared" "Shared foundation: pyproject/[tool.forge] config, git + logging utils, CI run-context, ruff/doctor, single-scan pip-audit helper" "Python"
                harness_integration = component "Harness integration" "Turns the shipped agents, skills and guard wiring into each harness's generated form" "Python"
            }
            audit_seam = container "Audit seam" "The shared audit log contract (forge.audit.common) every forge.audit child composes" "Python" {
                audit_common = component "Audit common" "Log format / scope / severity contract every forge-audit-* speaks (longest-prefix claim wins over forge.audit)" "Python"
            }
            import_graph_seam = container "Import-graph seam" "The shared import-graph builder (forge.import_graph) graph-facing packages compose" "Python" {
                import_graph = component "Import graph" "Module discovery + transitive closure shared by the audit suite and smart-test" "Python (AST)"
            }
        }
        github = softwareSystem "GitHub" "Hosts repos, PRs, issues, labels, releases"

        # relationships
        forge_developer -> forge "develops, commits, runs CLIs"
        consumer_repo -> forge "installs + invokes forge CLIs/hooks"
        forge -> github "reads/writes via gh"
        pre_commit_dispatcher -> verifiers "runs each verifier via subprocess"
        pre_commit_dispatcher -> audit_suite "runs audit steps via subprocess"
        pre_commit_dispatcher -> doc_generators "runs --check drift steps"
        installers -> doc_generators "bootstrap runs generators"
        commit_gate -> audit_seam "audit steps import the shared log contract"
        commit_gate -> import_graph_seam "audit and smart-test import the graph builder"
        commit_gate -> setup_foundation "all commit-gate modules import config, git utils, logging"
        commit_gate -> pr_release "dispatcher shells out to PR/release CLIs"
        commit_gate -> backlog_planning "dispatcher and steps import backlog/intake state"
        pr_release -> setup_foundation "PR modules import config, repo plumbing, run context"
        pr_release -> backlog_planning "PR modules read intake, continuation and write-access state"
        backlog_planning -> setup_foundation "planning modules import config, git utils, text clip"
        backlog_planning -> pr_release "planning modules import PR workflow helpers (gh comments, pr delta)"
        pr_release -> commit_gate "pr_evidence reads dispatcher timing state and the audit suite registry"
        pr_release -> audit_seam "pr_evidence reads audit logs through the shared log contract"
        audit_common -> config_shared "imports"
        audit_suite -> audit_common "imports"
        audit_suite -> config_shared "imports"
        audit_suite -> harness_integration "imports"
        audit_suite -> import_graph "imports"
        backlog_planning_2 -> config_shared "imports"
        backlog_planning_2 -> pr_workflow "imports"
        backlog_planning_2 -> release_tooling "imports"
        config_shared -> harness_integration "imports"
        config_shared -> release_tooling "imports"
        config_shared -> smart_test "imports"
        continuation -> config_shared "imports"
        continuation -> pr_workflow "imports"
        continuation -> release_tooling "imports"
        cost_metrics -> config_shared "imports"
        cost_metrics -> doc_generators "imports"
        cost_metrics -> harness_integration "imports"
        cost_metrics -> release_tooling "imports"
        doc_generators -> audit_common "imports"
        doc_generators -> audit_suite "imports"
        doc_generators -> config_shared "imports"
        doc_generators -> import_graph "imports"
        doc_generators -> pr_workflow "imports"
        emergency_bypass -> config_shared "imports"
        emergency_bypass -> pr_workflow "imports"
        git_hook_entrypoints -> config_shared "imports"
        guarded_vcs_surface -> backlog_planning_2 "imports"
        guarded_vcs_surface -> config_shared "imports"
        guarded_vcs_surface -> cost_metrics "imports"
        guarded_vcs_surface -> doc_generators "imports"
        guarded_vcs_surface -> emergency_bypass "imports"
        guarded_vcs_surface -> installers "imports"
        guarded_vcs_surface -> pr_workflow "imports"
        guarded_vcs_surface -> pre_commit_dispatcher "imports"
        guarded_vcs_surface -> release_tooling "imports"
        harness_integration -> config_shared "imports"
        harness_integration -> cost_metrics "imports"
        harness_integration -> installers "imports"
        installers -> config_shared "imports"
        installers -> harness_integration "imports"
        installers -> release_tooling "imports"
        pr_workflow -> audit_common "imports"
        pr_workflow -> audit_suite "imports"
        pr_workflow -> backlog_planning_2 "imports"
        pr_workflow -> config_shared "imports"
        pr_workflow -> continuation "imports"
        pr_workflow -> emergency_bypass "imports"
        pr_workflow -> pre_commit_dispatcher "imports"
        pr_workflow -> release_tooling "imports"
        pre_commit_dispatcher -> backlog_planning_2 "imports"
        pre_commit_dispatcher -> config_shared "imports"
        pre_commit_dispatcher -> continuation "imports"
        pre_commit_dispatcher -> emergency_bypass "imports"
        pre_commit_dispatcher -> installers "imports"
        pre_commit_dispatcher -> pr_workflow "imports"
        pre_commit_dispatcher -> release_tooling "imports"
        release_tooling -> config_shared "imports"
        release_tooling -> doc_generators "imports"
        release_tooling -> installers "imports"
        smart_test -> config_shared "imports"
        smart_test -> import_graph "imports"
        smart_test -> pr_workflow "imports"
        verifiers -> audit_common "imports"
        verifiers -> config_shared "imports"
        verifiers -> harness_integration "imports"
        verifiers -> pr_workflow "imports"
    }

    views {
        systemContext forge "SystemContext" {
            include *
            autolayout tb
        }
        container forge "Containers" {
            include *
            autolayout tb
        }
        component commit_gate "Commit gate Components" {
            include *
            autolayout tb
        }
        component pr_release "PR & release Components" {
            include *
            autolayout tb
        }
        component backlog_planning "Backlog & planning Components" {
            include *
            autolayout tb
        }
        component setup_foundation "Setup & foundation Components" {
            include *
            autolayout tb
        }
        component audit_seam "Audit seam Components" {
            include *
            autolayout tb
        }
        component import_graph_seam "Import-graph seam Components" {
            include *
            autolayout tb
        }
        theme default
    }
}
