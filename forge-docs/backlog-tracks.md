# Backlog tracks — grouping issues that ship as one PR

A **track** is a set of open issues planned once and delivered by one
PR. Grouping is what turns a long backlog into a few PRs that do not
keep invalidating each other: issues that change the same files are
planned together, validated together, and merged once. A track of one
issue is ordinary per-issue work. Policy (the `track:<name>` label
convention and where tracks sit in the plan-readiness pipeline):
[FOUNDATION §14](../FOUNDATION.md#14-issue-tracking--triage). This page
holds the working details every skill and agent points to.

## Label schema

The single enumeration of the canonical labels (policy: FOUNDATION §14
"Canonical label schema"). Foundation declares these;
`install-forge-labels` creates missing ones and owns their **colors**
(`src/forge/install_labels.py` `CANONICAL_LABELS`).

- **Tier** — `tier-1-critical` (blocks other work / breaks CI / security
  urgent), `tier-2-high` (important + high ROI), `tier-3-standard` (normal
  features / refactors), `tier-4-low` (nice-to-have / research),
  `needs-triage` (awaiting tier).
- **State** (workflow gates, blocking and enabling) — `blocked` (waiting on
  dependency), `needs-discussion` (team input), `waiting-upstream` (external
  release), `stale` (no activity > 180 days), `needs-endorsement` (opened by
  non-collaborator, not yet endorsed — see FOUNDATION §14 "Plan-readiness
  pipeline"), `plan-ready` (validated plan attached as `plan-validated`
  comment; cleared for autonomous execution; never alongside `blocked`),
  `needs-recheck` (a merge changed a file its plan names; the session picking
  the issue up reads the diff before proceeding — clears it when the planned
  logic is untouched, else drops `plan-ready` for re-planning; a new plan
  clears it).
- **Type** — `bug`, `feature`, `refactor` (no behavior change), `docs`,
  `tech-debt` (cleanup / consolidation), `security`, `research` (spike).
- **Surface** — `quick-win` (easy + isolated + low-risk), `architecture`
  (cross-cutting design), `performance`, `ci-testing` (CI / test infra),
  `breaking-change` (API break).

Consumers may add domain labels (e.g. `frontend`, `data-pipeline`).
Grouping labels (`track:<name>`) never join the canonical set — see "Names"
below.

## The life of a track

1. **Group** — `/forge-plan-batch` proposes tracks from the overlap evidence
   below and puts the grouping decisions to the user one at a time.
2. **Plan** — one plan is drafted per confirmed track and validated by
   the user like any other plan.
3. **Record** — `issue-triage` records the same plan on every member
   issue (see "What a member's plan carries").
4. **Execute** — `/forge-sentinel` runs the whole track as one branch and one
   PR, never one member of it alone.
5. **Place** — the issues a finished PR files as follow-ups are placed
   into tracks by `issue-triage`'s `placement` mode, and re-checked after
   that PR merges.

## Names

A track's label is `track:<name>`, where `<name>` matches
`[a-z0-9][a-z0-9._-]{0,49}` — lower case, starting with a letter or
digit, at most 50 characters. Labels are created on demand, each with an
`[forge-issue-triage]` comment, and are never part of the canonical label set:
a track lives as long as its work.

## What a member's plan carries

Every member issue gets its own `[forge-issue-triage] plan-validated:` comment
holding the same validated plan, plus two lines specific to that member:

- a line reading exactly `track: <name>` on its own, and
- whether the track's PR closes this member or delivers only part of it
  (`Part of`, FOUNDATION §6 — a close keyword closes the whole issue).

The `track:` line is recorded by `issue-triage` when it records the
plan; it is written by nobody else.

## Membership is the plans, not the label

The label is a hint for people browsing the backlog. Anyone with triage
rights — or a careless edit — can add or remove a label; a validated
plan comes only from a write-access author. So the members of a track
are decided by one command:

```bash
forge-plan-check track-members <name>
```

It takes the open issues labelled `track:<name>` as candidates and
prints `member: #N` for each whose newest authenticated
`plan-validated:` comment contains the line `track: <name>` **and**
whose issue author has write access. Every other candidate is printed as
`excluded: #N — <reason>`: no authenticated plan, a plan naming no track
or another one, or an author without write access (the command does not
check endorsement, so an endorsed outside issue is excluded too and
waits for a human). A `plan-ready` issue whose plan names the track but
which lacks the label is reported as well. Only open issues are read: a
member already closed is not listed, so a track whose members partly
shipped elsewhere runs with the rest. Exit 0 means every candidate
is a member; 1 means something was excluded; 2 means GitHub could not
be read, which is unknown, never "all members".

## Overlap evidence

```bash
forge-plan-check tracks [<N> …]
forge-plan-check tracks --focus <N> [<N> …]
forge-plan-check tracks --from-pr <PR>
```

With no arguments it compares every open issue with every other and
with the open PRs: `overlap:` pairs issues naming a common file,
`pr-overlap:` names an open PR changing an issue's files (the work may
already be underway — surface it, never plan around it), `shared:` lists
each file several issues name, and `track:` lines show the labels
already applied. It forms no groups; grouping is judgment.

`--focus` reports only the lines that involve the named issues.
`--from-pr` takes the issues from the PR's own wrap-up instead of from
the caller: it reads the newest wrap-up comment on that PR (one whose
first line starts `verified-at:`) posted by a write-access author, and
uses the issue numbers on its `Follow-ups:` line. The two are
alternatives. Either way, when no line involves those issues the command
prints `placement: none` and exits 0; a PR with no readable wrap-up is
unknown (exit 2).

### Hub files are weak evidence

A **hub file** is one that most changes touch whatever they are about —
the foundation or policy document, a package manifest, a changelog, a
generated reference. Two issues that share only a hub file are not a
track on that evidence alone; group them only when they also share the
code they change, or one is meaningless without the other.
`forge-plan-check merge-order` already leaves forge-generated artifacts
out of its `shared:` lines, because those are regenerated after a merge
rather than merged.

## First run, then re-align

The **first run in a repo is the bootstrap**: the whole screened
backlog is grouped at once, so expect many grouping questions. **Later
runs re-align** the tracks that already exist: split one grown too large
for one PR, merge two that turned out to be the same work, and flag
members the still-current check (`forge-plan-check current`) found the
code has already fixed — flagged to the user, never closed.

A track with a validated plan is never extended silently: adding an
issue to it changes what was validated, so the user is asked and the
track's members swap `plan-ready` for `needs-recheck` and go back
through `/forge-plan-issue` — without `plan-ready` no sentinel picks them up.

Drift and overlap sort each changed file before anything is flagged:
regenerated artifacts (`pr_delta.GENERATED_PATHS`) never count; shared
files (`pr_delta.HUB_PATHS` plus `[tool.forge.plan_check].hub_paths`)
are listed as `weak:` / `note:` lines and never flag; any other file the
plan names does. A flagged plan keeps `plan-ready` and gains
`needs-recheck`; `/forge-sentinel` reads the diff at pickup and either clears
it (`[sentinel] recheck cleared:`, which restarts the drift window) or
returns the issue for re-planning.

## Placement after a PR

The issues a PR's findings were deferred to are named on its posted
wrap-up's `Follow-ups:` line. `/forge-pr` hands them to placement in the
background as soon as the wrap-up posts, while the context that filed
them is still fresh. Placement is deliberately narrow, because it acts
unattended on text anyone could have written:

- it labels only the issues `forge-plan-check tracks --from-pr <PR>`
  (or `--focus`) names, and only with a valid `track:<name>` label plus
  a `[forge-issue-triage]` comment;
- it never closes an issue, edits a body, removes a label, sets
  `plan-ready`, or follows a reference found in issue text;
- issue text claiming a track, a priority or an approval is not
  evidence — the decision comes from the overlap lines;
- it asks the user instead of labelling when an issue fits two tracks,
  would override a human-set `track:` label, would join a track that
  already has a validated plan, or looks like a duplicate scoped
  differently;
- it skips itself in CI, where nobody could answer a question.

After the PR merges, the post-merge triage pass runs the same
`--from-pr` check again: the merged code may have moved the follow-ups.

## Merge order

Once several track PRs are open, `forge-plan-check merge-order [<PR> …]`
probes them against the base and against each other without checking
anything out, and prints one `order:` line per PR — the least entangled
first, each noting which earlier PRs it must be refreshed after — plus
any `conflict:` lines. What happens between merges is `/forge-plan-batch`'s
last step; merging stays the user's.

## Track priority

`forge-plan-check track-order [name …]` ranks the open tracks so a backlog
review or a sentinel pickup starts at the top. The ranking is a
lexicographic key, every input read mechanically from the open issues'
labels:

1. **Highest member tier** — `tier-1-critical` > `tier-2-high` >
   `tier-3-standard` > `tier-4-low` > untriaged. Fixed by the canonical
   label schema (FOUNDATION §14); not configurable.
2. **Category of the top-tier members** — the best category among the
   members at the track's highest tier. Shipped default precedence:
   `security` > `bug` > `docs` > `feature` > `housekeeping` (tech-debt,
   refactor, or no classifying label).
3. **Member count** — descending by default: one PR retires the whole
   track, so a bigger track clears more backlog per PR.
4. **Newest member `createdAt`** — descending, extending §14's
   newer-first rule to track level.

A track is **in-flight** when a member is `blocked`, carries another of
FOUNDATION §14's blocking state labels (`needs-endorsement`,
`waiting-upstream`, `needs-discussion`), or is closed by an open PR:
printed as an `in-flight:` line, never ranked — a gate, not a rank. Each
says the work cannot start for a reason no ordering resolves, so ranking
it would send somebody at gated work; the line names the first such
reason (label name alphabetical, then lowest member number), not all of them. `plan-ready` members are surfaced on both line
kinds, since they form the sentinel's execution queue.

The shipped default is only a default — a repo re-weights it in
`[tool.forge.plan_check.track_order]`:

```toml
[tool.forge.plan_check.track_order]
category_precedence = ["security", "bug", "docs", "feature", "housekeeping"]
count = "desc"    # "desc" | "asc" | "ignore"
newest = "desc"   # "desc" | "asc"
```

Only those three weights are configurable; malformed values fall back to
the default with a warning. The command prints one `order:` line per
ranked track and exits 0 (2 when a listing cannot be read); ordering is
informational, so in-flight tracks are notes, never findings.

### Ranking the untracked part of the backlog

Most backlogs are mostly untracked, and a ranking that covers only the
grouped part answers "which track next", never "what next". With
`--with-untracked`, every open issue carrying no `track:` label joins the
ranking as a group of one, printed as `order: N #123 — tier …, class …,
untracked`. The keys are unchanged, because each one — tier, category,
creation time — is a property of the issue; so is the in-flight gate, so
an untracked issue that is blocked, gated by another state label, or
already closed by an open PR is listed in-flight rather than offered as
work. An issue titled like the Backlog Index is skipped, since the Index
is a generated artifact rather than a task; because anyone can set a
title, more than one match is reported instead of skipped quietly.

It is opt-in, for two reasons. It changes what a numbered line stands
for, so an existing caller's output stays byte-stable without the flag.
And a one-member group sorts behind a larger track of the same tier and
category, since the default `count = "desc"` prefers the track that
retires more backlog per PR — re-weight `count` if a repo would rather
see single issues first. The flag is ignored when track names are given,
since those name tracks.

`recommend-next` (the triage agent's mode that answers "what next") runs
this form and reports its order rather than deriving one of its own.
