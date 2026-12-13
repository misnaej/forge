# forge-continuation check blames gh for a reference-cap miss

- surface: forge-continuation
- release: forge 16.5.3.dev1+gd2e6e42be
- seen: 2026-12-02
- branch: main

## Evidence

`forge-continuation check` printed:

    .plan/CONTINUATION.md: staleness unavailable (gh not usable)

gh was usable. Same session, same tree:

    $ gh auth status   -> logged in, token scopes include repo
    $ gh api rate_limit -> 4406/5000 remaining
    $ _query_reference_states(Path("."), nums[:5]) is None -> False

Real cause: the note's written section names **12** distinct issue/PR
numbers; `_MAX_STALE_REFS = 10`. `_landed_references`
(`src/forge/continuation.py:261`) returns `None` on *either* cause — cap
exceeded, or gh unusable — and `check_note` (:370) has one message for
both, naming only gh.

## What it costs

Two code branches, one emitted sentence, and the sentence names the
branch that did not fire (FOUNDATION §8: a tool's prose is behavior; a
false sentence is a bug). The reader is sent to gh auth, rate limits and
tokens; nothing there is wrong. The actual remedy — trim the note, or
raise the cap — is not reachable from what the tool says.

Hit on a `/next` run whose note had been rewritten minutes earlier, so
the condition is ordinary: the cap is 10 and an orientation note that
names a dozen issues is normal after a batch of merges.

## What would fix it

Separate the two returns, so each cause gets its own line — e.g.
`_landed_references` returning a reason, or `_stale_line_count` checking
the cap itself and emitting `staleness unavailable (12 references, cap
10 — trim the note)`. One branch plus its test.
