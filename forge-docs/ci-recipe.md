# Running forge in CI — recipe

A pasteable GitHub Actions setup for keeping `forge-scripts` current
in a consumer repo. Channel-pinned, no third-party bot, no per-version
pin maintenance.

> The full pasteable CI setup for forge.

---


**Reproduce a runner locally.** A suite can pass on a workstation and fail on a runner without either being wrong: the runner has no global git identity, no `init.defaultBranch`, and `CI` set, and forge's own tools branch on the last of those. Run
`CI=true HOME=$(mktemp -d) GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null pytest`
before blaming the runner. The empty `HOME` matters as much as the rest: a test that
reads a real cache or config under your home directory passes on your machine for a
reason the runner does not have.

## 1. Pin a channel in `pyproject.toml`

```toml
[project.optional-dependencies]
dev = [
    "forge-scripts @ git+https://github.com/misnaej/forge.git@main",
    # ... your other dev deps
]
```

`@main` = every release (forge is single-track). See the
[pin table](https://github.com/misnaej/forge/blob/main/docs/adopting.md#pick-a-pin).

A tag pin (`@v1.9.1`) is also supported for one-off frozen releases.
For ongoing automated upgrades the channel pin is the recommended
default: it requires no per-version maintenance and the scheduled
workflow below handles the rest. Switching an existing branch pin to a
tag pin? Read ["Pick a pin"](https://github.com/misnaej/forge/blob/main/docs/adopting.md#pick-a-pin)
first — branch-only refresh wrappers silently stop updating forge after
the switch; `forge-upgrade` and `forge-doctor` now detect the mismatch.

## 2. Per-PR CI

`.github/workflows/ci.yml`:

```yaml
name: ci
on:
  push:
    branches: [main]
  pull_request:
    # ready_for_review added to the default set so a draft PR (the /forge-pr
    # skill's early-visibility escape hatch) gets its first CI run the
    # moment it is marked ready.
    types: [opened, synchronize, reopened, ready_for_review]

# Defense-in-depth: this workflow only reads — see https://github.com/misnaej/forge/blob/main/docs/security.md
# "Least-privilege GITHUB_TOKEN". Jobs needing writes (the upgrade /
# resync / tag-on-merge workflows below) declare their own overrides.
permissions:
  contents: read
  # Both read-only, and both only for the tree gate below: it asks which
  # pull request produced this commit, and whether that pull request's
  # own run of this workflow passed. Drop them and the gate declines.
  pull-requests: read
  actions: read

jobs:
  test:
    # Draft PRs skip CI: /forge-pr's verification-first flow runs the same checks
    # locally before publishing, so CI on an unfinished draft is waste. A
    # skipped job satisfies required status checks.
    if: github.event_name != 'pull_request' || github.event.pull_request.draft == false
    runs-on: ubuntu-latest
    steps:
      # SHA-pin actions (tag comment for humans) — tags are movable, SHAs are
      # not; see https://github.com/misnaej/forge/blob/main/docs/security.md "Pin GitHub Actions". To keep pinned SHAs
      # current, enable Dependabot's `github-actions` ecosystem in your repo
      # (or run `gha-update`).
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
        with:
          # 0, because the secret scan below resolves `origin/main..HEAD`:
          # a shallow checkout has no `origin/main` to diff against. The
          # tree gate needs at least 2 (HEAD's first parent, which depth 1
          # does not fetch), and anything deriving a version from git
          # history needs 0 as well.
          fetch-depth: 0

      # Secret scan before the rest: a leak must fail fast, and this step
      # needs no Python. Scanning only the commits the PR adds keeps the
      # gate adoptable — a first-adoption scan of full history produces a
      # backlog nobody clears, and the gate then gets switched off, so
      # history before adoption and direct pushes stay unscanned.
      # `--redact` masks the matched secret, not the rest of its line, so
      # the log still shows surrounding context. The binary is pinned by
      # digest as well as version because it runs unattended; both values
      # come from the release's own checksums file, and a bump means
      # refreshing both. Assumes a Linux x64 runner with curl.
      - name: Secret scan (gitleaks)
        env:
          GITLEAKS_VERSION: '8.18.4'
          GITLEAKS_SHA256: 'ba6dbb656933921c775ee5a2d1c13a91046e7952e9d919f9bac4cec61d628e7d'
          BASE_REF: ${{ github.base_ref || 'main' }}
        run: |
          set -euo pipefail
          archive="gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
          curl -fsSL -o "$archive" \
            "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/${archive}"
          echo "${GITLEAKS_SHA256}  ${archive}" | sha256sum -c -
          tar -xzf "$archive" gitleaks
          ./gitleaks detect --source . --log-opts="origin/${BASE_REF}..HEAD" \
            --config=.gitleaks.toml --verbose --redact

      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: "3.11"

      - name: Install project + forge-scripts
        run: pip install -e ".[dev]"
```

The scan needs a `.gitleaks.toml` at your repo root, or the step errors
rather than passing: `[extend]` with `useDefault = true`, then a narrow
`[allowlist]`. Two rules bind every allowlist entry. An allowlist regex is
tested against the matched fragment, never the line it sits on, so each
entry describes a secret-shaped string and must be anchored and
length-bounded — an unanchored entry silently exempts every longer string
containing it. And a real credential that reaches history is **rotated,
never allowlisted**: an entry hides it from the scanner and leaves it in
the history. Expect to allowlist synthetic fixtures (a test's fake AWS key)
and, if you commit a lock file, any digest whose first characters happen to
spell a token prefix — allowlist the shape, not the value, since a
regenerated lock carries a different digest. Better still, avoid the entry:
build a test's secret-shaped fixture at runtime (`"AKIA" + "A" * 16`) so no
literal exists to flag. Entries are global in 8.18.4, not path-scoped, so
one exempts that string everywhere. And rotating a leaked credential does
not clear the finding: the commit stays in the scanned range until it
leaves it, so the branch stays red until the history is dealt with.

A failing step prints its own captured output under the `see code_health/<step>.log` line whenever `forge.run_context.is_ci()` is true — the log itself lives on a runner that is gone by the time anyone reads the run, so the pointer alone names the failure without saying what was wrong. Blocking failures only, to bound volume; locally nothing changes.

That output goes to the job log, where it is as visible as the log is. It is capped, and it is what the checker printed — a linter's findings, a type error, a failing assertion — but if your logs are forwarded somewhere less private than the repository, weigh that before adopting the recipe.

```yaml
      - name: Bootstrap forge artifacts (idempotent)
        run: install-forge-bootstrap

      - name: Verify no drift
        run: install-forge-bootstrap --check

      - name: Run forge pre-commit
        run: forge-precommit

      - name: Has this tree already passed?
        id: tree_gate
        continue-on-error: true   # an optimisation must never fail the job
        env:
          GH_TOKEN: ${{ github.token }}
        run: forge-tree-verified --github-output

      - name: Tests
        if: steps.tree_gate.outputs.verified != 'true'
        shell: bash   # not optional: the default run shell has no pipefail,
                      # so `pytest | tee` would exit with tee's status
        run: pytest -q --durations=25 --durations-min=1.0 | tee code_health/pytest.log

      - name: Slow tests report
        if: always() && steps.tree_gate.outputs.verified != 'true'
        run: forge-slow-tests-report --log code_health/pytest.log --out code_health/slow_tests.log
```

The gate needs `pull-requests: read` and `actions: read` — both read
scopes — which is why the `permissions:` block in the snippet above
carries them alongside `contents: read`. Without them `gh api` fails,
the gate prints `api unavailable (token/permissions?)` and the suite
runs, so the only symptom is that nothing is ever skipped. Adopt the
gate and those two lines together, or the optimisation is dead on
arrival.

Notes:

- The `--durations` flags are passed **explicitly on the command line**
  so the report works regardless of how your repo configures pytest (or
  whether it does at all). Don't rely on a `[tool.pytest.ini_options]`
  block existing — that's a per-repo choice, and a consumer who copies a
  bare `pytest` would get an empty report.
- If you also want timings on a bare local `pytest`, mirror the flags in
  *your* pytest config — `addopts` under `[tool.pytest.ini_options]`
  (pyproject.toml), `[pytest]` (pytest.ini), or `[tool:pytest]`
  (tox.ini / setup.cfg). Optional convenience; the CI command above does
  not depend on it.
- `forge-slow-tests-report` parses that log, merges every durations
  section, and prints the slowest tests ranked. `if: always()` runs it
  even when tests fail — slow + failing is when you most want the list.
  It is read-only and always exits `0`, so it never changes the job's
  pass/fail.
- The tee'd `code_health/pytest.log` is **not evidence**: it carries no
  `# produced-at:` stamp, lives only on the runner, and exists to feed
  `forge-slow-tests-report` in the same job. Nothing should gate on it.
- `forge-tree-verified` skips the **test execution only**, on a push whose
  tree is byte-identical to the one the pull request already tested.
  Everything else in the job still runs on `main`, pre-commit included,
  and the job still reports on the commit. Both the slow-tests report and
  the step that feeds it are gated on the same output, since that report
  has no log to read when the suite did not run.
  It is fail-closed at every branch and names its reason in one line;
  the module's own docstring carries the rationale and the full list of
  refusals, so neither drifts from the code (`--help` carries the flags,
  not the reasoning). A skip names its evidence — tree, pull request,
  head, workflow, run, job — to be re-checked by hand.
- **Decide first whether your suite is tree-determined.** The whole
  argument is that an identical tree gives an identical result, and that
  is a claim about *your tests*, not about tests in general. A suite that
  reads git history (a version derived from tag distance or commit SHA,
  as setuptools-scm does), the clock, a lifecycle window,
  or the network is not tree-determined, and skipping on `main` can hide
  a real failure in exactly those places. If that describes your suite,
  do not adopt the gate, or restrict it to jobs that are.
- **Tree identity is also not environment identity.** A skipped run does
  not re-prove the suite against today's dependency releases or runner
  image, so a break that only a newer transitive dependency would show is
  not caught by that `main` run. Keep `forge-precommit` (with `pip_audit`
  and `typecheck`) unskipped on `main`, as above, and add a scheduled full
  run if you want that signal on a timer.
- **The saving depends on your merge settings, not on the CLI.** The
  trees match only when the branch already contained the base when it
  merged. On GitHub that is the branch-protection option **"Require
  branches to be up to date before merging"**; without it, a behind
  branch can be squashed and the gate will simply decline — usually with
  `pr head tree differs`, since the squash absorbed the base's changes
  too. Declining costs a normal test run, so a repo without that setting
  is no worse off than before, just unimproved.
- **The evidence is a job of this workflow, not a check of that name.**
  The gate reads the Actions API: the pull-request run whose `path` is
  this workflow file (from `$GITHUB_WORKFLOW_REF`, or `--workflow`), then
  that run's job named by `--check-name`. A check-run's name identifies
  nothing — anything with `checks: write` can post one under any name,
  and a step using `GITHUB_TOKEN` posts it as the GitHub Actions app
  itself — so neither a third-party reporter nor a second workflow of
  yours sharing a job name can satisfy it.
- `--check-name` must match the job's **displayed name**, which is the
  job id only when the job sets no `name:` and has no matrix. A matrix
  job shows as `ci (3.12)` and a reusable workflow as `caller / ci`;
  those will not match `$GITHUB_JOB`, so the gate declines with
  `job <name> not found` and the optimisation quietly does nothing. Pass
  the displayed name explicitly in those cases.
- **Only the named job is read, not the whole run.** Other jobs of the
  same run may have failed; the gate does not look. With one job, as in
  the snippet above, there is nothing else to look at — with several,
  name the job that runs the tests and know that its siblings are not
  part of the evidence.
- **The base is not part of the match.** The run is identified by the
  pull request's head commit, branch and repository, not by what it was
  merging into. One head commit can belong to two pull requests with
  different bases — a retarget, or a reopen against another base — and
  each run tested the merge with its own base. GitHub produces no new
  run for a bare retarget (the `pull_request` trigger here has no
  `edited` type), so the exposure is narrow, but the gate cannot tell
  those runs apart.
- **The job's success is what gets trusted, so the test step must carry
  no condition of its own** beyond the gate's output. A job concludes
  success with a step skipped by its own `if:`, or passing under
  `continue-on-error:`; the gate cannot see inside. In the recipe above
  that holds, because the only condition on the test step is the gate's
  verdict. Add another and you are trusting a job that may not have run
  its tests.
- **On a self-hosted runner, require a clean checkout.** The gate
  compares HEAD's *committed* tree, while pytest runs the working tree.
  A persistent runner that reuses a dirty workspace can therefore test
  something the committed tree never described. Hosted runners start
  clean every time, so this is a self-hosted caveat only.

- `install-forge-bootstrap` is idempotent — running it on every CI
  job is cheap and guarantees the managed artifacts (`FOUNDATION.md`,
  `docs/cli-reference.md`, label schema, etc.) match the installed
  forge version.
- `install-forge-bootstrap --check` fails the step if anything
  drifted — drop this in a PR-required check to refuse merges that
  would land out-of-sync content.
- `doctor` and `audit-deps` self-skip in CI (FOUNDATION §15):
  `forge.run_context.is_non_interactive()` returns true under GitHub
  Actions / GitLab CI / etc., so the gates fire automatically. No
  `--skip` flags needed.

### Workflow `run:` injection gate

GitHub Actions substitutes `${{ ... }}` into a step's `run:` script *before*
the shell parses it, so `run: echo "${{ github.head_ref }}"` executes a
fork PR's branch name as shell code — remote code execution in CI. Route such
values through `env:` and reference `"$VAR"` instead. `verify-forge-workflow-injection`
fails on any `run:` interpolation whose context is not on its safe allowlist
(it fails closed: `github.event.*` and anything unrecognized are findings).
Interpolations outside `run:` (`if:`, `env:`, `concurrency:`, `ref:`) are not
shell-executed and out of scope:

```yaml
      - name: verify-forge-workflow-injection
        run: verify-forge-workflow-injection
```

The same check is available as the opt-in `workflow_injection` pre-commit
step (`[tool.forge.precommit] enable`); it self-skips visibly in repos without
`.github/workflows`.

### Gating on a `code_health/` log yourself

Per FOUNDATION §13, a log that is missing, empty, unstamped or
incomplete means *unknown*, and a gate must fail on unknown — a bare `grep -q FAIL` passes when the file
is absent. Prefer the verdict command, which already applies that rule:

```yaml
      - name: Gate on the pre-commit verdict
        run: forge-precommit --verdict   # non-zero unless every enabled step passed on this tree
```

If you must read a log directly, guard it first:

```bash
log=code_health/ruff.log
test -s "$log" || { echo "unknown: $log missing or empty"; exit 1; }
head -1 "$log" | grep -q '^# produced-at: ' || { echo "unknown: $log unstamped"; exit 1; }
```

### Stranded-changelog gate as a required PR check (single-track repos)

The `changelog_version` step detects entries stranded under an
already-released heading — but a one-shot check goes stale: a PR green
when checked can strand *afterwards*, when a sibling PR merges first
and the base cuts the tag, with no merge conflict to warn (see
[`consumer-release.md`](https://github.com/misnaej/forge/blob/main/docs/consumer-release.md) "Enforcement"). To catch
that pre-merge, run the step as its own **required status check**:

```yaml
  changelog-gate:
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
        with:
          # Full history + tags: the gate compares against the LIVE
          # latest tag, which a shallow checkout does not carry.
          fetch-depth: 0
      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: "3.11"
      - name: Install project + forge-scripts
        run: pip install -e ".[dev]"
      - name: Changelog gate against the live tag
        run: forge-precommit --only changelog_version
```

- **The branch-protection pairing IS the re-evaluation mechanism**:
  mark the job a required status check AND enable *"require branches
  to be up to date before merging"*. When the base advances (a sibling
  merge cuts a tag), the PR must take the base back in, which re-runs
  this job against the now-live tag — a stranded PR goes red *before*
  merge instead of blocking the post-merge tagger.
- **Trigger on `pull_request`** (as above): the stranded half of the
  check identifies the PR branch via `GITHUB_HEAD_REF` on the detached
  merge-ref checkout; a `push`-triggered run still validates heading
  structure but has no PR branch to diff against.
- Repos where the step self-skips (plugin-manifest repos) satisfy the
  required check via the skip — safe to require everywhere.
- The job is read-only and **inherits the workflow-level
  `permissions: contents: read`** added in the §2 snippet — no
  per-job permissions block needed.

### Smart-test cadence in CI (the classic schema)

CI carries the cadence, and these two jobs are how: tiered smart tests on
PRs, the full suite on every main-branch push. Event-driven — the main
path needs no clock; add the `schedule:` trigger as a quiet-period
backstop. Nothing to configure.

The full-suite job is what makes lifecycle deselection safe, so run it if
your repo marks any test `pytestmark = pytest.mark.development`. It needs
no `--all-tests`: the selector refuses to deselect under
`forge.run_context.is_ci()`, so a `full` job in CI is always truly all. A
repo whose CI already runs the whole suite on every pull request has the
guarantee and needs neither job.

What this does **not** catch: a job that is deleted, renamed or never
triggered turns nothing red — it just stops happening. Only a *failing*
job is a signal. Keep the push trigger (or the `schedule:`) rather than
leaving the full run to whoever remembers.

```yaml
  smart-test-pr:            # PR job: change-scoped tiers
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -e ".[dev]"
      - run: forge-smart-test --depth 2

  full-suite-main:          # main-push (+ optional cron) job: truly all
    if: github.event_name != 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -e ".[dev]"
      - run: forge-smart-test --depth full
```

- Add `schedule: [{cron: "0 4 * * *"}]` to the workflow triggers if
  main can go quiet for days — the scheduler then owns the cadence
  clock instead of the merge stream.
- Nothing is written back to the repo: no stamp, no commit, no push, so
  the job needs no `contents: write`.

## 3. Scheduled `forge-upgrade --apply` workflow

`.github/workflows/forge-upgrade.yml`:

```yaml
name: forge-upgrade
on:
  schedule:
    - cron: "0 5 * * 1"  # every Monday 05:00 UTC
  workflow_dispatch:

permissions:
  contents: write
  pull-requests: write

jobs:
  upgrade:
    runs-on: ubuntu-latest
    steps:
      # SHA-pinned per https://github.com/misnaej/forge/blob/main/docs/security.md "Pin GitHub Actions" — see the §2
      # note for the rationale and how to keep the SHAs current.
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: "3.11"

      - name: Install project + forge-scripts
        run: pip install -e ".[dev]"

      - name: Run forge-upgrade --apply
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: forge-upgrade --apply

      - name: Open PR if anything changed
        uses: peter-evans/create-pull-request@c5a7806660adbe173f04e3e038b0ccdcd758773c  # v6.1.0
        with:
          commit-message: "chore: forge-upgrade (automated)"
          title: "chore: forge-upgrade"
          body: |
            Automated forge-scripts re-sync. Review the diff for
            `FOUNDATION.md`, `.githooks/`, and the generated docs.
          branch: forge-upgrade/automated
          delete-branch: true
```

How it works:

- `forge-upgrade --apply` force-reinstalls `forge-scripts` from the
  pinned ref (`@main`) and re-runs `install-forge-bootstrap`.
  Because pip caches branch refs by `(package_name, version)`, the
  `--force-reinstall --no-deps` inside `--apply` is what actually
  pulls the new content; a plain `pip install` would silent-no-op.
- The `block_install_deps` Claude hook refuses `--apply` for agents,
  but CI has no such guard — that is the point of `--apply`.
- `GITHUB_TOKEN` is detected by `forge.run_context.git_auth_mode()`
  → `"https-token"`. The pip install uses the HTTPS URL form, which
  the token can authenticate against (relevant for forks of forge
  into a private repo).
- The scheduled run opens a PR only when something changed on disk.
  Empty diffs no-op.
- The PR's `pull_request` event triggers the per-PR CI in step 2 —
  every forge upgrade is exercised by the full quality gate before
  you merge it.

Pick a cadence that matches how aggressively you want forge updates:

| Cron | Effect |
|---|---|
| `0 5 * * 1`        | Once a week (Monday 05:00 UTC) — default in the snippet above. |
| `0 5 * * *`        | Daily. |
| `0 5 1 * *`        | Monthly. |

### Scheduled resync (drift without a pin change)

An `@main`-pinned repo drifts even when its pin never moves:
each forge release changes the canonical content of committed managed
artifacts (`FOUNDATION.md`, generated docs, hook wrappers). Upgrade ≠
resync — the workflow above PRs *pin* changes; `forge-resync` PRs the
*artifact regen*, with a built-in dedup guard (an open
`chore/forge-resync-*` PR → it reports the URL and stops). In sync →
exit 0, no PR. Same permissions block as the upgrade workflow.

```yaml
name: forge-resync
on:
  schedule:
    - cron: "0 6 * * 1"  # Mondays, after the upgrade run
  workflow_dispatch:

permissions:
  contents: write
  pull-requests: write

jobs:
  resync:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: "3.11"

      - name: Install project + forge-scripts
        run: pip install -e ".[dev]"

      - name: Resync managed artifacts (PR on drift)
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: forge-resync
```

The resync PR body reminds the reviewer that mechanical regen does not
surface adoption-required changes — `forge-upgrade --check` lists the
pending `**Action:**` items for the version range.

---

## 4. Tag-on-merge release automation

Cutting the release tag on every merge removes the human-latency window
in which further PRs pile onto an already-declared version, and closes
the stale-local-tag gap entirely — the remote is always current.

### Single-track repos (CHANGELOG-declared version)

Add a job to your CI workflow that runs after your tests, on pushes to
the base branch only. `forge-release --from-changelog` cuts the version
the CHANGELOG top heading declares; it is idempotent (already tagged →
exit 0, including after an assembly that backfilled notes for tagged
versions) and race-tolerant (a concurrent manual cut of the same version
counts as success), so re-runs and races are safe. The one deliberate
failure is stranded work — entries added under a section that already
existed at the tag — which exits 1 with the repair to run.

```yaml
  tag-release:
    needs: test            # gate on your test job — recommended
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      # SHA-pin actions in write-capable jobs (v4.2.2 / v5.3.0 shown —
      # resolve current SHAs for your copies).
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
        with:
          fetch-depth: 0   # setuptools-scm + tag comparison need history
          # checkout defaults to github.sha on push events — the exact
          # commit the gate job validated; do not override with a branch ref
      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: '3.13'
      - run: pip install "forge-scripts @ git+https://github.com/misnaej/forge.git@main"
      - run: forge-release --from-changelog
```

The `needs: test` gate means a broken merge never becomes a released
tag. Repos that prefer tag-immediately + forward-fix (a patch PR opens
the next heading) can drop the `needs:` line — both modes are
supported; gated is the recommended default because a `v*` tag is
distribution the moment it lands.

The job runs on a detached `HEAD`; `forge-release --from-changelog`
verifies it is the tip of `origin/<base_branch>` instead of requiring a
branch checkout. Only the `push` trigger is safe here — never run a
`contents: write` job from `pull_request_target`.

### Fragments-mode repos (`changelog.d/` fragments)

Fragments-mode repos tag from the fragments each merge brought, not from a
CHANGELOG heading, so the tag job lives in a **separate workflow** gated
with `workflow_run` — `needs:` cannot cross workflow files, and a separate
file also keeps your `ci.yml` read-only, since the tag job needs
`contents: write`. The workflow fires when CI completes, keeps only runs
that succeeded, were `push` events, and targeted the base branch, and
checks out `workflow_run.head_sha` — the exact commit CI validated, never
a branch ref that could re-resolve to a newer, unvalidated tip.

Opt in with `[tool.forge.release] auto = "merge"` in `pyproject.toml`;
without it `forge-changelog auto-tag` exits `3` (surface it as a warning,
not a failure) and cuts nothing. The command is idempotent — tag already
cut, or another runner won the race, both exit `0` — and it validates the
new fragments first (bad level line → exit `2`, no tag).

`.github/workflows/tag-release.yml`:

```yaml
name: tag-release
on:
  workflow_run:
    workflows: [ci]        # must match ci.yml's `name:` exactly
    types: [completed]

permissions:
  contents: read

jobs:
  tag-main:
    if: >
      github.event.workflow_run.conclusion == 'success' &&
      github.event.workflow_run.event == 'push' &&
      github.event.workflow_run.head_branch == 'main'
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683  # v4.2.2
        with:
          fetch-depth: 0   # tag comparison + setuptools-scm need history and tags
          ref: ${{ github.event.workflow_run.head_sha }}
      - uses: actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b  # v5.3.0
        with:
          python-version: '3.13'
      - run: pip install -e ".[dev]"
      - name: Tag the release from the fragments this merge brought
        run: |
          set +e
          out=$(forge-changelog auto-tag 2>&1); rc=$?
          echo "$out"
          if [ "$rc" = "3" ]; then echo "::warning::$out"; rc=0; fi
          exit $rc
```

SHA-pin the actions as in §2. The assembly PR that later collates the
fragments into `CHANGELOG.md` prose is §5 below; on the assembly merge
itself, `auto-tag` no-ops (the fragments were just consumed) — see §5 for
the post-assembly cure.

### Safety details (both flavors)

- **Keep the write surface separate.** A dedicated tag workflow (or at
  minimum a dedicated job) holds the only `contents: write`; your CI
  workflow stays read-only. Cross-workflow gating uses `workflow_run` +
  a `conclusion == 'success'` check.
- **Filter to `push` events.** CI also completes for PR runs — fork PRs
  included — so a `workflow_run`-triggered write job must check
  `github.event.workflow_run.event == 'push'` (and the branch) before
  doing anything.
- **Tag the validated commit, never the tip.** Check out
  `${{ github.event.workflow_run.head_sha }}` (or `${{ github.sha }}`
  in an inline job) — a branch `ref:` re-resolves the tip and can tag a
  fast-following, unvalidated merge. With `forge-next-prep`, pass
  `--no-sync` so the CLI stays on that pinned commit.
- **SHA-pin actions** in any write-capable workflow.

With either job in place, `/forge-next`'s tag step becomes a no-op fallback
(both CLIs are idempotent), and the manual `forge-release` recipe in
[`consumer-release.md`](https://github.com/misnaej/forge/blob/main/docs/consumer-release.md) remains available for
repos without the workflow.

## 5. Scheduled assembly PRs (fragments mode)

Fragments-mode repos accumulate `changelog.d/` entries between
releases; `forge-changelog release-pr` opens the assembly PR that
collates them (branch `chore/assemble-vX.Y.Z`, `CHANGELOG.md` +
manifest sync staged and committed, PR opened with in-body
versioning-gate evidence). It can be run on a schedule: a cron plus
`workflow_dispatch`, job-scoped `contents` + `pull-requests` write,
SHA-pinned actions, and a single `forge-changelog release-pr` step.
The command is idempotent: nothing pending or an assembly PR already
open exits 0 quietly, so a cron cadence is safe to leave on.

Decide deliberately whether you want one. Forge itself does not: a
release is reviewed and tested before it ships, and an unattended
assembly takes that decision away. Repos that would rather the PR be
waiting for them each morning are the case this supports.

> **⚠️ Settle PR-creation rights before adopting the workflow.** Two
> separate things bite here. First, most repositories forbid Actions
> from opening pull requests at all ("Allow GitHub Actions to create
> and approve pull requests", off by default). Where that is off, the
> `gh pr create` step **fails outright** — and because the branch is
> pushed before the PR is opened, the run leaves a branch behind with
> no PR, which every later run then collides with. The job does not
> recover on its own. Second, even where creation is permitted, a PR
> created with the default `GITHUB_TOKEN` does **not** trigger
> `pull_request` CI (GitHub's anti-recursion rule), so it looks
> completely normal while no CI ever ran on it. A fine-grained PAT
> (contents + pull-requests write, this repo only), passed to checkout
> and the `gh` step, solves both. Merging the assembly PR stays a human
> decision either way.

**The assembly merge does not self-tag.** `auto-tag` no-ops on the
assembly merge (the fragments were just deleted by it). The assembly PR
body says so and names the cure: run
`forge-release --from-changelog` after merging — it reads the heading
the assembly just wrote. Wire it into your tag workflow as the
post-assembly step if you want it automatic.

## Auth troubleshooting

| Symptom | Fix |
|---|---|
| `forge-upgrade --apply` aborts with `git_auth_mode() == "none"` in CI | Add `GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}` to the step's `env`. |
| pip hangs on credential prompt | The runner lacks both SSH keys and a GitHub token. Inject `GITHUB_TOKEN` as above. |
| Fork is private, CI can't clone | See [`ci-access.md`](https://github.com/misnaej/forge/blob/main/docs/ci-access.md) for deploy-key + token recipes. |

`forge.run_context.git_auth_mode()` picks the URL form
(`ssh` / `https-token` / `https-anonymous` / `none`) based on what the
runner can actually authenticate against — see
[FOUNDATION §15](../FOUNDATION.md#15-runtime-context-awareness).

---

## Why no `--skip doctor --skip audit-deps`?

`forge-doctor` and `forge-audit-deps` both consult
`forge.run_context.is_non_interactive()` and self-skip when stdin
isn't a TTY or `$CI` is set. The bootstrap CLI announces each skip
in its log line — explicit, not silent. CI jobs need no `--skip`
flags.

To force `doctor` to run in CI (e.g. on a release-gate job where you
want the install report), invert the gate by setting `CI=` (empty)
for that step. The skip is convenience, not a guarantee.
