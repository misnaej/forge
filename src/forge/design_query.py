"""forge-design — where code belongs, what a change does to the design.

One command over the design surface of a repository, so the answers an
agent or a reviewer needs do not come from hand-reading the model:

- ``where <module|path>`` — the component and container that own a module,
  what it may depend on, and which design records govern it. It refuses
  when the model cannot answer: a blank would read as "nothing applies".
- ``diff`` — how far a committed change reaches into the design, as one of
  ``design:neutral``, ``design:visible`` or ``design:changing``. It
  classifies; it never fails on what it finds.
- ``requirements`` / ``records`` — the two document checks.
- ``all`` — ``diff``, then every gate, each with its own verdict; a failing
  gate never hides the ones after it.

The two checks run only where their pre-commit step is enabled, like the
design gate: a repository that keeps same-named directories for its own
tooling is told they were not checked.

``--paths`` names the changed set. Give it once bare to say "the changed
set is known" and once per path as ``--paths=<path>``; the ``=`` form keeps
a path that starts with a dash from being read as an option. Absent means
the changed set is unknown, which is not the same as empty.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from forge import design_gate, design_records, design_requirements
from forge.audit.common import under_module_prefix
from forge.config import (
    load_config,
    resolve_model_section,
    resolve_tool_roots,
    step_opted_in,
)
from forge.design_anchors import SourceIndex, build_source_index, goal_line
from forge.design_diff import classify, gather_diff_facts, render_diff
from forge.design_documents import (
    DESIGNS_DIR,
    REQUIREMENTS_DIR,
    DesignFinding,
    Record,
    has_blocking,
    read_records,
    read_text,
    render_lines,
    write_findings_log,
)
from forge.gen_api_digest import DOC_RELPATH
from forge.gen_c4 import Component, assign_components, load_c4_config
from forge.git_utils import (
    configure_cli_logging,
    emit,
    file_at_ref,
    repo_root,
    resolve_base_branch_ref,
    run_git,
)
from forge.import_graph import resolve_module_name


if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence


_DEBT_PREFIX: Final[str] = "debt:"
_GATE_STEP: Final[str] = "design_gate"
_HEAD: Final[str] = "HEAD"


class RefusalError(Exception):
    """A question the command will not answer with a guess."""


def _changed_set(raw: list[str] | None) -> frozenset[str] | None:
    """Turn the ``--paths`` occurrences into the changed set.

    Args:
        raw: Collected ``--paths`` values; a bare ``--paths`` contributes
            an empty string.

    Returns:
        The named paths, or None when ``--paths`` was never given — an
        unknown changed set, which callers must not treat as empty.
    """
    if raw is None:
        return None
    return frozenset(path for path in raw if path)


def _report(
    root: Path, name: str, findings: Sequence[DesignFinding], notes: Sequence[str]
) -> int:
    """Print a check's verdict lines, write its log, and return its exit code.

    The lines go to stdout because the pre-commit dispatcher records a
    step's stdout as that step's log; the log written here is what a direct
    run of the command leaves behind.

    Args:
        root: Repository root.
        name: Check name; also its log's stem.
        findings: Findings of the run.
        notes: What the run did not check.

    Returns:
        1 when a finding blocks, else 0.
    """
    for line in render_lines(findings, notes):
        emit(line)
    write_findings_log(root, name, findings, notes)
    return 1 if has_blocking(findings) else 0


def _not_enabled(root: Path, step: str, directory: str) -> str | None:
    """Explain why a check runs nothing here, or None when it applies.

    Args:
        root: Repository root.
        step: Pre-commit step that arms the check.
        directory: The document directory the check reads.

    Returns:
        The line to report, or None when the step is enabled.
    """
    if step_opted_in(root, step):
        return None
    found = f"{directory}/ found but " if (root / directory).is_dir() else ""
    return (
        f"{step}: {found}not enabled — NOT CHECKED. Add {step} to "
        "[tool.forge.precommit].enable to adopt this check."
    )


def run_requirements(root: Path) -> int:
    """Run the requirement-file check.

    Args:
        root: Repository root.

    Returns:
        Process exit code.
    """
    name = design_requirements.CHECK_NAME
    skip = _not_enabled(root, name, REQUIREMENTS_DIR)
    if skip is not None:
        return _report(root, name, [], [skip])
    return _report(root, name, design_requirements.run(root), [])


def run_records(
    root: Path,
    *,
    context: design_records.Context,
    changed: frozenset[str] | None,
    base: str | None,
) -> int:
    """Run the design-record check.

    Args:
        root: Repository root.
        context: When the check is asked.
        changed: The changed set, or None when unknown.
        base: Revision whose API digest signatures are compared against,
            or None to skip the comparison.

    Returns:
        Process exit code.
    """
    name = design_records.CHECK_NAME
    skip = _not_enabled(root, name, DESIGNS_DIR)
    if skip is not None:
        return _report(root, name, [], [skip])
    base_digest = file_at_ref(root, base, DOC_RELPATH) if base else None
    outcome = design_records.run(
        root, context=context, changed=changed, base_digest=base_digest
    )
    return _report(root, name, outcome.findings, outcome.notes)


# ---------------------------------------------------------------------------
# where
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Placement:
    """Where a module sits in the design.

    Attributes:
        module: Dotted module name.
        exists: Whether the module is in the source tree; a name that does
            not exist yet is still placed, which is how a new file is
            sited before it is written.
        component: Owning component.
        component_goal: The component's stated responsibility.
        container: Owning container.
        goal: First docstring line of the module, or of its nearest
            existing package.
        may_depend_on: Containers a declared relationship allows.
        debt: Declared-debt relationships out of its container.
        composes: One line per composes rule owning the module, or one line
            saying why none is given.
        governed_by: Design records whose ``governs`` covers the module.
    """

    module: str
    exists: bool
    component: str
    component_goal: str
    container: str
    goal: str
    may_depend_on: tuple[str, ...]
    debt: tuple[str, ...]
    composes: tuple[str, ...]
    governed_by: tuple[str, ...]

    def lines(self) -> list[str]:
        """Render the placement, one fact per line.

        Returns:
            The lines; an empty list is always printed as an explicit
            ``none``, never as a missing line.
        """
        others = ", ".join(self.may_depend_on) or "none"
        return [
            f"module: {self.module}",
            f"exists: {'yes' if self.exists else 'no (not in the source tree)'}",
            f"component: {self.component}"
            + (f" — {self.component_goal}" if self.component_goal else ""),
            f"container: {self.container}",
            f"goal: {self.goal or '(no docstring)'}",
            (
                f"may depend on: {others} (its own container always; every other "
                "container is forbidden unless declared)"
            ),
            f"declared debt: {'; '.join(self.debt) or 'none'}",
            *(f"composes: {line}" for line in self.composes),
            f"governed by: {', '.join(self.governed_by) or 'none'}",
        ]


def _module_goal(root: Path, module: str, index: SourceIndex) -> str:
    """Find the goal line of a module or of its nearest existing package.

    Args:
        root: Repository root.
        module: Dotted module name, existing or planned.
        index: The source index.

    Returns:
        The goal line, or an empty string when no ancestor has one.
    """
    parts = module.split(".")
    for depth in range(len(parts), 0, -1):
        path = index.modules.get(".".join(parts[:depth]))
        if path is not None:
            return goal_line(read_text(root / path))
    return ""


def _composes_lines(root: Path, model: Mapping, module: str) -> tuple[str, ...]:
    """Say which composes rules own a module, or why none is given.

    The table is read only where the design gate is enabled: without that
    opt-in it may belong to the repository's own tooling.

    Args:
        root: Repository root.
        model: The C4 model table.
        module: Dotted module name.

    Returns:
        One line per owning rule, or a single line stating the reason.
    """
    if not step_opted_in(root, _GATE_STEP):
        return ("design_gate not enabled — [design_gate] table NOT READ",)
    gate = model.get("design_gate")
    if not isinstance(gate, dict) or not gate:
        return ("no [design_gate] table",)
    lines: list[str] = []
    for rule in gate.get("composes", []):
        package = str(rule.get("package", ""))
        if module == package or not under_module_prefix(module, package):
            continue
        child = module[len(package) + 1 :].split(".", 1)[0]
        reaches = ", ".join(str(r) for r in rule.get("reaches", []))
        exempt = next(
            (
                str(entry.get("reason", ""))
                for entry in rule.get("exempt", [])
                if isinstance(entry, dict) and entry.get("child") == child
            ),
            None,
        )
        note = "" if exempt is None else f" — child '{child}' is exempt: {exempt}"
        lines.append(f"every child of '{package}' must reach {reaches}{note}")
    return tuple(lines) or ("no composes rule owns this module",)


def _dependencies(
    model: dict, component: str, container: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split the declared relationships out of a module's owners.

    Args:
        model: The C4 model table.
        component: Owning component name.
        container: Owning container name.

    Returns:
        ``(allowed destinations, debt entries)``, each sorted.
    """
    allowed: set[str] = set()
    debt: set[str] = set()
    for (source, destination), text in design_gate.declared_edges(model).items():
        if source not in (component, container):
            continue
        if text.startswith(_DEBT_PREFIX):
            debt.add(f"{destination} ({text})")
        else:
            allowed.add(destination)
    return tuple(sorted(allowed)), tuple(sorted(debt))


def place(
    root: Path,
    module: str,
    components: tuple[Component, ...],
    index: SourceIndex,
    records: Iterable[Record],
) -> Placement:
    """Place one module in the design.

    Args:
        root: Repository root.
        module: Dotted module name, existing or planned.
        components: The model's components.
        index: The source index.
        records: Every design record.

    Returns:
        The placement.

    Raises:
        RefusalError: When no component claims the module — the model has
            no answer, and a guess would be acted on as one.
    """
    model = resolve_model_section(root) or {}
    assigned, _unmatched = assign_components([module], components)
    name = assigned.get(module)
    if name is None:
        msg = (
            f"no [[component]] claims '{module}'; add its prefix to a "
            "component's modules, then ask again"
        )
        raise RefusalError(msg)
    component = next(c for c in components if c.name == name)
    container = design_gate.module_container(
        module, design_gate.container_of(model)
    ) or (component.container or "")
    allowed, debt = _dependencies(model, name, container)
    return Placement(
        module=module,
        exists=index.exists(module),
        component=name,
        component_goal=component.description,
        container=container,
        goal=_module_goal(root, module, index),
        may_depend_on=allowed,
        debt=debt,
        composes=_composes_lines(root, model, module),
        governed_by=tuple(
            r.path
            for r in records
            if any(under_module_prefix(module, prefix) for prefix in r.governs)
        ),
    )


def _module_argument(root: Path, target: str) -> str:
    """Resolve the ``where`` argument to a dotted module name.

    Args:
        root: Repository root.
        target: A dotted module name, or a path to a ``.py`` file.

    Returns:
        The dotted name.

    Raises:
        RefusalError: When a path lies under no source root.
    """
    if "/" not in target and not target.endswith(".py"):
        return target
    roots = [(root / r).resolve() for r in resolve_tool_roots(root, _GATE_STEP)]
    path = Path(target)
    name = resolve_module_name(path if path.is_absolute() else root / path, roots)
    if name is None:
        msg = f"'{target}' is under no source root, so it names no module"
        raise RefusalError(msg)
    return name


def _model_components(root: Path) -> tuple[Component, ...]:
    """Load the components of the repository's C4 model.

    Args:
        root: Repository root.

    Returns:
        The model's components.

    Raises:
        RefusalError: When the model is invalid or none is configured.
    """
    try:
        config = load_c4_config(root)
    except ValueError as exc:
        msg = f"the C4 model is invalid ({exc})"
        raise RefusalError(msg) from exc
    if config is None:
        msg = "no C4 model is configured ([tool.forge.c4]); nothing owns anything"
        raise RefusalError(msg)
    return config.components


def run_where(root: Path, target: str, *, as_json: bool) -> int:
    """Answer where a module belongs.

    Args:
        root: Repository root.
        target: Dotted module name or ``.py`` path.
        as_json: Print the placement as one JSON object instead of lines.

    Returns:
        0 with the placement printed, 1 with one ``refused:`` line.
    """
    try:
        components = _model_components(root)
        placement = place(
            root,
            _module_argument(root, target),
            components,
            build_source_index(root),
            read_records(root),
        )
    except RefusalError as exc:
        emit(f"refused: {exc}")
        return 1
    if as_json:
        emit(json.dumps(asdict(placement), indent=2))
    else:
        for line in placement.lines():
            emit(line)
    return 0


# ---------------------------------------------------------------------------
# diff
# ---------------------------------------------------------------------------


def _merge_base(root: Path, base: str | None) -> str:
    """Resolve the revision a change is compared against.

    Args:
        root: Repository root.
        base: Ref the caller named, or None for the configured base branch.

    Returns:
        The merge base of that ref and the head.

    Raises:
        RefusalError: When no base ref resolves or it shares no history
            with the head — there is then nothing to compare.
    """
    ref = base or resolve_base_branch_ref(root, load_config(root).base_branch)
    if not ref:
        msg = "no base ref resolves; pass --base <ref>"
        raise RefusalError(msg)
    try:
        return run_git("merge-base", ref, _HEAD, cwd=root, log_errors=False)
    except (subprocess.CalledProcessError, OSError) as exc:
        msg = f"'{ref}' has no merge base with HEAD"
        raise RefusalError(msg) from exc


def run_diff(root: Path, base: str | None) -> int:
    """Classify the committed change since a base.

    Args:
        root: Repository root.
        base: Ref to compare against, or None for the configured base.

    Returns:
        0 with the classification printed — whatever the class — or 1 with
        one ``refused:`` line when there is no base to compare against.
    """
    return 1 if _emit_diff(root, base) is None else 0


def _emit_diff(root: Path, base: str | None) -> str | None:
    """Print the classification and return the revision it compared against.

    Args:
        root: Repository root.
        base: Ref to compare against, or None for the configured base.

    Returns:
        The merge base, or None after printing one ``refused:`` line.
    """
    try:
        merge_base = _merge_base(root, base)
    except RefusalError as exc:
        emit(f"refused: {exc}")
        return None
    facts = gather_diff_facts(root, merge_base)
    for line in render_diff(classify(facts), facts):
        emit(line)
    return merge_base


# ---------------------------------------------------------------------------
# all
# ---------------------------------------------------------------------------


def _gate_verdict(root: Path, changed: frozenset[str] | None) -> int | None:
    """Run the design gate, or report that it is not enabled.

    Args:
        root: Repository root.
        changed: The changed set, or None when unknown.

    Returns:
        The gate's exit code, or None where the step is not enabled.
    """
    if not step_opted_in(root, _GATE_STEP):
        return None
    paths = None if changed is None else sorted(changed)
    return design_gate.run(root, changed=changed is not None, paths=paths)


def _verdict_word(code: int | None) -> str:
    """Name a gate's outcome.

    Args:
        code: The gate's exit code, or None where it is not enabled.

    Returns:
        ``pass``, ``BLOCKING``, or the not-enabled statement.
    """
    if code is None:
        return "not enabled — NOT CHECKED"
    return "BLOCKING" if code else "pass"


def run_all(
    root: Path,
    *,
    context: design_records.Context,
    changed: frozenset[str] | None,
    base: str | None,
) -> int:
    """Run ``diff``, then every gate, and give one verdict per gate.

    Args:
        root: Repository root.
        context: When the record check is asked.
        changed: The changed set, or None when unknown.
        base: Ref to compare against, or None for the configured base.

    Returns:
        1 when any gate blocks or the comparison is refused for want of
        a base, else 0. Every gate runs whatever came before it; the class
        the comparison prints never decides the exit code.
        The records check compares signatures against the same merge base
        the classification used.
    """
    merge_base = _emit_diff(root, base)
    verdicts: list[tuple[str, int | None]] = [
        (_GATE_STEP, _gate_verdict(root, changed)),
    ]
    for step, directory, run in (
        (
            design_requirements.CHECK_NAME,
            REQUIREMENTS_DIR,
            lambda: run_requirements(root),
        ),
        (
            design_records.CHECK_NAME,
            DESIGNS_DIR,
            lambda: run_records(
                root, context=context, changed=changed, base=merge_base
            ),
        ),
    ):
        code = run()
        enabled = _not_enabled(root, step, directory) is None
        verdicts.append((step, code if enabled else None))
    for step, code in verdicts:
        emit(f"verdict {step}: {_verdict_word(code)}")
    return 1 if merge_base is None or any(code for _, code in verdicts) else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _add_paths(parser: argparse.ArgumentParser) -> None:
    """Add the repeatable ``--paths`` option.

    Args:
        parser: Subcommand parser to extend.
    """
    parser.add_argument(
        "--paths",
        action="append",
        nargs="?",
        const="",
        default=None,
        metavar="PATH",
        help="the changed set: bare --paths says it is known (possibly empty), "
        "each --paths=<path> adds one path; absent means unknown",
    )


def _add_base(parser: argparse.ArgumentParser, purpose: str) -> None:
    """Add the ``--base`` option.

    Args:
        parser: Subcommand parser to extend.
        purpose: What the base is compared for, for the help text.
    """
    parser.add_argument("--base", default=None, metavar="REF", help=purpose)


def _add_context(parser: argparse.ArgumentParser) -> None:
    """Add the ``--context`` option.

    Args:
        parser: Subcommand parser to extend.
    """
    parser.add_argument(
        "--context",
        choices=[c.value for c in design_records.Context],
        default=design_records.Context.COMMIT.value,
        help="when the check is asked: a moved anchor or an open plan is "
        "reported at commit and draft, refused at ready (default: commit)",
    )


def _build_parser() -> argparse.ArgumentParser:
    """Return the ``forge-design`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="forge-design",
        description="Where code belongs, what a change does to the design, and "
        "the design-document checks (exit 0 nothing blocks, 1 a blocking "
        "finding or a refusal).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    where = sub.add_parser(
        "where", help="Component, container, allowed dependencies and records."
    )
    where.add_argument("target", help="Dotted module name or path to a .py file.")
    where.add_argument("--json", action="store_true", help="Print one JSON object.")
    diff = sub.add_parser(
        "diff", help="Classify the committed change: neutral, visible or changing."
    )
    _add_base(diff, "ref to compare HEAD against (default: the base branch)")
    sub.add_parser("requirements", help="Check docs/requirements/ entries.")
    records = sub.add_parser("records", help="Check docs/designs/ records.")
    _add_base(records, "revision whose API digest signatures are compared against")
    _add_paths(records)
    _add_context(records)
    everything = sub.add_parser("all", help="diff, then every gate with its verdict.")
    _add_base(everything, "ref to compare HEAD against (default: the base branch)")
    _add_paths(everything)
    _add_context(everything)
    return parser


def main() -> int:
    """CLI entry point for ``forge-design``.

    Returns:
        Process exit code.
    """
    configure_cli_logging()
    args = _build_parser().parse_args()
    root = repo_root()
    if args.command == "where":
        return run_where(root, args.target, as_json=args.json)
    if args.command == "diff":
        return run_diff(root, args.base)
    if args.command == "requirements":
        return run_requirements(root)
    context = design_records.Context(args.context)
    changed = _changed_set(args.paths)
    if args.command == "records":
        return run_records(root, context=context, changed=changed, base=args.base)
    return run_all(root, context=context, changed=changed, base=args.base)


if __name__ == "__main__":
    sys.exit(main())
