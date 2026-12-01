bump: patch

- Tools resolve from the running env first (`resolve_cli`), never a foreign PATH copy
- `fix-forge-ruff` pin guard and pre-commit step argvs use the resolved binary
