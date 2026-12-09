bump: patch

- fix(dev): setup.sh aborts on a failed install-forge-bootstrap step (set -e), dropping the warn-only fallback
- fix(dev): a failed claude/vibe harness install is now fatal — no sessions starting without skills or guard hooks
- docs(dev): dev/README.md setup bullet notes bootstrap failure aborts setup
