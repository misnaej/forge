# forge-precommit-fixer corrupts test files on repeated passes (docstring mangling, truncation)

- surface: forge-precommit-fixer
- release: forge 22.0.2.dev2+g7f355c0a2
- seen: 2026-12-04
- branch: main

## Evidence

- Code: `agents/precommit-fixer.md:1` (agent prompt driving the repeated `forge-precommit` passes that mangled test files).

## What it costs

## What would fix it
