bump: major

- `forge-design-gate` checks nothing unless `design_gate` is in `[tool.forge.precommit].enable`
- if you relied on the `[design_gate]` table alone, add `design_gate` there
- a table without that opt-in is reported as not checked
- remove any `design_gate = false` override you added to decline the gate
