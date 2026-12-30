bump: minor

- new `forge-design` command: `where`, `diff`, `all`, `requirements`, `records`; guarantees in `docs/design-check.md` (#1285, #1287)
- `forge-design where <module|path>` prints component, container, allowed dependencies, composes rule, governing records; refuses when no component claims the module
- `forge-design diff` classes a committed change `design:neutral`, `design:visible` or `design:changing`
- new opt-in `design_requirements` step: `docs/requirements/` entries are one attributed sentence with one obligation word (#1283, #1288)
- new opt-in `design_records` step: `docs/designs/` records name real modules, symbols and tests (#1284, #1286, #1288)
- new `[tool.forge.design].gate_files`: extra files `diff` treats as judging changes
- `forge-pr-plan --evidence` adds a "Design checks" section where either step is enabled; it informs, never refuses
- `forge-prior-art` asks `forge-design where` instead of reading the `[design_gate]` table
- smart-test: a conftest absent at the base now selects widely instead of being diffed against an empty file
- `forge-design-gate` writes its log where `FORGE_CODE_HEALTH_DIR` points
