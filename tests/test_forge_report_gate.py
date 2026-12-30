"""Behavior tests for the forge-local ``dev/forge_report_gate.py`` gate.

# MOCKING STRATEGY:
# The dev script is loaded from its path with importlib, then run through
# its ``main(source=)`` injection seam. ``FakeGitHub`` supplies in-memory
# issue listings and permissions (None means an unreadable read); ``capsys``
# captures the print-only report. No ``Mock`` or real GitHub call is used.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from forge.plan_staleness_gh import Issue
from tests._plan_fakes import FakeGitHub


if TYPE_CHECKING:
    from types import ModuleType


_REPO_ROOT = Path(__file__).resolve().parents[1]
_GATE_PATH = _REPO_ROOT / "dev" / "forge_report_gate.py"


def _load_gate() -> ModuleType:
    """Load the dev gate from its file path.

    Returns:
        The loaded module, with its real ``main`` and constants intact.

    Raises:
        RuntimeError: When Python cannot create a loader for the gate path.
    """
    spec = importlib.util.spec_from_file_location(
        "_forge_report_gate_under_test", _GATE_PATH
    )
    if spec is None or spec.loader is None:
        msg = f"cannot load {_GATE_PATH}"
        raise RuntimeError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate: ModuleType = _load_gate()


def _issue(
    number: int,
    *,
    author: str = "stranger",
    body: str = "",
    labels: tuple[str, ...] = (),
) -> Issue:
    """Build one issue for the report-gate table.

    Args:
        number: Issue number.
        author: Issue author login.
        body: Issue body text.
        labels: Labels on the issue.

    Returns:
        The issue record.
    """
    return Issue(
        number,
        body,
        labels,
        "2026-01-01T00:00:00Z",
        author=author,
    )


def _source(*issues: Issue, permissions: dict[str, str] | None = None) -> FakeGitHub:
    """Build a fake GitHub listing.

    Args:
        *issues: Issues in listing order.
        permissions: Permission records; None installs writer/reader records.

    Returns:
        The fake source passed through ``main(source=)``.
    """
    return FakeGitHub(
        open_listing=list(issues),
        permissions=(
            {"maintainer": "write", "stranger": "read"}
            if permissions is None
            else permissions
        ),
    )


def _gate_scenario(scenario: str) -> FakeGitHub:
    """Arrange one report-gate exit-code scenario.

    Args:
        scenario: Scenario id from the parametrized table.

    Returns:
        The fake source for that scenario.
    """
    marker = f"{gate.MARKER_PREFIX}1.2.3 -->"
    scenarios = {
        "listing-unreadable": FakeGitHub(open_listing=None),
        "maintainer-author": _source(_issue(1, author="maintainer")),
        "non-writer-no-marker": _source(_issue(1, body="ordinary report")),
        "indented-marker": _source(_issue(1, body=f"    {marker}")),
        "mid-line-marker": _source(_issue(1, body=f"see {marker}")),
        "already-labelled": _source(
            _issue(1, labels=(gate.GATED_LABEL,)), permissions={}
        ),
        "permission-unreadable": _source(_issue(1, author="ghost"), permissions={}),
    }
    if scenario not in scenarios:
        msg = f"unknown report-gate scenario: {scenario}"
        raise AssertionError(msg)
    return scenarios[scenario]


@pytest.mark.parametrize(
    ("scenario", "expected_code", "expected_lines"),
    [
        (
            "listing-unreadable",
            2,
            ["unknown: the open-issue listing could not be read"],
        ),
        ("maintainer-author", 0, ["verdict: clean"]),
        (
            "non-writer-no-marker",
            1,
            ["gated: #1", "verdict: finding"],
        ),
        ("indented-marker", 0, ["verdict: clean"]),
        (
            "mid-line-marker",
            1,
            ["gated: #1", "verdict: finding"],
        ),
        ("already-labelled", 0, ["verdict: clean"]),
        (
            "permission-unreadable",
            2,
            ["unknown: #1", "verdict: unknown"],
        ),
    ],
)
def test_forge_report_gate_exit_codes(
    scenario: str,
    expected_code: int,
    expected_lines: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Behavior: author, marker, label and read-failure rules drive the exit code.

    Args:
        scenario: Issue/listing arrangement under test.
        expected_code: Expected process exit code.
        expected_lines: Exact stdout lines expected from the print-only gate.
    """
    source = _gate_scenario(scenario)

    assert gate.main(source=source) == expected_code
    assert capsys.readouterr().out.splitlines() == expected_lines


def test_forge_report_gate_1083_gated_and_unknown_are_both_printed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """#1083 regression: gated and unknown issues are both reported, never retired.

    An unknown permission read wins the exit code without hiding the
    candidate that was successfully classified as gated.
    """
    source = _source(
        _issue(1, body="ordinary report"),
        _issue(2, author="ghost"),
        permissions={"stranger": "read"},
    )

    assert gate.main(source=source) == 2
    assert capsys.readouterr().out.splitlines() == [
        "gated: #1",
        "unknown: #2",
        "verdict: unknown",
    ]


def test_marker_prefix_stays_in_sync_with_report_to_forge_skill() -> None:
    """Behavior: the gate and the skill ownership document share the marker literal."""
    skill = (_REPO_ROOT / "skills" / "report-to-forge" / "SKILL.md").read_text(
        encoding="utf-8"
    )

    assert gate.MARKER_PREFIX in skill
