bump: minor

- New `forge-pr-ready <N>` CLI gates the draft→ready transition: refuses unless the PR carries a wrap-up comment whose `verified-at` names current HEAD and a squash-merge comment
- New `block_pr_ready.sh` hook refuses raw `gh pr ready` and names `forge-pr-ready` as the gated path, wired into `hooks.toml`
- `/forge-pr` and `/forge-sentinel` skills now call `forge-pr-ready` instead of raw `gh pr ready`
