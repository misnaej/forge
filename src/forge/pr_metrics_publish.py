"""``forge-metrics publish``: the public metrics page, pushed to a page repo.

Builds the public variant of the report (:func:`render_public_html`,
:func:`public_payload`: no dates, no names, rows in a stable scrambled
order within each forge version) and pushes it to a dedicated public repo
served by GitHub Pages. The target is checked before anything is written:
the ``gh`` user must be forge's maintainer (publishing is an experiment),
and the repo must be theirs, exist, be public and hold nothing but files
this command writes. ``--dry-run`` writes the two files locally instead.
"""

from __future__ import annotations

import hashlib
import html
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from forge.git_utils import (
    _FORGE_GITHUB_REPO,
    GH_TIMEOUT_S,
    PUSH_TIMEOUT_S,
    create_commit,
    push_branch,
    ref_exists,
    release_of,
    run_git,
)
from forge.pr_metrics_bench import Runner, run_command, valid_slug
from forge.pr_metrics_charts import Series, category_chart, fmt_number
from forge.pr_metrics_report import (
    PR_HEADER,
    TOKEN_COLUMNS,
    html_page,
    pr_cells,
    token_dict,
    usage_values,
    version_name,
    version_order,
    version_section,
)
from forge.regen_docs import forge_version


if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from forge.pr_metrics_report import BenchRow, PrRow

#: A campaign record from the sandbox's ``results/campaigns/campaigns.json``.
Campaign = dict[str, Any]


#: The files a publish generates from the database.
PAGE_FILES: Final = ("index.html", "bench.html", "campaigns.html", "metrics.json")
#: Every file a page repo may track; anything else makes publish refuse.
ALLOWED_FILES: Final = frozenset({*PAGE_FILES, "README.md", ".nojekyll"})
PAGE_BRANCH: Final = "main"
#: Public repo labels: forge's own repo, and every other repo as one series.
FORGE_LABEL: Final = "forge"
OTHER_LABEL: Final = "external"
MAINTAINER_ONLY: Final = (
    "forge-metrics publish is limited to forge's maintainer while metrics "
    "publishing is an experiment."
)
README: Final = """# forge metrics

Cost of pull requests built with forge, grouped by forge version: tokens,
active time, review rounds and size per PR. Below that, bench campaigns:
fixed sandbox tasks comparing forge versions and agent-utility A/B runs
with their keep / not-kept verdicts.

Written by `forge-metrics publish`. It holds no repo, PR or branch names and
no dates: repos appear only as random ids, and PRs are scrambled within each
forge version. The commit history shows roughly when rows were added.
`index.html` is the page, `metrics.json` the same rows as data.
"""


class PublishError(RuntimeError):
    """The target repo is refused, or cloning or pushing failed."""


@dataclass(frozen=True)
class Published:
    """What a publish did."""

    url: str
    #: Whether GitHub Pages already serves the repo.
    pages_on: bool
    #: ``False`` when the page repo already held exactly these files.
    changed: bool


def _scatter_key(row: PrRow) -> str:
    """A stable, merge-order-free sort key: a hash of the row's own PR key.

    The PR key is already an HMAC under the machine secret, so its hash
    says nothing about when the PR merged, yet the same rows always sort
    the same way: an unchanged database republishes byte-identical files.

    Args:
        row: The PR.

    Returns:
        The key.
    """
    return hashlib.sha256(row.pr_key.encode()).hexdigest()


def public_order(rows: list[PrRow]) -> list[PrRow]:
    """*rows* grouped by forge version (release order), scattered in each group.

    Scattering removes the merge order, which would otherwise date each PR
    against the releases around it.

    Args:
        rows: PRs.

    Returns:
        The reordered rows.
    """
    ordered: list[PrRow] = []
    for version in version_order(rows):
        group = [row for row in rows if version_name(row) == version]
        ordered += sorted(group, key=_scatter_key)
    return ordered


def public_rows(rows: list[PrRow], forge_repo_id: str | None) -> list[PrRow]:
    """*rows* relabelled ``forge`` / ``external`` and in :func:`public_order`.

    No per-repo id reaches the public page: forge's own repo is ``forge``,
    every other repo merges into one ``external`` series.

    Args:
        rows: Every recorded PR.
        forge_repo_id: The local id of forge's own repo; ``None`` when this
            machine never recorded it.

    Returns:
        The relabelled, reordered rows.
    """
    relabelled = [
        replace(
            row,
            repo_id=FORGE_LABEL if row.repo_id == forge_repo_id else OTHER_LABEL,
        )
        for row in rows
    ]
    return public_order(relabelled)


def _nav(active: str) -> str:
    """The shared top navigation across the public pages.

    Args:
        active: The current page's file name.

    Returns:
        The nav HTML.
    """
    links = [
        ("index.html", "PR metrics"),
        ("bench.html", "Bench runs"),
        ("campaigns.html", "Agent campaigns"),
    ]
    items = "".join(
        '<li><a href="{href}"{cls}>{label}</a></li>'.format(
            href=href, cls=' class="here"' if href == active else "", label=label
        )
        for href, label in links
    )
    return f'<nav class="site"><ul>{items}</ul></nav>'


def _public_page(title: str, intro: str, body: str, active: str) -> str:
    """A public page with the shared site nav above the intro.

    Args:
        title: Page title.
        intro: Line under the title.
        body: Page content, already escaped.
        active: The current page's file name, for the nav highlight.

    Returns:
        The page.
    """
    return html_page(title, intro, f"{_nav(active)}{body}")


def _bench_section(bench_rows: Sequence[BenchRow]) -> str:
    """The public bench section: token chart plus a per-run table, no dates.

    Args:
        bench_rows: Recorded benchmark runs.

    Returns:
        The HTML section, empty when there are no runs.
    """
    if not bench_rows:
        return ""
    esc = html.escape
    by_task: dict[str, dict[str, list[BenchRow]]] = {}
    for row in bench_rows:
        per_version = by_task.setdefault(row.task_id, {})
        per_version.setdefault(row.forge_version, []).append(row)
    tasks = sorted(by_task)
    versions = sorted({v for per_version in by_task.values() for v in per_version})

    def median(values: list[float]) -> float:
        ordered = sorted(values)
        mid = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[mid]
        return (ordered[mid - 1] + ordered[mid]) / 2

    series = [
        Series(
            version,
            [
                median([r.new_tokens for r in by_task[t].get(version, [])]) / 1000
                if by_task[t].get(version)
                else None
                for t in tasks
            ],
        )
        for version in versions
    ]
    chart = category_chart(
        tasks, series, label="Median new tokens per bench run", y_title="new k tokens"
    )
    body_rows = "".join(
        "<tr>"
        f"<td>{esc(r.task_id)}</td><td>{esc(r.forge_version)}</td><td>{r.run_n}</td>"
        f"<td>{fmt_number(r.new_tokens)}</td>"
        f"<td>{'-' if r.cache_share is None else f'{r.cache_share:.0%}'}</td>"
        f"<td>{'-' if r.active_s is None else f'{r.active_s / 60:.0f}m'}</td>"
        f"<td>{'-' if r.review_rounds is None else r.review_rounds}</td>"
        f"<td>{r.additions + r.deletions}</td>"
        f"<td>{r.checks_passed}/{r.checks_total}</td>"
        f"<td>{'yes' if r.pr_opened else 'no'}</td>"
        f"<td>{'pass' if r.precommit_ok else 'fail'}</td>"
        "</tr>"
        for r in sorted(bench_rows, key=lambda r: (r.task_id, r.forge_version, r.run_n))
    )
    return (
        f"{chart}"
        '<div class="wrap"><table class="public"><thead><tr><th>task</th>'
        "<th>version</th><th>run</th><th>new tokens</th><th>cache</th>"
        "<th>active</th><th>rounds</th><th>lines</th><th>checks</th><th>PR</th>"
        f"<th>pre-commit</th></tr></thead><tbody>{body_rows}</tbody></table></div>"
    )


def render_bench_html(bench_rows: Sequence[BenchRow]) -> str:
    """The public bench page: token chart plus a per-run table, no dates.

    Args:
        bench_rows: Recorded benchmark runs.

    Returns:
        The page.
    """
    intro = (
        "Fixed tasks run by hand in a private sandbox repo, one full PR "
        "workflow per run. Median new tokens per task and forge version, then "
        "every recorded run. No names, no dates, no sandbox path. Generated "
        "by forge-metrics publish; new runs appear here on the next publish."
    )
    empty = '<p class="muted">No bench runs recorded yet.</p>'
    body = _bench_section(bench_rows) or empty
    return _public_page("Forge bench runs", intro, body, "bench.html")


def _campaigns_section(campaigns: Sequence[Campaign]) -> str:
    """The public campaigns table: agent A/B verdicts, no dates.

    Args:
        campaigns: Campaign records from the sandbox's campaigns file.

    Returns:
        The HTML section, empty when there are no campaigns.
    """
    if not campaigns:
        return ""
    esc = html.escape
    body_rows = "".join(
        "<tr>"
        f"<td>{esc(str(c.get('name', '?')))}</td>"
        f"<td>{esc(str(c.get('task', '?')))}</td>"
        f"<td>{esc(str(c.get('verdict', 'pending')))}</td>"
        f"<td>{esc(str(c.get('arms', '')))}</td>"
        "</tr>"
        for c in campaigns
    )
    return (
        '<div class="wrap"><table class="public"><thead><tr><th>campaign</th>'
        f"<th>task</th><th>verdict</th><th>arms (new tokens)</th></tr></thead>"
        f"<tbody>{body_rows}</tbody></table></div>"
    )


_CAMPAIGNS_ABOUT = (
    "<h2>About these experiments</h2>"
    "<p>Each campaign tests one candidate agent on a fixed bench task, wired "
    "in vs not, at the writing and the review usage point. Every run is a full "
    "forge workflow in a private sandbox repo, so runs are comparable. The "
    "keep rule: an agent is kept only if it pays for its fixed context — "
    "fewer new tokens, fewer review rounds, or bugs caught only when wired. "
    "A single run per arm is a pilot; adoption requires replication (at least "
    "3 runs per arm, medians compared). Kept and not-kept campaigns are both "
    "listed here — the verdicts, not just the wins, are the data. Procedure: "
    "forge-docs/agent-utility-campaigns.md in the forge repo; raw runs in the "
    "sandbox's results/benchmarks.json. More runs are collected on the "
    "maintainer's machine and republished here with subsequent PRs.</p>"
)


def render_campaigns_html(campaigns: Sequence[Campaign]) -> str:
    """The public campaigns page: verdicts table plus experiment description.

    Args:
        campaigns: Campaign records from the sandbox's campaigns file.

    Returns:
        The page.
    """
    intro = (
        "Agent-utility A/B campaigns: candidate agents wired in vs not, at "
        "writing and review points, with keep / not-kept verdicts. No names, "
        "no dates. Generated by forge-metrics publish."
    )
    body = f"{_CAMPAIGNS_ABOUT}{_campaigns_section(campaigns)}"
    return _public_page("Forge agent campaigns", intro, body, "campaigns.html")


def render_public_html(rows: list[PrRow]) -> str:
    """The public index page: by-version charts, per-PR numbers, section links.

    No merge day, no ordinal and no over-time chart reach it; repos show
    only as ``forge`` or ``external``.

    Args:
        rows: PRs in :func:`public_order`.

    Returns:
        The page.
    """
    esc = html.escape
    body_rows = "".join(
        f"<tr><td>{esc(version_name(row))}</td>"
        f"<td>{esc(row.repo_id)}</td><td>{esc(row.tool)}</td>"
        f"<td>{esc(row.model or '-')}</td>{pr_cells(row)}</tr>"
        for row in rows
    )
    body = (
        f"{version_section(rows, over_time=False)}<h2>Per PR</h2>"
        '<p class="muted">Grouped by forge version, in scrambled order.</p>'
        '<div class="wrap"><table class="public"><thead><tr><th>version</th>'
        f"<th>repo</th><th>tool</th><th>model</th>{PR_HEADER}</tr></thead>"
        f"<tbody>{body_rows}</tbody></table></div>"
        "<h2>Sections</h2><ul>"
        '<li><a href="bench.html">Bench runs</a> — fixed sandbox tasks per version</li>'
        '<li><a href="campaigns.html">Agent campaigns</a> — A/B verdicts</li>'
        "</ul>"
    )
    intro = (
        f"{len(rows)} merged PRs built with forge, by forge version: forge's "
        "own repo and every other repo as one external series. No names and no "
        "dates. Generated by forge-metrics publish."
    )
    return _public_page("Forge PR metrics", intro, body, "index.html")


def public_payload(
    rows: list[PrRow],
    *,
    schema: int,
    bench_rows: Sequence[BenchRow] = (),
    campaigns: Sequence[Campaign] | None = None,
) -> dict[str, Any]:
    """The public page's rows as JSON: no keys, names or dates.

    Args:
        rows: PRs in :func:`public_order`.
        schema: The database schema version the rows follow.
        bench_rows: Benchmark runs, exported without run id or day.
        campaigns: Campaign verdict records, exported as recorded.

    Returns:
        The JSON-ready payload.
    """
    return {
        "schema": schema,
        "generator": release_of(forge_version()),
        "bench": [
            {
                "task": row.task_id,
                "forge_version": row.forge_version,
                "run": row.run_n,
                "new_tokens": row.new_tokens,
                "cache_share": row.cache_share,
                "active_s": row.active_s,
                "wall_s": row.wall_s,
                "review_rounds": row.review_rounds,
                "lines": row.additions + row.deletions,
                "checks": f"{row.checks_passed}/{row.checks_total}",
                "pr_opened": row.pr_opened,
                "tests_green": row.tests_green,
                "precommit_ok": row.precommit_ok,
                "tokens": {
                    agent: dict(zip(TOKEN_COLUMNS, usage_values(usage), strict=True))
                    for agent, usage in sorted(row.tokens.items())
                },
            }
            for row in bench_rows
        ],
        "campaigns": list(campaigns or []),
        "prs": [
            {
                "repo": row.repo_id,
                "forge_version": row.forge_version,
                "tool": row.tool,
                "model": row.model,
                "files": row.files,
                "additions": row.additions,
                "deletions": row.deletions,
                "commits": row.commits,
                "review_rounds": row.review_rounds,
                "wrapups_posted": row.wrapups_posted,
                "precommit_runs": row.precommit_runs,
                "test_runs": row.test_runs,
                "active_s": row.active_s,
                "wall_s": row.wall_s,
                "tokens": token_dict(row),
            }
            for row in rows
        ],
    }


def public_files(
    rows: list[PrRow],
    *,
    schema: int,
    forge_repo_id: str | None,
    bench_rows: Sequence[BenchRow] = (),
    campaigns: Sequence[Campaign] | None = None,
) -> dict[str, str]:
    """The public page and data, in one shared scrambled order.

    Args:
        rows: Every recorded PR.
        schema: The database schema version.
        forge_repo_id: The local id of forge's own repo, or ``None``.
        bench_rows: Recorded benchmark runs, for the bench section.
        campaigns: Campaign verdict records, for the campaigns table.

    Returns:
        File name → content, for :data:`PAGE_FILES`.
    """
    ordered = public_rows(rows, forge_repo_id)
    payload = public_payload(
        ordered, schema=schema, bench_rows=bench_rows, campaigns=campaigns
    )
    return {
        "index.html": render_public_html(ordered),
        "bench.html": render_bench_html(bench_rows),
        "campaigns.html": render_campaigns_html(campaigns or []),
        "metrics.json": json.dumps(payload, indent=2) + "\n",
    }


def write_files(files: Mapping[str, str], dest: Path) -> list[Path]:
    """Write *files* into *dest*, creating it.

    Args:
        files: File name → content.
        dest: Target directory.

    Returns:
        The written paths.
    """
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in files.items():
        path = dest / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def pages_url(slug: str) -> str:
    """Where GitHub Pages serves a project repo.

    Args:
        slug: ``owner/name``.

    Returns:
        The URL.
    """
    owner, name = slug.split("/")
    return f"https://{owner.lower()}.github.io/{name}/"


def enable_pages_command(slug: str) -> str:
    """The one-time ``gh`` command serving *slug*'s ``main`` with Pages.

    Args:
        slug: ``owner/name``.

    Returns:
        The command line.
    """
    return (
        f"gh api -X POST repos/{slug}/pages "
        f"-f source[branch]={PAGE_BRANCH} -f source[path]=/"
    )


def check_maintainer(slug: str, runner: Runner, cwd: Path) -> None:
    """Refuse anyone but forge's maintainer, and any repo they do not own.

    Publishing is an experiment, limited to the owner of forge's upstream
    repo publishing to a repo under their own account.

    Args:
        slug: ``owner/name`` of the target.
        runner: Command runner.
        cwd: Where to run ``gh``.

    Raises:
        PublishError: The ``gh`` user is not the maintainer, or the target
            is not under the maintainer's account.
    """
    maintainer = _FORGE_GITHUB_REPO.partition("/")[0].lower()
    user = runner(
        ["gh", "api", "user", "--jq", ".login"], cwd=cwd, timeout=GH_TIMEOUT_S
    )
    if not user.ok or user.stdout.strip().lower() != maintainer:
        raise PublishError(MAINTAINER_ONLY)
    if slug.partition("/")[0].lower() != maintainer:
        msg = f"{MAINTAINER_ONLY} The target repo must be under {maintainer}."
        raise PublishError(msg)


def check_target(slug: str, runner: Runner, cwd: Path) -> None:
    """Refuse a repo that is private or not administered by the ``gh`` user.

    Args:
        slug: ``owner/name``.
        runner: Command runner.
        cwd: Where to run ``gh``.

    Raises:
        PublishError: The repo is malformed, unreadable, private or foreign.
    """
    if not valid_slug(slug):
        msg = f"forge-metrics publish: {slug!r} is not an owner/name repo"
        raise PublishError(msg)
    repo = runner(["gh", "api", f"repos/{slug}"], cwd=cwd, timeout=GH_TIMEOUT_S)
    try:
        info = json.loads(repo.stdout) if repo.ok else None
    except ValueError:
        info = None
    if not isinstance(info, dict):
        msg = f"forge-metrics publish: cannot read {slug} through gh; create it first"
        raise PublishError(msg)
    if info.get("private") is not False:
        msg = (
            f"forge-metrics publish: {slug} is private; GitHub Pages needs a "
            "public repo, so make it public or name another"
        )
        raise PublishError(msg)
    permissions = info.get("permissions")
    if not isinstance(permissions, dict) or permissions.get("admin") is not True:
        msg = f"forge-metrics publish: {slug} is not yours (no admin rights); refused"
        raise PublishError(msg)


def check_tracked(clone: Path) -> None:
    """Refuse a clone tracking any file publish does not write, or off ``main``.

    Args:
        clone: The page repo clone.

    Raises:
        PublishError: A foreign file is tracked, or the default branch is
            not :data:`PAGE_BRANCH`.
    """
    if not ref_exists(clone, "HEAD"):
        return
    branch = run_git("branch", "--show-current", cwd=clone)
    if branch != PAGE_BRANCH:
        msg = f"forge-metrics publish: default branch is {branch!r}, not {PAGE_BRANCH}"
        raise PublishError(msg)
    foreign = sorted(set(run_git("ls-files", cwd=clone).splitlines()) - ALLOWED_FILES)
    if foreign:
        msg = (
            "forge-metrics publish: the repo holds files publish did not write "
            f"({', '.join(foreign[:5])}); refused — use a dedicated repo"
        )
        raise PublishError(msg)


def _commit_and_push(clone: Path, files: Mapping[str, str]) -> bool:
    """Write the page files into *clone*, commit and push when anything changed.

    Args:
        clone: The checked page repo clone.
        files: :func:`public_files` output.

    Returns:
        Whether a commit was pushed.

    Raises:
        PublishError: Committing or pushing failed.
    """
    if not ref_exists(clone, "HEAD"):
        run_git("symbolic-ref", "HEAD", f"refs/heads/{PAGE_BRANCH}", cwd=clone)
    write_files({**files, "README.md": README, ".nojekyll": ""}, clone)
    run_git("add", "--", *sorted(ALLOWED_FILES), cwd=clone)
    if not run_git("status", "--porcelain", cwd=clone):
        return False
    try:
        create_commit(clone, "chore: publish forge metrics")
    except subprocess.CalledProcessError as exc:
        msg = f"forge-metrics publish: commit failed (exit {exc.returncode})"
        raise PublishError(msg) from exc
    # A CLI pushing main is sanctioned here only: this is a dedicated page
    # repo, checked to hold nothing but publish's own files, and the seam
    # cannot force, so it can add a commit but never rewrite one.
    pushed = push_branch(clone, PAGE_BRANCH, set_upstream=True)
    if not pushed.ok:
        msg = f"forge-metrics publish: push failed: {pushed.stderr}"
        raise PublishError(msg)
    return True


def publish(
    slug: str,
    files: Mapping[str, str],
    *,
    runner: Runner = run_command,
    workdir: Path | None = None,
) -> Published:
    """Check *slug*, then push *files* to its ``main``.

    Args:
        slug: ``owner/name`` of the page repo.
        files: :func:`public_files` output.
        runner: Command runner.
        workdir: Parent of the temporary clone; the system's when ``None``.

    Returns:
        The page URL, whether Pages is on, and whether anything changed.

    Raises:
        PublishError: The repo was refused, or cloning or pushing failed.
    """
    tmp = Path(tempfile.mkdtemp(prefix="forge-metrics-publish-", dir=workdir))
    try:
        check_maintainer(slug, runner, tmp)
        check_target(slug, runner, tmp)
        clone = tmp / "pages"
        cloned = runner(
            ["gh", "repo", "clone", slug, str(clone)], cwd=tmp, timeout=PUSH_TIMEOUT_S
        )
        if not cloned.ok:
            msg = f"forge-metrics publish: clone failed: {cloned.stderr.strip()}"
            raise PublishError(msg)
        check_tracked(clone)
        changed = _commit_and_push(clone, files)
        pages = runner(
            ["gh", "api", f"repos/{slug}/pages"], cwd=tmp, timeout=GH_TIMEOUT_S
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return Published(pages_url(slug), pages_on=pages.ok, changed=changed)
