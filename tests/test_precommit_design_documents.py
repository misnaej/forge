"""Tests for the opt-in design-document pre-commit steps.

Covers ``step_design_requirements`` and ``step_design_records``: opt-in
registration, the two skips, the argv each hands to ``forge-design``, and
the verdict taken from its exit code.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from forge import precommit
from tests.conftest import commit_all, git_stdout, init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


_STEPS = [
    ("design_requirements", "docs/requirements"),
    ("design_records", "docs/designs"),
]


def _enable(root: Path, *steps: str) -> None:
    """Write a ``pyproject.toml`` enabling pre-commit steps.

    Args:
        root: Repository root.
        *steps: Step names to enable.
    """
    names = ", ".join(f'"{step}"' for step in steps)
    (root / "pyproject.toml").write_text(
        f"[tool.forge.precommit]\nenable = [{names}]\n", encoding="utf-8"
    )


def test_steps_are_registered_opt_in() -> None:
    """Neither step runs by default; records re-run when the index moves."""
    steps = {step.name: step for step in precommit._STEP_REGISTRY}

    assert steps["design_requirements"].default_on is False
    assert steps["design_records"].default_on is False
    assert steps["design_records"].reads_index is True


@pytest.mark.parametrize(("name", "directory"), _STEPS)
def test_step_skip_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, directory: str
) -> None:
    """Without opt-in, then without documents, the CLI is never launched.

    Args:
        name: Step name.
        directory: Document directory the step reads.
    """

    def _never(*_args: object, **_kwargs: object) -> tuple[bool, str]:
        pytest.fail("a skipped step launched the CLI")

    monkeypatch.setattr(precommit, "_run", _never)
    step = getattr(precommit, f"step_{name}")

    _enable(tmp_path)
    (tmp_path / directory).mkdir(parents=True)
    not_enabled = step(tmp_path)
    assert not_enabled.skipped
    assert "nothing checked" in not_enabled.output

    _enable(tmp_path, name)
    (tmp_path / directory).rmdir()
    no_directory = step(tmp_path)
    assert no_directory.skipped
    assert f"no {directory}/" in no_directory.output


def test_step_passes_the_whole_changed_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleted, non-Python and dash-led paths all reach the records check.

    An unstaged edit is not part of the commit, so it is left out.
    """
    init_git_repo(tmp_path)
    _enable(tmp_path, "design_records")
    designs = tmp_path / "docs" / "designs"
    designs.mkdir(parents=True)
    for name in ("deleted.md", "staged.md", "unstaged.md"):
        (designs / name).write_text("v1\n", encoding="utf-8")
    commit_all(tmp_path, "base")
    git_stdout(tmp_path, "checkout", "-q", "-b", "feature")
    (designs / "deleted.md").unlink()
    commit_all(tmp_path, "delete a record")
    (designs / "staged.md").write_text("v2\n", encoding="utf-8")
    (tmp_path / "-dash.md").write_text("x\n", encoding="utf-8")
    git_stdout(tmp_path, "add", "-A")
    (designs / "unstaged.md").write_text("v2\n", encoding="utf-8")
    captured: list[list[str]] = []

    def _capture(cmd: list[str], **_kwargs: object) -> tuple[bool, str]:
        captured.append(cmd)
        return True, ""

    monkeypatch.setattr(precommit, "_run", _capture)

    precommit.step_design_records(tmp_path)

    (argv,) = captured
    fixed = ["records", "--context", "commit", "--base", "HEAD", "--paths"]
    prefix = [sys.executable, "-m", "forge.design_query", *fixed]
    assert argv[: len(prefix)] == prefix
    assert sorted(argv[len(prefix) :]) == [
        "--paths=-dash.md",
        "--paths=docs/designs/deleted.md",
        "--paths=docs/designs/staged.md",
    ]


@pytest.mark.parametrize(("name", "directory"), _STEPS)
@pytest.mark.parametrize("passed", [True, False])
def test_step_mirrors_exit_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    directory: str,
    *,
    passed: bool,
) -> None:
    """The step's verdict and output are the CLI's own.

    Args:
        name: Step name.
        directory: Document directory the step reads.
        passed: Whether the CLI exited 0.
    """
    _enable(tmp_path, name)
    (tmp_path / directory).mkdir(parents=True)
    monkeypatch.setattr(precommit, "_run", lambda *_a, **_kw: (passed, "the output"))
    monkeypatch.setattr(precommit, "get_modified_files", lambda **_kw: [])

    result = getattr(precommit, f"step_{name}")(tmp_path)

    assert (result.passed, result.skipped, result.output) == (
        passed,
        False,
        "the output",
    )
