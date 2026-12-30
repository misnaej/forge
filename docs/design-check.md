# Design checks — what forge checks, and what it does not

Forge can check three things about a repository's design:

- **the design gate** — the code respects the architecture model
  (`forge-design-gate`, described in [`audit-pack.md`](audit-pack.md));
- **requirement files** — each requirement is one well-formed, attributed
  sentence (`forge-design requirements`);
- **design records** — what a record says about the code is true
  (`forge-design records`).

`forge-design` also answers questions: `where` a module belongs, how far a
change reaches into the design (`diff`), and everything at once (`all`).

This page states what each check guarantees and what it does not, so that
replacing a stricter local checker with forge's is a decision made on
evidence. Nothing here runs until a repository enables it.

## Turning the checks on

Each check is an opt-in pre-commit step. Add its name to
`[tool.forge.precommit].enable`:

| Step | Runs | Skips itself when |
|---|---|---|
| `design_gate` | `forge-design-gate --changed` | the model has no `[design_gate]` table |
| `design_requirements` | `forge-design requirements` | `docs/requirements/` does not exist |
| `design_records` | `forge-design records --context commit` | `docs/designs/` does not exist |

A directory or table alone arms nothing. Run directly in a repository that
has not enabled the step, a check prints `not enabled — NOT CHECKED` and
exits 0. An enabled check with nothing to read exits 0 too, and
`forge-design all` words it `nothing to check`. Neither is reported as a
pass: the exit code says nothing blocked, the wording says nothing ran.

## Requirement files

`docs/requirements/*.md`, not recursive. `README.md` in that directory is
the format page and is never checked. Headings and prose are ignored, and
so is anything inside a fenced code block. A file may hold at most 150
lines.

```markdown
- AB-1: When a record anchors a symbol, the check MUST confirm that the
  symbol exists.
  Source: stated by <person>, 2026-01-31.
```

- **Entry**: `- <ID>: <statement>` at column 0. The statement may wrap; it
  ends at a blank line, the next bullet, or the `Source:` line.
- **ID**: `[A-Z][A-Z0-9]{1,7}-\d+`, unique across the directory.
- **Source**: the line directly after the statement, indented two spaces,
  not wrapped: `Source: stated by <person>, <YYYY-MM-DD>.` The date must be
  a real date. The person is refused when the text contains, as a whole
  word in any case, one of: `agent`, `inferred`, `best practice`,
  `the code`, `hearsay`, `tool`, `assistant`, `AI`, `bot`, `LLM`, `model`.
  A requirement is stated by someone; it is never inferred.
- **Obligation word**: exactly one of `MUST`, `MUST NOT`, `SHOULD`,
  `SHOULD NOT`, `MAY`.
- **Shape**, one of:
  - `The <subject> MUST <response>.`
  - `When <trigger>, the <subject> MUST <response>.`
  - `If <fault>, then the <subject> MUST <response>.`
  - `Where <feature>, the <subject> MUST <response>.`, optionally with
    `when <trigger>,` or `if <fault>, then` before `the`.
- The statement is one sentence: it ends in a full stop and holds no `. `.
  A capitalised `Where` is valid only as the first word. No other word of
  two or more letters is written in capitals; cited IDs are exempt.

**A refused sentence shape is fixed in form only, never by changing what
the entry obliges.** The check judges how an obligation is written and has
no opinion on the obligation.

## Design records

`docs/designs/*.md`, not recursive, at most 150 lines each, header
included. A record opens with a fenced `toml` block as its first non-blank
content; a later `toml` fence is a sample.

````markdown
```toml
governs = ["pkg.orders"]
symbols = ["pkg.orders.place", "pkg.orders.Order"]
planned = ["pkg.orders.cancel"]
invariants = ["AB-1: an order is never placed twice — tests/test_orders.py::test_place_is_idempotent"]
unverified = ["refunds follow the same path"]
```
````

All five keys are optional, each a list of strings. An unknown key or a
value that is not a list of strings blocks.

| Key | Meaning | Checked |
|---|---|---|
| `governs` | dotted module prefixes | each covers at least one module; the match stops at a dot |
| `symbols` | dotted names the record anchors | each exists (a module, function, class, method or constant) |
| `planned` | dotted names not built yet | none exists yet |
| `invariants` | one-line claims | each names a test as `<path>.py::<test>`, and every named test exists; a test in a class is written `path::test_name` |
| `unverified` | claims not yet verified | reported |

**The record check skips a record with no header**, the line cap
included, so a repository adopts the format one record at a time. Such a
record is still read for two things: the test references that hold a
requirement (next paragraph), and the requirement IDs it cites, which the
requirements check verifies.

No line of a record or a requirement file may exceed 1000 characters. A
longer line blocks (`records` in a record with a header, `entry` in a
requirement file) and is not searched. In a record without a header a
longer line is skipped like the rest of the record: it is not reported,
and a test reference on it holds nothing.

A requirement is **held** when its ID and a test reference share one
physical line anywhere in any record, headerless records included.

## Finding kinds

Every finding is one line: `<BLOCKING|reported> <kind> <subject>: <detail>`.
A check exits 1 when a finding blocks or the check refuses to run, else 0.

| Kind | Check | Verdict | Raised when |
|---|---|---|---|
| `keyword` | requirements | BLOCKING | no obligation word, or more than one |
| `sentence` | requirements | BLOCKING | no final full stop, or `. ` inside |
| `ears` | requirements | BLOCKING | wrong opening, clause order, missing subject or response, stray capitals |
| `source` | requirements | BLOCKING | Source line missing, malformed, wrong date, or not a person |
| `unique` | requirements | BLOCKING | an ID defined twice |
| `cap` | requirements | BLOCKING | a file over 150 lines |
| `entry` | requirements | BLOCKING | a bullet that looks like an entry but is not one; an unreadable file; a code fence that never closes |
| `citation` | requirements | BLOCKING | a cited ID no requirement defines, when its prefix is one the directory uses |
| `prefix` | requirements | reported | a cited ID-shaped token whose prefix no requirement uses (`UTF-8`) |
| `open` | requirements | reported | a `MUST` / `MUST NOT` no record holds with a test |
| `records` | records | BLOCKING | any header, cap, `governs`, `symbols`, `planned` or `invariants` defect; a source or test file that cannot be parsed; a review-time run with no changed set |
| `unverified` | records | reported | each `unverified` entry |
| `anchors` | records | by context | a signature a record anchors changed and the record was not touched |
| `plans` | records | by context | `planned` is not empty |

## Contexts

`forge-design records --context commit|draft|ready` says when the question
is asked. Only two kinds depend on it:

| Kind | `commit`, `draft` | `ready` |
|---|---|---|
| `anchors` | reported | BLOCKING |
| `plans` | reported | BLOCKING only when the change touches that record |

"Touched" is read from the changed set, passed as `--paths` (once bare to
say the set is known, then `--paths=<path>` per path). `ready` without a
changed set is refused wherever `docs/designs/` exists.

Signatures are compared between the committed API digest
(`docs/api-digest.md`) at `--base` and the one in the tree. A name added or
removed is not a changed signature. With no base, or no digest on either
side, the comparison is skipped and the output says so.

**The review-time run informs; it never refuses publication.** When either
step is enabled, `forge-pr-plan --evidence` runs
`forge-design all --context ready` and shows the result in its
"Design checks" section for the reviewer. Blocking a merge on it is a
decision for the repository's own CI, which can run the same command.

## `forge-design where`

`forge-design where <module|path>` prints the module, whether it exists,
its component and container, its goal line, the containers it may depend
on, declared debt, the composes rule it falls under, and the records that
govern it. A module that does not exist yet is still placed, which is how
a new file is sited before it is written; its goal line is then its
nearest existing package's, printed as `goal (from <package>):`. Asked
about a function, class or constant, it answers for the module that
defines it and opens with a `symbol:` line. `--json` prints one object.

It **refuses**, with one `refused:` line and exit 1, when no architecture
model is configured, the model is invalid, or no component claims the
module. It never guesses. The composes line is read only where
`design_gate` is enabled, and says so otherwise.

## `forge-design diff`

`forge-design diff [--base REF]` classifies the committed change between
the merge base and `HEAD`. It prints at most 40 lines, the first being
`<class> at <head> (base <base>)`, and exits 0 whatever the class; it exits
1 only when no base can be resolved.

- **`design:changing`** — any of: a file under `docs/requirements/` or
  `docs/designs/`, or the architecture model file, changed; a gate file
  changed (anything under `.github/` or `.githooks/`, `ruff.toml` or
  `CODEOWNERS` at any depth, or a path matching
  `[tool.forge.design].gate_files`); a package's goal line (the first line
  of its `__init__.py` docstring) was added, removed or reworded;
  `[tool.forge.c4]`, `[tool.forge.precommit]`, `[tool.forge.design]` or
  `[tool.forge.design_gate]` changed; a signature some record anchors
  changed, even when the record changed with it; or one of the
  comparisons named below could not be made.
- **`design:visible`** — otherwise, a component import edge was added or
  removed, or an unanchored public signature changed.
- **`design:neutral`** — everything else. Names only added or only removed
  stay neutral.

Three things that cannot be compared raise the class to
`design:changing`: no `pyproject.toml` at the base, or one that does not
parse on either side; an API digest present at the base and gone at the
head; and no API digest at the base while a package `__init__.py` changed.
A missing base digest on its own, a missing diagram on either side, and a
design record that is not UTF-8 text at the head are stated as a note and
do not raise the class.

Gate-file patterns are taken from both the base and the head, so a change
cannot drop a pattern and edit the file it covered in one go. Uncommitted
and untracked paths are outside the comparison; the output counts them and
names any that would raise the class.

`forge-design all` prints the `diff`, runs every gate, and ends with one
line per gate:

| Verdict | Meaning |
|---|---|
| `pass` | the gate ran and nothing blocks |
| `BLOCKING` | the gate ran and a finding blocks, or the gate refused |
| `not enabled — NOT CHECKED` | the step is not enabled here |
| `nothing to check` | the step is enabled but has nothing to read: no `[design_gate]` table, or no document directory |

Above the verdicts, each finding that blocks is printed on its own line;
the design gate's read `BLOCKING design_gate <path>: <message>`.

Every gate runs whatever the earlier ones found. Only `BLOCKING`, or a
base that cannot be resolved, makes the exit code 1. `all` writes nothing
under `code_health/`: the logs there belong to the commit-step runs, and
`all` reports on stdout only.

## What is not guaranteed

- **Constants and private methods.** A record may anchor them and their
  existence is checked, but the API digest lists neither, so a change to
  their signature goes undetected.
- **A stale digest.** Signature comparison reads the committed digest. A
  repository that does not keep it current (`api_digest_check`) compares
  stale text.
- **Truth of prose.** An invariant is checked for a test that exists, not
  for a test that proves the claim. A Source line is checked for its form,
  not for whether the person said it.
- **Tests are found, not run.** A test is located by parsing its file.
- **Component edges** in `diff` are read from the committed generated
  diagram, so they are as current as that file.
- **The gate's own limits** are in [`audit-pack.md`](audit-pack.md).

## Replacing a stricter local checker

A local checker of the same kind usually maps onto forge like this:

| Local check | Forge |
|---|---|
| imports cross only declared boundaries | `design_gate` step, `forge-design-gate` |
| requirement sentences are well-formed and attributed | `design_requirements` step, `forge-design requirements` |
| records match the code; invariants name real tests | `design_records` step, `forge-design records` |
| review-time pass over the whole branch | `forge-design all --context ready --base <ref> --paths …` |
| "where does this module belong" | `forge-design where` |
| "how must this change be reviewed" | `forge-design diff` |

Forge deliberately differs from the strictest reading of such a checker.
Each difference is listed so none is a surprise:

1. Commas inside the obligation clause are accepted; the sentence is
   parsed, not split on commas.
2. `If` without `then` is refused, and so is a `While` opening.
3. Every test reference in an invariant is checked, not only the first.
4. A malformed entry is reported (`entry`) instead of being read as prose.
   A bullet counts as entry-like when an ID-shaped head is followed by a
   colon.
5. A cited ID with an unknown prefix is reported (`prefix`) and never
   blocks.
6. The changed set is passed as `--paths`, and only to the checks that use
   it; `requirements` takes none.
7. `tool` and generic AI words are refused as a Source person; no product
   names are listed.
8. Gate files for `diff` are a generic built-in list plus one config key.
9. Citations are not checked at all in a repository that defines no
   requirement.
10. An unreadable requirement file and an unclosed code fence block
    (`entry`) rather than pass silently.
11. An unparsable source file blocks only when at least one record has a
    header.
12. A module name is a valid `symbols` or `planned` entry.
13. `diff` adds reasons of its own for what it cannot compare: no
    `pyproject.toml` at the base, an API digest removed at the head, and
    no API digest at the base while a package `__init__.py` changed.
14. `diff` also watches `[tool.forge.design]` and
    `[tool.forge.design_gate]`, and reads gate-file patterns from both
    revisions.
15. A line longer than 1000 characters blocks.

If your checker judges a change with the checker from the base revision,
nothing more is needed: a repository's CI runs the forge it installed, not
the tree under review.

## What the shipped agents read

| Agent | Reads | When the source is absent |
|---|---|---|
| `forge-prior-art` | `forge-design where` for placement | quotes the `refused:` line and continues its verdict from its other queries; quotes "not enabled" rather than reading the table |
| `forge-design-checker` | `code_health/design_gate.log` | treats a skip as "nothing checked", never as clean |

## Upgrading

Changes to the design gate that need action when upgrading — the
`exempt` table shape, table validation, and the step opt-in — are in the
"Upgrade notes" of [`CHANGELOG.md`](../CHANGELOG.md), under the releases
that introduced them. The checks on this page are new and change nothing
for a repository that does not enable them.
