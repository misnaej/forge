bump: major

- A `group` on a `[[component]]` or `[[person]]` is now refused at model load instead of silently ignored
- **Action:** drop the key from those tables before upgrading — it never had an effect, so nothing is lost
- Banding stays available on `[[container]]` and `[[external]]`, where it is rendered
