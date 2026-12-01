bump: major

- A `group` on a `[[component]]` or `[[person]]` is now refused at model load instead of silently ignored
- **Action:** delete `group = ...` from every `[[component]]` and `[[person]]` table in your C4 model; the load error names the table and element. The key was never rendered, so removing it changes no output
- Banding stays available on `[[container]]` and `[[external]]`, where it is rendered
