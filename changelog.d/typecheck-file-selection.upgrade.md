bump: major

- A type-check run selecting no files reports it, not passes
- A renamed or deleted root used to disable the gate silently
- `paths` adds to every tool's declared roots, never replacing them
- **Action:** audit every `[tool.forge.<tool>].paths`; it now widens
- To scan less, declare the subset under `[tool.forge.parts]` and select it
- **Action:** a previously green zero-file run now warns or fails
- `blocking` takes `true`, `false` or `"ci"`; any other value is refused
- **Action:** `blocking = "false"` used to block; write `false`
- A malformed path list is refused, not split into characters
- **Action:** write `source_dirs = ["src"]`, never `source_dirs = "src"`
- A dropped scan root warns once, where only debug showed it
- A `file_set` typo respects `blocking` instead of always hard-failing
- `[tool.forge].exclude` applies to the tracked and diff file sets
- Per-subtree `[tool.forge.typecheck.overrides]` set `blocking`
