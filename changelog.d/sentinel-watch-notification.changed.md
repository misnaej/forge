bump: minor

- The shipped `/forge-sentinel` skill now states the watch-notification rule explicitly: a terminal `forge-pr-watch` job is the delivery, and the next reply reports the event before any other action
- Prevents a clean watch exit (first watched event, e.g. PR merged) from being mistaken for a watch failure
