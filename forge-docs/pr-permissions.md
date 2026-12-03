# Permission rules: promotion and local tidying

The rule: permission rules are **proposed, never auto-applied** —
promotion into the committed `.claude/settings.json` needs explicit
user confirmation, and `deny` is reserved for a hard, unconditional
block, not a routine safety net. Policy: the Claude Code Bash
permission guidance; `/forge-pr` Step 3.5 and `/forge-next` Phase 1
point here.

## Promoting a rule to the shared baseline

Work accumulates one-off `Bash(...)` approvals in the gitignored
`.claude/settings.local.json`. PR finalization is the natural moment to
ask whether any became standard enough to share. Propose moving a rule
into the committed `.claude/settings.json` only when it is:

- **recurring** — used across sessions, not a one-off, AND
- **a forge-standard CLI or a safe read-only command**, AND
- **not over-broad** — argument-constraining patterns are fragile;
  prefer exact commands or space-boundary prefixes over wildcards.

`settings.json` and `settings.local.json` merge additively, so
promotion never removes a contributor's local rules. A broad rule like
`Bash(git *)` is tolerable only because forge's PreToolUse hooks
(`block_raw_git`, `block_force_push`, `block_protected_branches`,
`block_pr_merge`, `block_git_destructive`) block the worst calls
regardless of allow-rules; a command outside `allow` still prompts
in-context, so prefer a narrow rule unless a hook already covers its
dangerous forms.

**Never promote**: network tools (`curl`/`wget`), destructive
commands (`rm -rf`), anything touching secrets. List candidates, get
user confirmation, then edit `settings.json` — the change rides in the
current PR.

## Local tidying (once per `/next`)

- Drop one-off rules already covered by existing wildcards.
- Drop garbage entries (shell fragments, heredoc pieces).
- Consolidate repeated tool-specific rules into wildcards.
- Keep legitimate domain-specific WebFetch rules.
