"""Tests for forge.design_anchors — what the code and the API digest say."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

import pytest

from forge.design_anchors import (
    build_source_index,
    defined_tests,
    digest_name_map,
    goal_line,
    is_anchored,
    module_symbols,
    moved_signatures,
    parse_digest,
    read_repo_file,
)
from forge.gen_api_digest import ModuleDigest, extract_symbols, render_digest


if TYPE_CHECKING:
    from pathlib import Path


# ---------------------------------------------------------------------------
# API digest
# ---------------------------------------------------------------------------


_DIGESTED_SOURCE = '''
def plain(a: int, *, b: str = "x") -> int:
    """Do a plain thing — with a dash."""

async def fetch(url: str) -> bytes: ...

def _helper() -> None:
    """Help."""

class Thing:
    """A thing."""

    def run(self, n: int) -> None:
        """Run it."""
'''


def _digest(module: str, source: str) -> str:
    """Render the API digest of one module with the real generator.

    Args:
        module: Dotted module name.
        source: Module source.

    Returns:
        Digest markdown.
    """
    return render_digest([ModuleDigest(module, "", extract_symbols(ast.parse(source)))])


def test_parse_digest_reads_what_the_generator_renders() -> None:
    """Round trip through the real generator, so a format change is caught."""
    assert parse_digest(_digest("pkg.mod", _DIGESTED_SOURCE)) == {
        "pkg.mod.plain": "plain(a: int, *, b: str = 'x') -> int",
        "pkg.mod.fetch": "async fetch(url: str) -> bytes",
        "pkg.mod._helper": "_helper() -> None",
        "pkg.mod.Thing": "class Thing",
        "pkg.mod.Thing.run": "run(self, n: int) -> None",
    }


def test_reworded_summary_is_not_a_moved_signature() -> None:
    """A docstring edit changes the digest but moves no signature."""
    before = _digest("pkg.mod", _DIGESTED_SOURCE)
    after = _digest(
        "pkg.mod",
        _DIGESTED_SOURCE.replace("Help.", "Assist.").replace("Run it.", "Go."),
    )

    assert before != after
    assert moved_signatures(parse_digest(before), parse_digest(after)) == set()


def test_moved_signatures_ignores_added_and_removed() -> None:
    """Only a name on both sides can have moved."""
    before = {"m.kept": "kept()", "m.moved": "moved()", "m.gone": "gone()"}
    after = {"m.kept": "kept()", "m.moved": "moved(a)", "m.new": "new()"}

    assert moved_signatures(before, after) == {"m.moved"}


@pytest.mark.parametrize(
    ("path", "digest_name", "module"),
    [
        ("src/pkg/mod.py", "pkg.mod", "pkg.mod"),
        ("lib/pkg/mod.py", "lib.pkg.mod", "pkg.mod"),
        ("src/pkg/__init__.py", "pkg", "pkg"),
    ],
)
def test_digest_names_map_to_import_names(
    path: str, digest_name: str, module: str
) -> None:
    """Digest entries come out under the name the import graph uses.

    Args:
        path: Repo-relative module path.
        digest_name: Module name the digest prints for it.
        module: Import-graph module name.
    """
    names = digest_name_map({module: path})
    signatures = parse_digest(_digest(digest_name, "def f(): ..."), names)

    assert signatures == {f"{module}.f": "f()"}


@pytest.mark.parametrize(
    ("name", "anchored"),
    [("pkg.Foo", True), ("pkg.Foo.run", True), ("pkg.FooBar", False)],
)
def test_is_anchored_stops_at_dot(name: str, *, anchored: bool) -> None:
    """Anchoring a class covers its methods, not a longer sibling name.

    Args:
        name: Qualified name looked up.
        anchored: Whether ``pkg.Foo`` anchors it.
    """
    assert is_anchored(name, ["pkg.Foo"]) is anchored


# ---------------------------------------------------------------------------
# Source index
# ---------------------------------------------------------------------------


def test_module_symbols_indexes_every_addressable_name() -> None:
    """Every name a dotted path can reach is indexed, and nothing else.

    ``registry`` is only imported: assigning to its attribute defines no
    name in this module, so a record anchoring ``m.registry`` is wrong.
    """
    source = """
from other import registry

LIMIT = 1
typed: int = 2
first, (second, third) = 1, (2, 3)
registry.attr = 1

if TYPE_CHECKING:
    Alias = int

try:
    import fast
except ImportError:
    fast = None

def func():
    local = 1

class Foo:
    field: int = 0
    def _private(self): ...
"""

    assert module_symbols("m", source) == {
        "m.LIMIT",
        "m.typed",
        "m.first",
        "m.second",
        "m.third",
        "m.Alias",
        "m.fast",
        "m.func",
        "m.Foo",
        "m.Foo.field",
        "m.Foo._private",
    }


def test_module_symbols_is_none_for_a_syntax_error() -> None:
    """Unparsable source is unknown, not empty."""
    assert module_symbols("m", "def broken(:\n") is None


@pytest.mark.parametrize(
    "source",
    [f"x = a{'.b' * 20_000}\n", f"x = {'-' * 10_000}1\n"],
    ids=["recursion-error", "memory-error"],
)
def test_source_nested_too_deeply_is_unparsable(source: str) -> None:
    """Source too deep for the parser reads as unparsable, never as a crash.

    CPython gives up on depth with either exception, depending on which of
    its stages runs out first.

    Args:
        source: Valid syntax nested beyond what ``ast.parse`` handles.
    """
    assert module_symbols("m", source) is None
    assert defined_tests(source) is None
    assert goal_line(source) == ""


def test_build_source_index_lists_unparsable(tmp_path: Path) -> None:
    """A broken module is listed, by a path relative to the given root.

    A ``lib/`` source root also proves module names drop the root while
    paths keep it.
    """
    (tmp_path / "pyproject.toml").write_text(
        '[tool.forge]\nsource_dirs = ["lib"]\n', encoding="utf-8"
    )
    package = tmp_path / "lib" / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "good.py").write_text("def f(): ...\n", encoding="utf-8")
    (package / "bad.py").write_text("def g(:\n", encoding="utf-8")

    index = build_source_index(tmp_path)

    assert index.unparsable == ("lib/app/bad.py",)
    assert index.modules["app.good"] == "lib/app/good.py"
    assert index.exists("app.good.f")
    assert index.exists("app.bad")
    assert not index.exists("app.bad.g")


def test_defined_tests() -> None:
    """Top-level tests and class methods count; nested functions do not."""
    source = """
def test_top():
    def test_nested(): ...

async def test_async(): ...

class TestGroup:
    def test_method(self): ...
"""

    assert defined_tests(source) == {"test_top", "test_async", "test_method"}
    assert defined_tests("def broken(:\n") is None


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (None, ""),
        ("def broken(:\n", ""),
        ("x = 1\n", ""),
        ('"""\nFirst line.\n\nMore.\n"""\n', "First line."),
    ],
    ids=["missing", "unparsable", "no-docstring", "multi-line"],
)
def test_goal_line(source: str | None, expected: str) -> None:
    """The goal is the first docstring line, or empty when there is none.

    Args:
        source: Module source, or None.
        expected: Goal line.
    """
    assert goal_line(source) == expected


def test_read_repo_file_refuses_escape(tmp_path: Path) -> None:
    """A path written in a document cannot reach outside the repository."""
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "secret.py"
    outside.write_text("secret", encoding="utf-8")
    (root / "inside.py").write_text("inside", encoding="utf-8")

    assert read_repo_file(root, "../secret.py") is None
    assert read_repo_file(root, str(outside)) is None
    assert read_repo_file(root, "inside.py") == "inside"
