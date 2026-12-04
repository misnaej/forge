bump: patch

- `--from-commit-message` scans `base..HEAD` newest first, not `HEAD` alone
- a base merge no longer buries a `[depth-N]`/`[full]` directive
- no directive found now logs the resolved tier
