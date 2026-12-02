# forge-update-branch stopped on 1 conflict(s)

- surface: forge-update-branch
- release: forge 16.5.3.dev1+gd2e6e42be
- seen: 2026-12-02
- branch: fix/typecheck-file-selection

## What happened

Merging origin/main stopped on paths that need judgment:
- `tests/test_precommit.py`

Why they needed judgment: it was not a semantic clash at all. Both sides
appended a distinct block of tests to the end of the same file — this branch
a section for per-subtree typecheck overrides, the merged PR two tests for
env-first CLI resolution — and git cannot tell two appends at one insertion
point from two rewrites of the same thing. The resolution kept both blocks
verbatim with a section banner between them; no assertion was touched and no
shared helper had been redefined by either side.

## What it costs

A stop that needs an agent round trip to conclude "keep both". The file is
~10,600 lines and every test batch lands at its end, so any two branches
touching it concurrently collide there, however unrelated their subjects.
The cost is not the resolution, which is mechanical, but the judgment call
the stop demands before anyone can see it was mechanical.

## Fix, if known

Not obvious, and worth more thought than a guess. Splitting the file by
subject would remove the shared insertion point, but it is a large move
with its own churn, and a test module mirroring one source module is the
convention here (`precommit.py` is itself ~4,400 lines). The narrower
observation is that an append-only collision at end-of-file is a
recognisable shape: both sides add, neither deletes, and the hunks do not
overlap textually once the markers are removed. Whether that is safe to
resolve mechanically is exactly the judgment this stop exists to protect,
so this records the pattern rather than proposing the automation.

Record only. No fix attempted; filed per FOUNDATION §1 as something seen
twice would justify acting on.
