bump: patch

- `forge-update-branch` now validates the branch name for AI attribution at entry (before any merge starts) and checks only the generated merge-message body, so a vendor-named branch is refused with a clean tree instead of leaving a staged merge that `--continue` also refuses
