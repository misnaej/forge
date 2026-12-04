"""Tests for ``forge.smart_test.cli`` — the forge-smart-test entry point."""

# MOCKING STRATEGY: All tests monkeypatch functions in the ``cli`` module
# namespace (``forge.smart_test.cli.*``) — never in their originating modules.
# Specifically:
#   - cli.resolve_base_ref → returns a fixed ref string
#   - cli.changed_python_files → returns a controlled set of paths
#   - cli.select_tests → returns a canned SelectionPlan
#   - cli.run_pytest → returns (exit_code, output) without running real pytest
#   - cli.clear_python_cache → no-op (cache hygiene not under test here)
#   - sys.argv is patched per test to drive argparse
#   - monkeypatch.chdir(tmp_path) sets the cwd that main() uses as repo_root
# main() is called directly (not via the console script entry point).

from __future__ import annotations

import argparse
import fnmatch
import inspect
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from forge.git_utils import code_health_dir
from forge.smart_test import cli, lifecycle, runner
from forge.smart_test.dependencies import SelectionPlan
from forge.smart_test.run_log import LOCK_NAME, RunLog
from tests.conftest import (
    GIT_ENV,
    PRODUCED_AT_RE,
    CapturedCalls,
    commit_all,
    init_git_repo,
    log_body,
)
from tests.test_smart_test_lifecycle import _commit_file


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_plan(
    *,
    depth0: list[str] | None = None,
    depth1: list[str] | None = None,
    changed_tests: list[str] | None = None,
    max_depth: int = 1,
    total_tests: int = 10,
) -> SelectionPlan:
    """Build a minimal SelectionPlan for CLI tests.

    Args:
        depth0: Tests newly reachable at depth 0.
        depth1: Tests newly reachable at depth 1.
        changed_tests: Test files that were themselves modified.
        max_depth: Highest depth the plan covers.
        total_tests: Size of the whole suite; the default is under the
            widening notice's minimum so ordinary tests never trigger it.

    Returns:
        A ``SelectionPlan`` populated from the supplied lists.
    """
    newly: dict[int, list[str]] = {}
    if depth0:
        newly[0] = depth0
    if depth1:
        newly[1] = depth1
    return SelectionPlan(
        newly_at_depth=newly,
        changed_tests=changed_tests or [],
        max_depth=max_depth,
        total_tests=total_tests,
    )


class _FakeRunPytest:
    """Stand-in for ``cli.run_pytest`` that has the real signature.

    The signature is spelled out rather than swallowed by ``**kwargs`` so a
    future change to ``run_pytest`` breaks these tests instead of being
    absorbed silently.

    Attributes:
        results: ``(exit_code, output)`` pairs returned by successive calls;
            ``default`` once exhausted.
        default: Result returned when ``results`` is empty.
        streamed: Lines handed to ``on_output`` on every call, like pytest
            producing output while it runs.
        on_call: Optional hook run at the start of each call, with its paths.
        calls: Test paths of every call, in call order.
        coverage_flags: ``coverage`` of every call.
        telemetry_labels: ``telemetry_label`` of every call.
        captured: Optional ``CapturedCalls`` mirroring the same per-call data.
    """

    def __init__(
        self,
        results: list[tuple[int, str]] | None = None,
        *,
        default: tuple[int, str] = (0, "ok"),
        streamed: tuple[str, ...] = (),
        on_call: Callable[[list[str]], None] | None = None,
        captured: CapturedCalls | None = None,
    ) -> None:
        """Script the fake's per-call results and streamed output.

        Args:
            results: ``(exit_code, output)`` pairs returned by successive calls.
            default: Result returned once ``results`` is exhausted.
            streamed: Lines handed to ``on_output`` on every call.
            on_call: Optional hook run at the start of each call, with its paths.
            captured: Optional ``CapturedCalls`` mirroring the per-call data.
        """
        self.results = list(results or [])
        self.default = default
        self.streamed = streamed
        self.on_call = on_call
        self.calls: list[list[str]] = []
        self.coverage_flags: list[bool] = []
        self.telemetry_labels: list[str | None] = []
        self.captured = captured

    def __call__(
        self,
        repo_root: Path,
        test_paths: Sequence[str],
        *,
        coverage: bool = False,
        telemetry_label: str | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> tuple[int, str]:
        """Record the call, stream the configured lines, return the next result.

        Args:
            repo_root: Repository root (unused).
            test_paths: Test paths requested.
            coverage: Whether coverage was requested.
            telemetry_label: Telemetry label, None when not sampling.
            on_output: Receives each configured streamed line.

        Returns:
            The next queued result, else the default.
        """
        del repo_root
        if self.on_call is not None:
            self.on_call(list(test_paths))
        self.calls.append(list(test_paths))
        self.coverage_flags.append(coverage)
        self.telemetry_labels.append(telemetry_label)
        if self.captured is not None:
            self.captured.calls.append(list(test_paths))
            self.captured.telemetry_flags.append(telemetry_label is not None)
            self.captured.labels.append(telemetry_label or "")
        if on_output is not None:
            for line in self.streamed:
                on_output(line)
        return self.results.pop(0) if self.results else self.default


def test_fake_run_pytest_has_the_real_signature() -> None:
    """The fake mirrors ``run_pytest``'s parameter names and kinds.

    A real parameter dropped or renamed must fail here, not leave the fake
    silently accepting calls the real function would reject.
    """
    real = inspect.signature(runner.run_pytest).parameters
    fake = inspect.signature(_FakeRunPytest().__call__).parameters

    assert [(p.name, p.kind) for p in fake.values()] == [
        (p.name, p.kind) for p in real.values()
    ]


def _stub_cli_deps(
    monkeypatch: pytest.MonkeyPatch,
    *,
    plan: SelectionPlan,
    changed: set[str] | None = None,
    run_results: list[tuple[int, str]] | None = None,
) -> CapturedCalls:
    """Stub the four I/O seams in the ``cli`` module namespace.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        plan: SelectionPlan returned by ``cli.select_tests``.
        changed: Set returned by ``cli.changed_python_files``; defaults to one
            source file.
        run_results: List of ``(exit_code, output)`` pairs returned by
            successive calls to ``cli.run_pytest``.  When exhausted, returns
            ``(0, "ok")``.

    Returns:
        A ``CapturedCalls`` that accumulates every argv list ``run_pytest``
        was called with, for later assertion. Also carries whether each call
        had a ``telemetry_label``, in call order, in its ``telemetry_flags``
        field, and the label itself (empty when None) in its ``labels`` field.
    """
    _changed = changed if changed is not None else {"src/myapp/core.py"}
    _results = list(run_results or [])
    captured = CapturedCalls()

    monkeypatch.setattr(cli, "resolve_base_ref", lambda _root, _base: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _root, _ref: _changed)
    monkeypatch.setattr(cli, "select_tests", lambda _root, _ch, _depth, **_kw: plan)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)

    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest(_results, captured=captured))
    return captured


def test_parse_depth_numeric_tiers() -> None:
    """Integer strings '0', '1', '2' parse to their int counterparts."""
    assert cli._parse_depth("0") == 0
    assert cli._parse_depth("1") == 1
    assert cli._parse_depth("2") == 2


def test_parse_depth_full_sentinel() -> None:
    """'full' maps to the _FULL sentinel."""
    assert cli._parse_depth("full") == cli._FULL


def _writes(text: str) -> Callable[[RunLog], tuple[int, str]]:
    """Return a run function that appends *text* to the log and passes.

    Args:
        text: Text the returned run function appends to the log.

    Returns:
        A run function that writes *text* and reports exit code 0.
    """

    def _run(log: RunLog) -> tuple[int, str]:
        """Run one fake tier.

        Args:
            log: Run log that receives *text*.

        Returns:
            ``(0, "")``.
        """
        log.append(text)
        return 0, ""

    return _run


def _sinks(repo: Path) -> tuple[Path, Path]:
    """Return the two run-log sinks (``smart_test.log``, ``pytest.log``).

    Args:
        repo: Repository root whose code-health directory holds the sinks.

    Returns:
        The ``smart_test.log`` and ``pytest.log`` paths.
    """
    return code_health_dir(repo) / "smart_test.log", code_health_dir(
        repo
    ) / "pytest.log"


@pytest.mark.parametrize(
    ("code", "verdict"),
    [(0, "passed"), (3, "failed (exit 3)")],
)
def test_with_run_log_stamps_before_run_and_completes_after(
    tmp_path: Path, code: int, verdict: str
) -> None:
    """Both sinks are stamped before the run starts and end with the verdict.

    The snapshot is taken inside the run function, so a writer that only
    stamped at the end would fail it. The lock is gone afterwards.

    Args:
        code: Exit code the run function returns.
        verdict: Verdict text expected on the final ``# complete:`` line.
    """
    seen: dict[str, str] = {}

    def _run(log: RunLog) -> tuple[int, str]:
        """Run one fake tier.

        Args:
            log: Run log inspected at tier start.

        Returns:
            ``(code, "console")``.
        """
        seen["at_start"] = log.paths[0].read_text(encoding="utf-8")
        log.append("tier output\n")
        return code, "console"

    assert cli._with_run_log(tmp_path, "HEADER\n", _run) == code

    assert PRODUCED_AT_RE.fullmatch(seen["at_start"].splitlines()[0])
    assert seen["at_start"].endswith("HEADER\n")
    for sink in _sinks(tmp_path):
        text = sink.read_text(encoding="utf-8")
        assert PRODUCED_AT_RE.fullmatch(text.splitlines()[0])
        assert log_body(sink) == f"HEADER\ntier output\n\n# complete: {verdict}\n"
    assert not (code_health_dir(tmp_path) / LOCK_NAME).exists()


def test_with_run_log_run_that_raises_leaves_stamped_log_without_complete_line(
    tmp_path: Path,
) -> None:
    """An interrupted run keeps its stamp, never claims completion, frees the lock."""

    def _run(_log: RunLog) -> tuple[int, str]:
        """Run one fake tier.

        Args:
            _log: Run log (unused).

        Raises:
            RuntimeError: Always.
        """
        msg = "boom"
        raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="boom"):
        cli._with_run_log(tmp_path, "H\n", _run)

    for sink in _sinks(tmp_path):
        text = sink.read_text(encoding="utf-8")
        assert PRODUCED_AT_RE.fullmatch(text.splitlines()[0])
        assert "# complete:" not in text
    assert not (code_health_dir(tmp_path) / LOCK_NAME).exists()


def test_with_run_log_held_lock_exits_1_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A live holder's lock makes the run refuse: exit 1, no run, no log."""
    health = code_health_dir(tmp_path)
    health.mkdir(parents=True, exist_ok=True)
    (health / LOCK_NAME).write_text(f"{os.getpid()} 2026-01-01T00:00:00+00:00\n")
    calls: list[RunLog] = []

    def _run(log: RunLog) -> tuple[int, str]:
        """Run one fake tier.

        Args:
            log: Run log, recorded in ``calls``.

        Returns:
            ``(0, "")``.
        """
        calls.append(log)
        return 0, ""

    assert cli._with_run_log(tmp_path, "H\n", _run) == 1

    assert calls == []
    assert not any(sink.exists() for sink in _sinks(tmp_path))
    assert str(os.getpid()) in capsys.readouterr().err
    # The foreign lock is not ours to remove.
    assert (health / LOCK_NAME).exists()


def test_with_run_log_second_run_overwrites_first_runs_log(tmp_path: Path) -> None:
    """A later run truncates both sinks rather than appending to the old one."""
    cli._with_run_log(tmp_path, "", _writes("first\n"))
    cli._with_run_log(tmp_path, "", _writes("second\n"))

    for sink in _sinks(tmp_path):
        assert log_body(sink) == "second\n\n# complete: passed\n"


def test_run_tiers_appends_each_tier_section_as_it_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every tier's section lands in the log before the next tier runs.

    SCENARIO: two tiers; the fake ``run_pytest`` reads the log at call time.
    MOCK SETUP: ``run_pytest`` and ``clear_python_cache`` replaced in ``cli``.
    EXPECTED BEHAVIOR: when tier 1 runs, tier 0's section is already on disk.
    """
    log = RunLog.for_repo(tmp_path, ("smart_test.log",))
    log.start(tmp_path, "HEADER\n")
    snapshots: list[str] = []

    def _snapshot_log(_paths: list[str]) -> None:
        snapshots.append(log.paths[0].read_text(encoding="utf-8"))

    fake = _FakeRunPytest(
        [(0, "ran ['tests/test_a.py']\n"), (0, "ran ['tests/test_b.py']\n")],
        on_call=_snapshot_log,
    )
    monkeypatch.setattr(cli, "run_pytest", fake)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    plan = _make_plan(depth0=["tests/test_a.py"], depth1=["tests/test_b.py"])
    config = cli._RunConfig(
        coverage=False,
        extra_depth0=set(),
        header="HEADER\n",
        notice="",
        telemetry=False,
    )

    code, output = cli._run_tiers(tmp_path, 1, plan, config, log)

    assert code == 0
    assert f"=== depth 0: 1 of {plan.total_tests} test file(s) ===" in output
    assert f"=== depth 1: 1 of {plan.total_tests} test file(s) ===" in output
    assert "ran [" not in snapshots[0]
    assert "ran ['tests/test_a.py']" in snapshots[1]
    assert "ran ['tests/test_b.py']" not in snapshots[1]
    written = log_body(log.paths[0])
    assert written == output
    assert written.endswith("All selected depth tiers passed.\n")


def test_run_tiers_fail_fast_logs_failure_and_skips_higher_tiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing tier is logged with its marker and no later tier runs."""
    log = RunLog.for_repo(tmp_path, ("smart_test.log",))
    log.start(tmp_path, "")
    fake = _FakeRunPytest(default=(1, "red\n"))
    ran = fake.calls
    monkeypatch.setattr(cli, "run_pytest", fake)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    plan = _make_plan(depth0=["tests/test_a.py"], depth1=["tests/test_b.py"])
    config = cli._RunConfig(
        coverage=False, extra_depth0=set(), header="", notice="", telemetry=False
    )

    code, _output = cli._run_tiers(tmp_path, 1, plan, config, log)

    assert code == 1
    assert ran == [["tests/test_a.py"]]
    text = log_body(log.paths[0])
    assert "red\n" in text
    assert "FAILED at depth 0 — skipping higher depths." in text


def test_main_show_files_prints_plan_and_exits_0(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``--show-files`` prints the depth-N plan and returns 0; run_pytest never called.

    SCENARIO: ``--show-files --depth 1``.
    MOCK SETUP: cli.select_tests returns a plan with one test at depth 0;
        cli.run_pytest would fail the test if called.
    EXPECTED BEHAVIOR: exit code 0; run_pytest not invoked; plan header in log.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--show-files", "--depth", "1"]
    )
    plan = _make_plan(depth0=["tests/test_core.py"])
    called: list[bool] = []

    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: {"src/foo.py"})
    monkeypatch.setattr(cli, "select_tests", lambda _r, _c, _d, **_kw: plan)

    monkeypatch.setattr(
        cli,
        "run_pytest",
        _FakeRunPytest(on_call=lambda _paths: called.append(True)),
    )

    with caplog.at_level(logging.INFO, logger="forge.smart_test.cli"):
        code = cli.main()
    assert code == 0
    assert not called
    assert "📋 Tests covering changed code" in caplog.text


def test_main_show_files_full_prints_full_suite_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``--show-files --depth full`` logs the whole-suite notice and returns 0."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--show-files", "--depth", "full"]
    )
    with caplog.at_level(logging.INFO, logger="forge.smart_test.cli"):
        code = cli.main()
    assert code == 0
    assert "the entire suite" in caplog.text


def test_main_depth0_runs_only_one_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth 0`` calls run_pytest exactly once with depth-0 tests.

    SCENARIO: plan has tests at depth 0.
    MOCK SETUP: select_tests returns plan; run_pytest returns (0, "ok").
    EXPECTED BEHAVIOR: run_pytest called once; tests_up_to(0) paths in argv.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "0"])
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=0)
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert len(captured.calls) == 1
    assert "tests/test_core.py" in captured.calls[0]


def test_main_depth1_fail_fast_skips_higher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing depth-0 batch short-circuits; depth-1 batch never runs.

    SCENARIO: plan has tests at depth 0 and depth 1; depth-0 run exits 1.
    MOCK SETUP: run_pytest returns [(1, "FAIL"), (0, "ok")].
    EXPECTED BEHAVIOR: run_pytest called once; exit code 1.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "1"])
    plan = _make_plan(
        depth0=["tests/test_core.py"],
        depth1=["tests/test_service.py"],
        max_depth=1,
    )
    captured = _stub_cli_deps(
        monkeypatch, plan=plan, run_results=[(1, "FAIL"), (0, "ok")]
    )

    code = cli.main()
    assert code == 1
    assert len(captured.calls) == 1


def test_main_depth1_two_batches_when_depth0_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When depth-0 passes, depth-1 batch also runs.

    SCENARIO: plan has tests at depth 0 and depth 1; depth-0 run exits 0.
    MOCK SETUP: run_pytest returns [(0, "ok"), (0, "ok")].
    EXPECTED BEHAVIOR: run_pytest called twice; exit code 0.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "1"])
    plan = _make_plan(
        depth0=["tests/test_core.py"],
        depth1=["tests/test_service.py"],
        max_depth=1,
    )
    captured = _stub_cli_deps(
        monkeypatch, plan=plan, run_results=[(0, "ok"), (0, "ok")]
    )

    code = cli.main()
    assert code == 0
    assert len(captured.calls) == 2


def test_main_full_depth_calls_run_pytest_with_empty_paths_and_coverage_true(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth full`` calls run_pytest with empty paths and coverage=True.

    SCENARIO: depth=full tier.
    MOCK SETUP: capture kwargs passed to run_pytest.
    EXPECTED BEHAVIOR: paths=[] and coverage=True.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "full"])

    fake = _FakeRunPytest(default=(0, "full suite ok"))
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.calls
    assert fake.calls[0] == []
    assert fake.coverage_flags[0] is True


def test_main_no_tests_selected_returns_0(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the plan selects no tests, main returns 0 and run_pytest is not called.

    SCENARIO: empty SelectionPlan — no changed files that map to tests.
    MOCK SETUP: cli.select_tests returns an empty plan.
    EXPECTED BEHAVIOR: run_pytest never called; exit code 0.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "1"])
    plan = _make_plan(max_depth=1)
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert not captured.calls


def test_main_exit_code_propagated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-zero run_pytest result propagates as main()'s return value."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "0"])
    plan = _make_plan(depth0=["tests/test_x.py"], max_depth=0)
    _stub_cli_deps(monkeypatch, plan=plan, run_results=[(2, "error")])

    code = cli.main()
    assert code == 2


def test_main_log_written_after_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Write ``code_health/smart_test.log`` and ``pytest.log`` after run."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "1"])
    plan = _make_plan(depth0=["tests/test_x.py"], max_depth=1)
    _stub_cli_deps(monkeypatch, plan=plan, run_results=[(0, "run output")])

    cli.main()

    for sink in _sinks(tmp_path):
        text = sink.read_text(encoding="utf-8")
        assert PRODUCED_AT_RE.fullmatch(text.splitlines()[0])
        assert "run output" in text
        assert text.endswith("# complete: passed\n")
    assert not (code_health_dir(tmp_path) / LOCK_NAME).exists()


def test_main_changed_test_file_not_run_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A changed test file that also appears via imports is deduplicated across batches.

    SCENARIO: test_core.py is both a changed test file (in changed_tests) AND
        reachable at depth 0.  It must appear only once across all run_pytest
        calls — not in both the depth-0 batch and separately.
    MOCK SETUP: plan has test_core.py in changed_tests AND in newly_at_depth[0].
    EXPECTED BEHAVIOR: the total set of paths across all run_pytest calls
        contains test_core.py exactly once.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "0"])
    plan = SelectionPlan(
        newly_at_depth={0: ["tests/test_core.py"]},
        changed_tests=["tests/test_core.py"],
        max_depth=0,
        total_tests=5,
    )
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    cli.main()

    all_paths: list[str] = [p for call_paths in captured.calls for p in call_paths]
    assert all_paths.count("tests/test_core.py") == 1


# ---------------------------------------------------------------------------
# _depth_from_commit
# ---------------------------------------------------------------------------


def test_depth_from_commit_depth_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``[depth-2]`` in a branch commit message returns ``'2'``."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["fix: something [depth-2] here"],
    )
    result = cli._depth_from_commit(tmp_path, "main", {})
    assert result == "2"


def test_depth_from_commit_full_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``[full]`` in a branch commit message returns the ``_FULL`` sentinel."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["chore: nightly run [full]"],
    )
    result = cli._depth_from_commit(tmp_path, "main", {})
    assert result == cli._FULL


def test_depth_from_commit_no_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Commit messages without any directive return ``None``."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["fix: regular commit message"],
    )
    result = cli._depth_from_commit(tmp_path, "main", {})
    assert result is None


def test_depth_from_commit_custom_regex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``commit_directive_re`` in cfg overrides the default pattern."""
    monkeypatch.setattr(
        cli, "commit_messages_in_range", lambda _root, _base: ["TIER:2"]
    )
    cfg: dict[str, object] = {"commit_directive_re": r"TIER:(?P<n>[0-2])"}
    result = cli._depth_from_commit(tmp_path, "main", cfg)
    assert result == "2"


def test_depth_from_commit_depth_0_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``[depth-0]`` in a commit message returns ``'0'``."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["hotfix: emergency [depth-0]"],
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == "0"


def test_depth_from_commit_depth_1_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``[depth-1]`` in a commit message returns ``'1'``."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["feat: add thing [depth-1]"],
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == "1"


def test_depth_from_commit_newest_first_wins(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first directive in the newest-first walk wins over older ones."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["newer [depth-1]", "older [depth-2]"],
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == "1"
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["older [depth-2]", "newer [depth-1]"],
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == "2"


def test_depth_from_commit_skips_directive_free_merge_tip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A merge commit with an empty body does not hide a buried directive."""
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["Merge branch 'main' into feature", "feat: [full]"],
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == cli._FULL


def test_depth_from_commit_merge_tip_real_git(tmp_path: Path) -> None:
    """End-to-end: a base-merge on top of a directive commit still yields it.

    SCENARIO: a feature branch commits ``[depth-2]``, the base moves, the
        branch merges the base (empty-body merge commit at the tip).
    EXPECTED BEHAVIOR: ``_depth_from_commit(repo, "main")`` returns ``'2'``.
    """
    init_git_repo(tmp_path)
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"],
        cwd=tmp_path,
        env=GIT_ENV,
        check=True,
    )
    (tmp_path / "feat.py").write_text("x = 1\n", encoding="utf-8")
    commit_all(tmp_path, "feat: add thing [depth-2]")
    subprocess.run(
        ["git", "checkout", "-q", "main"], cwd=tmp_path, env=GIT_ENV, check=True
    )
    (tmp_path / "base.py").write_text("y = 2\n", encoding="utf-8")
    commit_all(tmp_path, "fix: base work")
    subprocess.run(
        ["git", "checkout", "-q", "feature"],
        cwd=tmp_path,
        env=GIT_ENV,
        check=True,
    )
    subprocess.run(
        ["git", "merge", "-q", "--no-edit", "main"],
        cwd=tmp_path,
        env=GIT_ENV,
        check=True,
    )
    assert cli._depth_from_commit(tmp_path, "main", {}) == "2"


def test_resolve_run_inputs_logs_tier_when_no_directive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The negative path names the tier that will run when no directive is found.

    SCENARIO: ``--from-commit-message`` with no directive in ``main..HEAD``.
    EXPECTED BEHAVIOR: depth stays at ``--depth`` and an info line names it.
    """
    args = argparse.Namespace(depth="1", base=None, from_commit_message=True)
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(
        cli, "commit_messages_in_range", lambda _r, _b: ["fix: no directive"]
    )
    monkeypatch.setattr(cli, "effective_base_ref", lambda _r, b, **_kw: (b, ""))
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: set())
    monkeypatch.setattr(cli, "_escalate_to_full", lambda *_a, **_k: False)
    with caplog.at_level(logging.INFO, logger="forge.smart_test.cli"):
        depth_raw, _base, _changed = cli._resolve_run_inputs(args, tmp_path, {})
    assert depth_raw == 1
    assert any(
        "No depth directive" in r.getMessage() and "'1'" in r.getMessage()
        for r in caplog.records
    )


# ---------------------------------------------------------------------------
# --from-commit-message integration
# ---------------------------------------------------------------------------


def test_main_from_commit_message_overrides_depth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A branch-commit ``[depth-2]`` overrides ``--depth 0``.

    SCENARIO: ``--depth 0 --from-commit-message``; a commit in ``main..HEAD``
        contains ``[depth-2]``.
    MOCK SETUP: cli.commit_messages_in_range returns a directive string; the
        depth passed to cli.select_tests is captured.
    EXPECTED BEHAVIOR: select_tests called with depth=2, not 0.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "0", "--from-commit-message"]
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=2)
    monkeypatch.setattr(
        cli,
        "commit_messages_in_range",
        lambda _root, _base: ["nightly [depth-2]"],
    )

    depths_used: list[int] = []

    def _capturing_select(
        _root: object, _ch: object, depth: int, **_kw: object
    ) -> SelectionPlan:
        depths_used.append(depth)
        return plan

    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: {"src/foo.py"})
    monkeypatch.setattr(cli, "select_tests", _capturing_select)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    code = cli.main()
    assert code == 0
    assert depths_used == [2], (
        f"Expected depth 2 from commit directive, got {depths_used}"
    )


# ---------------------------------------------------------------------------
# Coverage union (--coverage-json)
# ---------------------------------------------------------------------------


def test_main_coverage_union_in_depth0_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Coverage-validated tests from ``--coverage-json`` union into the depth-0 batch.

    SCENARIO: ``--depth 1 --coverage-json cov.json``; coverage stage returns one
        extra test not present in the static plan.
    MOCK SETUP: cli.cov_stage.tests_covering → ``{"tests/test_cov_only.py"}``
        (in the consuming namespace); cli.select_tests → plan with
        ``test_core.py`` at depth 0; run_pytest captured.
    EXPECTED BEHAVIOR: depth-0 batch contains both ``test_core.py`` and
        ``test_cov_only.py``; exit code 0.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        ["forge-smart-test", "--depth", "1", "--coverage-json", "cov.json"],
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=1)
    monkeypatch.setattr(
        cli.cov_stage,
        "tests_covering",
        lambda _path, _changed: {"tests/test_cov_only.py"},
    )
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert captured.calls, "run_pytest was not called"
    first_batch = captured.calls[0]
    assert "tests/test_core.py" in first_batch
    assert "tests/test_cov_only.py" in first_batch


def test_main_coverage_validate_config_key_activates_union(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``coverage_validate=true`` activates coverage union without ``--coverage-json``.

    SCENARIO: ``--depth 1`` with no ``--coverage-json`` CLI arg; the
        ``[tool.forge.smart_test]`` table has both ``coverage_validate = true``
        and ``coverage_json = "cov.json"``.
    MOCK SETUP: cli._smart_test_config returns the config dict so no real
        ``pyproject.toml`` is needed; cli.cov_stage.tests_covering returns one
        extra test; cli.select_tests and run_pytest captured via _stub_cli_deps.
    EXPECTED BEHAVIOR: the extra config-driven test appears in the depth-0
        batch even though ``--coverage-json`` was not passed on the CLI.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "1"])
    monkeypatch.setattr(
        cli,
        "_smart_test_config",
        lambda _root: {"coverage_validate": True, "coverage_json": "cov.json"},
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=1)
    monkeypatch.setattr(
        cli.cov_stage,
        "tests_covering",
        lambda _path, _changed: {"tests/test_from_config.py"},
    )
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert captured.calls, "run_pytest was not called"
    assert "tests/test_from_config.py" in captured.calls[0]


def test_main_follow_mock_patches_config_flows_to_select_tests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``follow_mock_patches=true`` flows to ``select_tests`` as kwarg.

    SCENARIO: ``--depth 0``; ``[tool.forge.smart_test]`` has
        ``follow_mock_patches = true``.
    MOCK SETUP: cli._smart_test_config returns the config dict; a capturing
        replacement for cli.select_tests records the keyword argument.
    EXPECTED BEHAVIOR: ``select_tests`` is called with
        ``follow_mock_patches=True``.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "0"])
    monkeypatch.setattr(
        cli,
        "_smart_test_config",
        lambda _root: {"follow_mock_patches": True},
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=0)
    follow_kwargs_seen: list[bool] = []

    def _capturing(
        _root: object,
        _ch: object,
        _depth: int,
        *,
        follow_mock_patches: bool = False,
        **_kw: object,
    ) -> SelectionPlan:
        follow_kwargs_seen.append(follow_mock_patches)
        return plan

    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: {"src/foo.py"})
    monkeypatch.setattr(cli, "select_tests", _capturing)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    cli.main()
    assert follow_kwargs_seen == [True], (
        f"Expected follow_mock_patches=True forwarded; got {follow_kwargs_seen}"
    )


def test_main_show_files_lists_coverage_additions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``--show-files`` logs coverage-validated additions with ``--coverage-json``.

    SCENARIO: ``--show-files --depth 1 --coverage-json cov.json``; coverage
        stage returns a test not in the static plan.
    MOCK SETUP: cli.cov_stage.tests_covering → ``{"tests/test_cov_extra.py"}``;
        cli.select_tests → plan with test_core.py.
    EXPECTED BEHAVIOR: exit 0; ``test_cov_extra.py`` appears in the log.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "forge-smart-test",
            "--show-files",
            "--depth",
            "1",
            "--coverage-json",
            "cov.json",
        ],
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=1)
    monkeypatch.setattr(
        cli.cov_stage,
        "tests_covering",
        lambda _path, _changed: {"tests/test_cov_extra.py"},
    )
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: {"src/foo.py"})
    monkeypatch.setattr(cli, "select_tests", lambda _r, _c, _d, **_kw: plan)

    with caplog.at_level(logging.INFO, logger="forge.smart_test.cli"):
        code = cli.main()
    assert code == 0
    assert "test_cov_extra.py" in caplog.text


# ---------------------------------------------------------------------------
# --telemetry
# ---------------------------------------------------------------------------


def test_build_parser_telemetry_defaults_false() -> None:
    """``--telemetry`` is off unless the flag is passed."""
    args = cli._build_parser().parse_args(["--depth", "0"])
    assert args.telemetry is False


def test_build_parser_telemetry_flag_sets_true() -> None:
    """``--telemetry`` toggles ``args.telemetry`` to ``True``."""
    args = cli._build_parser().parse_args(["--depth", "0", "--telemetry"])
    assert args.telemetry is True


def test_main_depth0_telemetry_flag_forwarded_to_run_pytest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth 0 --telemetry`` passes a ``telemetry_label`` to ``run_pytest``.

    SCENARIO: a single depth-0 batch with ``--telemetry`` on the CLI.
    MOCK SETUP: ``_stub_cli_deps``'s fake records the ``telemetry_label`` of
        every ``run_pytest`` call.
    EXPECTED BEHAVIOR: the sole recorded call carries a label (not None).
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "0", "--telemetry"]
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=0)
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert captured.telemetry_flags == [True]


def test_main_depth0_no_telemetry_flag_forwards_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without ``--telemetry``, ``run_pytest`` gets no ``telemetry_label``.

    SCENARIO: a single depth-0 batch with no ``--telemetry`` flag on the CLI.
    MOCK SETUP: ``_stub_cli_deps``'s fake records the ``telemetry_label`` of
        every ``run_pytest`` call.
    EXPECTED BEHAVIOR: the sole recorded call carries ``telemetry_label=None``.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "0"])
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=0)
    captured = _stub_cli_deps(monkeypatch, plan=plan)

    code = cli.main()
    assert code == 0
    assert captured.telemetry_flags == [False]


def test_main_depth1_telemetry_flag_forwarded_to_every_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth 1 --telemetry`` passes a ``telemetry_label`` to every batch.

    SCENARIO: a plan with tests at both depth 0 and depth 1, ``--telemetry``
        on the CLI; both batches pass, so both run.
    MOCK SETUP: ``_stub_cli_deps``'s fake records the ``telemetry_label`` of
        every ``run_pytest`` call, in call order.
    EXPECTED BEHAVIOR: two ``run_pytest`` calls, both carrying a label.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    plan = _make_plan(
        depth0=["tests/test_core.py"],
        depth1=["tests/test_service.py"],
        max_depth=1,
    )
    captured = _stub_cli_deps(
        monkeypatch, plan=plan, run_results=[(0, "ok"), (0, "ok")]
    )

    code = cli.main()
    assert code == 0
    assert len(captured.calls) == 2
    assert captured.telemetry_flags == [True, True]


def test_main_full_depth_telemetry_flag_and_coverage_true(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth full --telemetry`` calls ``run_pytest`` with both flags set.

    SCENARIO: the ``full`` tier always enables coverage; ``--telemetry`` adds
        resource sampling on top.
    MOCK SETUP: a ``_FakeRunPytest`` records ``coverage`` and
        ``telemetry_label``.
    EXPECTED BEHAVIOR: the recorded call has ``coverage=True`` and a
        ``telemetry_label``.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "full", "--telemetry"]
    )

    fake = _FakeRunPytest(default=(0, "full suite ok"))
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.calls
    assert fake.coverage_flags[0] is True
    assert fake.telemetry_labels[0] is not None


# ---------------------------------------------------------------------------
# telemetry run label — per-tier artifacts
# ---------------------------------------------------------------------------


def test_main_depth_batches_label_each_call_by_tier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each depth batch is labeled ``depth<N>`` so tiers keep separate artifacts.

    SCENARIO: a plan with tests at both depth 0 and depth 1; both batches pass.
    MOCK SETUP: ``_stub_cli_deps``'s fake records the ``telemetry_label`` of
        every ``run_pytest`` call, in call order.
    EXPECTED BEHAVIOR: the two calls carry ``telemetry_label="depth0"`` then
        ``telemetry_label="depth1"`` — never the same label twice.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    plan = _make_plan(
        depth0=["tests/test_core.py"],
        depth1=["tests/test_service.py"],
        max_depth=1,
    )
    captured = _stub_cli_deps(
        monkeypatch, plan=plan, run_results=[(0, "ok"), (0, "ok")]
    )

    code = cli.main()
    assert code == 0
    assert captured.labels == ["depth0", "depth1"]


@pytest.fixture(autouse=True)
def _outside_ci_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin ``cli.is_ci`` false so no test inherits the runner's CI variables.

    Under CI ``_run_full`` runs truly everything (label ``all``, no
    deselection); a test asserting the ordinary ``full`` behaviour must not
    depend on where it runs. Tests of the CI path re-patch it to true.
    """
    monkeypatch.setattr(cli, "is_ci", lambda: False)


def _stub_run_full_deps(
    monkeypatch: pytest.MonkeyPatch,
    *,
    all_tests: set[str],
    dev_marked: set[str],
    skippable: set[str],
    run_result: tuple[int, str] = (0, "ok"),
) -> CapturedCalls:
    """Stub ``_run_full``'s I/O seams: file discovery, lifecycle, and pytest.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        all_tests: Set returned by ``cli.all_test_files``.
        dev_marked: Set returned by ``cli.lifecycle.development_marked_files``.
        skippable: Set returned by ``cli.lifecycle.lifecycle_skippable``.
        run_result: ``(exit_code, output)`` returned by every ``cli.run_pytest``
            call.

    Returns:
        A ``CapturedCalls`` accumulating each ``run_pytest`` invocation's
        paths and label, in call order.
    """
    captured = CapturedCalls()
    monkeypatch.setattr(cli, "all_test_files", lambda _root: all_tests)
    monkeypatch.setattr(
        cli.lifecycle, "development_marked_files", lambda _root, _files: dev_marked
    )
    monkeypatch.setattr(
        cli.lifecycle,
        "lifecycle_skippable",
        lambda _root, _files, _changed, **_kw: skippable,
    )

    monkeypatch.setattr(
        cli, "run_pytest", _FakeRunPytest(default=run_result, captured=captured)
    )
    return captured


# ---------------------------------------------------------------------------
# Safe-fallback escalation — a non-Python change the selector cannot map
# forces depth=full before the depth-tiered path is ever entered.
# ---------------------------------------------------------------------------


def test_main_depth1_nonpython_change_escalates_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stubbed unmappable non-Python change escalates ``--depth 1`` to full.

    SCENARIO: ``--depth 1``; ``changed_non_python_files`` reports one
        unmappable change.
    MOCK SETUP: cli.changed_non_python_files → ``{"unmappable.rst"}``;
        cli.changed_python_files → empty; cli.run_pytest captures the call.
    EXPECTED BEHAVIOR: the single run_pytest call carries ``label="full"``
        and ``coverage=True`` — proof the full path ran, not the depth-1 path.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: set())
    monkeypatch.setattr(
        cli, "changed_non_python_files", lambda _r, _ref, **_kw: {"unmappable.rst"}
    )
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.telemetry_labels == ["full"]
    assert fake.coverage_flags == [True]


def _escalation(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    cfg: dict[str, object],
    *,
    non_python: set[str],
    changed: set[str] | None = None,
) -> bool:
    """Run ``_escalate_to_full`` against a stubbed unmappable change set.

    Args:
        repo: Repo root handed to the function.
        monkeypatch: Used to stub ``changed_non_python_files``.
        cfg: Smart-test configuration dict.
        non_python: What the stub reports as unmappable non-Python changes.
        changed: The changed paths handed in; defaults to none.

    Returns:
        The escalation verdict.
    """
    monkeypatch.setattr(
        cli, "changed_non_python_files", lambda _r, _ref, **_kw: set(non_python)
    )
    return cli._escalate_to_full(repo, "main", changed or set(), cfg)


def test_safe_fallback_default_escalates_on_unmappable_non_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no ``safe_fallback`` set, an unmappable non-Python change escalates."""
    assert _escalation(tmp_path, monkeypatch, {}, non_python={"a.rst"}) is True


def test_safe_fallback_escalate_without_unmappable_change_does_not_escalate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Escalation needs a trigger: no unmappable change means no full run."""
    assert _escalation(tmp_path, monkeypatch, {}, non_python=set()) is False


def test_safe_fallback_warn_logs_paths_and_does_not_escalate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``warn`` keeps the selected depth but names every unselected path.

    SCENARIO: two unmappable non-Python changes under ``safe_fallback = "warn"``.
    MOCK SETUP: cli.changed_non_python_files → the two paths.
    EXPECTED BEHAVIOR: no escalation; a warning lists both paths.
    """
    with caplog.at_level(logging.WARNING, logger="forge.smart_test.cli"):
        result = _escalation(
            tmp_path,
            monkeypatch,
            {"safe_fallback": "warn"},
            non_python={"a.rst", "b.cfg"},
        )
    assert result is False
    assert "a.rst" in caplog.text
    assert "b.cfg" in caplog.text


def test_safe_fallback_off_logs_one_warning_line_and_does_not_escalate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``off`` ignores non-Python changes but warns, so CI logs show it did so."""
    with caplog.at_level(logging.INFO, logger="forge.smart_test.cli"):
        result = _escalation(
            tmp_path, monkeypatch, {"safe_fallback": "off"}, non_python={"a.rst"}
        )
    assert result is False
    records = [r for r in caplog.records if "Safe fallback off" in r.getMessage()]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING


def test_safe_fallback_invalid_value_escalates_with_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A typo must never silently weaken the fallback: it escalates and says why."""
    with caplog.at_level(logging.WARNING, logger="forge.smart_test.cli"):
        result = _escalation(
            tmp_path, monkeypatch, {"safe_fallback": "wran"}, non_python={"a.rst"}
        )
    assert result is True
    assert "'wran'" in caplog.text
    assert "using 'escalate'" in caplog.text


def test_safe_fallback_non_string_value_escalates_with_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A TOML ``true`` is not a mode: it escalates and warns, never weakens."""
    with caplog.at_level(logging.WARNING, logger="forge.smart_test.cli"):
        result = _escalation(
            tmp_path, monkeypatch, {"safe_fallback": True}, non_python={"a.rst"}
        )
    assert result is True
    assert "using 'escalate'" in caplog.text


@pytest.mark.parametrize("mode", ["warn", "off"])
def test_safe_fallback_does_not_excuse_an_unscanned_conftest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """A repo-root conftest rewires fixtures for unseen tests; no mode excuses it.

    Args:
        mode: The ``safe_fallback`` value under test.
    """
    result = _escalation(
        tmp_path,
        monkeypatch,
        {"safe_fallback": mode},
        non_python=set(),
        changed={"conftest.py"},
    )
    assert result is True


def test_main_safe_fallback_warn_from_pyproject_does_not_escalate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``safe_fallback = "warn"`` in a real pyproject keeps ``--depth 1`` bounded.

    SCENARIO: as ``test_main_depth1_nonpython_change_escalates_to_full`` but
    the repo's pyproject sets ``[tool.forge.smart_test].safe_fallback = "warn"``.
    MOCK SETUP: cli.changed_non_python_files → one unmappable change;
    cli.changed_python_files → empty; cli.run_pytest records its calls.
    EXPECTED BEHAVIOR: no run_pytest call carries ``label="full"``.
    """
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.smart_test]\nsafe_fallback = "warn"\n'
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: set())
    monkeypatch.setattr(
        cli, "changed_non_python_files", lambda _r, _ref, **_kw: {"unmappable.rst"}
    )
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    assert cli.main() == 0
    assert "full" not in fake.telemetry_labels


@pytest.mark.parametrize("trigger", ["root_commit", "unscanned_conftest"])
def test_main_unsafe_diff_escalates_depth0_to_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    trigger: str,
) -> None:
    """A root commit or a repo-root conftest change escalates to the full suite.

    Args:
        trigger: The scenario to test - "root_commit" or "unscanned_conftest".

    SCENARIO: ``--depth 0``; either no previous commit exists to diff
        against, or the only change is a conftest outside every test root.
    MOCK SETUP: cli.resolve_base_ref -> "main"; cli.effective_base_ref and
        cli.changed_python_files stubbed per trigger; run_pytest captured.
    EXPECTED BEHAVIOR: the single run_pytest call carries ``label="full"``.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "0", "--telemetry"]
    )
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    root_commit = trigger == "root_commit"
    monkeypatch.setattr(
        cli,
        "effective_base_ref",
        lambda _r, _b, **_kw: (None, "root") if root_commit else ("main", ""),
    )
    monkeypatch.setattr(
        cli,
        "changed_python_files",
        lambda _r, _ref: set() if root_commit else {"conftest.py"},
    )
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    assert cli.main() == 0
    assert fake.telemetry_labels == ["full"]


def test_main_depth1_ignored_glob_change_no_escalation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A change filtered out by ``ignore_globs`` does not escalate the run.

    SCENARIO: ``--depth 1``; ``changed_non_python_files`` reports no
        unmappable changes (simulating a glob-ignored path already filtered).
    MOCK SETUP: cli.changed_non_python_files → empty set; cli.select_tests →
        a plan with one depth-0 test.
    EXPECTED BEHAVIOR: the depth-tiered path runs — the sole run_pytest call
        carries ``label="depth0"``, never ``"full"``.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=1)
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: set())
    monkeypatch.setattr(cli, "changed_non_python_files", lambda _r, _ref, **_kw: set())
    monkeypatch.setattr(cli, "select_tests", lambda _r, _c, _d, **_kw: plan)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.telemetry_labels == ["depth0"]


def test_main_reads_nonpython_ignore_from_pyproject_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured ``nonpython_ignore`` glob is honored over the built-in default.

    SCENARIO: a real ``pyproject.toml`` sets
        ``[tool.forge.smart_test].nonpython_ignore = ["*.custom"]``; the
        change set contains one ``*.custom`` file, which the configured glob
        (not the built-in default, which knows nothing about ``*.custom``)
        must filter out. The counterpart — an equivalent un-ignored change
        escalating to full — is already covered by
        ``test_main_depth1_nonpython_change_escalates_to_full``.
    MOCK SETUP: ``cli.changed_non_python_files`` is replaced with a fake that
        applies the ``ignore_globs`` kwarg it receives (mirroring the real
        filter) against a fixed ``{"note.custom"}`` change set, so the
        assertion proves the *configured* pattern reached the call — not a
        canned return value.
    EXPECTED BEHAVIOR: the depth-tiered path runs — the sole run_pytest call
        carries ``label="depth0"``, never ``"full"`` — because the
        ``*.custom`` change was filtered by the configured ignore glob.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge.smart_test]\nnonpython_ignore = ["*.custom"]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "1", "--telemetry"]
    )
    plan = _make_plan(depth0=["tests/test_core.py"], max_depth=1)
    monkeypatch.setattr(cli, "resolve_base_ref", lambda _r, _b: "main")
    monkeypatch.setattr(cli, "changed_python_files", lambda _r, _ref: set())

    def _fake_changed_non_python_files(
        _root: object, _ref: object, *, ignore_globs: tuple[str, ...] = ()
    ) -> set[str]:
        changed = {"note.custom"}
        return {
            rel
            for rel in changed
            if not any(fnmatch.fnmatch(rel, pat) for pat in ignore_globs)
        }

    monkeypatch.setattr(cli, "changed_non_python_files", _fake_changed_non_python_files)
    monkeypatch.setattr(cli, "select_tests", lambda _r, _c, _d, **_kw: plan)
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.telemetry_labels == ["depth0"]


def test_main_depth_full_never_calls_changed_non_python_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit ``--depth full`` skips the non-Python escalation probe entirely.

    SCENARIO: ``--depth full`` (already the highest tier, so the safe-fallback
        probe would be redundant work).
    MOCK SETUP: cli.changed_non_python_files replaced with a function that
        raises if called at all.
    EXPECTED BEHAVIOR: main() completes successfully without invoking the
        stubbed probe.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", "--depth", "full"])

    def _raise(*_a: object, **_kw: object) -> set[str]:
        msg = "changed_non_python_files must not be called for explicit --depth full"
        raise AssertionError(msg)

    monkeypatch.setattr(cli, "changed_non_python_files", _raise)
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    code = cli.main()
    assert code == 0


# ---------------------------------------------------------------------------
# _run_full — lifecycle deselection, --all-tests, and the differential check
# ---------------------------------------------------------------------------


def test_run_full_deselects_stale_dev_file_and_reports_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A skippable stale dev file is excluded from the batch and reported.

    SCENARIO: two test files total; one is lifecycle-skippable.
    MOCK SETUP: ``_stub_run_full_deps`` fixes ``all_test_files`` and
        ``lifecycle_skippable``'s return values.
    EXPECTED BEHAVIOR: run_pytest's batch omits the skippable file; the
        output carries a ``lifecycle-skipped: 1`` line.
    """
    monkeypatch.chdir(tmp_path)
    captured = _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py", "tests/test_stale.py"},
        dev_marked={"tests/test_stale.py"},
        skippable={"tests/test_stale.py"},
    )
    code, out = cli._run_full(tmp_path, {}, set())
    assert code == 0
    assert captured.calls == [["tests/test_a.py"]]
    assert "lifecycle-skipped: 1" in out


def test_run_full_all_tests_flag_includes_everything_no_skip_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``all_tests=True`` disables lifecycle deselection — no skip reporting.

    SCENARIO: same file set as the deselection test, but ``all_tests=True``.
    MOCK SETUP: ``_stub_run_full_deps``'s ``lifecycle_skippable`` stub is never
        even called (guarded by ``if not all_tests`` in ``_run_full``), so its
        configured non-empty return value has no effect.
    EXPECTED BEHAVIOR: the batch degenerates to ``[]`` (pytest runs
        everything); no ``lifecycle-skipped`` line.
    """
    monkeypatch.chdir(tmp_path)
    captured = _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py", "tests/test_stale.py"},
        dev_marked={"tests/test_stale.py"},
        skippable={"tests/test_stale.py"},
    )
    code, out = cli._run_full(tmp_path, {}, set(), all_tests=True)
    assert code == 0
    assert captured.calls == [[]]
    assert "lifecycle-skipped" not in out


@pytest.fixture
def repo_with_stale_development_file(tmp_path: Path) -> Path:
    """Real git repo: one fresh plain test file, one development file 90 days stale."""
    init_git_repo(tmp_path)
    old = (datetime.now(tz=UTC) - timedelta(days=90)).isoformat()
    for rel, body, when in (
        ("tests/test_plain.py", "def test_ok():\n    assert True\n", None),
        (
            "tests/test_scaffold.py",
            "import pytest\n\npytestmark = pytest.mark.development\n",
            old,
        ),
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        env = dict(GIT_ENV)
        if when:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
        subprocess.run(["git", "add", rel], cwd=tmp_path, env=env, check=True)
        subprocess.run(
            ["git", "commit", "-q", "-m", f"add {rel}"],
            cwd=tmp_path,
            env=env,
            check=True,
        )
    return tmp_path


def test_run_full_under_ci_deselects_nothing_and_announces_it(
    repo_with_stale_development_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Under CI a ``full`` run runs everything, stale development files included.

    SCENARIO: real repo holding a development-marked file 90 days past the
        30-day skip window; ``is_ci()`` true; ``all_tests`` left False.
    MOCK SETUP: ``cli.is_ci`` forced True (patched in the ``cli`` namespace);
        ``run_pytest`` faked to capture the batch. Discovery and lifecycle
        run for real — the deselection decision is what is under test.
    EXPECTED BEHAVIOR: empty batch (pytest runs everything), no
        ``lifecycle-skipped`` line, and an INFO line saying CI widened it.
    """
    monkeypatch.setattr(cli, "is_ci", lambda: True)
    captured = CapturedCalls()
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest(captured=captured))
    with caplog.at_level(logging.INFO, logger=cli.logger.name):
        code, out = cli._run_full(repo_with_stale_development_file, {}, set())
    assert code == 0
    assert captured.calls == [[]]
    assert "lifecycle-skipped" not in out
    assert "CI detected" in caplog.text


def test_run_full_outside_ci_still_deselects_the_stale_development_file(
    repo_with_stale_development_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Outside CI the same repo still deselects the stale development file.

    SCENARIO: same repo as the CI test; ``is_ci()`` false.
    MOCK SETUP: ``cli.is_ci`` forced False; ``run_pytest`` faked.
    EXPECTED BEHAVIOR: batch omits ``tests/test_scaffold.py`` and the output
        reports ``lifecycle-skipped: 1``.
    """
    monkeypatch.setattr(cli, "is_ci", lambda: False)
    captured = CapturedCalls()
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest(captured=captured))
    code, out = cli._run_full(repo_with_stale_development_file, {}, set())
    assert code == 0
    assert captured.calls == [["tests/test_plain.py"]]
    assert "lifecycle-skipped: 1" in out


def test_run_full_threads_lifecycle_skip_days_from_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``cfg["lifecycle_skip_days"]`` threads through to ``lifecycle_skippable``.

    SCENARIO: ``cfg={"lifecycle_skip_days": 7}`` — a config override of the
        30-day default.
    MOCK SETUP: ``cli.lifecycle.lifecycle_skippable`` is stubbed to record
        its keyword arguments (instead of swallowing them via ``**_kw``), so
        the threaded value can be asserted directly.
    EXPECTED BEHAVIOR: ``lifecycle_skippable`` is called with
        ``skip_days=7.0`` — the configured value coerced to float, not the
        30-day default.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "all_test_files", lambda _root: {"tests/test_a.py"})
    monkeypatch.setattr(
        cli.lifecycle, "development_marked_files", lambda _root, _files: set()
    )
    recorded_kwargs: dict[str, object] = {}

    def _fake_skippable(
        _root: object, _files: set[str], _changed: set[str], **kwargs: object
    ) -> set[str]:
        recorded_kwargs.update(kwargs)
        return set()

    monkeypatch.setattr(cli.lifecycle, "lifecycle_skippable", _fake_skippable)
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    cli._run_full(tmp_path, {"lifecycle_skip_days": 7}, set())

    assert recorded_kwargs == {"skip_days": 7.0}


def test_run_full_no_skippable_degenerates_to_empty_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When nothing is skippable, the batch is ``[]`` (a full pytest run).

    Distinct from the existing full-depth ``main()`` test above: this stubs
    ``_run_full``'s dependencies directly instead of exercising main()'s
    unstubbed real-filesystem path.

    SCENARIO: two test files total; ``lifecycle_skippable`` reports none of
        them as skippable.
    MOCK SETUP: ``_stub_run_full_deps`` fixes ``all_test_files`` and
        ``lifecycle_skippable``'s return values (an empty set).
    EXPECTED BEHAVIOR: ``run_pytest``'s batch degenerates to ``[]`` (pytest
        runs everything on an empty argv list); no ``lifecycle-skipped``
        line in the output.
    """
    monkeypatch.chdir(tmp_path)
    captured = _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py", "tests/test_b.py"},
        dev_marked=set(),
        skippable=set(),
    )
    code, out = cli._run_full(tmp_path, {}, set())
    assert code == 0
    assert captured.calls == [[]]
    assert "lifecycle-skipped" not in out


def test_run_full_differential_line_for_failure_outside_depth2_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A FAILED file outside the depth-2 selection is reported as a differential.

    SCENARIO: ``changed`` is non-empty; the pytest run fails a file the
        depth-2 static plan would not have selected.
    MOCK SETUP: ``_stub_run_full_deps``'s ``run_pytest`` returns a FAILED line
        for ``tests/test_outside.py``; ``cli.select_tests`` returns a plan
        that selects only ``tests/test_a.py`` at depth 2.
    EXPECTED BEHAVIOR: the output carries a ``differential: 1 failing
        file(s)`` line naming ``tests/test_outside.py``.
    """
    monkeypatch.chdir(tmp_path)
    _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py"},
        dev_marked=set(),
        skippable=set(),
        run_result=(1, "FAILED tests/test_outside.py::test_x - AssertionError\n"),
    )
    plan = _make_plan(depth0=["tests/test_a.py"], max_depth=2)
    monkeypatch.setattr(cli, "select_tests", lambda _r, _c, _d, **_kw: plan)

    code, out = cli._run_full(tmp_path, {}, changed={"src/foo.py"})
    assert code == 1
    assert "differential: 1 failing file(s)" in out
    assert "tests/test_outside.py" in out


def test_run_full_no_differential_line_when_changed_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With an empty change set, the differential check is skipped entirely.

    SCENARIO: ``changed=set()`` — no changed files to diff against.
    MOCK SETUP: ``_stub_run_full_deps``'s run returns a passing result;
        ``cli.select_tests`` is never called (the ``if changed:`` guard short-
        circuits).
    EXPECTED BEHAVIOR: no ``differential`` text in the output.
    """
    monkeypatch.chdir(tmp_path)
    _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py"},
        dev_marked=set(),
        skippable=set(),
        run_result=(0, "1 passed\n"),
    )
    code, out = cli._run_full(tmp_path, {}, changed=set())
    assert code == 0
    assert "differential" not in out


def test_run_full_appends_exactly_one_history_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One ``_run_full`` invocation appends exactly one history record.

    Uses the real (unstubbed) ``lifecycle.append_history`` so the on-disk
    line content is asserted directly, not just that a stub was called.

    SCENARIO: two test files, one development-marked; nothing skippable.
    MOCK SETUP: ``_stub_run_full_deps`` fixes ``all_test_files`` and
        ``development_marked_files``'s return values; ``run_pytest`` and
        ``lifecycle_skippable`` are stubbed, but ``append_history`` runs for
        real against ``tmp_path``.
    EXPECTED BEHAVIOR: the history log has exactly one line, recording
        ``label=full``, ``files=2``, and ``dev_files=1``.
    """
    monkeypatch.chdir(tmp_path)
    _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py", "tests/test_b.py"},
        dev_marked={"tests/test_b.py"},
        skippable=set(),
    )
    cli._run_full(tmp_path, {}, changed=set())

    log = code_health_dir(tmp_path) / "smart_test_history.log"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "label=full" in lines[0]
    assert "files=2" in lines[0]
    assert "dev_files=1" in lines[0]


# ---------------------------------------------------------------------------
# _widening_notice — saying so when a cheap tier selects nearly the whole suite
# ---------------------------------------------------------------------------

_NO_CAUSE = "most test files import something that changed"


def _test_names(prefix: str, count: int) -> list[str]:
    """Return *count* distinct test paths under *prefix*.

    Args:
        prefix: Distinguishes one group of names from another.
        count: How many names.

    Returns:
        ``tests/test_<prefix><i>.py`` paths.
    """
    return [f"tests/test_{prefix}{i}.py" for i in range(count)]


@dataclass(frozen=True)
class _WideningCase:
    """One row of the widening-notice table.

    Attributes:
        at_depth0: Tests newly reachable at depth 0.
        at_depth1: Tests newly reachable at depth 1.
        depth: Highest depth the run executes.
        total: Size of the whole suite.
        extra_new: Coverage-derived extras not otherwise selected.
        extra_inside: Coverage-derived extras already in the depth-0 batch.
        changed: Changed ``.py`` paths.
        contains: Substrings the notice must hold; None means no notice.
        absent: Substrings the notice must not hold.
    """

    at_depth0: int
    total: int = 20
    at_depth1: int = 0
    depth: int = 0
    extra_new: int = 0
    extra_inside: int = 0
    changed: frozenset[str] = frozenset()
    contains: tuple[str, ...] | None = None
    absent: tuple[str, ...] = ()


_WIDENING_CASES = {
    "fires-at-90pct": _WideningCase(18, contains=("18 of 20",)),
    "below-90pct": _WideningCase(17),
    "19-of-19-too-small": _WideningCase(19, total=19),
    "20-of-20": _WideningCase(20, contains=("20 of 20",)),
    "nothing-selected": _WideningCase(0),
    "empty-suite": _WideningCase(1, total=0),
    "cumulative-over-tiers": _WideningCase(
        10, at_depth1=8, depth=1, contains=("18 of 20",)
    ),
    "same-plan-at-depth-0": _WideningCase(10, at_depth1=8),
    "extra-depth0-counts": _WideningCase(10, extra_new=8, contains=("18 of 20",)),
    "extra-already-in-batch-once": _WideningCase(10, extra_inside=8),
    "names-a-changed-conftest": _WideningCase(
        18,
        changed=frozenset({"tests/conftest.py"}),
        contains=("tests/conftest.py",),
        absent=(_NO_CAUSE,),
    ),
    "conftest-outranks-init": _WideningCase(
        18,
        changed=frozenset({"tests/conftest.py", "src/pkg/__init__.py"}),
        contains=("tests/conftest.py",),
        absent=("__init__.py", _NO_CAUSE),
    ),
    "names-a-changed-init": _WideningCase(
        18,
        changed=frozenset({"src/pkg/__init__.py"}),
        contains=("src/pkg/__init__.py",),
        absent=(_NO_CAUSE,),
    ),
    "no-culprit": _WideningCase(
        18,
        changed=frozenset({"src/pkg/mod.py"}),
        contains=(_NO_CAUSE,),
        absent=("conftest", "__init__"),
    ),
    "several-conftests-sorted": _WideningCase(
        18,
        changed=frozenset({"tests/b/conftest.py", "tests/a/conftest.py"}),
        contains=("tests/a/conftest.py, tests/b/conftest.py",),
    ),
    "lookalike-names-are-not-conftests": _WideningCase(
        18,
        changed=frozenset({"tests/myconftest.py", "tests/conftest.py.bak"}),
        contains=(_NO_CAUSE,),
        absent=("myconftest", ".bak"),
    ),
}


@pytest.mark.parametrize("case", _WIDENING_CASES.values(), ids=list(_WIDENING_CASES))
def test_widening_notice_fires_on_nearly_the_whole_suite(
    case: _WideningCase,
) -> None:
    """The notice appears from 90% of a 20+ file suite, naming the likeliest cause.

    Args:
        case: The plan shape, run depth and expected notice text.
    """
    depth0 = _test_names("a", case.at_depth0)
    plan = _make_plan(
        depth0=depth0,
        depth1=_test_names("b", case.at_depth1),
        total_tests=case.total,
    )
    extra = set(_test_names("x", case.extra_new)) | set(depth0[: case.extra_inside])

    notice = cli._widening_notice(plan, case.depth, extra, set(case.changed))

    if case.contains is None:
        assert notice == ""
        return
    assert all(text in notice for text in case.contains)
    assert not any(text in notice for text in case.absent)


class _EventLog(logging.Handler):
    """Logging handler that appends ``"notice"`` to a shared event list.

    Attributes:
        events: Shared, ordered list of what happened.
        records: The WARNING-or-above records seen.
    """

    def __init__(self, events: list[str]) -> None:
        """Start recording into the shared event list.

        Args:
            events: Shared, ordered list the handler appends to.
        """
        super().__init__(level=logging.DEBUG)
        self.events = events
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Note a WARNING-or-above record in the shared event list.

        Args:
            record: The record being logged.
        """
        if record.levelno >= logging.WARNING:
            self.records.append(record)
            self.events.append("notice")


_NOTICE = "selection is 18 of 20 test file(s) — nearly the whole suite (x)\n"


@pytest.mark.parametrize("notice", [_NOTICE, ""], ids=["notice", "no-notice"])
def test_run_tiers_warns_and_records_the_notice_before_any_tier_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    notice: str,
) -> None:
    """A widening notice is a WARNING and a log line, ahead of the first tier.

    SCENARIO: one tier runs with and without a notice in the run config.
    MOCK SETUP: ``cli.run_pytest`` is a ``_FakeRunPytest`` appending ``"run"``
        to the same ``events`` list a logging handler on the ``cli`` logger
        appends ``"notice"`` to, so their order is observed directly.
    EXPECTED BEHAVIOR: with a notice, exactly one WARNING record, one copy in
        the run log, none on stdout (the logger is its console channel, so
        printing it too would show it twice), and ``"notice"`` precedes
        ``"run"``; with none, no WARNING record at all.

    Args:
        notice: The notice carried by the run config.
    """
    events: list[str] = []
    handler = _EventLog(events)
    cli_logger = logging.getLogger(cli.__name__)
    cli_logger.addHandler(handler)
    monkeypatch.setattr(cli_logger, "level", logging.DEBUG)
    log = RunLog.for_repo(tmp_path, ("smart_test.log",))
    log.start(tmp_path, "HEADER\n")
    monkeypatch.setattr(
        cli, "run_pytest", _FakeRunPytest(on_call=lambda _p: events.append("run"))
    )
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    config = cli._RunConfig(
        coverage=False,
        extra_depth0=set(),
        header="HEADER\n",
        notice=notice,
        telemetry=False,
    )
    try:
        cli._run_tiers(tmp_path, 0, _make_plan(depth0=["tests/test_a.py"]), config, log)
    finally:
        cli_logger.removeHandler(handler)

    if notice:
        assert len(handler.records) == 1
        assert handler.records[0].levelno == logging.WARNING
        assert notice.rstrip() in handler.records[0].getMessage()
        assert log_body(log.paths[0]).count(notice) == 1
        assert notice.rstrip() not in capsys.readouterr().out
        assert events.index("notice") < events.index("run")
    else:
        assert handler.records == []
        assert events == ["run"]


def test_run_tiers_prints_each_streamed_line_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Pytest's lines reach the console as streamed, not again from the output.

    SCENARIO: the fake ``run_pytest`` streams two lines through ``on_output``
        and also returns them as its combined output, as the real one does.
    MOCK SETUP: ``cli.run_pytest`` is a ``_FakeRunPytest`` with ``streamed``.
    EXPECTED BEHAVIOR: each line is on stdout once — a second copy would mean
        the end-of-run dump came back — and both are in the run log.
    """
    log = RunLog.for_repo(tmp_path, ("smart_test.log",))
    log.start(tmp_path, "HEADER\n")
    monkeypatch.setattr(
        cli,
        "run_pytest",
        _FakeRunPytest(
            default=(0, "streamed-one\nstreamed-two\n"),
            streamed=("streamed-one\n", "streamed-two\n"),
        ),
    )
    monkeypatch.setattr(cli, "clear_python_cache", lambda _root: None)
    config = cli._RunConfig(
        coverage=False,
        extra_depth0=set(),
        header="HEADER\n",
        notice="",
        telemetry=False,
    )

    _code, output = cli._run_tiers(
        tmp_path, 0, _make_plan(depth0=["tests/test_a.py"]), config, log
    )

    lines = capsys.readouterr().out.splitlines()
    assert lines.count("streamed-one") == 1
    assert lines.count("streamed-two") == 1
    assert "streamed-one\nstreamed-two\n" in output
    assert "streamed-one\nstreamed-two\n" in log_body(log.paths[0])


def test_run_full_prints_each_streamed_line_and_the_skip_line_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The full tier shows streamed lines and its own tail once each.

    SCENARIO: a full run with one lifecycle-skippable file; pytest streams one
        line and returns it as output.
    MOCK SETUP: ``_stub_run_full_deps`` for discovery and lifecycle, then
        ``cli.run_pytest`` replaced by a streaming ``_FakeRunPytest``.
    EXPECTED BEHAVIOR: the streamed line and the ``lifecycle-skipped:`` line
        are each on stdout once, and the latter is in the returned output.
    """
    monkeypatch.chdir(tmp_path)
    _stub_run_full_deps(
        monkeypatch,
        all_tests={"tests/test_a.py", "tests/test_stale.py"},
        dev_marked={"tests/test_stale.py"},
        skippable={"tests/test_stale.py"},
    )
    monkeypatch.setattr(
        cli,
        "run_pytest",
        _FakeRunPytest(default=(0, "full-streamed\n"), streamed=("full-streamed\n",)),
    )

    _code, out = cli._run_full(tmp_path, {}, set())

    lines = capsys.readouterr().out.splitlines()
    assert lines.count("full-streamed") == 1
    assert sum(line.startswith("lifecycle-skipped: 1") for line in lines) == 1
    assert out.count("lifecycle-skipped: 1") == 1


def test_main_full_depth_labels_run_full(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--depth full`` labels its single ``run_pytest`` call ``"full"``."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["forge-smart-test", "--depth", "full", "--telemetry"]
    )
    fake = _FakeRunPytest(default=(0, "full suite ok"))
    monkeypatch.setattr(cli, "run_pytest", fake)

    code = cli.main()
    assert code == 0
    assert fake.telemetry_labels == ["full"]


# ---------------------------------------------------------------------------
# --history / --lifecycle: read-only reporting modes
# ---------------------------------------------------------------------------
# Lifecycle class for every test below: behavior. They pin the observable
# output and the never-runs-tests contract of two CLI flags; each detects a
# distinct failure (missing file, bad ledger, flag threshold, suite run).

_DEV_MARKER = "import pytest\n\npytestmark = pytest.mark.development\n"


def _run_main(monkeypatch: pytest.MonkeyPatch, repo: Path, flag: str) -> None:
    """Point ``main()`` at *repo* with *flag* and a ``run_pytest`` that records calls.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        repo: Directory used as the cwd (and so repo root).
        flag: The reporting flag to pass.
    """
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["forge-smart-test", flag])


def _history_metrics(wall_s: float, total_files: int) -> lifecycle.RunMetrics:
    """Build one full-run metrics record.

    Args:
        wall_s: Wall time recorded.
        total_files: File count recorded.

    Returns:
        A ``RunMetrics`` labelled ``full``.
    """
    return lifecycle.RunMetrics(
        label="full",
        wall_s=wall_s,
        total_files=total_files,
        dev_files=0,
        lifecycle_skipped=0,
        differential_mismatches=0,
    )


def test_history_without_ledger_names_path_and_creates_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A missing ledger yields guidance naming its path, exit 0, no file made."""
    _run_main(monkeypatch, tmp_path, "--history")
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    with caplog.at_level(logging.INFO):
        code = cli.main()

    ledger = code_health_dir(tmp_path) / lifecycle.HISTORY_NAME
    assert code == 0
    assert str(ledger) in caplog.text
    assert "--depth full" in caplog.text
    assert not ledger.exists()
    assert fake.calls == []


def test_history_prints_every_run_in_file_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each recorded run's values reach the output, oldest first."""
    lifecycle.append_history(tmp_path, _history_metrics(106.0, 81))
    lifecycle.append_history(tmp_path, _history_metrics(219.0, 112))
    _run_main(monkeypatch, tmp_path, "--history")
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    with caplog.at_level(logging.INFO):
        code = cli.main()

    assert code == 0
    assert "2 runs" in caplog.text
    assert "106.0" in caplog.text
    assert "219.0" in caplog.text
    assert caplog.text.index("106.0") < caplog.text.index("219.0")
    assert fake.calls == []


@pytest.mark.parametrize("content", ["", "garbage with no fields\n\n"])
def test_history_with_unparsable_ledger_reports_none_without_raising(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    content: str,
) -> None:
    """An empty or garbage ledger says it holds no parsable runs; exit 0.

    Args:
        content: Raw text written to the history ledger before `--history` runs.
    """
    ledger = code_health_dir(tmp_path) / lifecycle.HISTORY_NAME
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(content, encoding="utf-8")
    _run_main(monkeypatch, tmp_path, "--history")
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    with caplog.at_level(logging.INFO):
        code = cli.main()

    assert code == 0
    assert "no parsable runs" in caplog.text


def test_lifecycle_without_marked_files_reports_total_scanned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With no development-marked file the output says so and counts the suite."""
    init_git_repo(tmp_path)
    _commit_file(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    _commit_file(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    _run_main(monkeypatch, tmp_path, "--lifecycle")
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    with caplog.at_level(logging.INFO):
        code = cli.main()

    assert code == 0
    assert "No development-marked test files among 2" in caplog.text
    assert fake.calls == []


def test_lifecycle_flags_stale_skipped_and_recent_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A file past the default window is SKIPPED, one inside it is active."""
    init_git_repo(tmp_path)
    _commit_file(tmp_path, "tests/test_old.py", _DEV_MARKER, days_ago=60)
    _commit_file(tmp_path, "tests/test_new.py", _DEV_MARKER, days_ago=2)
    _run_main(monkeypatch, tmp_path, "--lifecycle")
    fake = _FakeRunPytest()
    monkeypatch.setattr(cli, "run_pytest", fake)

    with caplog.at_level(logging.INFO):
        code = cli.main()

    by_file = {
        name: next(line for line in caplog.text.splitlines() if name in line)
        for name in ("test_old.py", "test_new.py")
    }
    assert code == 0
    assert "SKIPPED" in by_file["test_old.py"]
    assert "active" in by_file["test_new.py"]
    assert "SKIPPED" not in by_file["test_new.py"]
    assert fake.calls == []


def test_lifecycle_honours_configured_skip_days(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 10-day file is active by default but SKIPPED under a 5-day skip threshold."""
    init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forge.smart_test]\nlifecycle_skip_days = 5\n", encoding="utf-8"
    )
    _commit_file(tmp_path, "tests/test_mid.py", _DEV_MARKER, days_ago=10)
    _run_main(monkeypatch, tmp_path, "--lifecycle")
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())

    with caplog.at_level(logging.INFO):
        code = cli.main()

    line = next(ln for ln in caplog.text.splitlines() if "test_mid.py" in ln)
    assert code == 0
    assert "SKIPPED" in line


# ---------------------------------------------------------------------------
# --history hardening: the ledger is world-writable, untrusted input
# ---------------------------------------------------------------------------
# Lifecycle class for every test below: behavior. Each pins one guarantee of
# a read path that puts file contents in front of a terminal or an agent
# (escape stripping, field caps, tail bound, never-raises); a regression in
# any is a security or availability bug, not a formatting change.


def _write_ledger(repo: Path, data: bytes) -> Path:
    """Write raw bytes as the history ledger and return its path.

    Args:
        repo: Repo root whose code-health directory holds the ledger.
        data: Exact bytes to write.

    Returns:
        The ledger path.
    """
    ledger = code_health_dir(repo) / lifecycle.HISTORY_NAME
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_bytes(data)
    return ledger


def _history_output(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    repo: Path,
) -> tuple[int, str]:
    """Run ``--history`` against *repo* and return ``(exit code, output)``.

    Args:
        monkeypatch: pytest monkeypatch fixture.
        caplog: Log capture fixture.
        repo: Repo root.

    Returns:
        The exit code and everything logged during the run.
    """
    _run_main(monkeypatch, repo, "--history")
    monkeypatch.setattr(cli, "run_pytest", _FakeRunPytest())
    with caplog.at_level(logging.INFO):
        code = cli.main()
    return code, caplog.text


def test_history_ansi_escape_in_ledger_value_is_not_rendered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An ESC byte in any ledger field never reaches the output; exit 0."""
    esc = "\x1b[2J\x1b[31mRED"
    _write_ledger(
        tmp_path,
        f"ts={esc} label={esc} wall_s=1.5 files={esc} dev_files=0\n".encode(),
    )

    code, text = _history_output(monkeypatch, caplog, tmp_path)

    assert code == 0
    assert "\x1b" not in text
    assert "1.5" in text


def test_history_non_numeric_value_in_numeric_column_renders_question_mark(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``files=NOTANUMBER`` shows ``?`` and the text itself never appears."""
    _write_ledger(tmp_path, b"ts=T label=full wall_s=1.5 files=NOTANUMBER\n")

    code, text = _history_output(monkeypatch, caplog, tmp_path)

    assert code == 0
    assert "NOTANUMBER" not in text
    assert "1.5" in text
    row = next(ln for ln in text.splitlines() if "1.5" in ln)
    assert "?" in row


def test_history_oversized_values_are_capped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 10,000-character number or text value cannot widen the row."""
    huge = "9" * 10_000
    _write_ledger(
        tmp_path,
        f"ts={'x' * 10_000} label={'y' * 10_000} wall_s={huge} files={huge}\n".encode(),
    )

    code, text = _history_output(monkeypatch, caplog, tmp_path)

    assert code == 0
    row = next(ln for ln in text.splitlines() if "9" in ln)
    longest_token = max(len(token) for token in row.split())
    # +1: a truncated value carries a one-character ellipsis marker.
    assert longest_token <= max(cli._FIELD_MAX, cli._NUM_MAX) + 1
    assert len(row) < 10 * (cli._FIELD_MAX + cli._NUM_MAX)


def test_history_invalid_utf8_ledger_returns_0_and_still_renders_a_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Bytes that are not UTF-8 are replaced, not raised on; the row survives."""
    _write_ledger(
        tmp_path, b"ts=T label=full wall_s=1.5 files=\xff\xfe\x80\ngarbage \xff\n"
    )

    code, text = _history_output(monkeypatch, caplog, tmp_path)

    assert code == 0
    assert "1 runs" in text
    assert "1.5" in text


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="mode 000 is not enforced for root",
)
def test_history_unreadable_ledger_returns_0_and_reports_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A ledger the user cannot read is reported, never a traceback."""
    ledger = _write_ledger(tmp_path, b"ts=T label=full wall_s=1.5\n")
    ledger.chmod(0o000)
    try:
        if os.access(ledger, os.R_OK):
            pytest.skip("mode 000 is not enforced here")
        code, text = _history_output(monkeypatch, caplog, tmp_path)
    finally:
        ledger.chmod(0o600)

    assert code == 0
    assert "could not be read" in text
    assert str(ledger) in text


def test_history_shows_only_the_newest_rows_and_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Beyond the row cap the oldest runs drop out and the header counts both."""
    total = cli._HISTORY_TAIL_ROWS + 10
    lines = [f"ts=T label=full wall_s={1000 + i}.0 files=1\n" for i in range(total)]
    _write_ledger(tmp_path, "".join(lines).encode())

    code, text = _history_output(monkeypatch, caplog, tmp_path)

    assert code == 0
    assert f"{cli._HISTORY_TAIL_ROWS} of {total} runs" in text
    assert f"{1000 + total - 1}.0" in text
    assert "1000.0" not in text
    assert f"{1000 + total - cli._HISTORY_TAIL_ROWS}.0" in text
    assert f"{1000 + total - cli._HISTORY_TAIL_ROWS - 1}.0" not in text
