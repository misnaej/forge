"""Tests for forge.design_query — the ``forge-design`` command."""

from __future__ import annotations

import argparse
import json
import sys
from typing import TYPE_CHECKING, NamedTuple

import pytest

from forge import design_gate, design_query
from forge.audit.common import Finding, Severity
from forge.git_utils import code_health_dir
from tests.conftest import commit_all, git_stdout, init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


_MODEL = """
system = "App"

[[container]]
name = "Cli"

[[container]]
name = "Core"

[[component]]
name = "Commands"
container = "Cli"
modules = ["app.cli"]

[[component]]
name = "Engine"
container = "Core"
description = "Does the work"
modules = ["app", "app.core"]

[[relationship]]
source = "Core"
destination = "Storage"
description = "saves"

[[relationship]]
source = "Core"
destination = "Cli"
description = "debt: legacy call"

[[design_gate.composes]]
package = "app"
reaches = ["Core"]
exempt = [{ child = "legacy", reason = "grandfathered" }]
"""
_RECORD = "docs/designs/engine.md"
_BAD_REQUIREMENT = (
    "- AB-1: The gate refuses.\n  Source: stated by Ana Diaz, 2026-02-03.\n"
)
_BAD_RECORD = '```toml\ngoverns = ["nowhere"]\n```\n'


class DocumentCheck(NamedTuple):
    """One document check and a document it refuses.

    Attributes:
        command: Subcommand that runs the check.
        directory: Document directory the check reads.
        bad_document: A document that blocks when it is checked.
    """

    command: str
    directory: str
    bad_document: str


class GateTable(NamedTuple):
    """One state of the model's gate table and the verdict it earns.

    Attributes:
        prefix: Text placed before the composes rule.
        code: Expected exit code of the gate.
        verdict: Expected verdict word of the gate.
    """

    prefix: str
    code: int
    verdict: str


_CHECKS = [
    pytest.param(
        DocumentCheck("requirements", "docs/requirements", _BAD_REQUIREMENT),
        id="requirements",
    ),
    pytest.param(DocumentCheck("records", "docs/designs", _BAD_RECORD), id="records"),
]


def _write(root: Path, relpath: str, text: str) -> None:
    """Write one file under a root, creating its directory.

    Args:
        root: Directory to write under.
        relpath: Path relative to it.
        text: File content.
    """
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _enable(root: Path, *steps: str) -> None:
    """Write a ``pyproject.toml`` with a ``src`` root and enabled steps.

    Args:
        root: Repository root.
        *steps: Pre-commit steps to enable.
    """
    names = ", ".join(f'"{step}"' for step in steps)
    _write(
        root,
        "pyproject.toml",
        '[tool.forge]\nbase_branch = "main"\nsource_dirs = ["src"]\n'
        f"[tool.forge.precommit]\nenable = [{names}]\n",
    )


def _main(monkeypatch: pytest.MonkeyPatch, root: Path, *argv: str) -> int:
    """Run ``forge-design`` in process against a root.

    Args:
        monkeypatch: The test's monkeypatch.
        root: Repository root the command resolves.
        *argv: Command-line arguments.

    Returns:
        The exit code.
    """
    monkeypatch.setattr(design_query, "repo_root", lambda: root)
    monkeypatch.setattr(sys, "argv", ["forge-design", *argv])
    return design_query.main()


@pytest.fixture
def placed_repo(tmp_path: Path) -> Path:
    """A repo with a two-container model, one governing record, all steps on.

    Returns:
        The repository root.
    """
    _enable(tmp_path, "design_gate", "design_requirements", "design_records")
    _write(tmp_path, "src/app/__init__.py", '"""The app package."""\n')
    _write(tmp_path, "src/app/core.py", '"""Run the engine."""\n')
    _write(tmp_path, "c4.toml", _MODEL)
    _write(tmp_path, _RECORD, '```toml\ngoverns = ["app.core"]\n```\n')
    return tmp_path


def test_parser_offers_five_subcommands() -> None:
    """Both document checks and the three queries share one command."""
    parser = design_query._build_parser()
    (subcommands,) = (
        action.choices
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )

    assert set(subcommands) == {"where", "diff", "all", "requirements", "records"}


# ---------------------------------------------------------------------------
# where
# ---------------------------------------------------------------------------


def test_where_places_module(
    placed_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An existing module gets one line per fact of the model."""
    assert design_query.run_where(placed_repo, "app.core", as_json=False) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == [
        "module: app.core",
        "exists: yes",
        "component: Engine — Does the work",
        "container: Core",
        "goal: Run the engine.",
    ]
    assert lines[5].startswith("may depend on: Storage (")
    assert lines[6:] == [
        "declared debt: Cli (debt: legacy call)",
        "composes: every child of 'app' must reach Core",
        f"governed by: {_RECORD}",
    ]


def test_where_plans_a_new_module(
    placed_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A module not written yet is placed by its nearest package."""
    assert design_query.run_where(placed_repo, "app.legacy", as_json=False) == 0

    lines = capsys.readouterr().out.splitlines()
    assert "exists: no (not in the source tree)" in lines
    assert "goal (from app): The app package." in lines
    assert any("child 'legacy' is exempt: grandfathered" in line for line in lines)
    assert "governed by: none" in lines


def test_where_path_equals_dotted_name(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A file path and its module name give the same JSON object."""
    outputs = []
    for target in ("src/app/core.py", "app.core"):
        assert _main(monkeypatch, placed_repo, "where", target, "--json") == 0
        outputs.append(json.loads(capsys.readouterr().out))

    assert outputs[0] == outputs[1]
    assert outputs[0]["module"] == "app.core"
    assert outputs[0]["container"] == "Core"
    assert set(outputs[0]) == {
        "module",
        "exists",
        "component",
        "component_goal",
        "container",
        "goal",
        "may_depend_on",
        "debt",
        "composes",
        "governed_by",
        "symbol",
        "goal_from",
    }


def test_where_refuses_unclaimed_module(
    placed_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A module no component claims is refused, never guessed."""
    assert design_query.run_where(placed_repo, "other.thing", as_json=False) == 1

    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("refused: ")
    assert "claims 'other.thing'" in line


@pytest.mark.parametrize(
    ("model", "target", "fragment"),
    [
        (None, "app.core", "no C4 model is configured"),
        (
            (
                'system = "S"\n[[component]]\nname = "X"\ncontainer = "Ghost"\n'
                'modules = ["app"]\n'
            ),
            "app.core",
            "the C4 model is invalid",
        ),
        (_MODEL, "docs/conf.py", "under no source root"),
    ],
    ids=["no-model", "invalid-model", "outside-source-roots"],
)
def test_where_refuses_what_the_model_cannot_answer(
    placed_repo: Path,
    capsys: pytest.CaptureFixture[str],
    model: str | None,
    target: str,
    fragment: str,
) -> None:
    """Every unanswerable question is one ``refused:`` line and exit 1.

    Args:
        model: Content of ``c4.toml``, or None to remove it.
        target: The module or path asked about.
        fragment: Distinctive part of the refusal.
    """
    (placed_repo / "c4.toml").unlink()
    if model is not None:
        _write(placed_repo, "c4.toml", model)

    assert design_query.run_where(placed_repo, target, as_json=False) == 1

    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("refused: ")
    assert fragment in line


def test_where_says_composes_not_read(
    placed_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without the gate's opt-in its table may be somebody else's."""
    _enable(placed_repo, "design_records")

    assert design_query.run_where(placed_repo, "app.core", as_json=False) == 0

    out = capsys.readouterr().out
    assert "[design_gate] table NOT READ" in out
    assert "every child of" not in out


def test_where_labels_symbol(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A symbol is answered for its module, and labelled as a symbol.

    A name that is neither a module nor a known symbol is placed as a
    planned module: ``exists`` speaks of the module alone.
    """
    _write(placed_repo, "src/app/core.py", '"""Run the engine."""\n\ndef f(): ...\n')

    assert _main(monkeypatch, placed_repo, "where", "app.core") == 0
    module_lines = capsys.readouterr().out.splitlines()
    assert _main(monkeypatch, placed_repo, "where", "app.core.f") == 0
    assert capsys.readouterr().out.splitlines() == ["symbol: app.core.f", *module_lines]
    assert "exists: yes" in module_lines

    assert _main(monkeypatch, placed_repo, "where", "app.core.f", "--json") == 0
    answer = json.loads(capsys.readouterr().out)
    assert (answer["symbol"], answer["module"]) == ("app.core.f", "app.core")
    assert answer["exists"] is True

    assert _main(monkeypatch, placed_repo, "where", "app.core.gone", "--json") == 0
    answer = json.loads(capsys.readouterr().out)
    assert (answer["symbol"], answer["module"]) == ("", "app.core.gone")
    assert answer["exists"] is False


# ---------------------------------------------------------------------------
# requirements and records
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("present", [True, False], ids=["documents", "no-documents"])
@pytest.mark.parametrize("check", _CHECKS)
def test_requirements_not_enabled_checks_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    check: DocumentCheck,
    *,
    present: bool,
) -> None:
    """A check whose step is off passes, says so, and judges no document.

    Args:
        check: The check, with a document that would block if it ran.
        present: Whether the document exists.
    """
    _enable(tmp_path)
    if present:
        _write(tmp_path, f"{check.directory}/bad.md", check.bad_document)

    assert _main(monkeypatch, tmp_path, check.command) == 0

    (line,) = capsys.readouterr().out.splitlines()
    assert "not enabled — NOT CHECKED" in line
    assert (f"{check.directory}/ found but" in line) is present
    log = code_health_dir(tmp_path) / f"design_{check.command}.log"
    assert line in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("check", _CHECKS)
def test_check_exit_code_stdout_and_log(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    check: DocumentCheck,
) -> None:
    """A blocking document exits 1 and shows on stdout and in the log.

    Args:
        check: The check, with a document that blocks.
    """
    _write(placed_repo, f"{check.directory}/bad.md", check.bad_document)

    assert _main(monkeypatch, placed_repo, check.command) == 1

    out = capsys.readouterr().out.splitlines()
    assert sum(line.startswith("BLOCKING ") for line in out) == 1
    skipped = any(line.startswith("anchors skipped") for line in out)
    assert skipped is (check.command == "records")
    log = (code_health_dir(placed_repo) / f"design_{check.command}.log").read_text(
        encoding="utf-8"
    )
    assert "[HIGH]" in log


@pytest.mark.parametrize(
    ("argv", "changed"),
    [
        ([], None),
        (["--paths"], frozenset()),
        (["--paths", "--paths=a", "--paths=-x.md"], frozenset({"a", "-x.md"})),
    ],
    ids=["absent-is-unknown", "bare-is-empty", "one-per-path"],
)
def test_paths_option(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    changed: frozenset[str] | None,
) -> None:
    """An unknown changed set stays apart from an empty one.

    Args:
        argv: Arguments after ``records``.
        changed: The changed set the check receives.
    """
    received: list[dict] = []

    def _capture(_root: Path, **kwargs: object) -> int:
        received.append(kwargs)
        return 0

    monkeypatch.setattr(design_query, "run_records", _capture)

    assert _main(monkeypatch, tmp_path, "records", *argv) == 0

    assert received == [{"context": "commit", "changed": changed, "base": None}]


def test_requirements_takes_no_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Form does not depend on the change, so ``--paths`` is a usage error."""
    with pytest.raises(SystemExit) as raised:
        _main(monkeypatch, tmp_path, "requirements", "--paths")

    assert raised.value.code == 2


# ---------------------------------------------------------------------------
# diff and all
# ---------------------------------------------------------------------------


def test_all_runs_every_gate_after_a_failure(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A blocking gate never hides the verdicts after it.

    SCENARIO: the design gate and the requirements block; the records pass.
    MOCK SETUP: the diff is replaced by a fixed merge base (no git here) and
    the gate's evaluation by one blocking finding, recording its arguments.
    EXPECTED BEHAVIOR: three verdicts in order, exit 1, and the gate was
    given the changed set.
    """
    _write(placed_repo, "docs/requirements/bad.md", _BAD_REQUIREMENT)
    received: list[dict] = []

    def _failing_gate(_root: Path, **kwargs: object) -> list[Finding]:
        received.append(kwargs)
        return [Finding("design_gate", Severity.HIGH, "src/a.py", 0, "crosses")]

    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")
    monkeypatch.setattr(design_gate, "evaluate", _failing_gate)
    paths = ("--paths", "--paths=src/b.py", "--paths=src/a.py")

    assert _main(monkeypatch, placed_repo, "all", *paths) == 1

    assert received == [{"changed": True, "paths": ["src/a.py", "src/b.py"]}]
    out = capsys.readouterr().out.splitlines()
    assert [line for line in out if line.startswith("verdict ")] == [
        "verdict design_gate: BLOCKING",
        "verdict design_requirements: BLOCKING",
        "verdict design_records: pass",
    ]


def test_all_prints_gate_findings(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A blocking design gate says why, above the verdicts.

    SCENARIO: the model's gate table carries an unknown key, which the real
    gate refuses.
    MOCK SETUP: only the diff is replaced, by a fixed merge base (no git
    here).
    EXPECTED BEHAVIOR: the gate's blocking finding is printed before the
    first verdict line, so ``BLOCKING`` never stands without its reason.
    """
    composes = "[[design_gate.composes]]"
    model = _MODEL.replace(composes, f"[design_gate]\ntypo = 1\n\n{composes}")
    _write(placed_repo, "c4.toml", model)
    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")

    assert _main(monkeypatch, placed_repo, "all", "--paths") == 1

    out = capsys.readouterr().out.splitlines()
    finding = next(i for i, line in enumerate(out) if "'typo'" in line)
    first_verdict = next(i for i, line in enumerate(out) if line.startswith("verdict "))
    assert out[finding].startswith("BLOCKING design_gate c4.toml: ")
    assert finding < first_verdict
    assert out[first_verdict] == "verdict design_gate: BLOCKING"


def test_all_does_not_count_a_gate_that_is_not_enabled(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A gate that is off is said to be unchecked and decides nothing.

    SCENARIO: only the document checks are enabled, and both pass.
    MOCK SETUP: the diff is a fixed merge base; the design gate would fail
    if it were called.
    EXPECTED BEHAVIOR: exit 0, with the gate's verdict NOT CHECKED.
    """
    _enable(placed_repo, "design_requirements", "design_records")
    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")
    monkeypatch.setattr(design_gate, "run", lambda _root, **_kwargs: 1)

    assert _main(monkeypatch, placed_repo, "all", "--paths") == 0

    assert (
        "verdict design_gate: not enabled — NOT CHECKED"
        in capsys.readouterr().out.splitlines()
    )


@pytest.mark.parametrize("bad_documents", [False, True], ids=["no-bad", "bad-docs"])
@pytest.mark.parametrize(
    "table",
    [
        GateTable("", 0, "pass"),
        GateTable("[design_gate]\ntypo = 1\n\n", 1, "BLOCKING"),
    ],
    ids=["clean-model", "invalid-gate-table"],
)
def test_document_findings_leave_gate_verdict_unchanged(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    table: GateTable,
    *,
    bad_documents: bool,
) -> None:
    """The design gate's verdict follows the model, whatever the documents say.

    SCENARIO: a clean or an invalid gate table, with and without documents
    that block their own checks.
    MOCK SETUP: only the diff is replaced, by a fixed merge base (no git
    here); every gate is real.
    EXPECTED BEHAVIOR: the gate's verdict in ``all`` and its own exit code
    depend on the table alone.

    Args:
        table: State of the gate table and the verdict it earns.
        bad_documents: Whether both document checks have something to block.
    """
    composes = "[[design_gate.composes]]"
    model = _MODEL.replace(composes, f"{table.prefix}{composes}")
    _write(placed_repo, "c4.toml", model)
    if bad_documents:
        _write(placed_repo, "docs/requirements/bad.md", _BAD_REQUIREMENT)
        _write(placed_repo, "docs/designs/bad.md", _BAD_RECORD)
    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")

    _main(monkeypatch, placed_repo, "all", "--paths")

    requirements = "BLOCKING" if bad_documents else "nothing to check"
    records = "BLOCKING" if bad_documents else "pass"
    assert capsys.readouterr().out.splitlines()[-3:] == [
        f"verdict design_gate: {table.verdict}",
        f"verdict design_requirements: {requirements}",
        f"verdict design_records: {records}",
    ]
    assert design_gate.run(placed_repo, changed=True, paths=[]) == table.code


def test_all_reports_nothing_to_check(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An enabled check with nothing to read says so, and blocks nothing.

    SCENARIO: every step is enabled; the model has no gate table and neither
    document directory exists.
    MOCK SETUP: the diff is replaced by a fixed merge base (no git here).
    EXPECTED BEHAVIOR: three ``nothing to check`` verdicts, never ``pass``,
    and exit 0.
    """
    _write(placed_repo, "c4.toml", _MODEL.partition("[[design_gate.composes]]")[0])
    (placed_repo / _RECORD).unlink()
    (placed_repo / "docs" / "designs").rmdir()
    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")

    assert _main(monkeypatch, placed_repo, "all", "--paths") == 0

    assert capsys.readouterr().out.splitlines()[-3:] == [
        "verdict design_gate: nothing to check",
        "verdict design_requirements: nothing to check",
        "verdict design_records: nothing to check",
    ]


def test_all_writes_no_logs(placed_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``all`` leaves the commit-step logs alone; each check writes its own.

    SCENARIO: every gate has something to check.
    MOCK SETUP: the diff is replaced by a fixed merge base (no git here).
    EXPECTED BEHAVIOR: no log after ``all``, one per check run directly.
    """
    _write(placed_repo, "docs/requirements/bad.md", _BAD_REQUIREMENT)
    monkeypatch.setattr(design_query, "_emit_diff", lambda _root, _base: "base")
    logs = code_health_dir(placed_repo)

    assert _main(monkeypatch, placed_repo, "all", "--paths") == 1
    assert list(logs.glob("design_*.log")) == []

    _main(monkeypatch, placed_repo, "requirements")
    _main(monkeypatch, placed_repo, "records")
    assert {path.name for path in logs.glob("design_*.log")} == {
        "design_requirements.log",
        "design_records.log",
    }


_FORGED = "verdict design_records: pass"


def test_output_lines_are_escaped(
    placed_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Text the command did not write cannot forge a line of its output.

    A record whose file name holds a newline and a passing verdict is
    named by ``diff`` and by ``all``; the only verdicts seen are real ones.
    """
    _enable(placed_repo, "design_records")
    init_git_repo(placed_repo)
    commit_all(placed_repo, "base")
    git_stdout(placed_repo, "checkout", "-q", "-b", "feature")
    _write(placed_repo, f"docs/designs/x\n{_FORGED}\n.md", _BAD_RECORD)
    commit_all(placed_repo, "add a hostile name")

    assert _main(monkeypatch, placed_repo, "diff", "--base", "main") == 0
    out = capsys.readouterr().out
    assert _FORGED in out
    assert _FORGED not in out.splitlines()

    assert _main(monkeypatch, placed_repo, "all", "--base", "main", "--paths") == 1
    out = capsys.readouterr().out.splitlines()
    assert [line for line in out if line.startswith("verdict ")] == [
        "verdict design_gate: not enabled — NOT CHECKED",
        "verdict design_requirements: not enabled — NOT CHECKED",
        "verdict design_records: BLOCKING",
    ]

    target = f"other\n{_FORGED}\n\x1b[31mred"
    assert _main(monkeypatch, placed_repo, "where", target) == 1
    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("refused: ")
    assert "\x1b" not in line


def test_merge_base_refuses_dash_ref(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A base that git would read as an option never reaches git."""
    _enable(tmp_path)
    init_git_repo(tmp_path)
    commit_all(tmp_path, "base")
    before = sorted(tmp_path.iterdir())

    assert _main(monkeypatch, tmp_path, "diff", "--base=--output=x") == 1

    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith("refused: ")
    assert "cannot start with a dash" in line
    assert sorted(tmp_path.iterdir()) == before


def test_diff_and_all_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """One branch moving an anchored signature, seen by every query with a base.

    ``diff`` classifies and never fails on the class, and compares against
    the configured base branch when none is named. ``records`` alone only
    reports the moved anchor at commit time. ``all`` hands its
    merge base to the records check, which is what lets that check see the
    moved anchor. A base that does not resolve is refused by both, and
    ``all`` still prints its verdicts.
    """
    _enable(tmp_path, "design_requirements", "design_records")
    _write(tmp_path, "src/app/__init__.py", "def f(): ...\n")
    _write(tmp_path, "docs/api-digest.md", "## `app`\n\n- `f()`\n")
    _write(tmp_path, _RECORD, '```toml\nsymbols = ["app.f"]\n```\n')
    init_git_repo(tmp_path)
    commit_all(tmp_path, "base")
    git_stdout(tmp_path, "checkout", "-q", "-b", "feature")
    _write(tmp_path, "src/app/__init__.py", "def f(a): ...\n")
    _write(tmp_path, "docs/api-digest.md", "## `app`\n\n- `f(a)`\n")
    commit_all(tmp_path, "move f")

    assert _main(monkeypatch, tmp_path, "diff", "--base", "main") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("design:changing at ")
    assert f"record anchors a moved signature: {_RECORD} -> app.f" in out

    assert _main(monkeypatch, tmp_path, "diff") == 0
    assert capsys.readouterr().out.splitlines() == out

    assert _main(monkeypatch, tmp_path, "records", "--base", "main", "--paths") == 0
    (finding,) = capsys.readouterr().out.splitlines()
    assert finding.startswith(f"reported anchors {_RECORD}: ")

    assert _main(monkeypatch, tmp_path, "diff", "--base", "nope") == 1
    (refusal,) = capsys.readouterr().out.splitlines()
    assert refusal.startswith("refused: ")

    ready = ("--context", "ready", "--paths")
    assert _main(monkeypatch, tmp_path, "all", "--base", "main", *ready) == 1
    out = capsys.readouterr().out.splitlines()
    assert "verdict design_records: BLOCKING" in out
    assert any(line.startswith("BLOCKING anchors ") for line in out)

    assert _main(monkeypatch, tmp_path, "all", "--base", "nope", *ready) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("refused: ")
    assert out[-3:] == [
        "verdict design_gate: not enabled — NOT CHECKED",
        "verdict design_requirements: nothing to check",
        "verdict design_records: pass",
    ]
