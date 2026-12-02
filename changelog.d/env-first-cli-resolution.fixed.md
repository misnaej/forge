bump: patch

- `resolve_cli` resolves tools from the running env, never a foreign PATH copy
- `fix-forge-ruff` pin guard and pre-commit step argvs use the resolved binary
