"""Tests for forge.design_documents — the two document formats and verdict lines."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from forge.design_documents import (
    LINE_LENGTH_CAP,
    DesignFinding,
    cited_ids,
    find_test_references,
    held_ids,
    parse_record,
    parse_requirements,
    read_records,
    read_requirements,
)


if TYPE_CHECKING:
    from pathlib import Path


# ---------------------------------------------------------------------------
# Verdict lines and cited IDs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("finding", "expected"),
    [
        (DesignFinding("ears", "AB-1", "x", blocking=True), "BLOCKING ears AB-1: x"),
        (DesignFinding("open", "AB-1", "x", blocking=False), "reported open AB-1: x"),
        (
            DesignFinding(
                "entry", "a\nb", "c\nBLOCKING ears AB-2: forged", blocking=False
            ),
            r"reported entry a\nb: c\nBLOCKING ears AB-2: forged",
        ),
    ],
    ids=["blocking", "reported", "newlines-escaped"],
)
def test_finding_line_shape_and_escaping(finding: DesignFinding, expected: str) -> None:
    """A finding is one line, and document text cannot forge a second one.

    Args:
        finding: Finding to render.
        expected: The exact verdict line.
    """
    assert finding.line() == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("see AB-1.", ["AB-1"]),
        ("held (AB-12) twice AB-12", ["AB-12", "AB-12"]),
        ("XAB-12a", []),
        ("foo-AB-1", []),
        ("ab-1", []),
        ("A-1", []),
    ],
)
def test_cited_ids_boundaries(text: str, expected: list[str]) -> None:
    """Only a whole ID-shaped token counts as a citation.

    Args:
        text: Document text.
        expected: Tokens found, in order.
    """
    assert cited_ids(text) == expected


# ---------------------------------------------------------------------------
# Design records
# ---------------------------------------------------------------------------


_FIVE_KEYS = """```toml
governs = ["app"]
symbols = ["app.f"]
planned = ["app.g"]
invariants = ["AB-1 — tests/test_a.py::test_a"]
unverified = ["maybe"]
```
"""


def test_parse_record_header_reads_the_five_keys() -> None:
    """Blank lines may precede the header; a later toml fence is a sample."""
    record = parse_record(
        "docs/designs/a.md", f"\n\n{_FIVE_KEYS}\n```toml\nnonsense = 1\n```\n"
    )

    assert record.has_header
    assert record.problems == ()
    assert record.governs == ("app",)
    assert record.symbols == ("app.f",)
    assert record.planned == ("app.g",)
    assert record.invariants == ("AB-1 — tests/test_a.py::test_a",)
    assert record.unverified == ("maybe",)


def test_prose_before_the_fence_means_no_header() -> None:
    """A toml fence after prose is a sample, so the record is unheadered."""
    record = parse_record("docs/designs/a.md", f"# Title\n\n{_FIVE_KEYS}")

    assert not record.has_header
    assert record.governs == ()


@pytest.mark.parametrize(
    ("bad_line", "fragment"),
    [
        ('extra = ["x"]', "unknown header key 'extra'"),
        ('symbols = "app.f"', "'symbols' must be a list of strings"),
        ('symbols = ["app.f", 3]', "'symbols' must be a list of strings"),
    ],
    ids=["unknown-key", "string-value", "non-string-item"],
)
def test_bad_header_key_is_reported_and_good_keys_survive(
    bad_line: str, fragment: str
) -> None:
    """One bad key is a problem of its own; the others are still read.

    Args:
        bad_line: Offending header line.
        fragment: Distinctive part of the problem.
    """
    record = parse_record(
        "docs/designs/a.md", f'```toml\ngoverns = ["app"]\n{bad_line}\n```\n'
    )

    assert record.has_header
    assert len(record.problems) == 1
    assert fragment in record.problems[0]
    assert record.symbols == ()
    assert record.governs == ("app",)


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ('```toml\ngoverns = ["app"]\n', "never closed"),
        ("```toml\ngoverns = [\n```\n", "not valid TOML"),
        (f"```toml\ngoverns = {'[' * 500}\n{']' * 500}\n```\n", "nested too deeply"),
    ],
    ids=["unclosed", "invalid-toml", "too-deep"],
)
def test_unusable_header_is_a_problem_not_a_missing_header(
    text: str, fragment: str
) -> None:
    """A broken header still counts as a header, so the record is checked.

    Args:
        text: Record text.
        fragment: Distinctive part of the problem.
    """
    record = parse_record("docs/designs/a.md", text)

    assert record.has_header
    assert len(record.problems) == 1
    assert fragment in record.problems[0]
    assert record.governs == ()


def test_held_ids_needs_same_line() -> None:
    """An ID is held only by a test reference on its own physical line."""
    record = parse_record(
        "docs/designs/a.md",
        "Prose, no header.\n"
        "- AB-1 is held by tests/test_a.py::test_a\n"
        "- AB-2 is not:\n"
        "  tests/test_a.py::test_b\n",
    )

    assert not record.has_header
    assert held_ids([record]) == {"AB-1"}


@pytest.mark.parametrize("filler", ["a", "a/", "a.py"])
def test_find_test_references_is_bounded_by_line_length(filler: str) -> None:
    """A line over the cap is not searched; one at the cap still is.

    The 16,000-character line is path text throughout, the input a path
    search backtracks over, so an unbounded search would stall right here.

    Args:
        filler: Path text the long line repeats.
    """
    reference = "tests/test_a.py::test_a"
    crafted = (filler * 16_000)[: 16_000 - len(reference)] + reference
    at_cap = reference.rjust(LINE_LENGTH_CAP)

    assert find_test_references(crafted) == []
    assert find_test_references(at_cap) == [("tests/test_a.py", "test_a")]
    assert find_test_references(f" {at_cap}") == []


# ---------------------------------------------------------------------------
# Requirement files
# ---------------------------------------------------------------------------


_SOURCE = "  Source: stated by Ana Diaz, 2026-02-03."


@pytest.mark.parametrize(
    ("tail", "source"),
    [
        (f"\n{_SOURCE}\n", _SOURCE),
        ("\n\nprose\n", ""),
        ("\n- another bullet\n", "- another bullet"),
        ("", None),
    ],
    ids=["source-line", "blank-line", "next-bullet", "end-of-file"],
)
def test_parse_requirements_statement_end(tail: str, source: str | None) -> None:
    """Wrapped lines join with single spaces up to the end of the statement.

    Args:
        tail: Text following the wrapped statement.
        source: The line expected directly after the statement.
    """
    parsed = parse_requirements(
        "docs/requirements/a.md",
        f"# Title\n\n- AB-1: The gate MUST\n    refuse\n  the file.{tail}",
    )

    (entry,) = parsed.entries
    assert entry.id == "AB-1"
    assert entry.line == 3
    assert entry.statement == "The gate MUST refuse the file."
    assert entry.source == source


@pytest.mark.parametrize(
    "bullet",
    [
        "- ab-2: x",
        "* AB-3: x",
        " - AB-4: x",
        "- AB-6:",
        "- AB-7:x",
        "- ABCDEFGHIJ-1: x",
    ],
)
def test_malformed_entries_are_kept_apart(bullet: str) -> None:
    """A mistyped requirement is reported, never read as prose.

    Args:
        bullet: A line that looks like an entry but is not one.
    """
    parsed = parse_requirements("docs/requirements/a.md", f"# Title\n{bullet}\n")

    assert parsed.entries == ()
    assert parsed.malformed == ((2, bullet.strip()),)


@pytest.mark.parametrize("bullet", ["- UTF-8 is prose", "- AB-5 text", "- plain"])
def test_ordinary_bullets_are_prose(bullet: str) -> None:
    """A bullet without an ID and colon is neither an entry nor a mistake.

    Args:
        bullet: An ordinary prose bullet.
    """
    parsed = parse_requirements("docs/requirements/a.md", f"{bullet}\n")

    assert parsed.entries == ()
    assert parsed.malformed == ()


def test_fences_in_requirements() -> None:
    """A closed fence is a sample; an unclosed one is reported where it opens."""
    parsed = parse_requirements(
        "docs/requirements/a.md",
        "```\n- AB-1: sample.\n```\n"
        "- AB-2: The gate MUST refuse.\n"
        "\n```markdown\n- AB-3: hidden.\n",
    )

    assert [entry.id for entry in parsed.entries] == ["AB-2"]
    assert parsed.malformed == ((6, "code fence is never closed"),)


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------


def test_readers_scope_and_unreadable(tmp_path: Path) -> None:
    """Readers skip the format page and subdirectories, never an unreadable file."""
    assert read_requirements(tmp_path) == []
    assert read_records(tmp_path) == []

    requirements = tmp_path / "docs" / "requirements"
    designs = tmp_path / "docs" / "designs"
    for folder in (requirements / "nested", designs / "nested"):
        folder.mkdir(parents=True)
        (folder / "deep.md").write_text("- AB-9: deep.\n", encoding="utf-8")
    (requirements / "README.md").write_text("- AB-1: sample.\n", encoding="utf-8")
    (requirements / "good.md").write_text("- AB-2: x.\n", encoding="utf-8")
    (requirements / "latin.md").write_bytes(b"- AB-3: caf\xe9.\n")
    (designs / "latin.md").write_bytes(b"caf\xe9\n")

    files = {file.path: file for file in read_requirements(tmp_path)}
    (record,) = read_records(tmp_path)

    assert set(files) == {"docs/requirements/good.md", "docs/requirements/latin.md"}
    assert not files["docs/requirements/good.md"].unreadable
    assert files["docs/requirements/latin.md"].unreadable
    assert record.path == "docs/designs/latin.md"
    assert record.has_header
    assert "UTF-8" in record.problems[0]
