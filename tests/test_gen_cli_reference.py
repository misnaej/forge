"""Tests for the forge-gen-cli-reference CLI public API."""

from __future__ import annotations

import logging
import sys
import time
from typing import TYPE_CHECKING

import pytest

from forge.gen_cli_reference import (
    DOC_RELPATH,
    CliEntry,
    capture_help,
    discover_clis,
    main,
    render_reference,
)
from forge.gen_common import HELP_UNAVAILABLE_MARKER


if TYPE_CHECKING:
    from pathlib import Path


def test_discover_clis_returns_sorted_named_entries() -> None:
    """Discovery yields forge CLIs as sorted CliEntry tuples."""
    entries = discover_clis()
    assert entries, "expected forge-scripts to ship console scripts"
    names = [entry.name for entry in entries]
    assert names == sorted(names)
    assert "forge-precommit" in names
    by_name = {entry.name: entry for entry in entries}
    assert by_name["forge-precommit"].module == "forge.precommit"


def test_capture_help_returns_usage_text() -> None:
    """Capturing --help for a real CLI yields its argparse usage block."""
    entry = CliEntry(name="forge-precommit", module="forge.precommit")
    help_text = capture_help(entry)
    assert help_text is not None
    assert "usage:" in help_text


def test_capture_help_returns_none_on_bad_module(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A non-importable module yields ``None`` and one error naming the CLI.

    Never a placeholder string: a placeholder is indistinguishable from
    real help once rendered, so the page would lose the section silently.
    The message carries ``HELP_UNAVAILABLE_MARKER`` because ``precommit``
    classifies a generator failure by searching its output for it.
    """
    entry = CliEntry(name="ghost-cli", module="forge.does_not_exist")
    with caplog.at_level(logging.ERROR):
        assert capture_help(entry) is None
    named = [r for r in caplog.records if "ghost-cli" in r.getMessage()]
    assert len(named) == 1
    assert HELP_UNAVAILABLE_MARKER in named[0].getMessage()


def test_capture_help_is_width_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``capture_help`` pins ``COLUMNS`` so output does not vary by caller width.

    argparse's HelpFormatter honors the ambient ``COLUMNS`` so the
    captured output is environment-dependent unless we pin it.
    ``capture_help`` overrides ``COLUMNS`` in the subprocess env to
    keep the output byte-identical regardless of caller width — the
    drift gate (``forge-gen-cli-reference --check``) is otherwise
    unwinnable on any runner whose width differs from where the
    committed reference was generated.
    """
    entry = CliEntry(name="forge-precommit", module="forge.precommit")
    monkeypatch.setenv("COLUMNS", "40")
    narrow = capture_help(entry)
    monkeypatch.setenv("COLUMNS", "200")
    wide = capture_help(entry)
    assert narrow == wide, (
        "capture_help output must be identical regardless of caller "
        "$COLUMNS — see CLI_REFERENCE_COLUMNS pin"
    )


def test_render_reference_covers_every_cli() -> None:
    """The rendered doc is non-empty and has a section per CLI."""
    entries = [
        CliEntry(name="forge-precommit", module="forge.precommit"),
        CliEntry(name="forge-doctor", module="forge.doctor"),
    ]
    rendered = render_reference(entries)
    assert rendered.unavailable == []
    doc = rendered.text
    assert doc.startswith("# CLI Reference")
    assert doc.endswith("\n")
    for entry in entries:
        assert f"## {entry.name}" in doc


def test_render_reference_includes_generated_note() -> None:
    """The rendered doc warns it is generated and how to regenerate it."""
    doc = render_reference([CliEntry(name="forge-doctor", module="forge.doctor")]).text
    assert "do not edit by hand" in doc.lower()
    assert "forge-gen-cli-reference" in doc


def test_main_writes_doc_and_returns_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default mode writes docs/cli-reference.md and exits 0."""
    monkeypatch.setattr(
        "forge.gen_cli_reference.repo_root",
        lambda: tmp_path,
    )
    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference"])
    assert main() == 0
    doc_path = tmp_path / DOC_RELPATH
    assert doc_path.exists()
    content = doc_path.read_text()
    assert content.startswith("# CLI Reference")
    assert "## forge-precommit" in content


def test_main_check_returns_zero_when_in_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """--check exits 0 when the committed doc matches the generated content."""
    monkeypatch.setattr(
        "forge.gen_cli_reference.repo_root",
        lambda: tmp_path,
    )
    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference"])
    assert main() == 0

    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference", "--check"])
    with caplog.at_level(logging.INFO):
        assert main() == 0
    assert any("in sync" in record.getMessage() for record in caplog.records)


def test_main_check_returns_one_on_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """--check exits 1 and logs an error when the committed doc has drifted."""
    monkeypatch.setattr(
        "forge.gen_cli_reference.repo_root",
        lambda: tmp_path,
    )
    doc_path = tmp_path / DOC_RELPATH
    doc_path.parent.mkdir(parents=True)
    doc_path.write_text("# CLI Reference\n\nstale content\n")

    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference", "--check"])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    assert any("out of sync" in record.getMessage() for record in caplog.records)


def test_main_check_returns_one_when_doc_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """--check exits 1 and logs an error when the doc does not exist."""
    monkeypatch.setattr(
        "forge.gen_cli_reference.repo_root",
        lambda: tmp_path,
    )
    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference", "--check"])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    assert any("does not exist" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("argv_tail", [[], ["--check"]], ids=["write", "check"])
def test_main_writes_nothing_when_one_help_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    argv_tail: list[str],
) -> None:
    """One of N CLIs without help: exit 1, doc byte-identical, the CLI named.

    Args:
        argv_tail: Extra CLI arguments after ``forge-gen-cli-reference``
            (``[]`` for write mode, ``["--check"]`` for check mode).

    SCENARIO: two CLIs; one captures fine, the other's module does not
        import (the stale-install shape). The committed doc predates both.
    MOCK SETUP: ``discover_clis`` → the two entries; ``capture_help`` →
        canned help for the good CLI, the real ``capture_help`` (a failing
        subprocess) for the ghost one; ``repo_root`` → ``tmp_path``.
    EXPECTED BEHAVIOR: in both write and ``--check`` mode ``main`` returns
        1, the doc's bytes are unchanged, and exactly one log line names
        the ghost CLI.
    """
    real_capture = capture_help
    good = CliEntry(name="good-cli", module="forge.doctor")
    ghost = CliEntry(name="ghost-cli", module="forge.does_not_exist")

    def _capture(entry: CliEntry) -> str | None:
        return "usage: good-cli" if entry == good else real_capture(entry)

    monkeypatch.setattr("forge.gen_cli_reference.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.gen_cli_reference.discover_clis", lambda: [good, ghost])
    monkeypatch.setattr("forge.gen_cli_reference.capture_help", _capture)
    doc_path = tmp_path / DOC_RELPATH
    doc_path.parent.mkdir(parents=True)
    committed = b"# CLI Reference\n\n## ghost-cli\n\n```text\nusage: ghost\n```\n"
    doc_path.write_bytes(committed)

    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference", *argv_tail])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    assert doc_path.read_bytes() == committed
    named = [r for r in caplog.records if "ghost-cli" in r.getMessage()]
    assert len(named) == 1


@pytest.mark.parametrize("argv_tail", [[], ["--check"]], ids=["write", "check"])
def test_main_stale_install_reports_environment_not_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    argv_tail: list[str],
) -> None:
    """Discovered CLIs != declared [project.scripts]: stale install, exit 1, no write.

    SCENARIO: the forge repo's pyproject declares two CLIs but discovery
        (stale editable install) finds one — the committed doc is correct
        and must not be blamed.
    MOCK SETUP: ``repo_root`` → ``tmp_path`` holding a forge-scripts
        pyproject declaring two scripts; ``discover_clis`` → one entry.
    EXPECTED BEHAVIOR: in both write and ``--check`` mode ``main`` returns
        1, an error names the stale environment and ``./dev/setup.sh``,
        no "out of sync" line is logged, and write mode leaves no doc.

    Args:
        tmp_path: Pytest fixture.
        monkeypatch: Pytest fixture.
        caplog: Pytest fixture.
        argv_tail: Extra CLI arguments after ``forge-gen-cli-reference``
            (``[]`` for write mode, ``["--check"]`` for check mode).
    """
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "forge-scripts"\n\n[project.scripts]\n'
        'forge-a = "forge.doctor:main"\nforge-b = "forge.doctor:main"\n'
    )
    monkeypatch.setattr("forge.gen_cli_reference.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        "forge.gen_cli_reference.discover_clis",
        lambda: [CliEntry(name="forge-a", module="forge.doctor")],
    )
    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference", *argv_tail])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    messages = [record.getMessage() for record in caplog.records]
    assert any("stale" in m and "./dev/setup.sh" in m for m in messages)
    assert not any("is out of sync —" in m for m in messages)
    assert not (tmp_path / DOC_RELPATH).exists()


def test_main_declared_mismatch_ignored_in_consumer_repo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A repo whose [project.name] is not forge-scripts never triggers the guard.

    SCENARIO: a consumer repo declares its own scripts; discovery still
        enumerates forge-scripts' CLIs, so the sets disagree by
        construction — that is not staleness, and the doc check proceeds.
    MOCK SETUP: ``repo_root`` → ``tmp_path`` holding a consumer pyproject;
        ``discover_clis`` → one real forge CLI.
    EXPECTED BEHAVIOR: write mode returns 0, writes the doc, and logs no
        stale-environment error.

    Args:
        tmp_path: Pytest fixture.
        monkeypatch: Pytest fixture.
        caplog: Pytest fixture.
    """
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "consumer-pkg"\n\n'
        '[project.scripts]\nconsumer-cli = "consumer.cli:main"\n'
    )
    monkeypatch.setattr("forge.gen_cli_reference.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        "forge.gen_cli_reference.discover_clis",
        lambda: [CliEntry(name="forge-doctor", module="forge.doctor")],
    )
    monkeypatch.setattr(sys, "argv", ["forge-gen-cli-reference"])
    with caplog.at_level(logging.ERROR):
        assert main() == 0
    assert (tmp_path / DOC_RELPATH).exists()
    assert not any("stale" in record.getMessage() for record in caplog.records)


def test_render_reference_captures_concurrently_but_keeps_entry_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Help capture overlaps in time while the rendered order stays the input order.

    SCENARIO: eight CLIs whose capture sleeps longer the earlier the entry
    sits in the list, so a concurrent run finishes them in reverse order.
    MOCK SETUP: ``forge.gen_cli_reference.capture_help`` → a sleeping stub
        returning ``help-of-<name>``.
    EXPECTED BEHAVIOR: the ``## <name>`` headings appear in input order, each
        followed by its own help text, and wall time is well under the sum
        of the sleeps (the captures ran in parallel).
    """
    count = 8
    step = 0.15
    entries = [CliEntry(name=f"cli-{i}", module=f"mod{i}") for i in range(count)]
    delays = {e.name: (count - i) * step / count * 2 for i, e in enumerate(entries)}

    def _slow_capture(entry: CliEntry) -> str | None:
        time.sleep(delays[entry.name])
        return f"help-of-{entry.name}"

    monkeypatch.setattr("forge.gen_cli_reference.capture_help", _slow_capture)
    started = time.monotonic()
    rendered = render_reference(entries)
    elapsed = time.monotonic() - started

    assert rendered.unavailable == []
    text = rendered.text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [f"## {e.name}" for e in entries]
    for entry in entries:
        assert f"## {entry.name}\n\n```text\nhelp-of-{entry.name}\n```" in text
    assert elapsed < sum(delays.values()) * 0.6
