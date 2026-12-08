bump: minor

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
