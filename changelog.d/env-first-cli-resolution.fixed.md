bump: patch

- Forge tools now resolve executables from the running environment first (`resolve_cli`: the bin dir beside the interpreter wins over PATH), so a foreign ruff/forge copy earlier on PATH can no longer run or rewrite files; `fix-forge-ruff`'s pin guard now checks the resolved binary
- `forge-precommit` step invocations launch forge CLIs via the running interpreter (`sys.executable -m`) instead of bare PATH names
