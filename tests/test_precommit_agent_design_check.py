"""Tests for step_agent_design_check and _changed_agent_files (#1251 fix).

Covers: base read from [tool.forge].base_branch (not hardcoded origin/main);
diff is base..index (staged) so the introducing commit is reviewed; None
(unknown) on unresolvable base; StepDef reads_index=True.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from forge import precommit
from forge.precommit import _changed_agent_files, step_agent_design_check


if TYPE_CHECKING:
    from pathlib import Path
from tests.conftest import GIT_ENV, init_single_track_repo


def _stage(work: Path, rel: str, content: str) -> Path:
    """Write *rel* under *work*, stage it, and return the absolute path.

    Args:
        work: Repo working directory.
        rel: Path of the file relative to *work*.
        content: Text content to write.

    Returns:
        Absolute path of the staged file.
    """
    p = work / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", rel], cwd=work, env=GIT_ENV, check=True)
    return p


def test_agent_design_check_step_def_has_reads_index() -> None:
    """The agent_design_check StepDef must declare reads_index=True (#1251)."""
    for entry in precommit._STEP_REGISTRY:
        if entry.name == "agent_design_check":
            assert entry.reads_index is True
            return
    pytest.fail("agent_design_check not found in StepDef registry")


@pytest.mark.git
def test_staged_agent_file_is_reviewed_not_skipped(tmp_path: Path) -> None:
    """A staged agents/*.md edit with a broken forge: marker FAILs, not skips.

    Regression for #1251: the introducing (staged, uncommitted) commit must
    be reviewed, not reported as "no agent/skill files changed — skipped".
    """
    work, _bare = init_single_track_repo(tmp_path)
    (work / "pyproject.toml").write_text('[tool.forge]\nbase_branch = "main"\n')
    _stage(
        work,
        "agents/test_agent.md",
        "---\nname: test_agent\n---\n\nDelegates to forge:ghost-agent.\n",
    )
    result = step_agent_design_check(work)
    assert not result.passed, f"expected FAIL, got {result}"
    assert not result.skipped
    assert "ghost-agent" in result.output


@pytest.mark.git
def test_unresolvable_base_reports_unknown(tmp_path: Path) -> None:
    """An unresolvable base_branch is reported unknown (non-blocking), not passed."""
    work, _bare = init_single_track_repo(tmp_path)
    (work / "pyproject.toml").write_text(
        '[tool.forge]\nbase_branch = "does-not-exist-xyz"\n'
    )
    _stage(work, "agents/test_agent.md", "---\nname: test_agent\n---\n\nbody\n")
    result = step_agent_design_check(work)
    assert not result.passed
    assert result.non_blocking is True
    assert not result.skipped
    assert "unknown" in result.output.lower()


@pytest.mark.git
def test_changed_agent_files_returns_none_on_unresolvable_base(
    tmp_path: Path,
) -> None:
    """_changed_agent_files returns None (unknown) when the base cannot resolve."""
    work, _bare = init_single_track_repo(tmp_path)
    (work / "pyproject.toml").write_text(
        '[tool.forge]\nbase_branch = "does-not-exist-xyz"\n'
    )
    assert _changed_agent_files(work) is None


@pytest.mark.git
def test_base_branch_read_from_config(tmp_path: Path) -> None:
    """A custom [tool.forge].base_branch is honored, not hardcoded origin/main."""
    work, _bare = init_single_track_repo(tmp_path)
    (work / "pyproject.toml").write_text('[tool.forge]\nbase_branch = "develop"\n')
    subprocess.run(
        ["git", "checkout", "-q", "-b", "develop"], cwd=work, env=GIT_ENV, check=True
    )
    subprocess.run(
        ["git", "push", "-q", "-u", "origin", "develop"],
        cwd=work,
        env=GIT_ENV,
        check=True,
    )
    agent = _stage(work, "agents/test_agent.md", "# Test\n")
    changed = _changed_agent_files(work)
    assert changed is not None
    assert agent in changed
