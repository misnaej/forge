bump: minor

- `forge-plan-check claimed [issue ...] [--json]` lists open issues whose `[sentinel] taken up` marker is still in execution
- Bare issue IDs by default, one per line; `--json` adds author, date, branch
- Same trust rule as `claim`: stranger markers ignored, unreadable access unknown
