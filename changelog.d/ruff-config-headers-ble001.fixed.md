bump: patch

- ruff.toml gains an editing-guidelines header with a per-code legend; the unapproved `# noqa: BLE001` in pr_watch.py moves to a reasoned per-file-ignores entry
- FOUNDATION §8: config files own their editing guidelines in their header; pyproject.toml, .gitleaks.toml, .vibe/config.toml headers state their edit rules
