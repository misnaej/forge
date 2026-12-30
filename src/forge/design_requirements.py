"""Requirement-file check: one well-formed, attributed sentence per entry.

A requirement file is only worth gating if each entry can be read one way.
So an entry is a single sentence in one of four shapes, carries exactly one
RFC 2119 obligation word, and is followed by a line naming the person who
stated it and when — a requirement nobody stated is an inference, and this
check refuses to launder one into a rule.

A refused sentence shape is fixed in form only, never by changing what the
entry obliges: the check judges how the obligation is written, and has no
opinion on the obligation.

The sentence is parsed, never split on commas: a comma inside the obligation
clause (``the gate MUST refuse, name the file, and exit``) is ordinary
prose.
"""

from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING, Final

from forge.design_documents import (
    ID_RE,
    LINE_CAP,
    DesignFinding,
    Record,
    Requirement,
    RequirementFile,
    cited_ids,
    held_ids,
    read_records,
    read_requirements,
)


if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from pathlib import Path


CHECK_NAME: Final[str] = "design_requirements"

# Longest alternatives first, so `MUST NOT` is one obligation word and not
# `MUST` followed by a stray capitalised `NOT`.
_KEYWORD_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:MUST NOT|SHOULD NOT|MUST|SHOULD|MAY)\b"
)
# Obligation words that bind: an entry using one is reported until a test
# holds it.
_BINDING: Final[frozenset[str]] = frozenset({"MUST", "MUST NOT"})
_CAPS_RE: Final[re.Pattern[str]] = re.compile(r"\b[A-Z]{2,}\b")
_LATER_WHERE_RE: Final[re.Pattern[str]] = re.compile(r"(?<!^)\bWhere ")
_SOURCE_RE: Final[re.Pattern[str]] = re.compile(
    r"^  Source: stated by (?P<person>\S.*), (?P<date>\d{4}-\d{2}-\d{2})\.$"
)
# Who cannot be the source of a requirement: anything that is not a person
# stating it. Matched whole-word, case-insensitive.
_NOT_A_PERSON: Final[tuple[str, ...]] = (
    "agent",
    "inferred",
    "best practice",
    "the code",
    "hearsay",
    "tool",
    "assistant",
    "AI",
    "bot",
    "LLM",
    "model",
)
_NOT_A_PERSON_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:" + "|".join(re.escape(word) for word in _NOT_A_PERSON) + r")\b",
    re.IGNORECASE,
)
_OPENINGS: Final[tuple[str, ...]] = ("The", "When", "If", "Where")
_PLAIN_OPENER: Final[str] = ", the "
_THEN_OPENER: Final[str] = ", then the "
_FORM_ONLY: Final[str] = "fix the form only, never what the entry obliges"


def _keyword_problems(statement: str) -> Iterator[tuple[str, str]]:
    """Yield a problem unless the statement has exactly one obligation word.

    Args:
        statement: The joined statement text.

    Yields:
        ``(kind, detail)`` pairs.
    """
    found = _KEYWORD_RE.findall(statement)
    if not found:
        yield (
            "keyword",
            (
                "no obligation word; use exactly one of MUST, MUST NOT, SHOULD, "
                "SHOULD NOT, MAY"
            ),
        )
    elif len(found) > 1:
        yield (
            "keyword",
            (
                f"{len(found)} obligation words ({', '.join(found)}); one entry "
                "states one obligation"
            ),
        )


def _sentence_problems(statement: str) -> Iterator[tuple[str, str]]:
    """Yield a problem when the statement is not exactly one sentence.

    Args:
        statement: The joined statement text.

    Yields:
        ``(kind, detail)`` pairs.
    """
    if not statement.endswith("."):
        yield ("sentence", "statement must end in a full stop")
    if ". " in statement:
        yield ("sentence", "statement must be one sentence ('. ' found inside)")


def _capital_problems(statement: str) -> Iterator[tuple[str, str]]:
    """Yield problems for capitals that could be read as a second keyword.

    All-caps is reserved for the obligation word so it cannot be missed or
    doubled by emphasis; cited requirement IDs are the one exemption.

    Args:
        statement: The joined statement text.

    Yields:
        ``(kind, detail)`` pairs.
    """
    plain = ID_RE.sub("", _KEYWORD_RE.sub("", statement))
    shouted = sorted(set(_CAPS_RE.findall(plain)))
    if shouted:
        yield (
            "ears",
            (
                f"all-caps word(s) {', '.join(shouted)}; only the obligation word "
                "and cited IDs are written in capitals"
            ),
        )
    if _LATER_WHERE_RE.search(statement):
        yield ("ears", "capitalised 'Where' is only valid as the first word")


def _last_clause(head: str) -> tuple[int, bool] | None:
    """Locate the clause that carries the obligation.

    Args:
        head: The statement up to the obligation word.

    Returns:
        ``(start of the subject, opened with 'then')``, or None when the
        text before the obligation word has no ``, the`` / ``, then the``
        clause opening.
    """
    plain = head.rfind(_PLAIN_OPENER)
    then = head.rfind(_THEN_OPENER)
    if max(plain, then) < 0:
        return None
    if then > plain:
        return then + len(_THEN_OPENER), True
    return plain + len(_PLAIN_OPENER), False


def _expects_then(opening: str, head: str) -> bool:
    """Say whether the obligation clause must open with ``then the``.

    Args:
        opening: The statement's first word.
        head: The statement up to the obligation word.

    Returns:
        True for a fault condition — ``If …`` or ``Where …, if …``.
    """
    return opening == "If" or (opening == "Where" and ", if " in head)


def _conditional_problems(opening: str, head: str) -> Iterator[tuple[str, str]]:
    """Yield clause-order problems of a ``When`` / ``If`` / ``Where`` entry.

    Args:
        opening: The statement's first word.
        head: The statement up to the obligation word.

    Yields:
        ``(kind, detail)`` pairs.
    """
    clause = _last_clause(head)
    if clause is None:
        yield (
            "ears",
            (
                f"after the '{opening} …' clause the obligation clause must open "
                "', the <subject>' or ', then the <subject>' and carry the "
                f"obligation word; {_FORM_ONLY}"
            ),
        )
        return
    start, has_then = clause
    if _expects_then(opening, head) and not has_then:
        yield (
            "ears",
            (
                "a fault condition ('If …' / 'if …') must be followed by "
                f"', then the <subject>'; {_FORM_ONLY}"
            ),
        )
    elif has_then and not _expects_then(opening, head):
        yield (
            "ears",
            (
                "'then' follows only a fault condition ('If …' / 'if …'); write "
                f"', the <subject>'; {_FORM_ONLY}"
            ),
        )
    if not head[start:].strip():
        yield ("ears", "no subject between 'the' and the obligation word")


def _shape_problems(
    statement: str, keyword: re.Match[str]
) -> Iterator[tuple[str, str]]:
    """Yield problems with the sentence shape around its obligation word.

    Args:
        statement: The joined statement text.
        keyword: The statement's single obligation-word match.

    Yields:
        ``(kind, detail)`` pairs.
    """
    head = statement[: keyword.start()]
    opening = head.split(" ", 1)[0]
    if opening == "While":
        yield ("ears", f"a 'While' opening is not an accepted shape; {_FORM_ONLY}")
    elif opening not in _OPENINGS:
        yield (
            "ears",
            (
                f"statement opens '{opening}'; accepted openings are "
                f"{', '.join(_OPENINGS)}; {_FORM_ONLY}"
            ),
        )
    elif opening == "The":
        if not head[len("The ") :].strip():
            yield ("ears", "no subject between 'The' and the obligation word")
    else:
        yield from _conditional_problems(opening, head)
    if not statement[keyword.end() :].strip(" ."):
        yield ("ears", "no response after the obligation word")


def statement_problems(statement: str) -> list[tuple[str, str]]:
    """Check one requirement statement's form.

    Args:
        statement: The statement, wrapped lines already joined.

    Returns:
        ``(kind, detail)`` pairs; empty when the statement is well-formed.
        The sentence shape is judged only when there is exactly one
        obligation word to anchor it on.
    """
    problems = [
        *_keyword_problems(statement),
        *_sentence_problems(statement),
        *_capital_problems(statement),
    ]
    keywords = list(_KEYWORD_RE.finditer(statement))
    if len(keywords) == 1:
        problems.extend(_shape_problems(statement, keywords[0]))
    return problems


def source_problem(source: str | None) -> str | None:
    """Check the attribution line that must follow a statement.

    Args:
        source: The line directly after the statement, or None.

    Returns:
        What is wrong, or None when the line names a person and a real
        date.
    """
    match = _SOURCE_RE.match(source) if source is not None else None
    if match is None:
        return (
            "the line after the statement must read, two-space indented and "
            "unwrapped, 'Source: stated by <person>, <YYYY-MM-DD>.'"
        )
    try:
        date.fromisoformat(match.group("date"))
    except ValueError:
        return f"'{match.group('date')}' is not a calendar date"
    denied = _NOT_A_PERSON_RE.search(match.group("person"))
    if denied is not None:
        return (
            f"'{match.group('person')}' is not a person ('{denied.group(0)}'): "
            "a requirement is stated by someone, never inferred"
        )
    return None


def _entry_findings(entry: Requirement) -> Iterator[DesignFinding]:
    """Yield the form findings of one entry.

    Args:
        entry: A parsed requirement entry.

    Yields:
        Blocking findings for the statement and its Source line.
    """
    for kind, detail in statement_problems(entry.statement):
        yield DesignFinding(kind, entry.id, detail, blocking=True, path=entry.path)
    problem = source_problem(entry.source)
    if problem is not None:
        yield DesignFinding("source", entry.id, problem, blocking=True, path=entry.path)


def _file_findings(file: RequirementFile) -> Iterator[DesignFinding]:
    """Yield the findings that belong to a file rather than to one entry.

    Args:
        file: A parsed requirement file.

    Yields:
        Blocking findings: unreadable file, line cap, malformed entries.
    """
    if file.unreadable:
        yield DesignFinding(
            "entry",
            file.path,
            "file cannot be read as UTF-8 text",
            blocking=True,
            path=file.path,
        )
    if file.line_count > LINE_CAP:
        yield DesignFinding(
            "cap",
            file.path,
            f"{file.line_count} lines, cap is {LINE_CAP}; split the file",
            blocking=True,
            path=file.path,
        )
    for line, text in file.malformed:
        yield DesignFinding(
            "entry",
            f"{file.path}:{line}",
            f"not a well-formed entry: '{text}' — an entry is "
            "'- <ID>: <statement>' at column 0, ID like 'AB-1'",
            blocking=True,
            path=file.path,
        )


def _unique_findings(entries: Sequence[Requirement]) -> Iterator[DesignFinding]:
    """Yield a finding for every ID defined more than once.

    Args:
        entries: Every entry of the directory, in file order.

    Yields:
        One blocking finding per repeated definition.
    """
    first: dict[str, Requirement] = {}
    for entry in entries:
        earlier = first.setdefault(entry.id, entry)
        if earlier is not entry:
            yield DesignFinding(
                "unique",
                entry.id,
                f"defined at {entry.path}:{entry.line} and already at "
                f"{earlier.path}:{earlier.line}",
                blocking=True,
                path=entry.path,
            )


def _citation_sites(
    entries: Sequence[Requirement], records: Iterable[Record]
) -> Iterator[tuple[str, str]]:
    """Yield every place a requirement-ID-shaped token is cited.

    Args:
        entries: Every requirement entry.
        records: Every design record, headerless ones included.

    Yields:
        ``(path, cited token)`` pairs, each pair once.
    """
    seen: set[tuple[str, str]] = set()
    texts = [(e.path, e.statement) for e in entries]
    texts.extend((r.path, "\n".join(r.lines)) for r in records)
    for path, text in texts:
        for cited in cited_ids(text):
            if (path, cited) not in seen:
                seen.add((path, cited))
                yield path, cited


def _citation_findings(
    entries: Sequence[Requirement], records: Iterable[Record]
) -> Iterator[DesignFinding]:
    """Yield findings for cited IDs that no requirement defines.

    A token is only certainly a broken citation when its prefix is one the
    directory uses; ``UTF-8`` has the shape of an ID without being one, so
    an unknown prefix is reported and never blocks.

    Args:
        entries: Every requirement entry.
        records: Every design record.

    Yields:
        ``citation`` (blocking) and ``prefix`` (reported) findings; nothing
        when the directory defines no requirement, since a repo with
        records but no requirement files cites nothing.
    """
    defined = {e.id for e in entries}
    if not defined:
        return
    prefixes = {i.rsplit("-", 1)[0] for i in defined}
    for path, cited in _citation_sites(entries, records):
        if cited in defined:
            continue
        known = cited.rsplit("-", 1)[0] in prefixes
        yield DesignFinding(
            "citation" if known else "prefix",
            cited,
            f"cited in {path} but no requirement defines it"
            if known
            else f"cited in {path}; no requirement uses this prefix — not "
            "checked as a citation",
            blocking=known,
            path=path,
        )


def _open_findings(
    entries: Sequence[Requirement], records: Iterable[Record]
) -> Iterator[DesignFinding]:
    """Yield a finding for every binding requirement no test holds.

    Args:
        entries: Every requirement entry.
        records: Every design record.

    Yields:
        One reported finding per ``MUST`` / ``MUST NOT`` entry whose ID
        shares no record line with a test reference.
    """
    held = held_ids(records)
    for entry in entries:
        keywords = _KEYWORD_RE.findall(entry.statement)
        if len(keywords) == 1 and keywords[0] in _BINDING and entry.id not in held:
            yield DesignFinding(
                "open",
                entry.id,
                f"{keywords[0]} held by no test: no design record line carries "
                "this ID together with a test reference",
                blocking=False,
                path=entry.path,
            )


def check_requirements(
    files: Sequence[RequirementFile], records: Sequence[Record]
) -> list[DesignFinding]:
    """Check parsed requirement files against the format and the records.

    Args:
        files: Every parsed requirement file.
        records: Every design record — the source of test references that
            hold a requirement, and a place IDs are cited from.

    Returns:
        Findings in file order, cross-file findings last. The verdict is
        the same in every context: form does not depend on what changed.
    """
    entries = [entry for file in files for entry in file.entries]
    findings: list[DesignFinding] = []
    for file in files:
        findings.extend(_file_findings(file))
        for entry in file.entries:
            findings.extend(_entry_findings(entry))
    findings.extend(_unique_findings(entries))
    findings.extend(_citation_findings(entries, records))
    findings.extend(_open_findings(entries, records))
    return findings


def run(root: Path) -> list[DesignFinding]:
    """Check the requirement files of a repository.

    Args:
        root: Repository root.

    Returns:
        Findings; empty when ``docs/requirements/`` is absent, which is a
        repo that has not adopted requirement files.
    """
    return check_requirements(read_requirements(root), read_records(root))
