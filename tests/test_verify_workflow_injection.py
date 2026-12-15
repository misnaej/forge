"""Tests for verify-forge-workflow-injection (verify_workflow_injection.py)."""

from pathlib import Path

import pytest

from forge import verify_workflow_injection as vwi


def _write_workflow(root: Path, body: str, name: str = "ci.yml") -> Path:
    """Write *body* as workflow file *name* under the repo's workflows dir.

    Args:
        root: Repository root containing .github/workflows.
        body: Workflow file contents.
        name: Workflow filename, defaults to ci.yml.
    """
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    path = workflows / name
    path.write_text(body, encoding="utf-8")
    return path


VULNERABLE = """\
name: ci
on: pull_request
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: checkout
        uses: actions/checkout@v4
      - name: echo branch
        run: echo "${{ github.head_ref }}"
"""

EVENT_TITLE = """\
name: ci
on: issues
jobs:
  triage:
    runs-on: ubuntu-latest
    steps:
      - run: echo "${{ github.event.issue.title }}"
"""

SAFE_ENV_ROUTED = """\
name: ci
on: pull_request
jobs:
  build:
    runs-on: ubuntu-latest
    env:
      HEAD_REF: ${{ github.head_ref }}
    steps:
      - run: echo "$HEAD_REF"
"""

SAFE_SHA = """\
name: ci
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo "${{ github.sha }}"
"""

NON_RUN_ONLY = """\
name: ci
on: workflow_run
jobs:
  release:
    runs-on: ubuntu-latest
    concurrency:
      group: ${{ github.event.workflow_run.head_branch }}
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.workflow_run.head_sha }}
"""

UNPARSEABLE = """\
name: ci
jobs:
  build:
    steps:
      - run: [unclosed
"""


def test_head_ref_in_run_is_a_finding(tmp_path: Path) -> None:
    """A fork-PR branch name in run: is a finding."""
    _write_workflow(tmp_path, VULNERABLE)
    findings, skipped = vwi.scan_workflows(tmp_path)
    assert not skipped
    assert len(findings) == 1
    assert findings[0].context == "github.head_ref"
    assert findings[0].line > 0


def test_event_title_in_run_is_a_finding(tmp_path: Path) -> None:
    """github.event.* in run: is a finding."""
    _write_workflow(tmp_path, EVENT_TITLE)
    findings, _ = vwi.scan_workflows(tmp_path)
    assert [f.context for f in findings] == ["github.event.issue.title"]


def test_env_routed_value_is_clean(tmp_path: Path) -> None:
    """env:-routed attacker data in run: is clean."""
    _write_workflow(tmp_path, SAFE_ENV_ROUTED)
    findings, _ = vwi.scan_workflows(tmp_path)
    assert findings == []


def test_allowlisted_sha_in_run_is_clean(tmp_path: Path) -> None:
    """Allowlisted github.sha in run: is clean."""
    _write_workflow(tmp_path, SAFE_SHA)
    findings, _ = vwi.scan_workflows(tmp_path)
    assert findings == []


def test_non_run_interpolations_are_out_of_scope(tmp_path: Path) -> None:
    """concurrency:/ref: interpolations are out of scope."""
    _write_workflow(tmp_path, NON_RUN_ONLY)
    findings, _ = vwi.scan_workflows(tmp_path)
    assert findings == []


def test_unparseable_workflow_is_a_finding(tmp_path: Path) -> None:
    """An unparseable workflow file is a finding, not a skip."""
    _write_workflow(tmp_path, UNPARSEABLE)
    findings, _ = vwi.scan_workflows(tmp_path)
    assert len(findings) == 1
    assert "unparseable" in findings[0].expression


def test_no_workflows_dir_is_a_visible_skip(tmp_path: Path) -> None:
    """No workflows dir means a visible skip."""
    findings, skipped = vwi.scan_workflows(tmp_path)
    assert skipped
    assert findings == []


@pytest.mark.parametrize(
    ("context", "safe"),
    [
        ("github.sha", True),
        ("github.ref", True),
        ("github.head_ref", False),
        ("github.event.issue.title", False),
        ("github.event.workflow_run.head_branch", False),
        ("env.MY_VAR", True),
        ("matrix.python", True),
        ("github.some_new_context", False),
    ],
)
def test_context_classification_fails_closed(context: str, *, safe: bool) -> None:
    """Classification is allowlist-based and fails closed.

    Args:
        context: Dotted context path to classify.
        safe: Expected verdict.
    """
    assert vwi._is_safe(context) is safe


def _noop_log(root: Path, name: str, output: str) -> None:
    """Stand-in for write_step_log that writes nothing.

    Args:
        root: Repo root (unused).
        name: Log slug (unused).
        output: Log body (unused).
    """


def test_main_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """main() exits 0 on skip/clean, 1 on findings."""
    monkeypatch.setattr(vwi, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(vwi, "write_step_log", _noop_log)
    monkeypatch.setattr("sys.argv", ["verify-forge-workflow-injection"])
    assert vwi.main() == 0  # no workflows dir — visible skip
    _write_workflow(tmp_path, VULNERABLE)
    assert vwi.main() == 1
    _write_workflow(tmp_path, SAFE_SHA, name="safe.yml")
    (tmp_path / ".github" / "workflows" / "ci.yml").unlink()
    assert vwi.main() == 0
