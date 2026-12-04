bump: minor

- The shipped `/forge-pr` skill Step 7 now states the watch-notification rule explicitly: a terminal `forge-pr-watch` job is the delivery, and the next reply reports the event before any other action
- Applies to every session that arms a PR watch, not just `/forge-sentinel`; prevents a clean watch exit (first watched event, e.g. PR merged) from being mistaken for a watch failure
