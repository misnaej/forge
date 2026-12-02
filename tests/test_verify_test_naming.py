"""Tests for forge.verify_test_naming.

Justification: this CLI catches test
conventions that ruff cannot — error-test naming patterns, helper
function placement (conftest vs in-file), parametrize ID style,
descriptive fixture names, module-level constant casing, duplicate
filename detection. These rules are semantic, not syntactic, so they
live here rather than in ruff config.

Each test below either:
- Confirms the rule fires on a deliberately-bad fixture, or
- Confirms ruff would NOT have caught the same violation (proving
  non-redundancy).
"""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import pytest

from forge import config, verify_test_naming


if TYPE_CHECKING:
    from pathlib import Path


def _verify(tmp_path: Path, name: str, source: str) -> list[verify_test_naming.Issue]:
    """Write *source* as *name* under tmp_path and run verify_file.

    Args:
        tmp_path: Pytest tmp dir.
        name: Filename (e.g. ``"test_widget.py"``).
        source: File contents.

    Returns:
        List of issues reported by ``verify_file``.
    """
    path = tmp_path / name
    path.write_text(source)
    return verify_test_naming.verify_file(path)


def test_rule3_singular_raises_in_test_name_flagged(tmp_path: Path) -> None:
    """A test named ``test_X_raise`` → flagged (must be ``_raises``).

    Ruff has no equivalent — this is a test-naming convention.
    """
    src = """
def test_compute_negative_input_raise():
    pass
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert any("_raises" in i.description for i in issues)


def test_rule4_helper_in_test_file_needs_underscore_prefix(tmp_path: Path) -> None:
    """Non-`_` helper next to tests → flagged (move to conftest or rename).

    Ruff has no equivalent — pytest convention, not syntax.
    """
    src = """
def build_widget():
    return object()

def test_widget_size():
    assert build_widget() is not None
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert any(i.function == "build_widget" and "_" in i.description for i in issues)


def test_rule4_underscore_prefixed_helper_is_fine(tmp_path: Path) -> None:
    """Same helper with `_` prefix produces no Rule 4 issue."""
    src = """
def _build_widget():
    return object()

def test_widget_size():
    assert _build_widget() is not None
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert not any(i.function == "_build_widget" for i in issues)


def test_rule7_generic_fixture_name_is_flagged(tmp_path: Path) -> None:
    """A fixture named ``data`` → flagged (must be descriptive).

    Ruff has no equivalent — semantic naming check.
    """
    src = """
import pytest

@pytest.fixture
def data():
    return {"a": 1}

def test_x(data):
    assert data["a"] == 1
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert any(i.function == "data" for i in issues)


def test_rule8_parametrize_ids_must_be_snake_case(tmp_path: Path) -> None:
    """Parametrize IDs in CamelCase or with spaces → flagged.

    Ruff has no equivalent — the IDs are string literals inside a decorator.
    """
    src = """
import pytest

@pytest.mark.parametrize(
    "x",
    [1, 2],
    ids=["HappyPath", "sad path"],
)
def test_widget(x):
    assert x in {1, 2}
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert len([i for i in issues if "parametrize" in i.description.lower()]) >= 1


def test_rule9_module_level_snake_case_constant_is_flagged(tmp_path: Path) -> None:
    """A module-level literal in snake_case → flagged (should be UPPERCASE).

    Ruff has no equivalent — N816 only catches mixed-case at module scope,
    not snake_case-vs-UPPER for constants.
    """
    src = """
default_size = 42

def test_widget():
    assert default_size == 42
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert any(i.function == "default_size" for i in issues)


def test_rule9_uppercase_constant_passes(tmp_path: Path) -> None:
    """A properly UPPERCASE constant does not trigger Rule 9."""
    src = """
DEFAULT_SIZE = 42

def test_widget():
    assert DEFAULT_SIZE == 42
"""
    issues = _verify(tmp_path, "test_widget.py", src)
    assert not any(i.function == "DEFAULT_SIZE" for i in issues)


def test_rule5_duplicate_filenames_in_same_dir_flagged(tmp_path: Path) -> None:
    """Two test files with the same normalized name in one dir → flagged.

    Ruff has no equivalent — cross-file check.
    Implementation only flags duplicates within the same directory
    (different dirs are commonly intentional).
    """
    # Implementation normalizes via: strip 'test_' → lowercase → drop '_'.
    # So `test_my_widget.py` and `test_mywidget.py` collide on `mywidget`.
    a = tmp_path / "test_my_widget.py"
    b = tmp_path / "test_mywidget.py"
    a.write_text("def test_x():\n    assert True\n")
    b.write_text("def test_y():\n    assert True\n")
    issues = verify_test_naming._check_duplicate_file_names([a, b])
    assert any("duplicate" in i.description.lower() for i in issues)


def test_conftest_helper_without_underscore_is_allowed(tmp_path: Path) -> None:
    """Conftest helpers do not need a `_` prefix (Rule 4 exception)."""
    src = """
def build_widget():
    return object()
"""
    issues = _verify(tmp_path, "conftest.py", src)
    assert not any(i.function == "build_widget" for i in issues)


def test_underscore_helper_module_is_neither_a_test_file_nor_flagged(
    tmp_path: Path,
) -> None:
    """Behavior: `_fakes.py` is a helper module, like conftest (Rules 2 and 4)."""
    path = tmp_path / "_fakes.py"
    path.write_text("def build_widget():\n    return object()\n")

    issues = verify_test_naming.verify_file(path)

    assert not any(i.function == "build_widget" for i in issues)
    assert verify_test_naming._check_file_name_alignment(path) == []


# ---------------------------------------------------------------------------
# main() — CLI entrypoint (verify-forge-test-naming)
# ---------------------------------------------------------------------------


def test_main_returns_zero_and_reports_clean_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A well-named target file exits 0 and reports no issues."""
    target = tmp_path / "tests" / "test_widget.py"
    target.parent.mkdir(parents=True)
    target.write_text("def test_widget_returns_expected():\n    assert True\n")
    monkeypatch.setattr("forge.verify_test_naming.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["verify-forge-test-naming", "tests/test_widget.py"]
    )
    with caplog.at_level(logging.INFO):
        result = verify_test_naming.main()
    assert result == 0
    assert any("No test naming issues found" in r.getMessage() for r in caplog.records)


def test_scope_all_uses_tracked_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--scope all` selects test files via tracked_files_under_roots."""
    used: list[str] = []
    monkeypatch.setattr("forge.verify_test_naming.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        "forge.verify_test_naming.tracked_files_under_roots",
        lambda *_a, **_kw: used.append("all") or [],
    )
    monkeypatch.setattr(
        config, "get_modified_files", lambda **_kw: used.append("diff") or []
    )
    monkeypatch.setattr(sys, "argv", ["verify-forge-test-naming", "--scope", "all"])
    assert verify_test_naming.main() == 0
    assert used == ["all"]


def test_main_is_warning_only_returns_zero_on_violation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A naming violation is reported but the exit code is still 0.

    ``verify-forge-test-naming`` is warning-only by contract (see the
    ``verify_test_naming`` module docstring / its ``main()`` returns 0):
    it surfaces issues in the log but never refuses a commit, so ``main()``
    returns 0 even when violations exist.
    """
    target = tmp_path / "tests" / "test_widget.py"
    target.parent.mkdir(parents=True)
    # Helper without a `_` prefix in a test file → Rule 4 violation.
    target.write_text(
        "def build_widget():\n    return 1\n\n\ndef test_widget_size():\n"
        "    assert build_widget()\n"
    )
    monkeypatch.setattr("forge.verify_test_naming.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["verify-forge-test-naming", "tests/test_widget.py"]
    )
    with caplog.at_level(logging.INFO):
        result = verify_test_naming.main()
    assert result == 0
    assert any("SUMMARY" in r.getMessage() for r in caplog.records)


def test_main_returns_zero_when_target_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A nonexistent target resolves to no files; main() exits 0."""
    monkeypatch.setattr("forge.verify_test_naming.repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["verify-forge-test-naming", "tests/test_absent.py"]
    )
    with caplog.at_level(logging.INFO):
        result = verify_test_naming.main()
    assert result == 0
    assert any("No test files to check" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# resolve_test_naming_roots (test-only root resolution, both scopes)
# ---------------------------------------------------------------------------


def test_resolve_test_naming_roots_no_pyproject_detects_tests_dir(
    tmp_path: Path,
) -> None:
    """With no pyproject.toml, auto-detects tests/ from the disk layout."""
    (tmp_path / "tests").mkdir()
    result = config.resolve_test_naming_roots(tmp_path)
    assert "tests" in result


def test_resolve_test_naming_roots_per_tool_paths_are_additive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[tool.forge.test_naming_check].paths adds to test_dirs and notices once."""
    monkeypatch.setattr(config, "_WARNED_PATHS", set())
    (tmp_path / "integration").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forge]\n"
        'test_dirs = ["tests"]\n'
        "[tool.forge.test_naming_check]\n"
        'paths = ["integration"]\n'
    )
    with caplog.at_level(logging.WARNING):
        result = config.resolve_test_naming_roots(tmp_path)
        config.resolve_test_naming_roots(tmp_path)
    assert result == ["tests", "integration"]
    notices = [r for r in caplog.records if "test_naming_check" in r.getMessage()]
    assert len(notices) == 1


def test_resolve_test_naming_roots_falls_back_to_test_dirs(tmp_path: Path) -> None:
    """With no per-tool paths key, returns [tool.forge].test_dirs."""
    (tmp_path / "pyproject.toml").write_text('[tool.forge]\ntest_dirs = ["suite"]\n')
    result = config.resolve_test_naming_roots(tmp_path)
    assert "suite" in result


def test_resolve_test_naming_roots_bare_string_paths_raises(tmp_path: Path) -> None:
    """Paths = 'string' (not a list) is refused, never silently dropped."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forge]\n"
        'test_dirs = ["tests"]\n'
        "[tool.forge.test_naming_check]\n"
        'paths = "string"\n'
    )
    with pytest.raises(config.ConfigValueError, match=r"paths"):
        config.resolve_test_naming_roots(tmp_path)


def test_resolve_test_naming_roots_excludes_source_dirs(tmp_path: Path) -> None:
    """resolve_test_naming_roots returns test_dirs only — never source_dirs.

    Even when both source_dirs and test_dirs are configured and both
    directories exist on disk, the result must contain the test root
    but must not contain the source root.
    """
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nsource_dirs = ["src"]\ntest_dirs = ["tests"]\n'
    )
    result = config.resolve_test_naming_roots(tmp_path)
    assert "src" not in result
    assert "tests" in result


# ---------------------------------------------------------------------------
# _resolve_test_files (issue #83 — file selection with root + exclude filters)
# ---------------------------------------------------------------------------

# MOCKING STRATEGY: _resolve_test_files delegates to
# ``tracked_files_under_roots`` / ``select_diff_files`` (patched at
# ``forge.verify_test_naming.*`` where they're looked up); ``get_modified_files``
# is patched at ``forge.config.*`` instead, since ``select_diff_files`` calls it
# as a module-local name there. A pyproject.toml or on-disk tests/ dir is
# written to tmp_path so load_config and resolve_test_naming_roots produce controlled
# roots and exclude lists. No real git state is required.


def test_resolve_test_files_scope_all_delegates_to_tracked_files_under_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """scope=all delegates file selection to tracked_files_under_roots.

    SCENARIO: _resolve_test_files must forward the exact repo_root and the
        exact roots resolve_test_naming_roots computed to tracked_files_under_roots
        (the composed root+exclude selector, covered directly in
        test_config.py) and return its result verbatim.
    MOCK SETUP: tests/ exists on disk so resolve_test_naming_roots resolves to
        ["tests"]; tracked_files_under_roots is patched to record its
        (repo_root, roots) call args and return a fixed file list.
    EXPECTED BEHAVIOR: _resolve_test_files returns the patched list, and the
        recorded call args equal (tmp_path, ["tests"]).
    """
    (tmp_path / "tests").mkdir()
    recorded: list[tuple[Path, list[str]]] = []

    def _fake_tracked(repo_root: Path, roots: list[str]) -> list[str]:
        recorded.append((repo_root, roots))
        return ["tests/test_foo.py"]

    monkeypatch.setattr(
        "forge.verify_test_naming.tracked_files_under_roots", _fake_tracked
    )
    result = verify_test_naming._resolve_test_files(tmp_path, None, "all")
    assert result == ["tests/test_foo.py"]
    assert recorded == [(tmp_path, ["tests"])]


def test_resolve_test_files_scope_diff_respects_exclude(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """scope=diff drops files matching [tool.forge].exclude globs.

    SCENARIO: two test files are modified; one matches a glob exclude.
    MOCK SETUP: get_modified_files returns both files; pyproject.toml
        declares the gen pattern in exclude.
    EXPECTED BEHAVIOR: tests/test_widget.py survives; tests/auto.gen_test.py
        is removed by filter_excluded.
    """
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nexclude = ["*.gen_test.py"]\n'
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_widget.py").write_text("")
    (tmp_path / "tests" / "auto.gen_test.py").write_text("")
    monkeypatch.setattr(
        config,
        "get_modified_files",
        lambda **_kw: ["tests/test_widget.py", "tests/auto.gen_test.py"],
    )
    result = verify_test_naming._resolve_test_files(tmp_path, None, "diff")
    assert "tests/test_widget.py" in result
    assert "tests/auto.gen_test.py" not in result


def test_resolve_test_files_scope_diff_drops_files_outside_test_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """scope=diff restricts the diff to files under the test/ or tests/ roots.

    SCENARIO: the diff includes one file under tests/ and one file under
        src/ (outside any test root).
    MOCK SETUP: get_modified_files is faked to apply its real `prefix`
        contract — filtering its fixed two-file list down to entries
        starting with a prefix it's called with — so the assertion proves
        select_diff_files actually forwards `("test/", "tests/")`, not just
        that some other filter happens to drop src/foo.py. Both files are
        created on disk so the drop_deleted filter cannot be the reason
        either survives or is dropped.
    EXPECTED BEHAVIOR: tests/test_widget.py survives; src/foo.py is dropped
        by the prefix restriction before it ever reaches filter_excluded.
    """
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_widget.py").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("")

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        files = ["tests/test_widget.py", "src/foo.py"]
        prefix = kwargs.get("prefix")
        if prefix:
            files = [f for f in files if f.startswith(prefix)]
        return files

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    result = verify_test_naming._resolve_test_files(tmp_path, None, "diff")
    assert "tests/test_widget.py" in result
    assert "src/foo.py" not in result


def test_resolve_test_files_scope_diff_honors_custom_test_dirs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """scope=diff resolves [tool.forge].test_dirs instead of a hardcoded prefix.

    SCENARIO: the repo configures a non-default test root (``suite/``); a
        test file modified under it must be selected in diff scope — the old
        hardcoded ``test/``/``tests/`` prefix would have wrongly dropped it.
    MOCK SETUP: get_modified_files is faked to apply its real `prefix`
        contract — filtering its fixed two-file list down to entries
        starting with a prefix it's called with — so the assertion proves
        the resolved prefix is actually ``("suite/",)``, not just that some
        other filter happens to drop src/foo.py. Both files are created on
        disk so the drop_deleted filter cannot be the reason either survives
        or is dropped.
    EXPECTED BEHAVIOR: suite/test_thing.py survives; src/foo.py is dropped
        by the prefix restriction before it ever reaches filter_excluded.
    """
    (tmp_path / "pyproject.toml").write_text('[tool.forge]\ntest_dirs = ["suite"]\n')
    (tmp_path / "suite").mkdir()
    (tmp_path / "suite" / "test_thing.py").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("")

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        files = ["suite/test_thing.py", "src/foo.py"]
        prefix = kwargs.get("prefix")
        if prefix:
            files = [f for f in files if f.startswith(prefix)]
        return files

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    result = verify_test_naming._resolve_test_files(tmp_path, None, "diff")
    assert "suite/test_thing.py" in result
    assert "src/foo.py" not in result
