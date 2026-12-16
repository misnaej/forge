bump: patch

- `forge-pr-squash-comment` refuses to post with no wrap-up comment on the PR (#1154)
- `forge-pr-create` refuses a body closing an issue the branch never mentions (#1078)
- `/pr` readies any draft via `forge-pr-ready` once verified, unless draft re-confirmed this run (#846)
- `forge-pr-watch await` reports failed-poll counts and takes a per-PR pid lock (#1080)
- `forge-pr-squash-comment` bullet floor is advisory, like the ceiling (#1156)
- `/pr` Step 3 syncs `docs/intake/` so intake records ride the PR (#1162)
- `forge-pr-plan --freshness` reports unpushed local commits on the PR branch (#1160)
