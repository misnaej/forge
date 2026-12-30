"""Classify a committed change by how far it reaches into the design.

A reviewer needs to know, before reading a diff, whether it only moves code
or also moves what the code was agreed to be. The classification answers
with one of three classes, from committed state only — merge base against
head:

- ``design:changing`` — a declared document, a file that judges changes, a
  package goal line, the check configuration, or a signature a design
  record anchors.
- ``design:visible`` — a component import edge or an unanchored public
  signature.
- ``design:neutral`` — everything else.

Precedence is changing over visible over neutral. A base without
``pyproject.toml``, one unparsable at either end, or a digest removed at
the head, counts as changing. A missing base digest does so only when a package
``__init__.py`` changed; otherwise it, like a missing diagram, is stated as
a note and does not raise the class. The report says what it left out, so
a clean-looking class is never the result of a comparison nobody was told
did not happen.

Gathering (git) and classifying (pure) are separate, so the rules are
testable from a hand-built :class:`DiffFacts`.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Final

from forge import design_gate
from forge.config import filter_excluded, resolve_model_section
from forge.design_anchors import (
    build_source_index,
    digest_module_name,
    digest_name_map,
    goal_line,
    is_anchored,
    moved_signatures,
    parse_digest,
)
from forge.design_documents import DESIGNS_DIR, REQUIREMENTS_DIR, Record, parse_record
from forge.gen_api_digest import DOC_RELPATH
from forge.gen_c4 import DEFAULT_OUTPUT
from forge.git_utils import (
    diff_names_z,
    file_at_ref,
    file_patch,
    get_untracked_files,
    git_z_names,
    run_git,
)


if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence
    from pathlib import Path


_DIFF_CAP: Final[int] = 40
_SHOWN_PATHS: Final[int] = 3
_GATE_DIRS: Final[tuple[str, ...]] = (".github/", ".githooks/")
_GATE_NAMES: Final[frozenset[str]] = frozenset({"ruff.toml", "CODEOWNERS"})
# The [tool.forge.*] tables that decide what is checked: a change to one
# changes the judge, whatever else the commit does. `design` is watched so
# that dropping a gate-file pattern cannot hide the edit it used to flag.
_WATCHED_TABLES: Final[tuple[str, ...]] = ("c4", "precommit", "design", "design_gate")
_PYPROJECT: Final[str] = "pyproject.toml"
_INIT: Final[str] = "__init__.py"
_HEAD: Final[str] = "HEAD"
# An edge line of the generated diagram: `source_id -> destination_id "…"`.
_DSL_EDGE_RE: Final[re.Pattern[str]] = re.compile(r"^\s*(\w+) -> (\w+)\b")


@dataclass(frozen=True)
class DiffFacts:
    """Everything the classification reads, gathered from git beforehand.

    Attributes:
        head: Short revision of the change's tip.
        base: Short revision of the merge base.
        changed: Paths committed between the two, renames not followed.
        dirty: Uncommitted or untracked paths — outside the comparison.
        model_path: Repo-relative path of the architecture model file.
        gate_globs: ``[tool.forge.design].gate_files`` patterns.
        goals: Changed ``__init__.py`` path → goal line at base and at head
            (empty where the file is absent or has none).
        tables: ``pyproject.toml`` table name → whether it differs, or None
            when the base has no ``pyproject.toml`` to compare against.
        before: Signatures at the base, or None without a digest there.
        after: Signatures at the head, or None without a digest there.
        records: Design records as committed at the head.
        edges_before: Diagram edges at the base, or None when unreadable.
        edges_after: Diagram edges at the head, or None when unreadable.
        diagram: Repo-relative path of the generated diagram.
        patches: Changed declared document → its raw ``+``/``-`` lines.
        setting_notes: Settings that were ignored for having the wrong
            type, one line each.
        unreadable: Design records listed at the head that could not be
            read as UTF-8 text.
    """

    head: str
    base: str
    changed: tuple[str, ...]
    dirty: tuple[str, ...]
    model_path: str
    gate_globs: tuple[str, ...]
    goals: Mapping[str, tuple[str, str]]
    tables: Mapping[str, bool] | None
    before: Mapping[str, str] | None
    after: Mapping[str, str] | None
    records: Sequence[Record]
    edges_before: frozenset[tuple[str, str]] | None
    edges_after: frozenset[tuple[str, str]] | None
    diagram: str
    patches: Mapping[str, tuple[str, ...]]
    setting_notes: tuple[str, ...] = ()
    unreadable: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiffReport:
    """A classified change.

    Attributes:
        klass: ``design:neutral``, ``design:visible`` or ``design:changing``.
        notes: What was not compared, or not included.
        reasons: Why the change is ``design:changing``.
        declared: Changed declared documents with their raw changed lines.
        helps: What makes the change ``design:visible``.
    """

    klass: str
    notes: tuple[str, ...]
    reasons: tuple[str, ...]
    declared: tuple[str, ...]
    helps: tuple[str, ...]


def is_declared_document(path: str, model_path: str) -> bool:
    """Report whether a path is a declared design document.

    Args:
        path: Repo-relative path.
        model_path: Repo-relative path of the architecture model file.

    Returns:
        True for the model file and anything under the requirement and
        record directories, the format page and headerless records
        included.
    """
    return path == model_path or path.startswith(
        (f"{REQUIREMENTS_DIR}/", f"{DESIGNS_DIR}/")
    )


def is_gate_file(path: str, globs: Sequence[str]) -> bool:
    """Report whether a path is a file that judges changes.

    Args:
        path: Repo-relative path.
        globs: Extra patterns from ``[tool.forge.design].gate_files``.

    Returns:
        True for CI and hook directories, lint policy and code-owner files
        at any depth, and anything the configured patterns match.
    """
    if path.startswith(_GATE_DIRS) or PurePosixPath(path).name in _GATE_NAMES:
        return True
    return bool(globs) and not filter_excluded([path], list(globs))


def _goal_reasons(facts: DiffFacts) -> Iterator[str]:
    """Yield a reason per package whose goal line moved.

    Args:
        facts: The gathered facts.

    Yields:
        ``goal line added|removed|changed: <module>``.
    """
    for path, (old, new) in sorted(facts.goals.items()):
        if old == new:
            continue
        verb = "added" if not old else "removed" if not new else "changed"
        yield f"goal line {verb}: {digest_module_name(path)}"


def _anchor_reasons(facts: DiffFacts, moved: set[str]) -> Iterator[str]:
    """Yield a reason per record anchoring a signature that moved.

    A moved anchor is a design change even when the record was updated in
    the same change: the reviewer is being asked to read both.

    Args:
        facts: The gathered facts.
        moved: Names whose signature differs between base and head.

    Yields:
        ``record anchors a moved signature: <record> -> <name>``.
    """
    for record in facts.records:
        for name in sorted(n for n in moved if is_anchored(n, record.symbols)):
            yield f"record anchors a moved signature: {record.path} -> {name}"


def _changing_reasons(facts: DiffFacts, moved: set[str]) -> list[str]:
    """List every reason the change reaches the design itself.

    Args:
        facts: The gathered facts.
        moved: Names whose signature differs between base and head.

    Returns:
        The reasons; empty when the change is not ``design:changing``.
    """
    reasons = [
        f"declared document changed: {p}"
        for p in facts.changed
        if is_declared_document(p, facts.model_path)
    ]
    reasons += [
        f"gate file changed: {p}"
        for p in facts.changed
        if is_gate_file(p, facts.gate_globs)
    ]
    reasons += _goal_reasons(facts)
    if facts.tables is None:
        reasons.append(f"not comparable: no {_PYPROJECT} at the base")
    else:
        reasons += [
            f"[tool.forge.{table}] changed in {_PYPROJECT}"
            for table, differs in sorted(facts.tables.items())
            if differs
        ]
    reasons += _anchor_reasons(facts, moved)
    if facts.before is None and facts.goals:
        reasons.append(
            f"not comparable: no {DOC_RELPATH} at the base while a package "
            f"{_INIT} changed"
        )
    if facts.before is not None and facts.after is None:
        reasons.append(f"not comparable: {DOC_RELPATH} removed at the head")
    return reasons


def _is_public(name: str) -> bool:
    """Report whether a qualified name is public at every level.

    Args:
        name: Dotted qualified name.

    Returns:
        True when no segment starts with an underscore.
    """
    return not any(part.startswith("_") for part in name.split("."))


def _visible_helps(facts: DiffFacts, moved: set[str]) -> list[str]:
    """List what makes a change visible in the design without changing it.

    Args:
        facts: The gathered facts.
        moved: Names whose signature differs between base and head.

    Returns:
        ``edge added|removed`` and ``signature changed`` lines.
    """
    helps: list[str] = []
    if facts.edges_before is not None and facts.edges_after is not None:
        helps += [
            f"edge added: {a} -> {b}"
            for a, b in sorted(facts.edges_after - facts.edges_before)
        ]
        helps += [
            f"edge removed: {a} -> {b}"
            for a, b in sorted(facts.edges_before - facts.edges_after)
        ]
    anchors = [symbol for record in facts.records for symbol in record.symbols]
    helps += [
        f"signature changed: {name}"
        for name in sorted(moved)
        if _is_public(name) and not is_anchored(name, anchors)
    ]
    return helps


def _notes(facts: DiffFacts, klass: str) -> list[str]:
    """List what the comparison left out.

    Args:
        facts: The gathered facts.
        klass: The class reached without the uncommitted paths.

    Returns:
        Notes; an uncommitted path that would raise the class is named,
        because the printed class is then about to be wrong.
    """
    notes: list[str] = list(facts.setting_notes)
    notes += [
        f"record not read: {path} is not UTF-8 text at the head"
        for path in facts.unreadable
    ]
    if facts.before is None:
        notes.append(f"signatures not compared: no {DOC_RELPATH} at the base")
    if facts.edges_before is None or facts.edges_after is None:
        side = "base" if facts.edges_before is None else "head"
        notes.append(f"edges not compared: no {facts.diagram} at the {side}")
    if facts.dirty:
        note = f"not included: {len(facts.dirty)} uncommitted or untracked path(s)"
        raising = [
            p
            for p in facts.dirty
            if is_declared_document(p, facts.model_path)
            or is_gate_file(p, facts.gate_globs)
        ]
        if raising and klass != "design:changing":
            shown = ", ".join(raising[:_SHOWN_PATHS])
            note += f" — and {len(raising)} would change the class: {shown}"
        notes.append(note)
    return notes


def classify(facts: DiffFacts) -> DiffReport:
    """Classify a committed change by how far it reaches into the design.

    Args:
        facts: The gathered facts.

    Returns:
        The report; its notes and reasons name every comparison that did
        not run.
    """
    moved = (
        moved_signatures(facts.before, facts.after)
        if facts.before is not None and facts.after is not None
        else set()
    )
    reasons = _changing_reasons(facts, moved)
    helps = _visible_helps(facts, moved)
    klass = "design:neutral"
    if reasons:
        klass = "design:changing"
    elif helps:
        klass = "design:visible"
    declared = [
        line
        for path, patch in sorted(facts.patches.items())
        for line in (path, *(f"  {raw}" for raw in patch))
    ]
    return DiffReport(
        klass=klass,
        notes=tuple(_notes(facts, klass)),
        reasons=tuple(reasons),
        declared=tuple(declared),
        helps=tuple(helps),
    )


def _rendered_size(blocks: Sequence[tuple[str, list[str]]], omitted: list[int]) -> int:
    """Count the lines a diff report would print as it stands.

    Args:
        blocks: The report's sections with the lines still kept.
        omitted: Lines dropped so far, per section.

    Returns:
        The class line, the kept lines, and one line per trimmed section.
    """
    return 1 + sum(len(b) for _, b in blocks) + sum(1 for n in omitted if n)


def render_diff(
    report: DiffReport, facts: DiffFacts, cap: int = _DIFF_CAP
) -> list[str]:
    """Render a report in at most *cap* lines.

    When it does not fit, the least decisive lines go first — help, then
    document lines, then reasons, then notes — and each trimmed section
    says how many lines it lost.

    Args:
        report: The classified change.
        facts: The gathered facts, for the first line.
        cap: Maximum number of lines.

    Returns:
        The lines, the class line first.
    """
    blocks = [
        ("note", list(report.notes)),
        ("reason", list(report.reasons)),
        ("document", list(report.declared)),
        ("help", list(report.helps)),
    ]
    omitted = [0] * len(blocks)
    for position in reversed(range(len(blocks))):
        while blocks[position][1] and _rendered_size(blocks, omitted) > cap:
            blocks[position][1].pop()
            omitted[position] += 1
    lines = [f"{report.klass} at {facts.head} (base {facts.base})"]
    for (label, kept), lost in zip(blocks, omitted, strict=True):
        lines += kept
        if lost:
            lines.append(f"… {lost} more {label} line(s) omitted")
    return lines


def _forge_tables(text: str | None) -> dict | None:
    """Parse the ``[tool.forge]`` table out of ``pyproject.toml`` content.

    Args:
        text: File content, or None when the file is absent.

    Returns:
        The table (empty for an absent file), or None when the content is
        not valid TOML — nested too deeply for the parser included.
    """
    try:
        return tomllib.loads(text or "").get("tool", {}).get("forge", {})
    except (tomllib.TOMLDecodeError, RecursionError):
        return None


def _gate_globs(
    pyprojects: Sequence[str | None],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Collect the configured gate-file patterns of both revisions.

    The union is taken so that a change cannot unflag a gate file by
    dropping its pattern in the same commit: a pattern in force at either
    end still marks the file.

    Args:
        pyprojects: ``pyproject.toml`` content at the base and at the head,
            None where the file is absent.

    Returns:
        ``(patterns, notes)`` — every ``[tool.forge.design].gate_files``
        pattern either side declares, sorted; and one note per side whose
        setting is not a list of strings. Such a setting is ignored, and
        said to be: a pattern nobody applied must not look applied.
    """
    globs: set[str] = set()
    notes: list[str] = []
    for side, text in zip(("base", "head"), pyprojects, strict=True):
        design = (_forge_tables(text) or {}).get("design", {})
        listed = design.get("gate_files", []) if isinstance(design, dict) else []
        if isinstance(listed, list) and all(isinstance(g, str) for g in listed):
            globs.update(listed)
        else:
            notes.append(
                f"[tool.forge.design].gate_files ignored at the {side}: not a "
                "list of strings"
            )
    return tuple(sorted(globs)), tuple(notes)


def _tables_changed(old: str | None, new: str | None) -> dict[str, bool] | None:
    """Compare the watched ``[tool.forge.*]`` tables of two ``pyproject.toml``.

    Args:
        old: Content at the base, or None when absent there.
        new: Content at the head, or None when absent there.

    Returns:
        Table name → whether it differs; None when the base has no file.
        A side that does not parse counts as differing: it cannot be shown
        to be the same.
    """
    if old is None:
        return None
    before, after = _forge_tables(old), _forge_tables(new)
    if before is None or after is None:
        return dict.fromkeys(_WATCHED_TABLES, True)
    return {t: before.get(t) != after.get(t) for t in _WATCHED_TABLES}


def _diagram_edges(text: str | None) -> frozenset[tuple[str, str]] | None:
    """Read the edges out of a generated architecture diagram.

    Args:
        text: Diagram source, or None when the file is absent.

    Returns:
        ``(source id, destination id)`` pairs, or None without a diagram.
    """
    if text is None:
        return None
    matches = (_DSL_EDGE_RE.match(line) for line in text.splitlines())
    return frozenset((m.group(1), m.group(2)) for m in matches if m)


def _records_at_head(root: Path) -> tuple[list[Record], tuple[str, ...]]:
    """Read the design records as committed at the head.

    Args:
        root: Repository root.

    Returns:
        ``(records, unreadable)`` — records in path order, and the paths
        that are listed at the head but could not be read as UTF-8 text.
        Those are named in the report: a record that was not read anchors
        nothing, and that must not pass for "no record anchors this". The
        working tree is not consulted, since the comparison is of
        committed state.
    """
    listed = git_z_names(root, "ls-tree", "--name-only", "-z", _HEAD, f"{DESIGNS_DIR}/")
    records: list[Record] = []
    unreadable: list[str] = []
    for path in sorted(p for p in listed if p.endswith(".md")):
        text = file_at_ref(root, _HEAD, path)
        if text is None:
            unreadable.append(path)
        else:
            records.append(parse_record(path, text))
    return records, tuple(unreadable)


def _patch_lines(root: Path, base: str, path: str) -> tuple[str, ...]:
    """Return the raw changed lines of one file between base and head.

    Args:
        root: Repository root.
        base: Base revision.
        path: Repo-relative path.

    Returns:
        The ``+`` and ``-`` lines, zero context. The file header is
        skipped by position — everything before the first hunk — never by
        its ``+++`` / ``---`` look, which a changed line can share (a
        removed markdown rule is ``----``).
    """
    return changed_lines(file_patch(root, base, _HEAD, path))


def changed_lines(patch: str) -> tuple[str, ...]:
    """Pick the changed lines out of a zero-context unified diff.

    The patch is split on the newline character alone. ``str.splitlines``
    also breaks on a carriage return, a vertical tab and the Unicode line
    separators, and
    whatever follows one inside a changed line would then start a "line"
    with no ``+`` or ``-`` and be dropped — changed text hidden from the
    reviewer. Kept whole, such a line is escaped when it is printed.

    Args:
        patch: Output of ``git diff -U0`` for one file.

    Returns:
        The ``+`` and ``-`` lines after the file header.
    """
    lines = patch.split("\n")
    first_hunk = next(
        (i for i, line in enumerate(lines) if line.startswith("@@")), len(lines)
    )
    return tuple(line for line in lines[first_hunk:] if line.startswith(("+", "-")))


def gather_diff_facts(root: Path, base: str) -> DiffFacts:
    """Collect from git everything the classification reads.

    Args:
        root: Repository root.
        base: Merge-base revision to compare the head against.

    Returns:
        The facts.
    """
    changed = diff_names_z(root, "--no-renames", base, _HEAD)
    model_path = design_gate.resolve_model_path(root)
    names = digest_name_map(build_source_index(root).modules)
    digests = [file_at_ref(root, ref, DOC_RELPATH) for ref in (base, _HEAD)]
    before, after = (None if d is None else parse_digest(d, names) for d in digests)
    diagram = str((resolve_model_section(root) or {}).get("output", DEFAULT_OUTPUT))
    pyprojects = [file_at_ref(root, ref, _PYPROJECT) for ref in (base, _HEAD)]
    gate_globs, setting_notes = _gate_globs(pyprojects)
    records, unreadable = _records_at_head(root)
    dirty = set(diff_names_z(root, _HEAD)) | set(
        get_untracked_files(suffix="", repo_root=root)
    )
    return DiffFacts(
        head=run_git("rev-parse", "--short", _HEAD, cwd=root, check=False),
        base=run_git("rev-parse", "--short", base, cwd=root, check=False),
        changed=tuple(changed),
        dirty=tuple(sorted(dirty)),
        model_path=model_path,
        gate_globs=gate_globs,
        setting_notes=setting_notes,
        goals={
            p: (
                goal_line(file_at_ref(root, base, p)),
                goal_line(file_at_ref(root, _HEAD, p)),
            )
            for p in changed
            if PurePosixPath(p).name == _INIT
        },
        tables=_tables_changed(*pyprojects),
        before=before,
        after=after,
        records=records,
        unreadable=unreadable,
        edges_before=_diagram_edges(file_at_ref(root, base, diagram)),
        edges_after=_diagram_edges(file_at_ref(root, _HEAD, diagram)),
        diagram=diagram,
        patches={
            p: _patch_lines(root, base, p)
            for p in changed
            if is_declared_document(p, model_path)
        },
    )
