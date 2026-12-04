bump: patch

- `CLAUDE.md` startup rule: shells start in the repo root and cwd persists between calls — agents do not prefix commands with `cd <repo> &&`; out-of-repo git uses `git -C <path>` (FOUNDATION §11)
