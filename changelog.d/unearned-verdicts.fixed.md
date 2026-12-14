bump: patch

- `forge-gen-cli-reference` reports a stale install (naming `./dev/setup.sh`) when discovered CLIs disagree with the declared `[project.scripts]`, instead of blaming `docs/cli-reference.md` for drift it may not have
- `foundation_md_check` reports the editable-install self-reference as skipped n/a instead of FAIL, so the evidence pack no longer calls an unverifiable artifact out of date
