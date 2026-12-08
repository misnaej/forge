bump: patch

- `forge-pr-create --body-file /dev/stdin` (and `/dev/fd/0`) is normalised to `-` so `gh` reads stdin on every harness — under Vibe it read an empty stdin and created a 0-char PR body
- Stdin bodies are now read locally, so the description length refusal and close-keyword warning apply to heredoc bodies, and an empty body is refused before publication
