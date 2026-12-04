bump: patch

- `CLAUDE.md` startup rules: the dev conda env is activated by the user before the session (agents assume it; stop and ask when `which python` resolves outside it) and `.plan/CONTINUATION.md` is read at the start of every session
