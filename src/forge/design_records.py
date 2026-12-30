"""Design-record check: a record's claims about the code must be true.

A design record opens with a small TOML header naming what it governs, the
symbols it anchors, the symbols it plans, and the invariants it holds with
tests. Each of those is a claim a program can settle, so each is settled:
a governed prefix covers a module, an anchored name exists, a planned name
does not exist yet, an invariant's test exists.

Two claims depend on *when* the question is asked, which is what the
context is for. A signature that moved under an untouched record, and a
plan still open, are worth saying at commit time and worth refusing once
the branch is offered for review — a draft may be mid-change, a review may
not.

A record with no header is not checked at all, the line cap included, so a
repository adopts the format one record at a time.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from forge.audit.common import under_module_prefix
from forge.design_anchors import (
    SourceIndex,
    build_source_index,
    defined_tests,
    digest_name_map,
    is_anchored,
    moved_signatures,
    parse_digest,
    read_repo_file,
    read_working_digest,
)
from forge.design_documents import (
    DESIGNS_DIR,
    LINE_CAP,
    LINE_LENGTH_CAP,
    DesignFinding,
    Record,
    find_test_references,
    read_records,
)


if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence
    from pathlib import Path


CHECK_NAME: Final[str] = "design_records"
_KIND: Final[str] = "records"


class Context(StrEnum):
    """When the check is asked: what a moved anchor or an open plan costs."""

    COMMIT = "commit"
    DRAFT = "draft"
    READY = "ready"


@dataclass(frozen=True)
class RecordInputs:
    """Everything the record checks read, gathered before any is run.

    Attributes:
        records: Every design record.
        index: Which modules and dotted names exist.
        read_test: Repo-relative path → file content, or None when it
            cannot be read — the seam that keeps the check off the disk.
        before: Signatures at the base revision, or None when there is no
            base or the base keeps no API digest.
        after: Signatures in the tree under review, or None when the tree
            keeps no API digest.
        changed: Repo-relative paths the change touches, or None when the
            caller did not say.
        context: When the check is asked.
    """

    records: Sequence[Record]
    index: SourceIndex
    read_test: Callable[[str], str | None]
    before: Mapping[str, str] | None
    after: Mapping[str, str] | None
    changed: frozenset[str] | None
    context: Context


@dataclass(frozen=True)
class Outcome:
    """Result of a record check.

    Attributes:
        findings: Verdict lines.
        notes: What was not compared. A skipped comparison is stated, so
            its silence cannot be read as a clean result.
    """

    findings: list[DesignFinding]
    notes: list[str]


def _blocking(record: Record, detail: str) -> DesignFinding:
    """Build a blocking structural finding on a record.

    Args:
        record: The record at fault.
        detail: What is wrong.

    Returns:
        The finding.
    """
    return DesignFinding(_KIND, record.path, detail, blocking=True, path=record.path)


def _shape_findings(record: Record) -> Iterator[DesignFinding]:
    """Yield header and size findings of one record.

    Args:
        record: A record with a header.

    Yields:
        Blocking findings.
    """
    for problem in record.problems:
        yield _blocking(record, problem)
    if len(record.lines) > LINE_CAP:
        yield _blocking(
            record,
            f"{len(record.lines)} lines, cap is {LINE_CAP} (header included); "
            "split the record",
        )


def _existence_findings(record: Record, index: SourceIndex) -> Iterator[DesignFinding]:
    """Yield findings for names the record gets wrong about the code.

    Args:
        record: A record with a header.
        index: Which modules and dotted names exist.

    Yields:
        Blocking findings for a governed prefix covering no module, an
        anchored name that does not exist, a planned name that does.
    """
    for prefix in record.governs:
        if not any(under_module_prefix(module, prefix) for module in index.modules):
            yield _blocking(record, f"governs '{prefix}' covers no module")
    for name in record.symbols:
        if not index.exists(name):
            yield _blocking(record, f"symbols names '{name}', which does not exist")
    for name in record.planned:
        if index.exists(name):
            yield _blocking(
                record,
                f"planned names '{name}', which now exists; move it to symbols",
            )


def _test_problem(
    path: str, name: str, read_test: Callable[[str], str | None]
) -> str | None:
    """Check one test reference.

    Args:
        path: Test file path as written in the invariant.
        name: Test name as written in the invariant.
        read_test: Repo-relative path → content, or None when it cannot be read.

    Returns:
        What is wrong, or None when the file defines the test.
    """
    source = read_test(path)
    if source is None:
        return f"test file '{path}' is missing, unreadable or outside the repository"
    names = defined_tests(source)
    if names is None:
        return f"test file '{path}' cannot be parsed"
    if name not in names:
        return f"'{path}' defines no test '{name}'"
    return None


def _invariant_findings(
    record: Record, read_test: Callable[[str], str | None]
) -> Iterator[DesignFinding]:
    """Yield findings for invariants no existing test holds.

    Every reference in an invariant is checked: an invariant citing two
    tests claims both.

    Args:
        record: A record with a header.
        read_test: Repo-relative path → content, or None when it cannot be read.

    Yields:
        Blocking findings.
    """
    for invariant in record.invariants:
        if len(invariant) > LINE_LENGTH_CAP:
            yield _blocking(
                record,
                f"an invariant is longer than {LINE_LENGTH_CAP} characters; "
                "an invariant is one line",
            )
            continue
        references = find_test_references(invariant)
        if not references:
            yield _blocking(
                record,
                f"invariant names no test ('<path>.py::<test>'): '{invariant}'",
            )
        for path, name in references:
            problem = _test_problem(path, name, read_test)
            if problem is not None:
                yield _blocking(record, f"invariant '{invariant}': {problem}")


def _unverified_findings(record: Record) -> Iterator[DesignFinding]:
    """Yield a reported finding per claim the author marked unverified.

    Args:
        record: A record with a header.

    Yields:
        Reported findings.
    """
    for claim in record.unverified:
        yield DesignFinding(
            "unverified", record.path, claim, blocking=False, path=record.path
        )


def _touched(record: Record, changed: frozenset[str] | None) -> bool:
    """Report whether the change touches a record.

    Args:
        record: A record.
        changed: Paths the change touches, or None when unknown.

    Returns:
        True only when the caller named the record among the changed paths;
        an unknown changed set touches nothing.
    """
    return changed is not None and record.path in changed


def _anchor_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]:
    """Yield findings for signatures that moved under an untouched record.

    Args:
        inputs: The gathered inputs; nothing is yielded when either
            digest is missing.
        record: A record with a header.

    Yields:
        One ``anchors`` finding per moved signature the record anchors and
        the change left the record alone — blocking only at review.
    """
    if inputs.before is None or inputs.after is None:
        return
    if _touched(record, inputs.changed):
        return
    moved = moved_signatures(inputs.before, inputs.after)
    for name in sorted(n for n in moved if is_anchored(n, record.symbols)):
        yield DesignFinding(
            "anchors",
            record.path,
            f"signature of '{name}' changed and this record, which anchors it, "
            "was not touched; review the record in the same change",
            blocking=inputs.context is Context.READY,
            path=record.path,
        )


def _plan_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]:
    """Yield a finding for a record that still plans code.

    Args:
        inputs: The gathered inputs.
        record: A record with a header.

    Yields:
        One ``plans`` finding when ``planned`` is non-empty — blocking only
        at review, and only when the change touches the record: an old plan
        in an untouched record is not this change's to settle.
    """
    if not record.planned:
        return
    blocking = inputs.context is Context.READY and _touched(record, inputs.changed)
    yield DesignFinding(
        "plans",
        record.path,
        f"still plans {', '.join(record.planned)}"
        + ("; build it or drop the plan before review" if blocking else ""),
        blocking=blocking,
        path=record.path,
    )


def _anchor_note(inputs: RecordInputs) -> str | None:
    """Say why signatures were not compared, when they were not.

    Args:
        inputs: The gathered inputs.

    Returns:
        The note, or None when both digests were available.
    """
    if inputs.after is None:
        return "anchors skipped: the tree keeps no API digest"
    if inputs.before is None:
        return "anchors skipped: no base given, or no API digest at the base"
    return None


def _record_findings(inputs: RecordInputs, record: Record) -> Iterator[DesignFinding]:
    """Yield every finding of one record with a header.

    Args:
        inputs: The gathered inputs.
        record: A record with a header.

    Yields:
        Findings, structural ones first.
    """
    yield from _shape_findings(record)
    yield from _existence_findings(record, inputs.index)
    yield from _invariant_findings(record, inputs.read_test)
    yield from _unverified_findings(record)
    yield from _anchor_findings(inputs, record)
    yield from _plan_findings(inputs, record)


def _missing_changed_set() -> DesignFinding:
    """Build the refusal for a review-time run with no changed set.

    Returns:
        The blocking finding.
    """
    return DesignFinding(
        _KIND,
        "context ready",
        "needs the changed paths (--paths) to tell which records the change "
        "touches; refused",
        blocking=True,
    )


def check_records(inputs: RecordInputs) -> Outcome:
    """Check design records against the code, the tests and the digest.

    Args:
        inputs: Everything the checks read.

    Returns:
        Findings and notes. A review-time run with no changed set is
        refused with a blocking finding: "touched" cannot be judged, and
        guessing either way would let a moved anchor through or block an
        innocent plan. The refusal does not depend on what the records
        hold — the caller's mistake is the same whether or not any record
        has a header yet.
    """
    headed = [r for r in inputs.records if r.has_header]
    findings: list[DesignFinding] = []
    if inputs.context is Context.READY and inputs.changed is None:
        findings.append(_missing_changed_set())
    if not headed:
        return Outcome(findings=findings, notes=[])
    findings.extend(
        DesignFinding(
            _KIND,
            path,
            "source file cannot be parsed, so names in it cannot be confirmed",
            blocking=True,
            path=path,
        )
        for path in inputs.index.unparsable
    )
    for record in headed:
        findings.extend(_record_findings(inputs, record))
    note = _anchor_note(inputs)
    return Outcome(findings=findings, notes=[note] if note else [])


def run(
    root: Path,
    *,
    context: Context,
    changed: frozenset[str] | None,
    base_digest: str | None,
) -> Outcome:
    """Check the design records of a repository.

    Args:
        root: Repository root.
        context: When the check is asked.
        changed: Repo-relative paths the change touches, or None when the
            caller did not say.
        base_digest: API-digest text at the base revision, or None when
            there is no base or the base keeps no digest. None and an empty
            digest are different facts; only None skips the comparison.

    Returns:
        Findings and notes; both empty when ``docs/designs/`` is absent or
        holds no record with a header — except that a review-time run with
        no changed set is refused wherever the directory exists.
    """
    records = read_records(root)
    if not any(r.has_header for r in records):
        refused = bool(records) or (root / DESIGNS_DIR).is_dir()
        if refused and context is Context.READY and changed is None:
            return Outcome(findings=[_missing_changed_set()], notes=[])
        return Outcome(findings=[], notes=[])
    index = build_source_index(root)
    names = digest_name_map(index.modules)
    working = read_working_digest(root)
    return check_records(
        RecordInputs(
            records=records,
            index=index,
            read_test=lambda rel: read_repo_file(root, rel),
            before=None if base_digest is None else parse_digest(base_digest, names),
            after=None if working is None else parse_digest(working, names),
            changed=changed,
            context=context,
        )
    )
