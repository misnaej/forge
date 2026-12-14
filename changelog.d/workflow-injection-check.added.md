bump: minor

- new `verify-forge-workflow-injection` CLI fails on attacker-controlled `${{ }}` contexts interpolated into GitHub Actions `run:` scripts (allowlist, fail closed)
- opt-in `workflow_injection` pre-commit step and gating step in forge's ci.yml; hazard documented in forge-docs/ci-recipe.md
- PyYAML promoted to core dependencies so the security check can never silently no-op
