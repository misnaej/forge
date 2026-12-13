bump: patch

- The handoff note's staleness warning fires; it could not on any platform
- `grep -P` is GNU-only, `date -j -f` BSD-only, and the stamp has no colon
- A missing or unreadable stamp now says the age is unknown, not nothing
- Vibe's injected note renders real newlines, not a literal `\n`
