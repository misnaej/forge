# Background PR watch armed with shell nohup dies silently; agent claimed it armed without process.list check

- surface: forge-sentinel (watch arming), harness background-process mechanism
- release: forge 22.0.2.dev2+g7f355c0a2
- seen: 2026-12-04
- branch: main (during sentinel run of #1214, PR #1218)

## Evidence

- Code: `src/forge/pr_watch.py:cmd_await` (the `await` command the watch should have used via the managed process API).
- Agent ran `nohup forge-pr-watch await --pr 1218 > code_health/pr_watch_1218.log 2>&1 &` in a plain bash call, then reported "watch armed".
- Later `ps aux | grep pr-watch` → no process; log file empty. The child did not survive the bash call returning.
- PR #1218 merged meanwhile; merge was discovered only by manual `gh pr view`, not by a watch event. `forge-pr-watch digest` afterwards: no alerts (watch never ran).
- Correct mechanism exists and was unused: `tools.process.start` (managed background process, stable processId, `tools.process.output` / `wait` notification). System guidance names it for exactly this case.

## What it costs

- Merge/review/CI events arrive as nothing; agent only learns via foreground polling, which the skill forbids. Session can end believing a PR is watched when nothing is.
- Claim "monitoring armed" is unverifiable prose — no processId was kept, nothing to inspect.

## What would fix it

- Rule: background watchers are armed ONLY via the managed process API (`tools.process.start` / harness equivalent), never shell `nohup &`; keep the processId.
- Rule: before reporting a watch armed, verify with `tools.process.list` (status running, command matches) — "armed" is a checkable claim, not prose.
- Skill text gap: forge-sentinel Step 7 and FOUNDATION §6 say "background job" without naming the mechanism; name it (mechanical-first: the mechanism is determined by the harness, so the doc should say it).
