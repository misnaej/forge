---
name: smart-test
description: Run only the tests a change set affects, in escalating import-depth tiers (0/1/2/full) with fail-fast. Use when the user wants a fast change-scoped test run instead of the whole suite, or asks to "smart test" / "run affected tests".
user-invocable: true
---

# /forge:smart-test — change-scoped test run

## Hard rules

- **Fail-fast** — a lower depth must pass before a higher one runs.
- **Never escalate past a failing depth** — fix and rerun first.
- **`full` is the only no-false-negatives tier** — force it for broad refactors.
- **Selection is approximate** — never report it as a coverage guarantee.

Run the tests affected by the current change set at a chosen import depth,
via the `forge-smart-test` CLI. Depth grows the blast radius: `0` runs only
tests that import a changed module directly, `1` adds one import hop, `2`
adds two, and `full` runs the entire suite with coverage. Lower depths must
pass before higher ones run (fail-fast).

## Parse the depth from `$ARGUMENTS`

- empty → depth `1` (the default)
- `0`, `1`, `2` → that depth
- `full` → the whole suite + coverage
- `files` (or `--show-files`) → print the selected-test plan and run nothing

## Steps

1. **Show the plan first** when the user wants to see what would run, or to
   sanity-check selection before a long run:
   ```bash
   forge-smart-test --show-files --depth <depth>
   ```
   This prints a `📋 Tests covering changed code` block (one `  - <path>`
   line per test) and exits without running pytest.

2. **Run the tier(s):**
   ```bash
   forge-smart-test --depth <depth>
   ```
   - Selection is computed from `git diff` vs the integration branch plus
     staged / unstaged / untracked edits — no extra arguments needed.
   - `--coverage` adds coverage to the smart tiers (it is always on for
     `full`).
   - `--base <ref>` overrides the diff base (e.g. a PR target branch in CI).
   - `--coverage-json <path>` unions tests whose coverage **contexts** cover a
     changed line (runtime links static analysis misses); needs a per-test
     map (`pytest --cov-context=test`). Enables `coverage_validate`.
   - `--from-commit-message` reads a `[depth-N]` / `[full]` directive from
     the branch's own commits (`base..HEAD`, newest first — a base-merge
     commit at the tip does not bury it) and overrides `--depth`; when no
     directive is found the resolved tier is logged (CI convenience).
   - `--telemetry` samples RSS/CPU during the run via `forge-telemetry`
     (`code_health/telemetry.log` + `.png`; needs the `[telemetry]`
     extra — degrades to an unprofiled run when absent).

3. **Report the outcome.** On failure the run stops at the first failing
   depth and exits non-zero; the full output is also written to
   `code_health/smart_test.log` for `forge:precommit-fixer`. Surface the
   failing depth and the failing tests; do not escalate to a higher depth
   until the current one is green.

## CI recipe

Drive the depth from the CI context — short on PR pushes, full on
release/default branches and risky changes:

```yaml
# PR push: depth from a [depth-N]/[full] commit directive (default depth 1)
- run: forge-smart-test --from-commit-message --base "origin/${{ github.base_ref }}"

# Default branch / release / dependency bump: run everything with coverage
- if: github.ref == 'refs/heads/main'
  run: forge-smart-test --depth full
```

For coverage validation, record a per-test map on the full run
(`pytest --cov-context=test`, export `coverage json --show-contexts`) and
pass it on PR runs: `forge-smart-test --depth 1 --coverage-json coverage.json`.
The full-suite escape (`--depth full`) is the no-false-negatives
tier — force it for broad refactors.

## Notes

- This is selection, not a coverage guarantee: the smart tiers are
  deliberately approximate and conservative (they err toward running an
  extra test). `full` is the only no-false-negatives tier. The opt-in
  `follow_mock_patches` and `coverage_validate` keys widen selection toward
  a safe superset for mock-/runtime-coupled suites (forge-docs/smart-test.md).
- No tests run at commit time — there is no `smart_test` pre-commit step.
  Run this skill when you want a change-scoped run; CI carries the
  periodic truly-all run (forge-docs/ci-recipe.md). The depth model and the
  speed/coverage trade-off are documented in forge-docs/smart-test.md.
