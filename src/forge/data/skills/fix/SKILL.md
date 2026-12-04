---
name: fix
description: Run precommit-fixer to clear every blocking pre-commit failure (lint, docstrings, naming, structure, dep advisories). Use when code needs cleanup before committing.
user-invocable: true
---

# Fix Code Quality

## Hard rules

- **Never invoke `ruff`, `fix-forge-ruff`, or `.githooks/pre-commit`** —
  `precommit-fixer` is the sole entry point.
- **No file list, no rule selection** — scope is whatever the report flagged.
- **Strict mode only when `$ARGUMENTS` is `strict`**.

Run the `precommit-fixer` agent. It runs `forge-precommit`, reads `code_health/*.log`, and dispatches each failure to the right fixer (Edit, `docs-types-checker`, `design-checker`). It takes no file list and no rule selection — its scope is whatever the report flagged.

```
Agent(subagent_type="forge:precommit-fixer", prompt="Clear all pre-commit failures.")
```

If `$ARGUMENTS` is `strict`, run in strict mode (also escalates remaining `pip_audit` advisories as failures):

```
Agent(subagent_type="forge:precommit-fixer", prompt="Clear all pre-commit failures. mode: strict")
```

**Never** invoke `ruff`, `fix-forge-ruff`, or `.githooks/pre-commit` from this skill or any caller — `precommit-fixer` is the sole entry point.
