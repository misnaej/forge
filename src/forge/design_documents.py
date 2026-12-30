"""Design-document formats: requirement files, design records, findings.

Requirement files (``docs/requirements/``) and design records
(``docs/designs/``) are read here and nowhere else, so the two checks
cannot disagree about what an ID looks like, where an entry ends, what a
record header may hold, or how a verdict line is written.

Parsing never raises on a malformed document. A defect is carried on the
parsed value (a record's ``problems``, a file's ``malformed`` entries), so
one bad document cannot hide the findings of the others, and what cannot be
read is reported as unknown rather than passed.

The parsers take text; only the readers taking the repository root touch
the filesystem.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from forge.audit.common import (
    Finding,
    Scope,
    Severity,
    sanitize_log_text,
    write_log,
)
from forge.git_utils import code_health_dir


if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path


LINE_CAP: Final[int] = 150
# Longest line a document may hold. Every line is searched for IDs and test
# references, so without a bound one crafted line could stall the check;
# no real entry or invariant comes near it.
LINE_LENGTH_CAP: Final[int] = 1000
REQUIREMENTS_DIR: Final[str] = "docs/requirements"
DESIGNS_DIR: Final[str] = "docs/designs"
FORMAT_PAGE: Final[str] = "README.md"
RECORD_KEYS: Final[tuple[str, ...]] = (
    "governs",
    "symbols",
    "planned",
    "invariants",
    "unverified",
)

_ID_BODY: Final[str] = r"[A-Z][A-Z0-9]{1,7}-\d+"
# A requirement ID wherever it is cited. The guards on both sides keep a
# longer token (`XDC-12a`, `foo-DC-1`) from being read as an ID inside it.
ID_RE: Final[re.Pattern[str]] = re.compile(
    rf"(?<![A-Za-z0-9-]){_ID_BODY}(?![A-Za-z0-9])"
)
# `tests/test_foo.py::test_bar` — a path ending in `.py`, then one name. The
# lookbehind lets a match start only where a path token starts, which keeps
# the search linear over a long run of path characters.
TEST_REF_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w./-])(?P<path>[\w.-]+(?:/[\w.-]+)*\.py)::(?P<name>\w+)"
)
_TEST_REF_MARK: Final[str] = ".py::"
# A well-formed entry opening: `- <ID>: <statement start>`, at column 0.
_ENTRY_RE: Final[re.Pattern[str]] = re.compile(
    rf"^- (?P<id>{_ID_BODY}): (?P<rest>\S.*)$"
)
# Any bullet whose head is ID-shaped and followed by a colon — an entry
# somebody meant to write, whatever is wrong with its marker, indent or ID.
_ENTRY_LIKE_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*[-*+]\s+[A-Za-z][A-Za-z0-9]*-\d+\s*:"
)
_BULLET_RE: Final[re.Pattern[str]] = re.compile(r"^\s*[-*+]\s")
_FENCE: Final[str] = "```"
_TOML_FENCE: Final[str] = "```toml"


@dataclass(frozen=True)
class DesignFinding:
    """One verdict line of a design-document check.

    Attributes:
        kind: The check that produced it (``ears``, ``records``, …).
        subject: What the finding is about: a requirement ID, a record
            path, a dotted name.
        detail: One line saying what is wrong and, where it helps, the fix.
        blocking: Whether the finding refuses the commit or review.
        path: Repo-relative file the finding points into, for the log.
    """

    kind: str
    subject: str
    detail: str
    blocking: bool
    path: str = ""

    def line(self) -> str:
        """Render the stdout verdict line.

        Subject and detail can carry text read from a document, so both are
        escaped: an embedded newline must not forge a second verdict line.

        Returns:
            ``<BLOCKING|reported> <kind> <subject>: <detail>``.
        """
        verdict = "BLOCKING" if self.blocking else "reported"
        return (
            f"{verdict} {self.kind} {sanitize_log_text(self.subject)}: "
            f"{sanitize_log_text(self.detail)}"
        )

    def as_audit_finding(self, audit: str) -> Finding:
        """Convert to the shared audit record ``write_log`` renders.

        Args:
            audit: Log name the finding is written under.

        Returns:
            A ``HIGH`` finding when blocking, ``LOW`` otherwise.
        """
        return Finding(
            audit=audit,
            severity=Severity.HIGH if self.blocking else Severity.LOW,
            path=self.path or self.subject,
            line=0,
            message=f"{self.kind} {self.subject}: {self.detail}",
        )


def has_blocking(findings: Iterable[DesignFinding]) -> bool:
    """Report whether any finding refuses.

    Args:
        findings: Findings of one check run.

    Returns:
        True when at least one finding is blocking.
    """
    return any(f.blocking for f in findings)


def render_lines(findings: Sequence[DesignFinding], notes: Sequence[str]) -> list[str]:
    """Render a run as stdout lines: notes first, then one line per finding.

    Args:
        findings: Findings of one check run.
        notes: Statements about what was *not* checked (a skipped
            comparison must be said, never read as clean).

    Returns:
        Lines without trailing newlines.
    """
    return [*(sanitize_log_text(n) for n in notes), *(f.line() for f in findings)]


def write_findings_log(
    root: Path,
    name: str,
    findings: Sequence[DesignFinding],
    notes: Sequence[str],
) -> Path:
    """Write a check's findings to ``code_health/<name>.log``.

    Args:
        root: Repository root.
        name: Check name; also the log's file stem.
        findings: Findings of the run.
        notes: What the run skipped, carried into the summary so a reader
            of the log sees the same caveats as a reader of stdout.

    Returns:
        Path of the written log.
    """
    blocking = sum(1 for f in findings if f.blocking)
    summary = f"{blocking} blocking, {len(findings) - blocking} reported"
    if notes:
        summary += "\n" + "\n".join(sanitize_log_text(n) for n in notes)
    return write_log(
        name,
        [f.as_audit_finding(name) for f in findings],
        summary,
        output=code_health_dir(root) / f"{name}.log",
        scope=Scope.FULL,
    )


def read_text(path: Path) -> str | None:
    """Read a UTF-8 text file, or None when it cannot be read.

    Args:
        path: File to read.

    Returns:
        The content, or None for a missing, unreadable or non-UTF-8 file.
    """
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def find_test_references(text: str) -> list[tuple[str, str]]:
    """Return the ``(path, test name)`` pairs one line of text cites.

    Args:
        text: One line, or one invariant.

    Returns:
        Every reference in order; none for a text longer than
        :data:`LINE_LENGTH_CAP`. The checks report such a line, except in
        a record without a usable header.
    """
    if _TEST_REF_MARK not in text or len(text) > LINE_LENGTH_CAP:
        return []
    return TEST_REF_RE.findall(text)


def overlong_lines(lines: Sequence[str]) -> list[int]:
    """Return the 1-based numbers of lines over :data:`LINE_LENGTH_CAP`.

    Args:
        lines: A document's lines.

    Returns:
        The line numbers, in order.
    """
    return [n for n, line in enumerate(lines, 1) if len(line) > LINE_LENGTH_CAP]


def cited_ids(text: str) -> list[str]:
    """Return every requirement-ID-shaped token in *text*, in order.

    Args:
        text: Any document text.

    Returns:
        The tokens, duplicates kept.
    """
    return ID_RE.findall(text)


def _document_paths(root: Path, directory: str) -> list[Path]:
    """List the markdown files directly inside a document directory.

    Args:
        root: Repository root.
        directory: Repo-relative directory.

    Returns:
        Sorted ``*.md`` files, non-recursive; empty when the directory is
        absent, which is a repo that has not adopted the documents.
    """
    folder = root / directory
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.md") if p.is_file())


@dataclass(frozen=True)
class Record:
    """One design record.

    Attributes:
        path: Repo-relative path.
        lines: Every physical line, header included — the held-requirement
            scan and the line cap both read the whole file.
        has_header: Whether the record opens with a ``toml`` fence. The
            record check skips one without it, so a repo can adopt the
            format one record at a time; its ID citations are still
            checked.
        problems: Why the header could not be used, one line each.
        governs: Dotted module prefixes the record governs.
        symbols: Dotted names the record anchors; they must exist.
        planned: Dotted names the record plans; they must not exist yet.
        invariants: One-line claims, each naming the test that holds it.
        unverified: Claims the author marks as not yet verified.
    """

    path: str
    lines: tuple[str, ...]
    has_header: bool = False
    problems: tuple[str, ...] = ()
    governs: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    planned: tuple[str, ...] = ()
    invariants: tuple[str, ...] = ()
    unverified: tuple[str, ...] = ()


def _header_text(lines: Sequence[str]) -> tuple[bool, str | None]:
    """Locate the ``toml`` header of a record.

    Only a fence that is the first non-blank content is the header; a later
    ``toml`` fence is a sample inside the prose.

    Args:
        lines: The record's lines.

    Returns:
        ``(has_header, body)`` — body is None when the fence never closes.
    """
    start = next((i for i, line in enumerate(lines) if line.strip()), None)
    if start is None or lines[start].strip() != _TOML_FENCE:
        return False, None
    for end in range(start + 1, len(lines)):
        if lines[end].strip() == _FENCE:
            return True, "\n".join(lines[start + 1 : end])
    return True, None


def _header_fields(body: str) -> tuple[dict[str, tuple[str, ...]], list[str]]:
    """Read the five record keys out of a header body.

    Args:
        body: TOML text between the fences.

    Returns:
        ``(fields, problems)`` — a key with a problem is left out of
        *fields*, so no later check runs on a value of the wrong shape.
    """
    try:
        table = tomllib.loads(body)
    except tomllib.TOMLDecodeError as exc:
        return {}, [f"header is not valid TOML ({exc})"]
    except RecursionError:
        return {}, ["header is not valid TOML (nested too deeply to parse)"]
    fields: dict[str, tuple[str, ...]] = {}
    problems: list[str] = []
    for key, value in table.items():
        if key not in RECORD_KEYS:
            problems.append(
                f"unknown header key '{key}' (known: {', '.join(RECORD_KEYS)})"
            )
        elif not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            problems.append(f"header key '{key}' must be a list of strings")
        else:
            fields[key] = tuple(value)
    return fields, problems


def parse_record(path: str, text: str) -> Record:
    """Parse one design record.

    Args:
        path: Repo-relative path, kept for findings.
        text: The record's content.

    Returns:
        The record; header defects are carried in ``problems`` rather than
        raised, so one bad record never hides the findings of the others.
    """
    lines = tuple(text.splitlines())
    has_header, body = _header_text(lines)
    if not has_header:
        return Record(path=path, lines=lines)
    if body is None:
        return Record(
            path=path,
            lines=lines,
            has_header=True,
            problems=("header fence is never closed",),
        )
    fields, problems = _header_fields(body)
    problems.extend(
        f"line {number} is longer than {LINE_LENGTH_CAP} characters"
        for number in overlong_lines(lines)
    )
    return Record(
        path=path,
        lines=lines,
        has_header=True,
        problems=tuple(problems),
        governs=fields.get("governs", ()),
        symbols=fields.get("symbols", ()),
        planned=fields.get("planned", ()),
        invariants=fields.get("invariants", ()),
        unverified=fields.get("unverified", ()),
    )


def read_records(root: Path) -> list[Record]:
    """Read every design record under ``docs/designs/``.

    Args:
        root: Repository root.

    Returns:
        Records in path order; an unreadable file is a record whose
        problem says so.
    """
    records: list[Record] = []
    for file in _document_paths(root, DESIGNS_DIR):
        rel = file.relative_to(root).as_posix()
        text = read_text(file)
        if text is None:
            records.append(
                Record(
                    path=rel,
                    lines=(),
                    has_header=True,
                    problems=("file cannot be read as UTF-8 text",),
                )
            )
        else:
            records.append(parse_record(rel, text))
    return records


def held_ids(records: Iterable[Record]) -> set[str]:
    """Return the requirement IDs some record holds with a test.

    An ID is held when it shares one physical line with a test reference,
    anywhere in any record — headerless records included, so a requirement
    can be held before its record adopts the header.

    Args:
        records: Every design record.

    Returns:
        The held IDs.
    """
    held: set[str] = set()
    for record in records:
        for line in record.lines:
            if find_test_references(line):
                held.update(cited_ids(line))
    return held


@dataclass(frozen=True)
class Requirement:
    """One requirement entry.

    Attributes:
        id: The entry's ID.
        statement: The statement, wrapped lines joined by single spaces.
        path: Repo-relative path of the file.
        line: 1-based line of the entry's bullet.
        source: The line directly after the statement, verbatim, or None
            when the statement is the last line of the file.
    """

    id: str
    statement: str
    path: str
    line: int
    source: str | None


@dataclass(frozen=True)
class RequirementFile:
    """One requirement file.

    Attributes:
        path: Repo-relative path.
        line_count: Physical line count, for the cap.
        entries: Well-formed entries, in file order.
        malformed: ``(line number, text)`` of bullets that look like an
            entry but are not one, of a code fence that never closes, and
            of lines over :data:`LINE_LENGTH_CAP`.
        unreadable: True when the file could not be read; it then holds no
            entries, and the check must say so rather than pass it.
    """

    path: str
    line_count: int
    entries: tuple[Requirement, ...]
    malformed: tuple[tuple[int, str], ...]
    unreadable: bool = False


def _statement_end(lines: Sequence[str], start: int) -> int:
    """Return the index of the first line after a statement.

    Args:
        lines: The file's lines.
        start: Index of the entry's bullet line.

    Returns:
        Index of the blank line, next bullet or ``Source:`` line that ends
        the statement, or ``len(lines)``.
    """
    index = start + 1
    while index < len(lines):
        line = lines[index]
        if (
            not line.strip()
            or _BULLET_RE.match(line)
            or line.strip().startswith("Source:")
        ):
            break
        index += 1
    return index


def _fenced(lines: Sequence[str]) -> tuple[set[int], int | None]:
    """Return the indexes of lines inside fenced code blocks.

    A fenced sample in a requirement file shows the format; it is not an
    entry and is not checked as one.

    Args:
        lines: The file's lines.

    Returns:
        ``(indexes, unclosed)`` — the fence lines and everything between an
        opening fence and its close, and the index of a fence that never
        closes (None when every fence does). An unclosed fence would hide
        every entry after it, so the caller reports it.
    """
    opened: int | None = None
    fenced: set[int] = set()
    for index, line in enumerate(lines):
        is_fence = line.strip().startswith(_FENCE)
        if opened is not None or is_fence:
            fenced.add(index)
        if is_fence:
            opened = index if opened is None else None
    return fenced, opened


def parse_requirements(path: str, text: str) -> RequirementFile:
    """Parse one requirement file into entries.

    Headings and prose are ignored. A bullet that looks like an entry but
    is not well-formed is kept apart, so the check can report it instead of
    letting a mistyped requirement pass as prose.

    Args:
        path: Repo-relative path, kept for findings.
        text: The file's content.

    Returns:
        The parsed file.
    """
    lines = text.splitlines()
    fenced, unclosed = _fenced(lines)
    entries: list[Requirement] = []
    malformed: list[tuple[int, str]] = []
    if unclosed is not None:
        malformed.append((unclosed + 1, "code fence is never closed"))
    overlong = overlong_lines(lines)
    malformed.extend(
        (number, f"line longer than {LINE_LENGTH_CAP} characters")
        for number in overlong
    )
    fenced |= {number - 1 for number in overlong}
    for index, line in enumerate(lines):
        if index in fenced:
            continue
        match = _ENTRY_RE.match(line)
        if match is None:
            if _ENTRY_LIKE_RE.match(line):
                malformed.append((index + 1, line.strip()))
            continue
        end = _statement_end(lines, index)
        wrapped = [match.group("rest"), *(ln.strip() for ln in lines[index + 1 : end])]
        entries.append(
            Requirement(
                id=match.group("id"),
                statement=" ".join(wrapped),
                path=path,
                line=index + 1,
                source=lines[end] if end < len(lines) else None,
            )
        )
    return RequirementFile(
        path=path,
        line_count=len(lines),
        entries=tuple(entries),
        malformed=tuple(malformed),
    )


def read_requirements(root: Path) -> list[RequirementFile]:
    """Read every requirement file under ``docs/requirements/``.

    Args:
        root: Repository root.

    Returns:
        Parsed files in path order. The directory's ``README.md`` is the
        format page and is never read as requirements. An unreadable file
        is returned flagged, never dropped: what cannot be read is unknown,
        not clean.
    """
    files: list[RequirementFile] = []
    for file in _document_paths(root, REQUIREMENTS_DIR):
        if file.name == FORMAT_PAGE:
            continue
        rel = file.relative_to(root).as_posix()
        text = read_text(file)
        if text is None:
            files.append(
                RequirementFile(
                    path=rel, line_count=0, entries=(), malformed=(), unreadable=True
                )
            )
        else:
            files.append(parse_requirements(rel, text))
    return files
