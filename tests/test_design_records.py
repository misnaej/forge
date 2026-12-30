"""Tests for forge.design_records — a record's claims against the code."""

from __future__ import annotations

from pathlib import Path

import pytest

from forge import design_requirements
from forge.design_anchors import SourceIndex
from forge.design_documents import (
    LINE_LENGTH_CAP,
    DesignFinding,
    has_blocking,
    parse_record,
)
from forge.design_records import Context, RecordInputs, check_records, run


_RECORD = "docs/designs/a.md"
_TESTS = {
    "tests/test_app.py": "def test_f(): ...\n",
    "tests/test_broken.py": "def test_g(:\n",
}
_INDEX = SourceIndex(
    modules={"app": "src/app/__init__.py", "app.core": "src/app/core.py"},
    symbols=frozenset(
        {"app.core.f", "app.core.LIMIT", "app.core.Foo", "app.core.Foo.run"}
    ),
    unparsable=(),
)


def _headed(header: str) -> str:
    """Wrap header lines in the record's opening fence.

    Args:
        header: TOML lines.

    Returns:
        Record text.
    """
    return f"```toml\n{header}\n```\n"


def _inputs(record_text: str, **overrides: object) -> RecordInputs:
    """Build commit-time inputs around one record.

    Args:
        record_text: Text of the record.
        **overrides: ``RecordInputs`` fields to replace.

    Returns:
        Inputs whose digests are present and equal.
    """
    fields: dict = {
        "records": [parse_record(_RECORD, record_text)],
        "index": _INDEX,
        "read_test": _TESTS.get,
        "before": {},
        "after": {},
        "changed": frozenset(),
        "context": Context.COMMIT,
    }
    return RecordInputs(**(fields | overrides))


def _of_kind(findings: list[DesignFinding], kind: str) -> list[DesignFinding]:
    """Keep the findings of one kind.

    Args:
        findings: Findings of a run.
        kind: Kind to keep.

    Returns:
        The matching findings, in order.
    """
    return [f for f in findings if f.kind == kind]


# ---------------------------------------------------------------------------
# Structural claims
# ---------------------------------------------------------------------------


def test_clean_record_passes() -> None:
    """True claims leave only the plan and the unverified claim, reported."""
    outcome = check_records(
        _inputs(
            _headed(
                'governs = ["app"]\n'
                'symbols = ["app.core", "app.core.LIMIT", "app.core.Foo.run"]\n'
                'planned = ["app.core.later"]\n'
                'invariants = ["AB-1 — tests/test_app.py::test_f"]\n'
                'unverified = ["refunds too"]'
            )
        )
    )

    assert [(f.kind, f.subject, f.blocking) for f in outcome.findings] == [
        ("unverified", _RECORD, False),
        ("plans", _RECORD, False),
    ]
    assert outcome.notes == []


@pytest.mark.parametrize(
    ("header", "fragment"),
    [
        ("extra = []", "unknown header key 'extra'"),
        ('governs = ["ap"]', "'ap' covers no module"),
        ('symbols = ["app.core.gone"]', "'app.core.gone', which does not exist"),
        ('planned = ["app.core.LIMIT"]', "'app.core.LIMIT', which now exists"),
        ('invariants = ["always true"]', "names no test"),
        (
            'invariants = ["x tests/test_none.py::test_f"]',
            "'tests/test_none.py' is missing, unreadable or outside the repository",
        ),
        ('invariants = ["x tests/test_app.py::test_no"]', "defines no test 'test_no'"),
        ('invariants = ["x tests/test_broken.py::test_g"]', "cannot be parsed"),
        (
            'invariants = ["x tests/test_app.py::test_f tests/test_app.py::test_no"]',
            "defines no test 'test_no'",
        ),
    ],
    ids=[
        "header-problem",
        "governs-stops-at-dot",
        "missing-symbol",
        "planned-constant-exists",
        "invariant-without-test",
        "missing-test-file",
        "missing-test",
        "unparsable-test-file",
        "second-reference-checked",
    ],
)
def test_structural_claims_block(header: str, fragment: str) -> None:
    """A false claim about code or tests blocks at commit time.

    Args:
        header: Header holding one false claim.
        fragment: Distinctive part of the finding.
    """
    findings = check_records(_inputs(_headed(header))).findings

    (finding,) = _of_kind(findings, "records")
    assert finding.blocking
    assert finding.subject == _RECORD
    assert fragment in finding.detail


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        (_headed("") + "x\n" * 148, ["records"]),
        (_headed("") + "x\n" * 147, []),
        ("x\n" * 151, []),
    ],
    ids=["header-151-lines", "header-150-lines", "headerless-151-lines"],
)
def test_cap_and_headerless(text: str, kinds: list[str]) -> None:
    """The cap counts the header and binds only records that have one.

    Args:
        text: Record text.
        kinds: Expected finding kinds.
    """
    assert [f.kind for f in check_records(_inputs(text)).findings] == kinds


_AT_CAP = "x" * LINE_LENGTH_CAP


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        (
            _headed("") + f"{_AT_CAP}\n{_AT_CAP}x\n",
            f"line 5 is longer than {LINE_LENGTH_CAP} characters",
        ),
        (
            _headed(f'invariants = ["""\n{_AT_CAP}\ntests/test_app.py::test_f"""]'),
            f"an invariant is longer than {LINE_LENGTH_CAP} characters",
        ),
    ],
    ids=["line", "invariant-over-short-lines"],
)
def test_overlong_line_blocks(text: str, fragment: str) -> None:
    """Text too long to search blocks, instead of being skipped in silence.

    Args:
        text: Record holding one overlong line or invariant.
        fragment: Distinctive part of the finding.
    """
    (finding,) = check_records(_inputs(text)).findings

    assert (finding.kind, finding.subject) == ("records", _RECORD)
    assert finding.blocking
    assert fragment in finding.detail


def test_unparsable_source_blocks() -> None:
    """Names in a broken source file cannot be confirmed, so it blocks."""
    index = SourceIndex(
        modules=_INDEX.modules,
        symbols=_INDEX.symbols,
        unparsable=("src/app/bad.py",),
    )

    (finding,) = check_records(
        _inputs(_headed('governs = ["app"]'), index=index)
    ).findings

    assert (finding.kind, finding.subject) == ("records", "src/app/bad.py")
    assert finding.blocking


# ---------------------------------------------------------------------------
# Claims that depend on when they are asked
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("context", "changed", "verdicts"),
    [
        (Context.COMMIT, frozenset(), [False]),
        (Context.DRAFT, frozenset(), [False]),
        (Context.READY, frozenset(), [True]),
        (Context.COMMIT, frozenset({_RECORD}), []),
        (Context.DRAFT, frozenset({_RECORD}), []),
        (Context.READY, frozenset({_RECORD}), []),
    ],
)
def test_anchor_matrix(
    context: Context, changed: frozenset[str], verdicts: list[bool]
) -> None:
    """A moved method under an untouched record blocks only at review.

    The record anchors the class, so this also shows a class anchor covers
    its methods.

    Args:
        context: When the check is asked.
        changed: Paths the change touches.
        verdicts: ``blocking`` of each expected ``anchors`` finding.
    """
    outcome = check_records(
        _inputs(
            _headed('symbols = ["app.core.Foo"]'),
            before={"app.core.Foo.run": "run(self)", "app.core.f": "f()"},
            after={"app.core.Foo.run": "run(self, n)", "app.core.f": "f(a)"},
            context=context,
            changed=changed,
        )
    )

    assert [f.kind for f in outcome.findings] == ["anchors"] * len(verdicts)
    assert [f.blocking for f in outcome.findings] == verdicts
    assert all("'app.core.Foo.run'" in f.detail for f in outcome.findings)


@pytest.mark.parametrize(
    ("context", "changed", "blocking"),
    [
        (Context.COMMIT, frozenset({_RECORD}), False),
        (Context.DRAFT, frozenset({_RECORD}), False),
        (Context.READY, frozenset(), False),
        (Context.READY, frozenset({_RECORD}), True),
    ],
)
def test_plan_matrix(
    context: Context, changed: frozenset[str], *, blocking: bool
) -> None:
    """An open plan blocks only at review of a change touching its record.

    Args:
        context: When the check is asked.
        changed: Paths the change touches.
        blocking: Expected verdict.
    """
    (finding,) = check_records(
        _inputs(
            _headed('planned = ["app.core.later"]'), context=context, changed=changed
        )
    ).findings

    assert finding.kind == "plans"
    assert finding.blocking is blocking
    assert "app.core.later" in finding.detail


@pytest.mark.parametrize(
    ("digests", "fragment"),
    [
        ({"after": None}, "the tree keeps no API digest"),
        ({"before": None}, "no base given"),
        ({"before": {}}, None),
    ],
    ids=["no-digest-in-tree", "no-digest-at-base", "empty-digest-compared"],
)
def test_anchor_skip_is_stated(digests: dict, fragment: str | None) -> None:
    """A comparison that did not run says so; an empty digest did run.

    Args:
        digests: Digest fields to override.
        fragment: Distinctive part of the note, or None for no note.
    """
    notes = check_records(_inputs(_headed('governs = ["app"]'), **digests)).notes

    assert len(notes) == (0 if fragment is None else 1)
    assert all(str(fragment) in note for note in notes)


# ---------------------------------------------------------------------------
# run — from a repository tree
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("record", "refused"),
    [
        (None, False),
        ("prose, no header\n", True),
        (_headed('governs = ["app"]'), True),
    ],
    ids=["no-directory", "headerless-only", "headed"],
)
def test_ready_without_changed_set_is_refused(
    tmp_path: Path, record: str | None, *, refused: bool
) -> None:
    """Review time needs the changed set wherever ``docs/designs/`` exists.

    Args:
        record: Text of the one record, or None for no directory.
        refused: Whether the run is refused.
    """
    (tmp_path / "src" / "app").mkdir(parents=True)
    (tmp_path / "src" / "app" / "__init__.py").write_text("", encoding="utf-8")
    if record is not None:
        (tmp_path / "docs" / "designs").mkdir(parents=True)
        (tmp_path / _RECORD).write_text(record, encoding="utf-8")

    outcome = run(tmp_path, context=Context.READY, changed=None, base_digest=None)

    assert [(f.kind, f.subject, f.blocking) for f in outcome.findings] == (
        [("records", "context ready", True)] if refused else []
    )


def test_run_reads_tree_and_base_digest(tmp_path: Path) -> None:
    """Source, tests, records and both digests are read from their places.

    The second record plans a name that sits in a file that does not parse:
    whether it exists is unknown, so the run blocks on the file.
    """
    contents = {
        "pyproject.toml": '[tool.forge]\nsource_dirs = ["src"]\n',
        "src/app/__init__.py": "",
        "src/app/core.py": "def f(a): ...\n",
        "src/app/bad.py": "def g(:\n",
        "tests/test_app.py": "def test_f(): ...\n",
        "docs/api-digest.md": "## `app.core`\n\n- `f(a)`\n",
        _RECORD: _headed(
            'symbols = ["app.core.f"]\ninvariants = ["x tests/test_app.py::test_f"]'
        ),
        "docs/designs/b.md": _headed('planned = ["app.bad.g"]'),
    }
    for relpath, text in contents.items():
        path = tmp_path / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    outcome = run(
        tmp_path,
        context=Context.COMMIT,
        changed=frozenset(),
        base_digest="## `app.core`\n\n- `f()`\n",
    )

    assert [(f.kind, f.subject, f.blocking) for f in outcome.findings] == [
        ("records", "src/app/bad.py", True),
        ("anchors", _RECORD, False),
        ("plans", "docs/designs/b.md", False),
    ]
    assert outcome.notes == []


def test_forge_own_documents_have_no_blocking_finding() -> None:
    """Forge's own requirements and records satisfy the checks they specify."""
    root = Path(__file__).resolve().parents[1]

    requirements = design_requirements.run(root)
    records = run(
        root, context=Context.COMMIT, changed=frozenset(), base_digest=None
    ).findings

    findings = [*requirements, *records]
    assert not has_blocking(findings), "\n".join(f.line() for f in findings)
