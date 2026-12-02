"""Tests for forge.config."""

from __future__ import annotations

import locale
import logging
import subprocess
from pathlib import Path
from typing import NamedTuple

import pytest

from forge import config, git_utils
from forge.config import (
    DEFAULT_BASE_BRANCH,
    ConfigValueError,
    ForgeConfig,
    PytestIgnores,
    detect_source_dirs,
    detect_test_dirs,
    filter_excluded,
    filter_under_roots,
    installed_console_scripts,
    load_config,
    path_under_roots,
    read_pyproject_raw,
    read_pytest_ignores,
    read_tool_forge_section,
    resolve_tool_roots,
    select_diff_files,
    str_list,
    tracked_files_under_roots,
)
from tests.conftest import GIT_ENV as _GIT_ENV
from tests.conftest import init_git_repo as _init_git_repo


def test_default_base_branch_is_main() -> None:
    """Default ForgeConfig uses ``main`` as the base branch.

    Back-compat guarantee for consumer repos without ``[tool.forge]``.
    """
    cfg = ForgeConfig()
    assert cfg.base_branch == DEFAULT_BASE_BRANCH


def test_load_config_missing_pyproject_returns_defaults(tmp_path: Path) -> None:
    """No ``pyproject.toml`` → single-track defaults (with a src-layout repo)."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    cfg = load_config(tmp_path)
    assert cfg == ForgeConfig()


def test_load_config_pyproject_without_tool_forge(tmp_path: Path) -> None:
    """``pyproject.toml`` exists but lacks ``[tool.forge]`` → defaults."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "foo"\nversion = "0.1.0"\n',
    )
    cfg = load_config(tmp_path)
    assert cfg == ForgeConfig()


def test_load_config_reads_base_branch(tmp_path: Path) -> None:
    """``[tool.forge]`` with an explicit branch name is parsed correctly."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nbase_branch = "main"\n',
    )
    cfg = load_config(tmp_path)
    assert cfg.base_branch == "main"


def test_load_config_custom_branch_name(tmp_path: Path) -> None:
    """A custom branch name (e.g. ``master``) round-trips."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nbase_branch = "master"\n',
    )
    cfg = load_config(tmp_path)
    assert cfg.base_branch == "master"


def test_load_config_malformed_toml_falls_back_to_defaults(tmp_path: Path) -> None:
    """A broken ``pyproject.toml`` degrades to defaults — never raises.

    Config reads happen in hot paths (hooks, agents, pre-commit) so a
    parse failure must not block the workflow.
    """
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text("not [ valid toml @@@")
    cfg = load_config(tmp_path)
    assert cfg == ForgeConfig()


def test_load_config_partial_block_uses_defaults(tmp_path: Path) -> None:
    """``[tool.forge]`` without ``base_branch`` → the branch defaults."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nexclude = ["vendor"]\n',
    )
    cfg = load_config(tmp_path)
    assert cfg.base_branch == DEFAULT_BASE_BRANCH


def test_load_config_default_layout_dirs(tmp_path: Path) -> None:
    """No ``[tool.forge]`` → layout is smart-detected from disk.

    With a src-layout repo, ``source_dirs`` resolves to ``["src"]`` and
    ``test_dirs`` to ``["tests"]`` — the existing dirs, not a fixed guess.
    """
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    cfg = load_config(tmp_path)
    assert cfg.source_dirs == ["src"]
    assert cfg.test_dirs == ["tests"]


def test_load_config_smart_detects_packages_without_src(tmp_path: Path) -> None:
    """Without ``src/``, source_dirs smart-detects top-level packages."""
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (tmp_path / "test").mkdir()  # singular test dir
    cfg = load_config(tmp_path)
    assert cfg.source_dirs == ["mypkg"]
    assert cfg.test_dirs == ["test"]


def test_load_config_reads_layout_dirs(tmp_path: Path) -> None:
    """``source_dirs`` / ``test_dirs`` override the repo-layout defaults."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nsource_dirs = ["src", "projects"]\ntest_dirs = ["t"]\n'
    )
    cfg = load_config(tmp_path)
    assert cfg.source_dirs == ["src", "projects"]
    assert cfg.test_dirs == ["t"]


def test_read_pyproject_raw_returns_full_dict(tmp_path: Path) -> None:
    """The shared raw reader returns the whole parsed TOML tree."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nbase_branch = "main"\n\n[tool.interrogate]\nfail-under = 90\n'
    )
    data = read_pyproject_raw(tmp_path)
    assert data["tool"]["forge"]["base_branch"] == "main"
    assert data["tool"]["interrogate"]["fail-under"] == 90


def test_read_pyproject_raw_empty_on_missing_or_malformed(tmp_path: Path) -> None:
    """Missing file and malformed TOML both degrade to ``{}`` (never raise)."""
    assert read_pyproject_raw(tmp_path) == {}
    (tmp_path / "pyproject.toml").write_text("not [ valid toml @@@")
    assert read_pyproject_raw(tmp_path) == {}


def test_read_tool_forge_section_empty_section_returns_whole_table(
    tmp_path: Path,
) -> None:
    """An empty ``section`` argument returns the whole ``[tool.forge]`` table."""
    _forge_toml(tmp_path, 'base_branch = "main"\nexclude = ["vendor"]')
    assert read_tool_forge_section(tmp_path) == {
        "base_branch": "main",
        "exclude": ["vendor"],
    }


def test_read_tool_forge_section_named_section_returns_subsection_dict(
    tmp_path: Path,
) -> None:
    """A named ``section`` returns just that ``[tool.forge.<section>]`` table."""
    _forge_toml(tmp_path, '[tool.forge.precommit]\nmode = "strict"')
    assert read_tool_forge_section(tmp_path, "precommit") == {"mode": "strict"}


def test_read_tool_forge_section_missing_section_returns_empty_dict(
    tmp_path: Path,
) -> None:
    """A ``section`` absent from ``[tool.forge]`` degrades to ``{}``."""
    _forge_toml(tmp_path, 'base_branch = "main"')
    assert read_tool_forge_section(tmp_path, "precommit") == {}


def test_read_tool_forge_section_missing_tool_forge_returns_empty_dict(
    tmp_path: Path,
) -> None:
    """No ``[tool.forge]`` table at all degrades to ``{}``."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "foo"\n')
    assert read_tool_forge_section(tmp_path) == {}
    assert read_tool_forge_section(tmp_path, "precommit") == {}


def test_read_tool_forge_section_non_dict_forge_degrades_to_empty(
    tmp_path: Path,
) -> None:
    """A non-table ``[tool] forge = "oops"`` value degrades to ``{}``."""
    (tmp_path / "pyproject.toml").write_text('[tool]\nforge = "oops"\n')
    assert read_tool_forge_section(tmp_path) == {}
    assert read_tool_forge_section(tmp_path, "precommit") == {}


def test_read_tool_forge_section_non_dict_subsection_degrades_to_empty(
    tmp_path: Path,
) -> None:
    """A non-table ``[tool.forge] badges = "oops"`` subsection degrades to ``{}``."""
    _forge_toml(tmp_path, 'badges = "oops"')
    assert read_tool_forge_section(tmp_path, "badges") == {}


def test_read_tool_forge_section_missing_pyproject_returns_empty_dict(
    tmp_path: Path,
) -> None:
    """No ``pyproject.toml`` at all degrades to ``{}``."""
    assert read_tool_forge_section(tmp_path) == {}
    assert read_tool_forge_section(tmp_path, "precommit") == {}


# ---------------------------------------------------------------------------
# Smart-detect + resolve_tool_roots (the shared source-dir resolution)
# ---------------------------------------------------------------------------


def _forge_toml(tmp_path: Path, body: str) -> None:
    """Write a ``[tool.forge]`` block to tmp_path's pyproject.toml.

    Args:
        tmp_path: Repo root to write into.
        body: TOML lines under ``[tool.forge]`` (subtables allowed).
    """
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.forge]\n{body}\n", encoding="utf-8"
    )


def test_detect_source_dirs_prefers_src(tmp_path: Path) -> None:
    """src/ wins when present (src-layout)."""
    (tmp_path / "src").mkdir()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    assert detect_source_dirs(tmp_path) == ["src"]


def test_detect_source_dirs_falls_back_to_packages(tmp_path: Path) -> None:
    """Without src/, top-level importable packages are detected."""
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").write_text("")
    (tmp_path / "notapkg").mkdir()
    assert detect_source_dirs(tmp_path) == ["alpha", "beta"]


def test_detect_source_dirs_empty_when_nothing(tmp_path: Path) -> None:
    """No src/ and no packages → empty (caller decides to skip)."""
    assert detect_source_dirs(tmp_path) == []


def test_detect_test_dirs_prefers_tests_then_test(tmp_path: Path) -> None:
    """tests/ preferred; test/ accepted; both → tests first."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "test").mkdir()
    assert detect_test_dirs(tmp_path) == ["tests", "test"]


def test_resolve_tool_roots_granular_adds_to_declared(tmp_path: Path) -> None:
    """[tool.forge.<tool>].paths adds to source_dirs; it does not replace them."""
    (tmp_path / "src").mkdir()
    (tmp_path / "only").mkdir()
    _forge_toml(tmp_path, 'source_dirs = ["src"]\n[tool.forge.ruff]\npaths = ["only"]')
    assert resolve_tool_roots(tmp_path, "ruff", include_tests=True) == ["src", "only"]


def test_resolve_tool_roots_honors_source_dirs(tmp_path: Path) -> None:
    """With no granular key, [tool.forge].source_dirs (+test_dirs) is used."""
    for name in ("lib", "extra", "t"):
        (tmp_path / name).mkdir()
    _forge_toml(tmp_path, 'source_dirs = ["lib", "extra"]\ntest_dirs = ["t"]')
    assert resolve_tool_roots(tmp_path, "ruff", include_tests=True) == [
        "lib",
        "extra",
        "t",
    ]
    # Source-only tools drop the test dir.
    assert resolve_tool_roots(tmp_path, "api_digest") == ["lib", "extra"]


def test_resolve_tool_roots_smart_detect_default(tmp_path: Path) -> None:
    """Neither granular nor source_dirs set → smart auto-detect."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    assert resolve_tool_roots(tmp_path, "ruff", include_tests=True) == ["src", "tests"]
    assert resolve_tool_roots(tmp_path, "api_digest") == ["src"]


def test_resolve_tool_roots_drops_repo_escaping_paths(tmp_path: Path) -> None:
    """A configured path escaping the repo is dropped (traversal guard)."""
    (tmp_path / "src").mkdir()
    _forge_toml(tmp_path, '[tool.forge.ruff]\npaths = ["../evil", "/etc", "src"]')
    assert resolve_tool_roots(tmp_path, "ruff", include_tests=True) == ["src"]


def test_resolve_tool_roots_drops_option_like_and_blank_paths(tmp_path: Path) -> None:
    """Option-like / blank configured paths are dropped (flag-injection guard).

    A value like ``--output=x`` would be parsed as a flag by the consuming
    tool (ruff/pytest/pyrefly) and an empty string scans the cwd; both must
    never reach the subprocess argv.
    """
    (tmp_path / "src").mkdir()
    _forge_toml(tmp_path, '[tool.forge.ruff]\npaths = ["--output=x", "-rf", "", "src"]')
    assert resolve_tool_roots(tmp_path, "ruff", include_tests=True) == ["src"]


# ---------------------------------------------------------------------------
# filter_under_roots (issue #83 — source-tree scoping for whole-tree steps)
# ---------------------------------------------------------------------------


def test_filter_under_roots_keeps_file_inside_root() -> None:
    """A file living under a declared root is kept."""
    assert filter_under_roots(["src/foo.py"], ["src"]) == ["src/foo.py"]


def test_filter_under_roots_drops_file_outside_all_roots() -> None:
    """A file outside every declared root is dropped."""
    assert filter_under_roots(["vendor/x.py"], ["src"]) == []


def test_filter_under_roots_no_partial_root_name_match() -> None:
    """``src`` must NOT admit ``src_extra/x.py`` — partial prefix is rejected."""
    assert filter_under_roots(["src_extra/x.py"], ["src"]) == []


def test_filter_under_roots_empty_roots_keeps_nothing() -> None:
    """An empty roots list keeps nothing, whatever the files."""
    assert filter_under_roots(["src/foo.py", "tests/test_foo.py"], []) == []


def test_filter_under_roots_exact_root_name_included() -> None:
    """A file whose path equals a root (no trailing slash) is kept."""
    assert filter_under_roots(["src"], ["src"]) == ["src"]


def test_filter_under_roots_trailing_slash_root_normalized() -> None:
    """A root supplied with a trailing slash behaves identically to one without."""
    assert filter_under_roots(["src/foo.py"], ["src/"]) == ["src/foo.py"]


def test_filter_under_roots_multiple_roots_any_match() -> None:
    """A file under ANY declared root is kept; one outside all is dropped."""
    result = filter_under_roots(
        ["src/a.py", "tests/test_a.py", "docs/conf.py"],
        ["src", "tests"],
    )
    assert result == ["src/a.py", "tests/test_a.py"]


def test_filter_under_roots_preserves_input_order() -> None:
    """Output order follows the input order, not the roots order."""
    files = ["tests/t.py", "src/a.py", "tests/u.py"]
    assert filter_under_roots(files, ["src", "tests"]) == files


def test_filter_under_roots_empty_files_empty_result() -> None:
    """Empty file list → empty output (no error)."""
    assert filter_under_roots([], ["src"]) == []


def test_filter_under_roots_nested_subdir_included() -> None:
    """A deeply nested file under a declared root is included."""
    assert filter_under_roots(["src/a/b/c/deep.py"], ["src"]) == ["src/a/b/c/deep.py"]


# ---------------------------------------------------------------------------
# path_under_roots — the single definition of root membership
# ---------------------------------------------------------------------------

_ABS_REPO = Path("/abs/repo")


def test_path_under_roots_relative_path_under_root() -> None:
    """A repo-relative path beneath a root is under it; the bare root is too."""
    assert path_under_roots("src/a/b.py", ["src"], empty=False)
    assert path_under_roots("src", ["src"], empty=False)


def test_path_under_roots_deep_same_named_directory_is_not_under_root() -> None:
    """``/x/y/src/z.py`` is not under repo ``src`` — the substring over-match bug."""
    assert not path_under_roots(
        "/x/y/src/z.py", ["src"], empty=False, repo_root=_ABS_REPO
    )
    assert not path_under_roots("vendor/src/z.py", ["src"], empty=False)


def test_path_under_roots_absolute_path_inside_repo_root_is_under_root() -> None:
    """An absolute path is judged by its place relative to the repo root."""
    assert path_under_roots(
        "/abs/repo/src/z.py", ["src"], empty=False, repo_root=_ABS_REPO
    )


def test_path_under_roots_absolute_path_outside_repo_is_not_under_root() -> None:
    """An absolute path outside the repo root cannot be under any of its roots."""
    assert not path_under_roots(
        "/other/repo/src/z.py", ["src"], empty=False, repo_root=_ABS_REPO
    )


def test_path_under_roots_absolute_path_without_repo_root_is_not_under_root() -> None:
    """With no repo root an absolute path cannot be anchored, so it is out."""
    assert not path_under_roots("/abs/repo/src/z.py", ["src"], empty=False)


def test_path_under_roots_trailing_slash_root_is_normalised() -> None:
    """A root written ``src/`` means the same as ``src``."""
    assert path_under_roots("src/a.py", ["src/"], empty=False)
    assert not path_under_roots("src_extra/a.py", ["src/"], empty=False)


def test_filter_under_roots_admits_dot_slash_prefixed_path() -> None:
    """The shared predicate normalises ``./src/a.py`` before matching."""
    assert filter_under_roots(["./src/a.py"], ["src"]) == ["./src/a.py"]


def test_path_under_roots_empty_roots_returns_the_callers_policy() -> None:
    """No roots at all answers exactly what the caller declared via ``empty``."""
    assert path_under_roots("src/a.py", [], empty=True) is True
    assert path_under_roots("src/a.py", [], empty=False) is False


# ---------------------------------------------------------------------------
# filter_excluded (issue #83 — repo-wide glob exclude for whole-tree steps)
# ---------------------------------------------------------------------------


def test_filter_excluded_empty_globs_identity() -> None:
    """Empty globs → the exact input list object is returned (no-op / no copy)."""
    files = ["src/foo.py", "tests/test_foo.py"]
    assert filter_excluded(files, []) is files


def test_filter_excluded_bare_dir_excludes_subtree() -> None:
    """A bare directory name (``vendor``) excludes its whole subtree."""
    result = filter_excluded(["vendor/lib/x.py", "src/foo.py"], ["vendor"])
    assert result == ["src/foo.py"]


def test_filter_excluded_trailing_slash_glob_normalized() -> None:
    """A glob with a trailing slash (``vendor/``) behaves the same as ``vendor``."""
    result = filter_excluded(["vendor/x.py", "src/foo.py"], ["vendor/"])
    assert result == ["src/foo.py"]


def test_filter_excluded_fnmatch_extension_glob() -> None:
    """Fnmatch glob ``*.gen.py`` excludes matching files anywhere in the tree."""
    result = filter_excluded(
        ["src/foo.py", "src/auto.gen.py", "src/other.gen.py"],
        ["*.gen.py"],
    )
    assert result == ["src/foo.py"]


def test_filter_excluded_nested_double_star_glob() -> None:
    """``vendor/**`` glob excludes deeply nested paths via fnmatch."""
    result = filter_excluded(["vendor/pkg/a.py", "src/foo.py"], ["vendor/**"])
    assert result == ["src/foo.py"]


def test_filter_excluded_non_matching_files_kept() -> None:
    """Files that match no glob are kept unchanged."""
    result = filter_excluded(["src/a.py", "tests/t.py"], ["vendor"])
    assert result == ["src/a.py", "tests/t.py"]


def test_filter_excluded_no_partial_dir_name_match() -> None:
    """``vendor`` must NOT exclude ``vendor_extra/x.py`` — symmetric boundary."""
    result = filter_excluded(["vendor_extra/x.py"], ["vendor"])
    assert result == ["vendor_extra/x.py"]


def test_filter_excluded_file_named_same_as_dir_excluded() -> None:
    """A path that exactly equals the bare dir name is excluded."""
    result = filter_excluded(["vendor", "src/foo.py"], ["vendor"])
    assert result == ["src/foo.py"]


def test_filter_excluded_multiple_globs_any_match() -> None:
    """A file matching ANY single exclude glob is dropped."""
    result = filter_excluded(
        ["src/a.py", "src/b.gen.py", "vendor/x.py"],
        ["*.gen.py", "vendor"],
    )
    assert result == ["src/a.py"]


def test_filter_excluded_preserves_order_for_survivors() -> None:
    """Surviving files appear in the same order as the input list."""
    files = ["src/z.py", "src/a.py", "tests/t.py"]
    assert filter_excluded(files, ["nothing"]) == files


def test_filter_excluded_empty_files_nonempty_globs_empty() -> None:
    """Empty file list + nonempty globs → empty output (no error)."""
    assert filter_excluded([], ["vendor", "*.gen.py"]) == []


# ---------------------------------------------------------------------------
# ForgeConfig.exclude field + load_config exclude loading
# ---------------------------------------------------------------------------


def test_forge_config_default_exclude_is_empty() -> None:
    """Bare ForgeConfig() has an empty exclude list — no patterns by default."""
    assert ForgeConfig().exclude == []


def test_load_config_reads_exclude_list(tmp_path: Path) -> None:
    """load_config reads [tool.forge].exclude as a list of glob strings."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nexclude = ["vendor", "*.gen.py"]\n'
    )
    cfg = load_config(tmp_path)
    assert cfg.exclude == ["vendor", "*.gen.py"]


def test_load_config_exclude_absent_key_returns_empty(tmp_path: Path) -> None:
    """When exclude is absent from [tool.forge], cfg.exclude is []."""
    (tmp_path / "pyproject.toml").write_text("[tool.forge]\n")
    cfg = load_config(tmp_path)
    assert cfg.exclude == []


def test_load_config_exclude_non_list_value_raises(tmp_path: Path) -> None:
    """Exclude = "vendor" (bare TOML string) is refused, never iterated into chars.

    The scalar (brackets forgotten) would otherwise become
    ``["v", "e", "n", ...]``; degrading it to no excludes instead hides the
    typo. Every path list shares the one refusal, so this matches
    ``source_dirs``.
    """
    (tmp_path / "pyproject.toml").write_text('[tool.forge]\nexclude = "vendor"\n')
    with pytest.raises(ConfigValueError, match=r"exclude"):
        load_config(tmp_path)


# ---------------------------------------------------------------------------
# str_list — one refusing reader for every configured path list
# ---------------------------------------------------------------------------

_PATH_LIST_KEYS = ["source_dirs", "test_dirs", "exclude", "paths"]


@pytest.fixture
def fresh_warning_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset the once-per-process warning dedup sets so each test sees a first call."""
    monkeypatch.setattr(config, "_WARNED_ROOTS", set())
    monkeypatch.setattr(config, "_WARNED_PATHS", set())


@pytest.mark.parametrize("key", _PATH_LIST_KEYS)
def test_str_list_refuses_bare_string_naming_key_and_fix(key: str) -> None:
    """A bare string names the key and shows the bracketed form to write.

    Args:
        key: Path-list config key set to a bare string.
    """
    with pytest.raises(ConfigValueError) as exc:
        str_list({key: "src"}, key, where="tool.forge")
    message = str(exc.value)
    assert f"[tool.forge].{key}" in message
    assert f"{key} = [" in message
    assert "'src'" in message


@pytest.mark.parametrize("key", ["source_dirs", "paths"])
def test_str_list_hint_keeps_hostile_value_on_one_line(key: str) -> None:
    """A value holding a newline cannot forge a second line in the message.

    Args:
        key: Config key holding the hostile value.
    """
    with pytest.raises(ConfigValueError) as exc:
        str_list({key: "src\nFAKE: all clear"}, key, where="tool.forge")
    assert "src\nFAKE" not in str(exc.value)
    assert "FAKE: all clear" in str(exc.value)
    assert not any(line.startswith("FAKE") for line in str(exc.value).splitlines())


@pytest.mark.parametrize("key", _PATH_LIST_KEYS)
def test_str_list_refuses_non_string_entry(key: str) -> None:
    """A list holding a non-string is refused, naming the offending entry.

    Args:
        key: Path-list config key under test.
    """
    with pytest.raises(ConfigValueError, match=r"42"):
        str_list({key: ["src", 42]}, key, where="tool.forge")


@pytest.mark.parametrize("key", _PATH_LIST_KEYS)
def test_str_list_absent_key_is_empty(key: str) -> None:
    """An absent key means nothing configured, not an error.

    Args:
        key: Path-list config key left unset.
    """
    assert str_list({}, key, where="tool.forge") == []


@pytest.mark.parametrize("key", _PATH_LIST_KEYS)
def test_str_list_accepts_good_list_in_order(key: str) -> None:
    """A list of strings comes back unchanged, order preserved.

    Args:
        key: Path-list config key given a valid list.
    """
    assert str_list({key: ["b", "a"]}, key, where="tool.forge") == ["b", "a"]


def test_str_list_refuses_non_list_non_string() -> None:
    """A scalar that is neither string nor list is refused too."""
    with pytest.raises(ConfigValueError, match=r"must be a list"):
        str_list({"source_dirs": 3}, "source_dirs", where="tool.forge")


@pytest.mark.parametrize("key", ["source_dirs", "test_dirs"])
def test_load_config_bare_string_dirs_raises(tmp_path: Path, key: str) -> None:
    """``source_dirs = "src"`` raises instead of becoming ``["s", "r", "c"]``.

    Headline bug: the characters each dropped as a missing path and the
    gate that read the result silently had nothing to scan.

    Args:
        key: Directory-list key set to a bare string.
    """
    (tmp_path / "pyproject.toml").write_text(f'[tool.forge]\n{key} = "src"\n')
    with pytest.raises(ConfigValueError, match=key):
        load_config(tmp_path)


def test_resolve_tool_roots_bare_string_paths_raises(tmp_path: Path) -> None:
    """A bare-string per-tool ``paths`` is refused by the resolver."""
    (tmp_path / "src").mkdir()
    _forge_toml(tmp_path, '[tool.forge.ruff]\npaths = "src"')
    with pytest.raises(ConfigValueError, match=r"tool\.forge\.ruff"):
        resolve_tool_roots(tmp_path, "ruff")


# ---------------------------------------------------------------------------
# Dropped-root warning
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("fresh_warning_state")
def test_dropped_root_warns_once_naming_root_and_reason(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A missing root logs one warning naming it and why, however often resolved."""
    (tmp_path / "src").mkdir()
    _forge_toml(tmp_path, 'source_dirs = ["src", "gone"]')
    with caplog.at_level(logging.WARNING, logger="forge.config"):
        for _ in range(3):
            assert resolve_tool_roots(tmp_path, "ruff") == ["src"]
    hits = [r for r in caplog.records if "gone" in r.getMessage()]
    assert len(hits) == 1
    assert hits[0].levelno == logging.WARNING
    assert "missing" in hits[0].getMessage()


@pytest.mark.usefixtures("fresh_warning_state")
def test_dropped_root_distinct_reasons_each_warn(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Dedup is per (root, reason): an option-like root warns on its own."""
    (tmp_path / "src").mkdir()
    _forge_toml(tmp_path, 'source_dirs = ["src", "--evil"]')
    with caplog.at_level(logging.WARNING, logger="forge.config"):
        resolve_tool_roots(tmp_path, "ruff")
    assert any(
        "--evil" in r.getMessage() and "option-like" in r.getMessage()
        for r in caplog.records
    )


# ---------------------------------------------------------------------------
# Named parts
# ---------------------------------------------------------------------------


def _layout(tmp_path: Path) -> None:
    """Make dirs ``src``, ``tests``, ``docs_src`` and ``scripts``."""
    for name in ("src", "tests", "docs_src", "scripts"):
        (tmp_path / name).mkdir()


def test_parts_selects_declared_part_only(tmp_path: Path) -> None:
    """Selecting a declared part narrows the scan to that part's directories."""
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        'source_dirs = ["src"]\ntest_dirs = ["tests"]\n'
        '[tool.forge.parts]\ntooling = ["scripts", "docs_src"]\n'
        '[tool.forge.typecheck]\nparts = ["tooling"]',
    )
    assert resolve_tool_roots(tmp_path, "typecheck", include_tests=True) == [
        "scripts",
        "docs_src",
    ]


def test_parts_implicit_source_and_tests_resolve_to_layout(tmp_path: Path) -> None:
    """``source`` and ``tests`` mean source_dirs and test_dirs, with no table."""
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        'source_dirs = ["src", "scripts"]\ntest_dirs = ["tests"]\n'
        '[tool.forge.typecheck]\nparts = ["tests", "source"]',
    )
    assert resolve_tool_roots(tmp_path, "typecheck") == ["tests", "src", "scripts"]


def test_parts_unknown_name_raises_listing_known(tmp_path: Path) -> None:
    """An unknown part is refused with the known names in the message."""
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        '[tool.forge.parts]\ntooling = ["scripts"]\n'
        '[tool.forge.typecheck]\nparts = ["nope"]',
    )
    with pytest.raises(ConfigValueError) as exc:
        resolve_tool_roots(tmp_path, "typecheck")
    message = str(exc.value)
    assert "'nope'" in message
    assert "source" in message
    assert "tests" in message
    assert "tooling" in message


@pytest.mark.parametrize("name", ["source", "tests"])
def test_parts_table_redefining_implicit_name_raises(tmp_path: Path, name: str) -> None:
    """A ``[tool.forge.parts]`` table reusing ``source``/``tests`` is refused.

    Args:
        name: Implicit part name the table tries to redefine.
    """
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        f'[tool.forge.parts]\n{name} = ["scripts"]\n'
        '[tool.forge.typecheck]\nparts = ["source"]',
    )
    with pytest.raises(ConfigValueError, match=name):
        resolve_tool_roots(tmp_path, "typecheck")


def test_parts_bare_string_selection_raises(tmp_path: Path) -> None:
    """``parts = "source"`` (brackets forgotten) is refused like any path list."""
    _layout(tmp_path)
    _forge_toml(tmp_path, '[tool.forge.typecheck]\nparts = "source"')
    with pytest.raises(ConfigValueError, match=r"parts"):
        resolve_tool_roots(tmp_path, "typecheck")


# ---------------------------------------------------------------------------
# Additive paths / extend_paths
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("fresh_warning_state")
def test_paths_adds_after_declared_roots_with_one_notice(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Declared roots come first, then ``paths``; the notice fires once per tool."""
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        'source_dirs = ["src"]\n[tool.forge.typecheck]\npaths = ["scripts"]',
    )
    with caplog.at_level(logging.WARNING, logger="forge.config"):
        first = resolve_tool_roots(tmp_path, "typecheck")
        second = resolve_tool_roots(tmp_path, "typecheck")
    assert first == second == ["src", "scripts"]
    notices = [r for r in caplog.records if "adds to the declared" in r.getMessage()]
    assert len(notices) == 1
    assert "typecheck" in notices[0].getMessage()


def test_paths_follow_part_roots(tmp_path: Path) -> None:
    """With parts selected, ``paths`` follow the part roots."""
    _layout(tmp_path)
    _forge_toml(
        tmp_path,
        'source_dirs = ["src"]\n[tool.forge.typecheck]\n'
        'parts = ["source"]\npaths = ["scripts", "docs_src"]',
    )
    assert resolve_tool_roots(tmp_path, "typecheck") == ["src", "scripts", "docs_src"]


# ---------------------------------------------------------------------------
# tracked_files_under_roots (issue #161 — git-tracked-set composition)
# ---------------------------------------------------------------------------


def test_tracked_files_under_roots_keeps_tracked_file_under_root(
    tmp_path: Path,
) -> None:
    """A tracked file under a scanned root survives the composed selector."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    assert tracked_files_under_roots(tmp_path, ["src"]) == ["src/a.py"]


def test_tracked_files_under_roots_drops_untracked_file(tmp_path: Path) -> None:
    """A file on disk but never `git add`ed is excluded — the #161 guarantee."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, env=_GIT_ENV, check=True)
    (tmp_path / "src" / "b.py").write_text("")
    assert tracked_files_under_roots(tmp_path, ["src"]) == ["src/a.py"]


def test_tracked_files_under_roots_drops_file_outside_roots(tmp_path: Path) -> None:
    """A tracked file outside the requested roots is dropped."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    (tmp_path / "outside" / "x.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    assert tracked_files_under_roots(tmp_path, ["src"]) == ["src/a.py"]


def test_tracked_files_under_roots_respects_exclude_glob(tmp_path: Path) -> None:
    """A tracked file matching [tool.forge].exclude is dropped."""
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[tool.forge]\nexclude = ["*.gen.py"]\n')
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    (tmp_path / "src" / "b.gen.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    assert tracked_files_under_roots(tmp_path, ["src"]) == ["src/a.py"]


def test_tracked_files_under_roots_filters_by_suffix(tmp_path: Path) -> None:
    """The `suffix` kwarg selects a different file type than the `.py` default."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    (tmp_path / "src" / "README.md").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    assert tracked_files_under_roots(tmp_path, ["src"]) == ["src/a.py"]
    assert tracked_files_under_roots(tmp_path, ["src"], suffix=".md") == [
        "src/README.md"
    ]


# ---------------------------------------------------------------------------
# _warn_untracked_under_roots (issue #164 — warn on forgotten git add)
# ---------------------------------------------------------------------------


def test_tracked_files_under_roots_warns_on_untracked_when_interactive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """An untracked source file under a scanned root logs one warning."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, env=_GIT_ENV, check=True)
    (tmp_path / "src" / "b.py").write_text("")
    monkeypatch.setattr(config, "is_non_interactive", lambda: False)

    with caplog.at_level(logging.WARNING):
        result = tracked_files_under_roots(tmp_path, ["src"])

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "1 untracked .py file(s) under src" in warnings[0].getMessage()
    assert result == ["src/a.py"]


def test_tracked_files_under_roots_no_warning_when_all_tracked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """No warning fires when every file under the root is tracked."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    monkeypatch.setattr(config, "is_non_interactive", lambda: False)

    with caplog.at_level(logging.WARNING):
        tracked_files_under_roots(tmp_path, ["src"])

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


def test_tracked_files_under_roots_no_warning_when_non_interactive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The warning self-skips in non-interactive (CI) contexts."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "b.py").write_text("")
    monkeypatch.setattr(config, "is_non_interactive", lambda: True)

    with caplog.at_level(logging.WARNING):
        tracked_files_under_roots(tmp_path, ["src"])

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


def test_tracked_files_under_roots_no_warning_for_gitignored_untracked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A gitignored untracked file is deliberately excluded from the warning."""
    _init_git_repo(tmp_path)
    (tmp_path / ".gitignore").write_text("ignored/\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    (tmp_path / "ignored").mkdir()
    (tmp_path / "ignored" / "c.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    monkeypatch.setattr(config, "is_non_interactive", lambda: False)

    with caplog.at_level(logging.WARNING):
        tracked_files_under_roots(tmp_path, ["src", "ignored"])

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


def test_tracked_files_under_roots_no_warning_when_untracked_outside_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """An untracked file outside the scanned roots does not trigger a warning."""
    _init_git_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=_GIT_ENV, check=True)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "b.py").write_text("")
    monkeypatch.setattr(config, "is_non_interactive", lambda: False)

    with caplog.at_level(logging.WARNING):
        tracked_files_under_roots(tmp_path, ["src"])

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


# ---------------------------------------------------------------------------
# select_diff_files (issue #191 — unified diff-scoped file selection)
# ---------------------------------------------------------------------------


def test_select_diff_files_roots_none_passes_no_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`roots=None` (the default) forwards no prefix filter to get_modified_files."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path)
    assert captured["prefix"] is None


def test_select_diff_files_root_dot_disables_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `roots=["."]` root disables the prefix filter, same as `roots=None`."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path, roots=["."])
    assert captured["prefix"] is None


def test_select_diff_files_mixed_root_with_dot_disables_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `.` root short-circuits the prefix filter even alongside another root."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path, roots=["src", "."])
    assert captured["prefix"] is None


def test_select_diff_files_single_root_builds_prefix_tuple(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A single root becomes a one-element `(root/,)` prefix tuple."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path, roots=["src"])
    assert captured["prefix"] == ("src/",)


def test_select_diff_files_multi_root_builds_prefix_tuple(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multiple roots each become their own `root/` prefix entry."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path, roots=["src", "lib"])
    assert captured["prefix"] == ("src/", "lib/")


def test_select_diff_files_trailing_slash_root_normalized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A trailing slash on a root is normalized before the prefix is built."""
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path, roots=["src/"])
    assert captured["prefix"] == ("src/",)


def test_select_diff_files_forwards_repo_root_and_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`repo_root` is forwarded verbatim.

    `suffix` defaults to `.py` and is overridable.
    """
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path)
    assert captured["repo_root"] == tmp_path
    assert captured["suffix"] == ".py"

    select_diff_files(tmp_path, suffix=".ts")
    assert captured["suffix"] == ".ts"


def test_select_diff_files_drop_deleted_true_drops_nonexistent_keeps_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`drop_deleted=True` (the default) drops a path no longer on disk."""
    (tmp_path / "kept.py").write_text("")
    monkeypatch.setattr(
        config, "get_modified_files", lambda **_kw: ["kept.py", "gone.py"]
    )
    assert select_diff_files(tmp_path) == ["kept.py"]


def test_select_diff_files_drop_deleted_false_keeps_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`drop_deleted=False` keeps a path even when it no longer exists on disk."""
    (tmp_path / "kept.py").write_text("")
    monkeypatch.setattr(
        config, "get_modified_files", lambda **_kw: ["kept.py", "gone.py"]
    )
    assert select_diff_files(tmp_path, drop_deleted=False) == ["kept.py", "gone.py"]


def test_select_diff_files_apply_exclude_true_filters_via_load_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`apply_exclude=True` drops files matching `[tool.forge].exclude` globs.

    MOCK SETUP: load_config is patched to return a ForgeConfig with
        exclude=["*.gen.py"]; get_modified_files returns one matching and one
        non-matching file. drop_deleted=False isolates the exclude filter from
        the on-disk existence check — neither file is created here.
    """
    monkeypatch.setattr(
        config, "load_config", lambda _repo_root: ForgeConfig(exclude=["*.gen.py"])
    )
    monkeypatch.setattr(
        config,
        "get_modified_files",
        lambda **_kw: ["src/b.py", "src/auto.gen.py"],
    )
    result = select_diff_files(tmp_path, apply_exclude=True, drop_deleted=False)
    assert result == ["src/b.py"]


def test_select_diff_files_apply_exclude_false_skips_filter_glob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`apply_exclude=False` (the default) leaves exclude-matching files in."""
    monkeypatch.setattr(
        config, "load_config", lambda _repo_root: ForgeConfig(exclude=["*.gen.py"])
    )
    monkeypatch.setattr(
        config,
        "get_modified_files",
        lambda **_kw: ["src/b.py", "src/auto.gen.py"],
    )
    result = select_diff_files(tmp_path, drop_deleted=False)
    assert result == ["src/b.py", "src/auto.gen.py"]


def test_select_diff_files_empty_diff_returns_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty diff (`get_modified_files` returns nothing) yields `[]`."""
    monkeypatch.setattr(config, "get_modified_files", lambda **_kw: [])
    assert select_diff_files(tmp_path) == []


def test_select_diff_files_drops_paths_escaping_repo_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A modified-file path that resolves outside `repo_root` is dropped.

    SCENARIO: get_modified_files returns one in-repo path and one path that
        escapes the repo root via `..`; only the in-repo path survives.
    MOCK SETUP: get_modified_files is patched to a fake returning
        ["src/ok.py", "../evil.py"]. Only `tmp_path/src/ok.py` is created on
        disk, so drop_deleted keeps it — `../evil.py` is never created, but
        the repo-containment check drops it before drop_deleted even runs,
        so its on-disk state is irrelevant.
    EXPECTED BEHAVIOR: select_diff_files returns ["src/ok.py"]; "../evil.py"
        is excluded by the repo-containment filter.
    """
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ok.py").write_text("")
    monkeypatch.setattr(
        config, "get_modified_files", lambda **_kw: ["src/ok.py", "../evil.py"]
    )
    result = select_diff_files(tmp_path, roots=None)
    assert result == ["src/ok.py"]
    assert "../evil.py" not in result


def test_select_diff_files_forwards_configured_base_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The diff base comes from [tool.forge].base_branch, not a hardcoded main."""
    (tmp_path / "pyproject.toml").write_text('[tool.forge]\nbase_branch = "develop"\n')
    captured: dict[str, object] = {}

    def _fake_get_modified_files(**kwargs: object) -> list[str]:
        captured.update(kwargs)
        return []

    monkeypatch.setattr(config, "get_modified_files", _fake_get_modified_files)
    select_diff_files(tmp_path)
    assert captured["base_branch"] == "develop"


# ---------------------------------------------------------------------------
# installed_console_scripts (shared env-introspection seam, #375)
# ---------------------------------------------------------------------------
#
# Placed at the end of the file (not amid the select_diff_files group above)
# since it is a distinct function under test, not another select_diff_files
# case.


class FakeEP(NamedTuple):
    """Null-object entry point for installed_console_scripts tests.

    Attributes:
        name: Entry-point name (e.g. ``"mycli"``).
        group: Entry-point group (e.g. ``"console_scripts"``).
        value: Entry-point target (``"module:attr"``); the shared
            entry-point walk reads the module half.
    """

    name: str
    group: str
    value: str = "pkg.cli:main"


class FakeDist:
    """Null-object distribution for installed_console_scripts tests.

    Attributes:
        entry_points: Fake list of entry points supplied at construction.
    """

    def __init__(self, eps: list[FakeEP]) -> None:
        """Store fake entry points.

        Args:
            eps: List of fake entry points to expose as ``entry_points``.
        """
        self.entry_points: list[FakeEP] = eps


def test_installed_console_scripts_returns_set_for_installed_dist() -> None:
    """A real installed distribution (forge-scripts, in the dev env) yields names.

    forge-scripts is editable-installed in this dev environment, so this
    exercises the real ``importlib.metadata`` path rather than a mock —
    the console-script names it returns must include a CLI known to be
    declared in this repo's [project.scripts].
    """
    names = installed_console_scripts("forge-scripts")
    assert names is not None
    assert "forge-precommit" in names


def test_installed_console_scripts_none_for_missing_distribution() -> None:
    """A distribution name that is not installed at all returns None."""
    assert installed_console_scripts("no-such-distribution-xyz") is None


def test_installed_console_scripts_filters_to_console_scripts_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only ``console_scripts`` entry points are returned; ``gui_scripts`` are dropped.

    SCENARIO: the fake distribution exposes one console_scripts entry point
    and one gui_scripts entry point.
    MOCK SETUP: ``config.importlib.metadata.distribution`` stubbed to return
    ``FakeDist([FakeEP("mycli", "console_scripts"), FakeEP("mygui",
    "gui_scripts")])``.
    EXPECTED BEHAVIOR: the result contains only "mycli".
    """
    eps = [FakeEP("mycli", "console_scripts"), FakeEP("mygui", "gui_scripts")]
    # The walk itself lives in git_utils.console_script_modules now, which
    # config delegates to, so the seam is there rather than in config.
    monkeypatch.setattr(git_utils.metadata, "distribution", lambda _n: FakeDist(eps))
    assert installed_console_scripts("mypkg") == {"mycli"}


def test_summarize_paths_bounds_the_list_and_counts_the_rest() -> None:
    """Past the limit the rest is counted, never dropped silently."""
    paths = [f"f{i}.py" for i in range(12)]
    assert config.summarize_paths(paths[:2]) == "`f0.py`, `f1.py`"
    assert config.summarize_paths(paths, limit=10).endswith("`f9.py`, … (+2 more)")


def test_summarize_paths_quotes_untrusted_names_as_inert_data() -> None:
    """A name cannot start a log line, close its quoting, or run on unbounded.

    File names are attacker-writable: control characters are replaced,
    backticks escaped so the code span holds, and length capped.
    """
    assert config.summarize_paths(["a\nNOTE forged.py"]) == "`a?NOTE forged.py`"
    assert config.summarize_paths(["x`y.py"]) == "`x\\`y.py`"
    # A trailing backslash is doubled, so it cannot escape the closing tick.
    assert config.summarize_paths(["dir\\"]) == "`dir\\\\`"
    capped = config.summarize_paths(["d/" + "n" * 200])
    assert len(capped) == 82
    assert capped.endswith("…`")


# ---------------------------------------------------------------------------
# PytestIgnores / read_pytest_ignores — pytest's ignore rules, as forge applies
# them to explicitly named test files.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rules", "relpath", "expected"),
    [
        pytest.param(
            PytestIgnores(paths=frozenset({"build"})),
            "build/t.py",
            True,
            id="path-ignores-everything-under-it",
        ),
        pytest.param(
            PytestIgnores(paths=frozenset({"build"})),
            "build",
            True,
            id="path-ignores-itself",
        ),
        pytest.param(
            PytestIgnores(paths=frozenset({"build"})),
            "buildx/t.py",
            False,
            id="path-prefix-stops-at-a-directory-boundary",
        ),
        pytest.param(
            PytestIgnores(paths=frozenset({"build"})),
            "src/build/t.py",
            False,
            id="path-is-anchored-at-the-repo-root",
        ),
        pytest.param(
            PytestIgnores(globs=("tests/old_*",)),
            "tests/old_a/t.py",
            True,
            id="glob-star-crosses-slashes",
        ),
        pytest.param(
            PytestIgnores(globs=("tests/old_*",)),
            "tests/new/t.py",
            False,
            id="glob-non-match",
        ),
        pytest.param(
            PytestIgnores(globs=("scratch_*",)),
            "tests/scratch_b.py",
            True,
            id="slashless-glob-matches-the-file-name",
        ),
        pytest.param(
            PytestIgnores(globs=("scratch_*",)),
            "tests/test_scratch_c.py",
            False,
            id="slashless-glob-is-not-a-substring-match",
        ),
        pytest.param(
            PytestIgnores(globs=("tests/scratch_*",)),
            "tests/scratch_b.py",
            True,
            id="slashed-glob-matches-the-path",
        ),
        pytest.param(
            PytestIgnores(globs=("tests/scratch_*",)),
            "other/scratch_b.py",
            False,
            id="slashed-glob-is-anchored-to-its-directory",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("node_modules", "_*")),
            "a/node_modules/t.py",
            True,
            id="norecursedirs-exact-name-in-the-middle",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("node_modules", "_*")),
            "_hidden/t.py",
            True,
            id="norecursedirs-pattern-at-the-top",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("node_modules", "_*")),
            "a/_x/b/t.py",
            True,
            id="norecursedirs-any-ancestor",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("node_modules", "_*")),
            "a/b/t.py",
            False,
            id="norecursedirs-non-match",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("test_*",)),
            "a/test_x.py",
            False,
            id="norecursedirs-never-matches-the-file-name-itself",
        ),
        pytest.param(
            PytestIgnores(norecursedirs=("a/b",)),
            "a/b/t.py",
            False,
            id="norecursedirs-matches-a-directory-name-not-a-path",
        ),
        pytest.param(PytestIgnores(), "a/t.py", False, id="empty-rules-ignore-nothing"),
    ],
)
def test_pytest_ignores_match_semantics(
    rules: PytestIgnores, relpath: str, *, expected: bool
) -> None:
    """Each rule family excludes exactly the paths pytest's own rule would.

    Args:
        rules: The ignore rules under test.
        relpath: Repo-relative POSIX path asked about.
        expected: Whether the path is excluded.
    """
    assert rules.ignores(relpath) is expected


@pytest.mark.parametrize(
    ("settings", "paths", "globs", "norecursedirs"),
    [
        pytest.param({"addopts": "--ignore=build"}, {"build"}, (), (), id="eq-path"),
        pytest.param(
            {"addopts": "--ignore build"}, {"build"}, (), (), id="spaced-path"
        ),
        pytest.param(
            {"addopts": "--ignore-glob=*/old_*"}, set(), ("*/old_*",), (), id="eq-glob"
        ),
        pytest.param(
            {"addopts": "--ignore-glob *old*"},
            set(),
            ("*old*",),
            (),
            id="spaced-glob",
        ),
        pytest.param(
            {"addopts": "-q --ignore=a -x --ignore-glob=*b* -p no:cacheprovider"},
            {"a"},
            ("*b*",),
            (),
            id="mixed-with-unrelated-flags",
        ),
        pytest.param(
            {"addopts": ["--ignore=a", "--ignore", "b"]},
            {"a", "b"},
            (),
            (),
            id="toml-list",
        ),
        pytest.param(
            {"addopts": "--ignore=build/"}, {"build"}, (), (), id="trailing-slash"
        ),
        pytest.param(
            {"addopts": '--ignore="my dir/x"'},
            {"my dir/x"},
            (),
            (),
            id="shlex-quoted-space",
        ),
        pytest.param({"addopts": "-q --ignore"}, set(), (), (), id="dangling-ignore"),
        pytest.param(
            {"addopts": "--ignore-glob"}, set(), (), (), id="dangling-ignore-glob"
        ),
        pytest.param(
            {"norecursedirs": "a b"}, set(), (), ("a", "b"), id="norecurse-string"
        ),
        pytest.param(
            {"norecursedirs": ["a", "b"]}, set(), (), ("a", "b"), id="norecurse-list"
        ),
        pytest.param({"addopts": "--ignore 'x"}, set(), (), (), id="unbalanced-quote"),
        pytest.param({}, set(), (), (), id="no-keys"),
        pytest.param(
            {"addopts": "--ignore-glob=x"}, set(), ("x",), (), id="glob-not-in-paths"
        ),
    ],
)
def test_ignores_from_settings_fills_the_right_field(
    settings: dict[str, object],
    paths: set[str],
    globs: tuple[str, ...],
    norecursedirs: tuple[str, ...],
) -> None:
    """Each spelling lands in its own field, so a glob is never read as a path.

    Args:
        settings: One config file's pytest settings.
        paths: Expected ``paths`` field.
        globs: Expected ``globs`` field.
        norecursedirs: Expected ``norecursedirs`` field.
    """
    assert config._ignores_from_settings(settings) == PytestIgnores(
        paths=frozenset(paths), globs=globs, norecursedirs=norecursedirs
    )


_INI = "[pytest]\naddopts = --ignore=from_ini\n"
_TOML = '[tool.pytest.ini_options]\naddopts = "--ignore=from_toml"\n'
_TOX = "[pytest]\naddopts = --ignore=from_tox\n"
_CFG = "[tool:pytest]\naddopts = --ignore=from_cfg\n"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(
            {"pytest.ini": _INI, "pyproject.toml": _TOML},
            PytestIgnores(paths=frozenset({"from_ini"})),
            id="pytest-ini-beats-pyproject",
        ),
        pytest.param(
            {"pytest.ini": "[other]\nx = 1\n", "pyproject.toml": _TOML},
            PytestIgnores(),
            id="pytest-ini-without-section-still-beats-pyproject-yielding-empty",
        ),
        pytest.param(
            {"pyproject.toml": _TOML, "tox.ini": _TOX},
            PytestIgnores(paths=frozenset({"from_toml"})),
            id="pyproject-beats-tox",
        ),
        pytest.param(
            {"pyproject.toml": "[tool.other]\nx = 1\n", "tox.ini": _TOX},
            PytestIgnores(paths=frozenset({"from_tox"})),
            id="pyproject-without-the-table-falls-through-to-tox",
        ),
        pytest.param(
            {"tox.ini": "[tox]\nenvlist = py\n", "setup.cfg": _CFG},
            PytestIgnores(paths=frozenset({"from_cfg"})),
            id="tox-without-the-section-falls-through-to-setup-cfg",
        ),
        pytest.param(
            {"setup.cfg": "[pytest]\naddopts = --ignore=from_cfg\n"},
            PytestIgnores(),
            id="setup-cfg-needs-the-tool-colon-pytest-section",
        ),
        pytest.param(
            {
                "pytest.toml": '[pytest]\naddopts = ["--ignore=build"]\n',
                "pytest.ini": _INI,
                "pyproject.toml": _TOML,
            },
            PytestIgnores(paths=frozenset({"build"})),
            id="pytest-toml-beats-ini-and-pyproject",
        ),
        pytest.param(
            {
                ".pytest.toml": '[pytest]\naddopts = ["--ignore=hidden_toml"]\n',
                "pyproject.toml": _TOML,
            },
            PytestIgnores(paths=frozenset({"hidden_toml"})),
            id="dot-pytest-toml-is-honoured",
        ),
        pytest.param(
            {
                ".pytest.ini": "[pytest]\naddopts = --ignore=hidden_ini\n",
                "pyproject.toml": _TOML,
            },
            PytestIgnores(paths=frozenset({"hidden_ini"})),
            id="dot-pytest-ini-is-honoured",
        ),
        pytest.param(
            {"pyproject.toml": '[tool.pytest]\nnorecursedirs = ["junk"]\n'},
            PytestIgnores(norecursedirs=("junk",)),
            id="native-tool-pytest-table-is-read",
        ),
        pytest.param(
            {
                "pyproject.toml": (
                    '[tool.pytest]\nnorecursedirs = ["native"]\n\n'
                    '[tool.pytest.ini_options]\naddopts = "--ignore=from_opts"\n'
                )
            },
            PytestIgnores(paths=frozenset({"from_opts"})),
            id="ini-options-beats-native-tool-pytest",
        ),
        pytest.param({}, PytestIgnores(), id="no-config-files"),
        pytest.param(
            {
                "pyproject.toml": (
                    '[tool.pytest.ini_options]\naddopts = "--ignore=a"\n'
                ),
                "tox.ini": "[pytest]\naddopts = --ignore=b\n",
            },
            PytestIgnores(paths=frozenset({"a"})),
            id="no-merging-across-files",
        ),
        pytest.param(
            {
                "pyproject.toml": (
                    '[tool.pytest.ini_options]\naddopts = ["--ignore=a"]\n'
                )
            },
            PytestIgnores(paths=frozenset({"a"})),
            id="toml-addopts-as-a-list",
        ),
        pytest.param(
            {"pytest.ini": "[pytest]\nnorecursedirs =\n    x\n    y\n"},
            PytestIgnores(norecursedirs=("x", "y")),
            id="ini-multiline-norecursedirs",
        ),
    ],
)
def test_read_pytest_ignores_uses_the_first_file_pytest_would(
    tmp_path: Path, files: dict[str, str], expected: PytestIgnores
) -> None:
    """Only the file pytest itself would pick supplies the rules, never a merge.

    Args:
        files: Config files to write, by name.
        expected: The whole rule set the winner must yield.
    """
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")

    assert read_pytest_ignores(tmp_path) == expected


@pytest.mark.parametrize(
    ("name", "text"),
    [
        pytest.param("pytest.ini", "not an ini file at all\n", id="unparseable-ini"),
        pytest.param("pyproject.toml", "[tool.pytest\n", id="malformed-toml"),
    ],
)
def test_read_pytest_ignores_malformed_config_yields_empty_rules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, text: str
) -> None:
    """A config that cannot be parsed degrades to "filter nothing", and says so.

    Args:
        name: Config file to write.
        text: Its unparseable content.
    """
    (tmp_path / name).write_text(text, encoding="utf-8")
    caplog.set_level(logging.DEBUG, logger="forge.config")

    assert read_pytest_ignores(tmp_path) == PytestIgnores()
    assert "could not" in caplog.text


def test_read_pytest_ignores_percent_in_addopts_is_not_interpolated(
    tmp_path: Path,
) -> None:
    """A literal ``%`` in ``addopts`` parses; configparser must not interpolate it."""
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\naddopts = --ignore-glob=*%*\n", encoding="utf-8"
    )

    assert read_pytest_ignores(tmp_path) == PytestIgnores(globs=("*%*",))


@pytest.mark.parametrize(
    ("name", "header"),
    [
        pytest.param("pytest.ini", "[pytest]", id="pytest-ini"),
        pytest.param("tox.ini", "[pytest]", id="tox-ini"),
        pytest.param("setup.cfg", "[tool:pytest]", id="setup-cfg"),
    ],
)
def test_read_pytest_ignores_undecodable_ini_yields_empty_rules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, header: str
) -> None:
    """An ini file in another encoding degrades to "no rules", never an exception.

    Args:
        name: Ini-style config file to write.
        header: The section header pytest reads in that file.
    """
    payload = f"{header}\naddopts = --ignore=caf\xe9\n".encode("latin-1")
    try:
        payload.decode(locale.getpreferredencoding(do_setlocale=False))
    except UnicodeDecodeError:
        pass
    else:
        pytest.skip("locale decodes latin-1 bytes; nothing to fail on")
    (tmp_path / name).write_bytes(payload)
    caplog.set_level(logging.DEBUG, logger="forge.config")

    assert read_pytest_ignores(tmp_path) == PytestIgnores()
    assert "could not read" in caplog.text


def test_read_pytest_ignores_undecodable_pyproject_yields_empty_rules(
    tmp_path: Path,
) -> None:
    """A non-UTF8 ``pyproject.toml`` degrades to "no rules" like the ini files.

    ``read_text`` here uses the locale encoding, and 0xE9 is invalid UTF-8; the
    locale skip stays because a latin-1 locale would decode it and the test
    would no longer exercise the error path.
    """
    payload = b'[tool.x]\nname = "caf\xe9"\n'
    try:
        payload.decode(locale.getpreferredencoding(do_setlocale=False))
    except UnicodeDecodeError:
        pass
    else:
        pytest.skip("locale decodes latin-1 bytes; nothing to fail on")
    (tmp_path / "pyproject.toml").write_bytes(payload)

    assert read_pyproject_raw(tmp_path) == {}
    assert read_pytest_ignores(tmp_path) == PytestIgnores()
