bump: major

- remove forge-audit-layering, the layering pre-commit step, and [tool.forge.layering]; the composes contract lives on the C4 model as [design_gate] rules via forge-design-gate
- the shipped design-checker agent now runs `forge-design-gate` on any `[design_gate]` table in your C4 model, including one your own tooling owns; to decline, set `design_gate = false` under `[tool.forge.c4]`, until a later release makes the gate opt-in
