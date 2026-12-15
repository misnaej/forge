bump: patch

- `forge-upgrade` derives the unassembled-notes cutoff and enumeration from the same live upstream tag list, so a released target tag is no longer mis-flagged as unassembled
- Removed `_pending_action_count`, a `--check` surface that could only ever report zero
