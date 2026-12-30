"""Tests for forge.design_requirements — form, attribution and citations."""

from __future__ import annotations

import pytest

from forge.design_documents import (
    LINE_LENGTH_CAP,
    DesignFinding,
    RequirementFile,
    parse_record,
    parse_requirements,
)
from forge.design_requirements import (
    check_requirements,
    source_problem,
    statement_problems,
)


_SOURCE = "  Source: stated by Ana Diaz, 2026-02-03."


def _file(text: str, path: str = "docs/requirements/a.md") -> RequirementFile:
    """Parse requirement text.

    Args:
        text: File content.
        path: Repo-relative path to report.

    Returns:
        The parsed file.
    """
    return parse_requirements(path, text)


def _entry(req_id: str, statement: str = "The gate MUST refuse.") -> str:
    """Write one attributed entry.

    Args:
        req_id: Requirement ID.
        statement: Requirement statement.

    Returns:
        Entry text ending in a blank line.
    """
    return f"- {req_id}: {statement}\n{_SOURCE}\n\n"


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
# Statement form
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "The gate MUST refuse, name the file, and exit.",
        "The gate MUST NOT refuse.",
        "When a, b, the gate MUST refuse.",
        "If x fails, then the gate MUST refuse.",
        "Where f, the gate MAY refuse.",
        "Where f, when t, the gate SHOULD refuse.",
        "Where f, if t, then the gate SHOULD NOT refuse.",
        "The gate MUST cite AB-1.",
        "The gate MUST cite UTF-8.",
    ],
)
def test_accepted_statements(statement: str) -> None:
    """Every accepted shape passes, commas and cited IDs included.

    Args:
        statement: A well-formed statement.
    """
    assert statement_problems(statement) == []


@pytest.mark.parametrize(
    ("statement", "kind"),
    [
        ("The gate refuses.", "keyword"),
        ("The gate MUST refuse and SHOULD log.", "keyword"),
        ("The gate MUST refuse", "sentence"),
        ("The gate MUST refuse. It exits.", "sentence"),
        ("When x, then the gate MUST refuse.", "ears"),
        ("While x, the gate MUST refuse.", "ears"),
        ("When x the gate MUST refuse.", "ears"),
        ("A gate MUST refuse.", "ears"),
        ("The MUST refuse.", "ears"),
        ("When x, the MUST refuse.", "ears"),
        ("The gate MUST.", "ears"),
        ("The gate MUST refuse ALL input.", "ears"),
        ("The gate MUST refuse Where b.", "ears"),
    ],
)
def test_refused_statements(statement: str, kind: str) -> None:
    """Each defect is refused once, under its own kind.

    Args:
        statement: A statement with one defect.
        kind: The kind it is refused as.
    """
    assert [k for k, _ in statement_problems(statement)] == [kind]


@pytest.mark.parametrize(
    "statement",
    ["If x fails, the gate MUST refuse.", "Where f, if t, the gate MUST refuse."],
)
def test_if_without_then_is_refused(statement: str) -> None:
    """A fault condition needs ``then``, and only the form is to be fixed.

    Args:
        statement: A fault condition missing ``then``.
    """
    ((kind, detail),) = statement_problems(statement)

    assert kind == "ears"
    assert "fix the form only, never what the entry obliges" in detail


# ---------------------------------------------------------------------------
# Source line
# ---------------------------------------------------------------------------


def test_well_formed_source_line_is_accepted() -> None:
    """A person and a real date are all the line needs."""
    assert source_problem(_SOURCE) is None


@pytest.mark.parametrize(
    ("source", "fragment"),
    [
        (None, "must read"),
        ("Source: stated by Ana Diaz, 2026-02-03.", "must read"),
        ("    Source: stated by Ana Diaz, 2026-02-03.", "must read"),
        ("  Source: stated by Ana Diaz, 2026-02-03", "must read"),
        ("  Source: stated by Ana Diaz, 2026-02-30.", "not a calendar date"),
    ],
    ids=["missing", "no-indent", "four-spaces", "no-full-stop", "impossible-date"],
)
def test_source_line_form(source: str | None, fragment: str) -> None:
    """Every departure from the one accepted form is refused.

    Args:
        source: The line after the statement, or None.
        fragment: Distinctive part of the problem.
    """
    problem = source_problem(source)

    assert problem is not None
    assert fragment in problem


@pytest.mark.parametrize(
    "person",
    [
        "the Agent",
        "Inferred",
        "Best Practice",
        "The Code",
        "hearsay",
        "a TOOL",
        "Assistant",
        "ai",
        "Bot",
        "llm",
        "the Model",
    ],
)
def test_source_must_be_a_person(person: str) -> None:
    """Whatever is not a person is refused, in any case.

    Args:
        person: Text in the person's place.
    """
    problem = source_problem(f"  Source: stated by {person}, 2026-02-03.")

    assert problem is not None
    assert "is not a person" in problem


def test_a_name_containing_a_denied_word_is_a_person() -> None:
    """Denied words match whole words only."""
    assert source_problem("  Source: stated by Abbot Toole, 2026-02-03.") is None


# ---------------------------------------------------------------------------
# File and directory level
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "kind", "subject"),
    [
        (_file("prose\n" * 151), "cap", "docs/requirements/a.md"),
        (_file("\n- ab-1: x\n"), "entry", "docs/requirements/a.md:2"),
        (_file("\n\n```\nsample\n"), "entry", "docs/requirements/a.md:3"),
        (
            RequirementFile("docs/requirements/a.md", 0, (), (), unreadable=True),
            "entry",
            "docs/requirements/a.md",
        ),
    ],
    ids=["over-cap", "malformed", "unclosed-fence", "unreadable"],
)
def test_file_level_findings(file: RequirementFile, kind: str, subject: str) -> None:
    """A defect of the file blocks and says where it is.

    Args:
        file: Parsed file with one defect.
        kind: Expected finding kind.
        subject: Expected finding subject.
    """
    (finding,) = check_requirements([file], [])

    assert (finding.kind, finding.subject) == (kind, subject)
    assert finding.blocking


def test_file_at_the_cap_passes() -> None:
    """150 lines is within the cap."""
    assert check_requirements([_file("prose\n" * 150)], []) == []


def test_overlong_line_blocks() -> None:
    """A line over the length cap blocks where it stands; one at the cap passes."""
    at_cap = "x" * LINE_LENGTH_CAP

    (finding,) = check_requirements([_file(f"{at_cap}\n{at_cap}x\n")], [])

    assert (finding.kind, finding.subject) == ("entry", "docs/requirements/a.md:2")
    assert finding.blocking
    assert f"longer than {LINE_LENGTH_CAP} characters" in finding.detail


def test_bad_source_line_blocks_its_entry() -> None:
    """The attribution check is applied to every entry of a file."""
    findings = check_requirements(
        [_file("- AB-1: The gate MAY refuse.\n\nprose\n")], []
    )

    assert [(f.kind, f.subject, f.blocking) for f in findings] == [
        ("source", "AB-1", True)
    ]


def test_duplicate_id_across_files() -> None:
    """An ID defined in two files blocks and names both places."""
    findings = check_requirements(
        [
            _file(_entry("AB-1"), "docs/requirements/a.md"),
            _file("\n" + _entry("AB-1"), "docs/requirements/b.md"),
        ],
        [],
    )

    (finding,) = _of_kind(findings, "unique")
    assert finding.blocking
    assert finding.subject == "AB-1"
    assert "docs/requirements/b.md:2" in finding.detail
    assert "docs/requirements/a.md:1" in finding.detail


def test_undefined_citation_blocks_once_per_document() -> None:
    """An undefined ID with a known prefix is a broken citation.

    It is caught in a record without a header too, and repeating it in the
    same document adds nothing.
    """
    record = parse_record("docs/designs/a.md", "Prose: DC-9, DC-1.\nAgain DC-9.\n")

    findings = check_requirements([_file(_entry("DC-1"))], [record])

    (finding,) = _of_kind(findings, "citation")
    assert finding.blocking
    assert finding.subject == "DC-9"
    assert finding.path == "docs/designs/a.md"


def test_unknown_prefix_is_reported_not_blocking() -> None:
    """``UTF-8`` looks like an ID; it is said, and the change passes."""
    findings = check_requirements(
        [_file(_entry("DC-1", "The gate MUST read UTF-8."))], []
    )

    (finding,) = _of_kind(findings, "prefix")
    assert finding.subject == "UTF-8"
    assert not any(f.blocking for f in findings)


def test_no_requirement_defined_means_no_citation_check() -> None:
    """A repo with records but no requirement cites nothing."""
    record = parse_record("docs/designs/a.md", "Prose: DC-9 and UTF-8.\n")

    assert check_requirements([], [record]) == []


def test_open_only_for_binding_unheld() -> None:
    """Only a MUST or MUST NOT without a test is open, and it never blocks."""
    entries = "".join(
        _entry(req_id, f"The gate {keyword} refuse.")
        for req_id, keyword in (
            ("AB-1", "MUST"),
            ("AB-2", "MUST NOT"),
            ("AB-3", "SHOULD"),
            ("AB-4", "MAY"),
            ("AB-5", "MUST"),
        )
    )
    record = parse_record("docs/designs/a.md", "AB-5 — tests/test_a.py::test_a\n")

    findings = check_requirements([_file(entries)], [record])

    assert [(f.kind, f.subject) for f in findings] == [
        ("open", "AB-1"),
        ("open", "AB-2"),
    ]
    assert not any(f.blocking for f in findings)
