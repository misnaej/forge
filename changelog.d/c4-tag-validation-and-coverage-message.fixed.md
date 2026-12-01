bump: patch

- `forge-gen-c4` now refuses a `tags` entry in `c4.toml` that is not a single token of letters, digits, `-` or `_` (e.g. `"third party"`), instead of drawing a broken diagram
- **Action:** only if `forge-gen-c4` now errors naming an element and tag: rename that tag, e.g. `"third-party"`; update any `include_tags` / `exclude_tags` entry that used the old spelling
- The docstring-coverage verdict reports counts, so a shortfall can no longer print as `100.0% < fail-under 100.0%`
