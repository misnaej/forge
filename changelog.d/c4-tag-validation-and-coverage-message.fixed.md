bump: patch

- A `tags` entry that is not a single token is refused at model load instead of corrupting the diagram
- **Action:** a tag with a space or other separator never styled anything; rename it to letters, digits, hyphen or underscore
- The docstring-coverage verdict reports counts, so a shortfall can no longer print as `100.0% < fail-under 100.0%`
