# forge-precommit overwrites the design_gate findings log

- surface: forge-precommit
- release: forge 23.10.1.dev18+gb2e11bf77.d20261230
- seen: 2026-12-30
- branch: feat/triage-guard-eligible-cli

## Evidence

`forge-design-gate` writes its findings to `code_health/design_gate.log` via `write_log` (src/forge/design_gate.py:run). `forge-precommit` runs the step as a subprocess (src/forge/precommit.py:1301), captures only its stderr logger line, then `write_step_log` (src/forge/git_utils.py:643) overwrites the same file with that one line. Observed on this branch: a 70-finding run left a log holding only `wrote ... (70 findings)`; the findings were readable only by re-running the step CLI directly.

## What it costs

After every full run the log carries no findings, so it fails as evidence (FOUNDATION §13) and a fixer must re-run the step CLI — outside the allowed-CLIs loop discipline — to dispatch fixes.

## What would fix it

Write step findings to a path precommit does not overwrite (e.g. `code_health/audit_design_gate.log`), or append the captured output instead of overwriting, or fold the findings into the captured output.
