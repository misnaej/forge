bump: major

- `forge-design-gate` and the shipped agents enforce a `[design_gate]` table only when `design_gate` is in `[tool.forge.precommit].enable`; add it there to keep the check if you relied on the table alone
- a table found without that opt-in is reported as not checked, never as clean; a `design_gate = false` override added to decline the gate can be removed
