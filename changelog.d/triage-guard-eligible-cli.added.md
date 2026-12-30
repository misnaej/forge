bump: minor

- `forge-plan-check eligible <N>` mechanizes FOUNDATION §14 issue eligibility (author write access or `[endorsed]` after last edit; exit 0/1/2, fail closed)
- forge-local `dev/forge_report_gate.py` print-only gate listing replaces the hand-applied needs-forge-report prose steps
- `forge-backlog-index --stale-scan` print-only candidate listing keys staleness on the last triage action (#986)
- `forge-pr-plan` JSON gains `base_sync` (behind_by, mergeable); `--evidence` pack prints the `verified-at:` header line
