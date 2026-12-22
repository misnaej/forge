bump: major

- [design_gate] `exempt` entries migrate from a plain string list to `[[design_gate.composes.exempt]]` tables with `child` and `reason`; stale exemptions naming removed children are reported until deleted
- `forge-design-gate` validates the `[design_gate]` table (unknown keys, undeclared container names in `reaches`, empty packages); strictness configurable via `[tool.forge.design_gate].strict` (default true = blocking)
- `classified_findings` now takes `changed_paths` and emits HIGH when an unclassified package's path is touched
- bare namespace roots in component `modules` no longer claim dotted children
- `forge-design-gate` gains `--paths` to accept a caller-supplied changed-path set; the pre-commit step passes staged+modified files so modify-only commits are covered
- design-gate findings anchor at the resolved C4 model path instead of a hardcoded `c4.toml`
