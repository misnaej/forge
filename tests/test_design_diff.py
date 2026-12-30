"""Tests for forge.design_diff — how far a committed change reaches."""

from __future__ import annotations

from pathlib import Path

import pytest

from forge.design_diff import (
    DiffFacts,
    DiffReport,
    _diagram_edges,
    _gate_globs,
    _tables_changed,
    changed_lines,
    classify,
    gather_diff_facts,
    is_gate_file,
    render_diff,
)
from forge.design_documents import parse_record
from tests.conftest import commit_all, git_stdout, init_git_repo


_RECORD = "docs/designs/a.md"
_ANCHORING = parse_record(_RECORD, '```toml\nsymbols = ["app.Foo"]\n```\n')


def _facts(**overrides: object) -> DiffFacts:
    """Build the facts of a change that reaches nothing.

    Args:
        **overrides: ``DiffFacts`` fields to replace.

    Returns:
        The facts; every comparison is possible and finds no difference.
    """
    fields: dict = {
        "head": "bbbbbbb",
        "base": "aaaaaaa",
        "changed": (),
        "dirty": (),
        "model_path": "c4.toml",
        "gate_globs": (),
        "goals": {},
        "tables": {"c4": False, "precommit": False},
        "before": {},
        "after": {},
        "records": [],
        "edges_before": frozenset(),
        "edges_after": frozenset(),
        "diagram": "docs/architecture.dsl",
        "patches": {},
    }
    return DiffFacts(**(fields | overrides))


# ---------------------------------------------------------------------------
# classify
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"changed": ("src/app/core.py", "docs/guide.md")},
        {"before": {"app.f": "f()"}, "after": {"app.g": "g()"}},
        {"before": {"app._x.f": "f()"}, "after": {"app._x.f": "f(a)"}},
    ],
    ids=["plain-paths", "names-added-and-removed", "private-signature"],
)
def test_neutral_cases(overrides: dict) -> None:
    """A change that moves only code is neutral, with nothing to report.

    Args:
        overrides: Facts of the change.
    """
    report = classify(_facts(**overrides))

    assert report.klass == "design:neutral"
    assert (report.reasons, report.helps, report.notes) == ((), (), ())


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {"changed": ("docs/requirements/README.md",)},
            "declared document changed: docs/requirements/README.md",
        ),
        ({"changed": (_RECORD,)}, f"declared document changed: {_RECORD}"),
        ({"changed": ("c4.toml",)}, "declared document changed: c4.toml"),
        ({"changed": ("ruff.toml",)}, "gate file changed: ruff.toml"),
        (
            {"goals": {"src/app/__init__.py": ("", "Goal.")}},
            "goal line added: app",
        ),
        (
            {"goals": {"src/app/__init__.py": ("Goal.", "")}},
            "goal line removed: app",
        ),
        (
            {"goals": {"src/app/__init__.py": ("Goal.", "Other.")}},
            "goal line changed: app",
        ),
        (
            {"tables": {"c4": True, "precommit": False}},
            "[tool.forge.c4] changed in pyproject.toml",
        ),
        (
            {"tables": {"c4": False, "precommit": True}},
            "[tool.forge.precommit] changed in pyproject.toml",
        ),
        ({"tables": None}, "not comparable: no pyproject.toml at the base"),
        (
            {
                "records": [_ANCHORING],
                "before": {"app.Foo.run": "run(self)"},
                "after": {"app.Foo.run": "run(self, n)"},
            },
            f"record anchors a moved signature: {_RECORD} -> app.Foo.run",
        ),
        (
            {"before": None, "goals": {"src/app/__init__.py": ("Goal.", "Goal.")}},
            (
                "not comparable: no docs/api-digest.md at the base while a package "
                "__init__.py changed"
            ),
        ),
        (
            {"after": None},
            "not comparable: docs/api-digest.md removed at the head",
        ),
    ],
    ids=[
        "format-page",
        "record",
        "model",
        "gate-file",
        "goal-added",
        "goal-removed",
        "goal-changed",
        "c4-table",
        "precommit-table",
        "no-base-pyproject",
        "anchored-signature",
        "no-base-digest",
        "digest-removed",
    ],
)
def test_changing_triggers(overrides: dict, reason: str) -> None:
    """Each trigger alone makes the change ``design:changing``.

    Args:
        overrides: Facts of the change.
        reason: The exact single reason.
    """
    report = classify(_facts(**overrides))

    assert report.klass == "design:changing"
    assert report.reasons == (reason,)


def test_anchored_signature_counts_when_its_record_changed_too() -> None:
    """Updating the record does not hide the moved anchor from the reviewer."""
    report = classify(
        _facts(
            changed=(_RECORD,),
            records=[_ANCHORING],
            before={"app.Foo.run": "run(self)"},
            after={"app.Foo.run": "run(self, n)"},
        )
    )

    assert report.reasons == (
        f"declared document changed: {_RECORD}",
        f"record anchors a moved signature: {_RECORD} -> app.Foo.run",
    )
    assert report.helps == ()


@pytest.mark.parametrize(
    ("path", "globs", "expected"),
    [
        (".github/x.yml", (), True),
        (".githooks/pre-commit", (), True),
        ("a/ruff.toml", (), True),
        ("docs/CODEOWNERS", (), True),
        ("policy/rules.cfg", ("policy/*.cfg",), True),
        ("policy/deep/rules.txt", ("policy",), True),
        ("myruff.toml", (), False),
        ("src/a.py", (), False),
        ("src/a.py", ("policy",), False),
    ],
)
def test_is_gate_file(path: str, globs: tuple[str, ...], *, expected: bool) -> None:
    """Built-in gate files and configured patterns count, nothing else.

    Args:
        path: Repo-relative path.
        globs: Configured patterns.
        expected: Whether the path judges changes.
    """
    assert is_gate_file(path, globs) is expected


@pytest.mark.parametrize(
    ("overrides", "help_line"),
    [
        ({"edges_after": frozenset({("a", "b")})}, "edge added: a -> b"),
        ({"edges_before": frozenset({("a", "b")})}, "edge removed: a -> b"),
        (
            {"before": {"app.f": "f()"}, "after": {"app.f": "f(a)"}},
            "signature changed: app.f",
        ),
    ],
    ids=["edge-added", "edge-removed", "public-signature"],
)
def test_visible_triggers(overrides: dict, help_line: str) -> None:
    """An edge or an unanchored public signature is visible, not changing.

    Args:
        overrides: Facts of the change.
        help_line: The exact single help line.
    """
    report = classify(_facts(**overrides))

    assert report.klass == "design:visible"
    assert report.helps == (help_line,)
    assert report.reasons == ()


def test_changing_outranks_visible() -> None:
    """The higher class wins and the visible evidence is kept."""
    report = classify(
        _facts(changed=("ruff.toml",), edges_after=frozenset({("a", "b")}))
    )

    assert report.klass == "design:changing"
    assert report.helps == ("edge added: a -> b",)


def test_declared_document_lines_follow_their_path() -> None:
    """The raw changed lines are shown indented under the document's path."""
    report = classify(_facts(changed=(_RECORD,), patches={_RECORD: ("+x",)}))

    assert report.declared == (_RECORD, "  +x")


_RAISING = ("c4.toml", "docs/designs/a.md", "docs/designs/b.md", "ruff.toml")


@pytest.mark.parametrize(
    ("overrides", "klass", "note"),
    [
        (
            {"before": None},
            "design:neutral",
            "signatures not compared: no docs/api-digest.md at the base",
        ),
        (
            {"edges_before": None},
            "design:neutral",
            "edges not compared: no docs/architecture.dsl at the base",
        ),
        (
            {"edges_after": None},
            "design:neutral",
            "edges not compared: no docs/architecture.dsl at the head",
        ),
        (
            {"dirty": ("src/a.py", "src/b.py")},
            "design:neutral",
            "not included: 2 uncommitted or untracked path(s)",
        ),
        (
            {"dirty": _RAISING},
            "design:neutral",
            (
                "not included: 4 uncommitted or untracked path(s) — and 4 would "
                "change the class: c4.toml, docs/designs/a.md, docs/designs/b.md"
            ),
        ),
        (
            {"dirty": _RAISING, "changed": ("ruff.toml",)},
            "design:changing",
            "not included: 4 uncommitted or untracked path(s)",
        ),
    ],
    ids=[
        "no-base-digest",
        "no-edges-at-base",
        "no-edges-at-head",
        "dirty",
        "dirty-would-raise",
        "dirty-already-changing",
    ],
)
def test_notes(overrides: dict, klass: str, note: str) -> None:
    """What the comparison left out is stated beside the class.

    Args:
        overrides: Facts of the change.
        klass: Expected class.
        note: The exact single note.
    """
    report = classify(_facts(**overrides))

    assert report.klass == klass
    assert report.notes == (note,)


# ---------------------------------------------------------------------------
# render_diff
# ---------------------------------------------------------------------------


def _lines(label: str, count: int) -> tuple[str, ...]:
    """Number *count* distinct lines.

    Args:
        label: Prefix of each line.
        count: How many.

    Returns:
        ``label 0`` … ``label <count - 1>``.
    """
    return tuple(f"{label} {i}" for i in range(count))


@pytest.mark.parametrize(
    ("sizes", "kept", "omitted"),
    [
        ((2, 5, 30, 10), (2, 5, 30, 1), ["… 9 more help line(s) omitted"]),
        (
            (2, 5, 60, 10),
            (2, 5, 30, 0),
            ["… 30 more document line(s) omitted", "… 10 more help line(s) omitted"],
        ),
        ((2, 50, 0, 0), (2, 36, 0, 0), ["… 14 more reason line(s) omitted"]),
        ((1, 1, 1, 1), (1, 1, 1, 1), []),
    ],
    ids=["trims-help", "then-documents", "then-reasons", "short"],
)
def test_render_first_line_and_overflow_order(
    sizes: tuple[int, ...], kept: tuple[int, ...], omitted: list[str]
) -> None:
    """The least decisive lines go first and every loss is counted.

    Args:
        sizes: Lines given per section: notes, reasons, documents, help.
        kept: Lines expected to survive per section.
        omitted: The exact omission lines.
    """
    labels = ("note", "reason", "document", "help")
    report = DiffReport(
        "design:changing",
        *(_lines(label, size) for label, size in zip(labels, sizes, strict=True)),
    )

    lines = render_diff(report, _facts())

    assert lines[0] == "design:changing at bbbbbbb (base aaaaaaa)"
    assert len(lines) <= 40
    assert [line for line in lines if line.startswith("…")] == omitted
    survivors = tuple(
        sum(line.startswith(f"{label} ") for line in lines) for label in labels
    )
    assert survivors == kept


# ---------------------------------------------------------------------------
# Readers of committed files
# ---------------------------------------------------------------------------


_WATCHED = ("c4", "precommit", "design", "design_gate")


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (None, "", None),
        ("[tool.forge.c4]\n", "not = = toml", dict.fromkeys(_WATCHED, True)),
        ("", f"x = {'[' * 500}{']' * 500}", dict.fromkeys(_WATCHED, True)),
        (
            '[tool.forge]\nbase_branch = "main"\n',
            '[tool.forge]\nbase_branch = "dev"\n',
            dict.fromkeys(_WATCHED, False),
        ),
    ],
    ids=["no-base-file", "unparsable-side", "too-deep-side", "unrelated-key"],
)
def test_tables_changed(
    old: str | None, new: str, expected: dict[str, bool] | None
) -> None:
    """Only the watched tables count, and an unreadable side counts as changed.

    Args:
        old: ``pyproject.toml`` at the base.
        new: ``pyproject.toml`` at the head.
        expected: Table name to whether it differs, or None.
    """
    assert _tables_changed(old, new) == expected


@pytest.mark.parametrize("table", ["design", "design_gate"])
def test_design_table_change_is_changing(table: str) -> None:
    """Changing what is judged is a design change, whatever else is done.

    Args:
        table: ``[tool.forge]`` table that differs.
    """
    tables = _tables_changed(
        "[tool.forge]\n", f"[tool.forge.{table}]\nstrict = false\n"
    )

    report = classify(_facts(tables=tables))

    assert report.klass == "design:changing"
    assert report.reasons == (f"[tool.forge.{table}] changed in pyproject.toml",)


def test_diagram_edges_reads_the_generated_diagram() -> None:
    """Forge's own committed diagram parses, so a format change is caught.

    An unread format would yield no edges on both sides, which looks exactly
    like a change that moves none.
    """
    diagram = Path(__file__).resolve().parents[1] / "docs" / "architecture.dsl"

    edges = _diagram_edges(diagram.read_text(encoding="utf-8"))

    assert edges is not None
    assert ("pre_commit_dispatcher", "audit_suite") in edges


def _write(root: Path, contents: dict[str, str]) -> None:
    """Write files under a root, creating their directories.

    Args:
        root: Directory to write under.
        contents: Relative path to file text.
    """
    for relpath, text in contents.items():
        path = root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_gate_files_wrong_type_is_noted() -> None:
    """A ``gate_files`` that is not a list of strings is ignored, and said to be.

    Covers a number and a bare string: a pattern nobody applied must not look
    applied.
    """
    base = "[tool.forge.design]\ngate_files = 5\n"
    head = '[tool.forge.design]\ngate_files = "policy"\n'

    globs, notes = _gate_globs([base, head])

    assert globs == ()
    assert notes == (
        "[tool.forge.design].gate_files ignored at the base: not a list of strings",
        "[tool.forge.design].gate_files ignored at the head: not a list of strings",
    )
    report = classify(_facts(setting_notes=notes))
    assert set(notes) <= set(report.notes)


def test_patch_lines_keep_text_after_unicode_separator() -> None:
    """Text after a line separator inside a changed line is not dropped.

    ``str.splitlines`` breaks on U+2028, a carriage return and a vertical
    tab; the remainder would then carry no ``+`` and vanish from the report.
    """
    patch = (
        "diff --git a/d.md b/d.md\n--- a/d.md\n+++ b/d.md\n@@ -1 +1 @@\n"
        "-old\n+new\u2028hidden\rtail\x0bend\n"
    )

    assert changed_lines(patch) == ("-old", "+new\u2028hidden\rtail\x0bend")


def test_patch_lines_keep_text_after_carriage_return(tmp_path: Path) -> None:
    """A committed line holding a bare carriage return is reported whole.

    Read in text mode, git's output would have the carriage return turned
    into a line break, and ``hidden text`` would lose its ``+`` and vanish.
    """
    init_git_repo(tmp_path)
    _write(tmp_path, {"docs/designs/note.md": "Title\n"})
    commit_all(tmp_path, "base")
    base = git_stdout(tmp_path, "rev-parse", "HEAD").strip()
    (tmp_path / "docs/designs/note.md").write_bytes(b"Title\nshown\rhidden text\n")
    commit_all(tmp_path, "add a line")

    facts = gather_diff_facts(tmp_path, base)

    assert facts.patches["docs/designs/note.md"] == ("+shown\rhidden text",)


def test_undecodable_record_at_head_is_noted(tmp_path: Path) -> None:
    """A committed record that is not UTF-8 text is named, and nothing crashes.

    Skipped in silence, it would anchor nothing and the report would read as
    if no record had anything to say about the change.
    """
    init_git_repo(tmp_path)
    _write(tmp_path, {"docs/designs/good.md": "Title\n"})
    commit_all(tmp_path, "base")
    base = git_stdout(tmp_path, "rev-parse", "HEAD").strip()
    (tmp_path / "docs/designs/bad.md").write_bytes(b"Title\n\xff\n")
    commit_all(tmp_path, "add a record that is not text")

    facts = gather_diff_facts(tmp_path, base)
    report = classify(facts)

    assert [record.path for record in facts.records] == ["docs/designs/good.md"]
    assert (
        "record not read: docs/designs/bad.md is not UTF-8 text at the head"
        in report.notes
    )


def test_gate_globs_union_base_and_head(tmp_path: Path) -> None:
    """Dropping a pattern in the commit that edits its file hides nothing."""
    init_git_repo(tmp_path)
    _write(
        tmp_path,
        {
            "pyproject.toml": '[tool.forge.design]\ngate_files = ["policy"]\n',
            "policy/rules.cfg": "strict\n",
        },
    )
    commit_all(tmp_path, "base")
    base = git_stdout(tmp_path, "rev-parse", "HEAD").strip()
    _write(
        tmp_path,
        {
            "pyproject.toml": '[tool.forge.design]\ngate_files = ["other"]\n',
            "policy/rules.cfg": "loose\n",
        },
    )
    commit_all(tmp_path, "loosen the policy")

    facts = gather_diff_facts(tmp_path, base)

    assert facts.gate_globs == ("other", "policy")
    assert "gate file changed: policy/rules.cfg" in classify(facts).reasons


def test_gather_reads_committed_state(tmp_path: Path) -> None:
    """Every fact comes from the two commits; the working tree is only counted."""
    init_git_repo(tmp_path)
    body = "\n".join(f"Line {i} of a record." for i in range(20))
    _write(
        tmp_path,
        {
            "pyproject.toml": '[tool.forge]\nsource_dirs = ["src"]\n',
            "c4.toml": 'system = "S"\n',
            "src/app/__init__.py": '"""Old goal."""\n',
            "docs/api-digest.md": "## `app`\n\n- `f()`\n",
            "docs/architecture.dsl": '  a -> b "imports"\n',
            "docs/designs/old.md": f"{body}\n",
            "docs/designs/kept.md": "Title\n\n---\n\nText\n",
        },
    )
    commit_all(tmp_path, "base")
    base = git_stdout(tmp_path, "rev-parse", "HEAD").strip()
    git_stdout(tmp_path, "mv", "docs/designs/old.md", "docs/designs/new.md")
    _write(
        tmp_path,
        {
            "pyproject.toml": (
                '[tool.forge]\nsource_dirs = ["src"]\n'
                '[tool.forge.c4]\nconfig = "c4.toml"\n'
                '[tool.forge.design]\ngate_files = ["policy"]\n'
            ),
            "src/app/__init__.py": '"""New goal."""\n',
            "docs/api-digest.md": "## `app`\n\n- `f(a)`\n",
            "docs/architecture.dsl": '  a -> c "imports"\n',
            "docs/designs/kept.md": "Title\n\nText\nCommitted\n",
        },
    )
    commit_all(tmp_path, "change")
    _write(
        tmp_path,
        {"docs/designs/kept.md": "Working copy only\n", "notes.txt": "untracked\n"},
    )

    facts = gather_diff_facts(tmp_path, base)

    assert {"docs/designs/old.md", "docs/designs/new.md"} <= set(facts.changed)
    assert facts.goals == {"src/app/__init__.py": ("Old goal.", "New goal.")}
    assert facts.tables == {
        "c4": True,
        "precommit": False,
        "design": True,
        "design_gate": False,
    }
    assert facts.gate_globs == ("policy",)
    assert (facts.before, facts.after) == ({"app.f": "f()"}, {"app.f": "f(a)"})
    assert facts.edges_before == frozenset({("a", "b")})
    assert facts.edges_after == frozenset({("a", "c")})
    records = {record.path: record for record in facts.records}
    assert set(records) == {"docs/designs/kept.md", "docs/designs/new.md"}
    assert "Committed" in records["docs/designs/kept.md"].lines
    assert facts.dirty == ("docs/designs/kept.md", "notes.txt")
    assert "----" in facts.patches["docs/designs/kept.md"]
    assert "+Committed" in facts.patches["docs/designs/kept.md"]
