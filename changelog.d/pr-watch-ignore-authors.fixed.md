bump: patch

- `[tool.forge.pr].watch_ignore_authors`: listed accounts' PR comments no longer end `forge-pr-watch await` (#1291)
- forge's own comments recognised by the author's repo permission, `authorAssociation` only as fallback
- the watch's exit line names each comment's author, association and forge marker
- `/forge-pr-comments` also reads conversation comments and review text, not only inline comments
- an approving review ends the wait, naming commit, currency and reviewer's write access
