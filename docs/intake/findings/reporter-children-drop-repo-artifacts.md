# Reporter children write report/proposal files into the repo tree, polluting repo_structure_check and CI

- surface: agents/forge-design-checker, forge-docs-types-checker (shipped reporter agents; FOUNDATION §11 says reporters hold no Write/Edit)
- release: forge 23.10.1.dev1+gf632beaa1.d20261216 (forge-doctor: version_skew aligned at v23.10.1, git hooks + pip)
- seen: 2026-12-16
- branch: fix/pr-escapes-quick-fixes

## Evidence

Rule side: `src/forge/data/FOUNDATION.md` §11 "Reporters do not have
`Write` or `Edit`"; toolset contract in `forge-docs/agent-authoring.md`
"Tool sets per role". Disk side: `src/forge/verify_repo_structure.py:604`
(`git ls-files` lists tracked + untracked-unignored, so a child-dropped
file under `docs/` is checked).

During PR finalization on branch fix/pr-escapes-quick-fixes, two
untracked files appeared in the tracked docs tree mid-session:
`docs/proposals/repo-structure-fate.md` and `docs/types-review-pr-<sha>.md`
(both created by reporter children; tree was clean at session start).
The precommit-fixer added a REPO_STRUCTURE.md bullet for the first; that
bullet was committed while the file was not, so CI's repo_structure_check
failed with "Listed but missing: docs/proposals/repo-structure-fate.md"
(ci job, run 49774127454). Fixed in-branch by dropping the bullet and
deleting the artifacts (7d1c209); CI green after (run 49780796679).

Measured, not remembered — `forge-agent-profile --agent-type
forge:design-checker --last 5 --no-history` shows `Write calls=48`,
`Edit calls=334`, `Bash calls=4819` across recent runs: the harness
grants reporter agents Write/Edit, so the §11 rule is doc-only and
recurs. (Running slot vs installed slot is undetermined per FOUNDATION
§11 plugin staleness; installed forge-scripts is v23.10.1.)

## What it costs

An untracked artifact in a tracked-docs dir is picked up by
repo_structure_check's disk side (tracked + untracked-unignored), so one
child write can fail the whole ci job if a listing bullet rides a PR
without the file. Beyond CI, shell/heredoc writes are invisible to the
subagent-edit ledger forge-commit prints, weakening evidence provenance
(same class as #1074).

## What would fix it

Duplicate of #1084 (reporter toolset vs report-file hand-off): either the
harness grants reporters no Write/Edit (enforcing §11 at the toolset), or
§11's reporter-with-artifact carve-out is applied and writes are scoped +
ledgered. The CI-pollution edge (artifacts under docs/) could also be
covered by repo_structure_check ignoring untracked files — but that would
hide real drops, so the toolset fix is the honest one.

Recurred (multiple sessions per user report), comment added to #1084.
