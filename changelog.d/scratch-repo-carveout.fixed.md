bump: patch

- forge-scratch-repo now writes a `forge.scratchRepo` marker into each scratch repo's local git config
- git guards (raw_git minus push, git_destructive, git_rebase) exempt repo-local verbs only when every git invocation is verifiably addressed at a marked scratch repo; push and remote-facing hooks unchanged
