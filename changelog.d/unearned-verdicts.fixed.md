bump: patch

- `forge-gen-cli-reference` names a stale install (`./dev/setup.sh`) when discovered CLIs disagree with declared `[project.scripts]`, instead of blaming the doc for drift
- `foundation_md_check` reports the editable-install self-reference as skipped n/a instead of FAIL, so the evidence pack no longer calls an unverifiable artifact out of date
