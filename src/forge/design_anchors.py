"""Shared anchor model for the design-document checks: what the code says.

A design record points at the code: dotted symbol names, and signatures in
the committed API digest. This module answers the two questions those
pointers raise, each from the source that can answer it:

- **Existence** comes from an AST walk over the source roots. The API
  digest cannot answer it: it lists neither constants nor private methods.
- **Signature change** comes from the committed API digest, base revision
  against working tree. Its coverage is the digest's: a ``symbols`` entry
  may name a constant or a private method, and it is checked for existence,
  but a change to its signature goes undetected.

Tests are indexed the same way as sources — an AST walk over the referenced
file, no collection — so a test reference is checked without importing
anything.

The parsers and indexers take text; only the readers taking the repository
root touch the filesystem, so the logic is testable without a repository.
The document formats themselves live in :mod:`forge.design_documents`.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Final

from forge.audit.common import Scope, iter_files, under_module_prefix
from forge.config import resolve_tool_roots
from forge.design_documents import read_text
from forge.gen_api_digest import DOC_RELPATH
from forge.import_graph import resolve_module_name


if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path


_DIGEST_MODULE_RE: Final[re.Pattern[str]] = re.compile(r"^## `(?P<module>[^`]+)`$")
_DIGEST_SYMBOL_OPEN: Final[str] = "- `"
_DIGEST_METHOD_OPEN: Final[str] = "  - `"
_DIGEST_TAILS: Final[tuple[str, ...]] = ("` _(internal)_", "` — ")
_SIGNATURE_NAME_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:class |async )?(?P<name>[A-Za-z_]\w*)"
)


# ---------------------------------------------------------------------------
# API digest: qualified name -> signature
# ---------------------------------------------------------------------------


def digest_module_name(path: str) -> str:
    """Return the module name the API digest prints for a source path.

    The digest names a module by its repo-relative path with only a leading
    ``src`` dropped, while the import graph names it relative to its source
    root. The two agree for ``src/pkg/mod.py`` and differ for any other
    root (``lib/pkg/mod.py`` is ``lib.pkg.mod`` in the digest, ``pkg.mod``
    in the graph), so anchors are compared only after mapping one onto the
    other.

    Args:
        path: Repo-relative POSIX path of a module file.

    Returns:
        The dotted name the digest uses for that file.
    """
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def digest_name_map(module_paths: Mapping[str, str]) -> dict[str, str]:
    """Map every digest module name to its import-graph module name.

    Args:
        module_paths: Import-graph module name → repo-relative path.

    Returns:
        Digest module name → import-graph module name.
    """
    return {digest_module_name(path): name for name, path in module_paths.items()}


def _digest_signature(line: str, opener: str) -> str | None:
    """Extract the signature from one digest bullet, without its summary.

    Args:
        line: A digest line.
        opener: The bullet opening that marks the level being read.

    Returns:
        The signature text, or None when the line is not such a bullet.
    """
    if not line.startswith(opener):
        return None
    body = line[len(opener) :]
    cuts = [i for i in (body.find(tail) for tail in _DIGEST_TAILS) if i >= 0]
    if cuts:
        return body[: min(cuts)]
    return body[:-1] if body.endswith("`") else None


def _signature_name(signature: str) -> str | None:
    """Return the bare symbol name a digest signature declares.

    Args:
        signature: ``name(args) -> ret``, ``async name(...)`` or
            ``class Name``.

    Returns:
        The name, or None when the text is not a signature.
    """
    match = _SIGNATURE_NAME_RE.match(signature)
    return match.group("name") if match else None


def _digest_entry(line: str) -> tuple[bool, str, str] | None:
    """Read one digest bullet as ``(is_method, name, signature)``.

    Args:
        line: A digest line.

    Returns:
        The entry, or None when the line declares no symbol.
    """
    openers = ((True, _DIGEST_METHOD_OPEN), (False, _DIGEST_SYMBOL_OPEN))
    for is_method, opener in openers:
        signature = _digest_signature(line, opener)
        if signature is None:
            continue
        name = _signature_name(signature)
        return (is_method, name, signature) if name else None
    return None


def parse_digest(
    text: str, module_names: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Parse API-digest markdown into qualified name → signature.

    Reads the format ``forge-gen-api-digest`` renders: a ``## `module```
    heading, one bullet per top-level symbol, an indented bullet per public
    method. The one-line summary after the signature is dropped, so a
    reworded docstring is never mistaken for a changed signature.

    Args:
        text: Content of the digest file.
        module_names: Digest module name → import-graph module name (see
            :func:`digest_name_map`). Modules absent from it keep the
            digest's name — a module deleted since the base has no path to
            map from.

    Returns:
        ``pkg.mod.func``, ``pkg.mod.Class`` and ``pkg.mod.Class.method``
        keys with their signatures.
    """
    names = module_names or {}
    signatures: dict[str, str] = {}
    module: str | None = None
    owner: str | None = None
    for line in text.splitlines():
        heading = _DIGEST_MODULE_RE.match(line)
        if heading:
            raw = heading.group("module")
            module, owner = names.get(raw, raw), None
            continue
        entry = _digest_entry(line) if module is not None else None
        if entry is None:
            continue
        is_method, name, signature = entry
        if not is_method:
            owner = f"{module}.{name}"
            signatures[owner] = signature
        elif owner is not None:
            signatures[f"{owner}.{name}"] = signature
    return signatures


def moved_signatures(before: Mapping[str, str], after: Mapping[str, str]) -> set[str]:
    """Return the names whose signature differs between two digests.

    Only names present on both sides count: an added or removed name is a
    new or retired symbol, which the existence checks own.

    Args:
        before: Signatures at the base revision.
        after: Signatures in the tree under review.

    Returns:
        Qualified names whose signature text changed.
    """
    return {
        name for name, sig in before.items() if name in after and after[name] != sig
    }


def is_anchored(name: str, symbols: Iterable[str]) -> bool:
    """Report whether a record's ``symbols`` list anchors *name*.

    Anchoring a class covers its methods and anchoring a module covers
    everything in it; the match stops at a dot, so ``pkg.Foo`` never
    anchors ``pkg.FooBar``.

    Args:
        name: Qualified symbol name.
        symbols: A record's anchored names.

    Returns:
        True when *name* is one of *symbols* or nested beneath one.
    """
    return any(under_module_prefix(name, anchor) for anchor in symbols)


# ---------------------------------------------------------------------------
# Source index: which dotted names exist
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceIndex:
    """What exists in the source roots.

    Attributes:
        modules: Import-graph module name → repo-relative path.
        symbols: Every dotted name defined in those modules — functions,
            classes, all methods, module- and class-level assignments.
        unparsable: Repo-relative paths that could not be read or parsed;
            names in them cannot be confirmed either way.
    """

    modules: Mapping[str, str]
    symbols: frozenset[str]
    unparsable: tuple[str, ...]

    def exists(self, name: str) -> bool:
        """Report whether *name* is a known module or symbol.

        Args:
            name: Dotted name.

        Returns:
            True when the name is defined in the indexed sources.
        """
        return name in self.symbols or name in self.modules


def _assigned_names(node: ast.stmt) -> Iterator[str]:
    """Yield the plain names an assignment statement binds.

    Args:
        node: A statement.

    Yields:
        Each bound name; nothing for a non-assignment or for attribute and
        subscript targets, which define no new name.
    """
    if isinstance(node, ast.Assign):
        targets: list[ast.expr] = list(node.targets)
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    else:
        return
    pending = targets
    while pending:
        target = pending.pop()
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, (ast.Tuple, ast.List)):
            pending.extend(target.elts)
        elif isinstance(target, ast.Starred):
            pending.append(target.value)


def _nested_bodies(node: ast.stmt) -> Iterator[list[ast.stmt]]:
    """Yield the statement blocks of a conditional or guarded definition.

    A name defined under ``if TYPE_CHECKING:`` or ``try:`` exists as far as
    a reader of the module is concerned, so those blocks are indexed too.

    Args:
        node: A statement.

    Yields:
        Each nested block of an ``if``, ``try`` or ``with`` statement.
    """
    if isinstance(node, ast.If):
        yield node.body
        yield node.orelse
    elif isinstance(node, ast.Try):
        yield node.body
        yield node.orelse
        yield node.finalbody
        for handler in node.handlers:
            yield handler.body
    elif isinstance(node, ast.With):
        yield node.body


def _defined_names(body: list[ast.stmt], prefix: str) -> Iterator[str]:
    """Yield every dotted name a statement block defines.

    Function bodies are not entered: a local is not addressable by a dotted
    name, so it is not something a record can anchor.

    Args:
        body: Statements of a module, class or nested block.
        prefix: Dotted name of the enclosing module or class.

    Yields:
        ``prefix.name`` for each definition, recursing into classes.
    """
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield f"{prefix}.{node.name}"
        elif isinstance(node, ast.ClassDef):
            yield f"{prefix}.{node.name}"
            yield from _defined_names(node.body, f"{prefix}.{node.name}")
        else:
            for name in _assigned_names(node):
                yield f"{prefix}.{name}"
            for block in _nested_bodies(node):
                yield from _defined_names(block, prefix)


def module_symbols(module: str, source: str) -> set[str] | None:
    """Index the dotted names one module's source defines.

    Args:
        module: Dotted module name.
        source: The module's source text.

    Returns:
        The defined names, or None when the source does not parse.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    return set(_defined_names(tree.body, module))


def index_sources(root: Path, module_paths: Mapping[str, str]) -> SourceIndex:
    """Build the existence index for a known set of modules.

    Args:
        root: Repository root the paths are relative to.
        module_paths: Import-graph module name → repo-relative path.

    Returns:
        The index; unreadable and unparsable files are listed, never
        silently treated as empty.
    """
    symbols: set[str] = set()
    unparsable: list[str] = []
    for module, path in sorted(module_paths.items()):
        source = read_text(root / path)
        names = module_symbols(module, source) if source is not None else None
        if names is None:
            unparsable.append(path)
        else:
            symbols |= names
    return SourceIndex(
        modules=dict(module_paths),
        symbols=frozenset(symbols),
        unparsable=tuple(unparsable),
    )


def build_source_index(root: Path) -> SourceIndex:
    """Index the repository's source roots.

    The roots are the design gate's, so "the code the design applies to"
    has one definition for the gate and for the records that describe it.
    The files are listed here rather than taken from the import graph:
    the graph drops a file that does not parse, and a name in such a file
    must be reported as unconfirmable, never as absent. Paths are made
    relative to *root*, not to the process's repository, so the index
    describes the tree it was asked about.

    Args:
        root: Repository root.

    Returns:
        The existence index over every module under the source roots.
    """
    base = root.resolve()
    roots = [(base / r).resolve() for r in resolve_tool_roots(root, "design_gate")]
    module_paths: dict[str, str] = {}
    for path in iter_files(Scope.FULL, roots):
        name = resolve_module_name(path, roots)
        if name:
            module_paths[name] = path.resolve().relative_to(base).as_posix()
    return index_sources(root, module_paths)


def defined_tests(source: str) -> set[str] | None:
    """Index the test names a test file defines, without collecting it.

    Args:
        source: Source text of a test file.

    Returns:
        Names of top-level functions and of methods of top-level classes
        (a class test is referenced as ``path::test_name``), or None when
        the source does not parse.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, functions):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            names |= {m.name for m in node.body if isinstance(m, functions)}
    return names


def goal_line(source: str | None) -> str:
    """Return the first docstring line of a module's source.

    Args:
        source: Module source text, or None when there is none.

    Returns:
        The line, or an empty string for a missing, unparsable or
        undocumented module.
    """
    if source is None:
        return ""
    try:
        docstring = ast.get_docstring(ast.parse(source))
    except (SyntaxError, ValueError):
        return ""
    return docstring.strip().splitlines()[0] if docstring and docstring.strip() else ""


def read_repo_file(root: Path, rel: str) -> str | None:
    """Read a file named by a document, refusing paths outside the repo.

    A test reference is text from a document; it must not be able to make
    the check open ``../../etc/passwd``.

    Args:
        root: Repository root.
        rel: Repo-relative path as written in the document.

    Returns:
        The content, or None when the path escapes the repository, is not a
        file, or cannot be read.
    """
    base = root.resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return None
    return read_text(target)


def read_working_digest(root: Path) -> str | None:
    """Read the API digest of the tree under review.

    Args:
        root: Repository root.

    Returns:
        The digest text, or None when the repo keeps no digest.
    """
    return read_text(root / DOC_RELPATH)
