bump: patch

- wrap-up Code Quality now leads with a plain verdict line (`verified: PASS at <sha>` / `NOT VERIFIED at <sha>`); `forge-pr-wrapup post` refuses when the tree's pre-commit verdict is not PASS; `validate` warns on an unverified verdict (#1267)
