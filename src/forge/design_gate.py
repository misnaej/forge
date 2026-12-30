"""forge-design-gate — enforce ``[design_gate]`` rules declared in the C4 model.

The C4 model (``c4.toml`` or ``[tool.forge.c4].config``) declares what the
architecture *is*; ``[design_gate]`` in the same model declares what the code
must *do* to stay consistent with it:

- **edges** — an import between two containers must match a declared
  ``[[relationship]]``. A relationship whose description starts with
  ``debt:`` is known debt: reported, not refused. A ``debt:`` entry no live
  import exercises any more is reported for deletion (stale debt rots
  silently otherwise).
- **composes** — every direct child of a ``[[design_gate.composes]]`` package
  must transitively reach the modules of the listed containers (the rule
  ``[tool.forge.layering]`` carried, hosted on the model), with visible
  ``exempt`` children.
- **classified** — every top-level package must be claimed by a
  ``[[component]]``.

With ``--changed`` only findings in commit-touched paths refuse (HIGH);
older findings are listed and pass — the semantics that make arming the gate
free on day one. Without it, every HIGH finding blocks.

Self-skips (exit 0) unless the repo lists ``design_gate`` in
``[tool.forge.precommit].enable``. The table alone never arms the gate: a
repo may own a same-named table that its own tooling reads, and the shipped
agents run this CLI whatever the repo configured. Also self-skips when the
model declares no ``[design_gate]`` table.
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import TYPE_CHECKING

from forge.audit.common import (
    Finding,
    Scope,
    Severity,
    under_module_prefix,
    write_log,
)
from forge.audit.deps import ModuleNode, build_module_graph
from forge.config import (
    DEFAULT_C4_MODEL_FILE,
    _model_file_in_repo,
    load_config,
    read_tool_forge_section,
    resolve_model_section,
    resolve_tool_roots,
    step_opted_in,
)
from forge.git_utils import (
    added_or_moved_files,
    code_health_dir,
    configure_cli_logging,
    repo_root,
)
from forge.import_graph import transitive_closure


if TYPE_CHECKING:
    from pathlib import Path


logger = logging.getLogger(__name__)

_GATE_TABLE = "design_gate"
_STEP_NAME = "design_gate"
DEBT_PREFIX = "debt:"


def model_design_gate(root: Path) -> dict | None:
    """Return the model's ``[design_gate]`` table, or None when absent.

    Args:
        root: Repository root.

    Returns:
        The merged ``design_gate`` table, or ``None`` when the C4 model is
        unconfigured or declares no gate rules.
    """
    model = resolve_model_section(root)
    if model is None:
        return None
    gate = model.get(_GATE_TABLE)
    return gate if isinstance(gate, dict) and gate else None


def container_of(model: dict) -> dict[str, str]:
    """Map every component module prefix to its container name.

    Args:
        model: Parsed C4 model table.

    Returns:
        Dotted-prefix → container mapping from every ``[[component]]``.
    """
    containers = [c.get("name", "") for c in model.get("container", [])]
    default = containers[0] if containers else ""
    mapping: dict[str, str] = {}
    for component in model.get("component", []):
        container = component.get("container") or default
        for module in component.get("modules", []):
            mapping[str(module)] = str(container)
    return mapping


def module_container(module: str, prefixes: dict[str, str]) -> str | None:
    """Return the container owning *module*, longest prefix wins.

    Args:
        module: Dotted module name.
        prefixes: Prefix → container mapping.

    Returns:
        The container name, or None when no component claims the module.
    """
    best: str | None = None
    for prefix in prefixes:
        if under_module_prefix(module, prefix) and (
            best is None or len(prefix) > len(best)
        ):
            best = prefix
    return prefixes.get(best) if best is not None else None


def _claimed_prefixes(
    modules: dict[str, ModuleNode], prefixes: dict[str, str]
) -> dict[str, str]:
    """Filter component prefixes to those backed by a real package.

    A ``modules`` entry that has no corresponding module in the graph is a
    bare namespace root: it must not claim dotted children (``pml`` with no
    ``pml`` module does not claim ``pml.foo``).

    Args:
        modules: Discovered modules keyed by dotted name.
        prefixes: Component prefix → container mapping.

    Returns:
        Prefixes whose own name exists as a module, with their containers.
    """
    return {p: c for p, c in prefixes.items() if p in modules}


def declared_edges(model: dict) -> dict[tuple[str, str], str]:
    """Return declared container→container edges and their debt reason.

    Args:
        model: Parsed C4 model table.

    Returns:
        ``(source, destination)`` → description; a description starting
        with ``debt:`` marks known debt.
    """
    return {
        (str(r.get("source", "")), str(r.get("destination", ""))): str(
            r.get("description", "")
        )
        for r in model.get("relationship", [])
    }


def edge_findings(
    model: dict,
    modules: dict[str, ModuleNode],
    graph: dict[str, set[str]],
    *,
    changed_paths: set[str],
    model_path: str = "c4.toml",
) -> list[Finding]:
    """Find imports between containers no ``[[relationship]]`` declares.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.
        graph: Internal adjacency map.
        changed_paths: Repo-relative paths added/moved by the commit; findings
            touching them are HIGH (blocking), older ones LOW (listed).
        model_path: Resolved path of the C4 model file, for finding anchors.

    Returns:
        Edge findings plus one LOW finding per stale ``debt:`` entry.
    """
    prefixes = container_of(model)
    declared = declared_edges(model)
    findings: list[Finding] = []
    seen_debt: set[tuple[str, str]] = set()
    for src, targets in sorted(graph.items()):
        src_container = module_container(src, prefixes)
        if src_container is None:
            continue
        for dst in sorted(targets):
            dst_container = module_container(dst, prefixes)
            if dst_container is None or dst_container == src_container:
                continue
            pair = (src_container, dst_container)
            description = declared.get(pair)
            if description is None:
                path = getattr(modules.get(src), "path", "")
                touched = str(path) in changed_paths
                findings.append(
                    Finding(
                        audit="design_gate",
                        severity=Severity.HIGH if touched else Severity.LOW,
                        path=str(path),
                        line=0,
                        message=(
                            f"import {src} -> {dst} crosses containers "
                            f"'{src_container}' -> '{dst_container}' with no "
                            "declared [[relationship]]"
                        ),
                    )
                )
            elif description.startswith(DEBT_PREFIX):
                seen_debt.add(pair)
    for pair, description in sorted(declared.items()):
        if description.startswith(DEBT_PREFIX) and pair not in seen_debt:
            findings.append(
                Finding(
                    audit="design_gate",
                    severity=Severity.LOW,
                    path=model_path,
                    line=0,
                    message=(
                        f"debt entry no import exercises any more; delete it: "
                        f"{description}"
                    ),
                )
            )
    return findings


def _direct_children(
    package: str, modules: dict[str, ModuleNode]
) -> dict[str, set[str]]:
    """Group a package's modules by their direct child segment.

    Args:
        package: Dotted package prefix.
        modules: Discovered modules keyed by dotted name.

    Returns:
        Child name → modules under ``package.<child>``.
    """
    children: dict[str, set[str]] = {}
    prefix = f"{package}."
    for module in modules:
        if not module.startswith(prefix):
            continue
        rest = module[len(prefix) :]
        child = rest.split(".", 1)[0]
        children.setdefault(child, set()).add(module)
    return children


def _exempt_tables(rule: dict) -> dict[str, str]:
    """Parse an ``exempt`` list of ``{child, reason}`` tables.

    Args:
        rule: A single ``[[design_gate.composes]]`` entry.

    Returns:
        Child name → reason mapping. Legacy plain-string entries are
        accepted with an empty reason.
    """
    result: dict[str, str] = {}
    for entry in rule.get("exempt", []):
        if isinstance(entry, str):
            result[entry] = ""
        elif isinstance(entry, dict):
            child = str(entry.get("child", ""))
            if child:
                result[child] = str(entry.get("reason", ""))
    return result


def composes_findings(
    model: dict,
    modules: dict[str, ModuleNode],
    graph: dict[str, set[str]],
    *,
    changed_paths: set[str],
    model_path: str = "c4.toml",
) -> list[Finding]:
    """Enforce ``[[design_gate.composes]]`` reach rules.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.
        graph: Internal adjacency map.
        changed_paths: Repo-relative paths added/moved by the commit.
        model_path: Resolved path of the C4 model file, for finding anchors.

    Returns:
        One finding per child that fails to reach a required container,
        REVIEW findings for visible exemptions, and LOW findings for stale
        exemptions naming children that no longer exist.
    """
    gate = model.get(_GATE_TABLE, {})
    prefixes = container_of(model)
    findings: list[Finding] = []
    for rule in gate.get("composes", []):
        package = str(rule.get("package", ""))
        reaches = [str(r) for r in rule.get("reaches", [])]
        exempt = _exempt_tables(rule)
        children = _direct_children(package, modules)
        for child, mods in sorted(children.items()):
            anchor = getattr(modules[min(mods)], "path", package)
            if child in exempt:
                reason = exempt[child]
                msg = f"'{package}.{child}' is exempt from composes reach"
                if reason:
                    msg += f" — {reason}"
                findings.append(
                    Finding(
                        audit="design_gate",
                        severity=Severity.REVIEW,
                        path=str(anchor),
                        line=0,
                        message=msg,
                    )
                )
                continue
            closure = transitive_closure(graph, mods)
            missing = [
                r
                for r in reaches
                if not any(module_container(m, prefixes) == r for m in closure)
            ]
            if missing:
                touched = str(anchor) in changed_paths or any(
                    str(getattr(modules[m], "path", "")) in changed_paths for m in mods
                )
                findings.append(
                    Finding(
                        audit="design_gate",
                        severity=Severity.HIGH if touched else Severity.LOW,
                        path=str(anchor),
                        line=0,
                        message=(
                            f"'{package}.{child}' does not reach container(s) "
                            f"{', '.join(missing)} in its import closure"
                        ),
                    )
                )
        # Stale exemptions: named children that no longer exist under package.
        findings.extend(
            Finding(
                audit="design_gate",
                severity=Severity.LOW,
                path=model_path,
                line=0,
                message=(
                    f"exempt entry '{package}.{child}' names a child that "
                    "no longer exists; delete it"
                ),
            )
            for child in sorted(exempt)
            if child not in children
        )
    return findings


def classified_findings(
    model: dict,
    modules: dict[str, ModuleNode],
    *,
    changed_paths: set[str],
    model_path: str = "c4.toml",
) -> list[Finding]:
    """Find top-level packages no ``[[component]]`` claims.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.
        changed_paths: Repo-relative paths added/moved by the commit; an
            unclassified package whose path is touched yields HIGH.
        model_path: Resolved path of the C4 model file, for finding anchors.

    Returns:
        One finding per unclassified top-level package — HIGH when its
        path is in *changed_paths*, LOW otherwise.
    """
    prefixes = _claimed_prefixes(modules, container_of(model))
    top = {m.split(".", 1)[0] for m in modules}
    findings: list[Finding] = []
    for pkg in sorted(top):
        if any(p == pkg or p.startswith(f"{pkg}.") for p in prefixes):
            continue
        # A top-level package is "touched" when any module under it appears
        # in changed_paths.
        pkg_touched = any(
            str(getattr(modules[m], "path", "")) in changed_paths
            for m in modules
            if m == pkg or m.startswith(f"{pkg}.")
        )
        findings.append(
            Finding(
                audit="design_gate",
                severity=Severity.HIGH if pkg_touched else Severity.LOW,
                path=model_path,
                line=0,
                message=f"top-level package '{pkg}' is claimed by no [[component]]",
            )
        )
    return findings


def resolve_model_path(root: Path) -> str:
    """Resolve the repo-relative path of the C4 model file.

    Args:
        root: Repository root.

    Returns:
        Repo-relative POSIX path (e.g. ``"c4.toml"``), or the default
        when the model cannot be located.
    """
    section = read_tool_forge_section(root, "c4")
    configured = section.get("config")
    if configured:
        source = str(configured)
    elif not section.get("system"):
        source = DEFAULT_C4_MODEL_FILE
    else:
        return "pyproject.toml"
    candidate = _model_file_in_repo(root, source)
    return str(candidate.relative_to(root.resolve())) if candidate else source


def _validate_gate_table(
    gate: dict,
    model: dict,
    *,
    strict: bool,
    model_path: str = "c4.toml",
) -> list[Finding]:
    """Validate the ``[design_gate]`` table against the model.

    Rejects unknown keys, container names in ``reaches`` that no
    ``[[container]]`` declares, and composes rules whose package has no
    modules. With *strict* the findings are HIGH (blocking); otherwise
    they are REVIEW (warning).

    Args:
        gate: The ``[design_gate]`` table.
        model: Full parsed C4 model.
        strict: When True, validation failures are HIGH; otherwise REVIEW.
        model_path: Resolved path of the C4 model file, for finding anchors.

    Returns:
        Validation findings.
    """
    severity = Severity.HIGH if strict else Severity.REVIEW
    findings: list[Finding] = []
    known_containers = {str(c.get("name", "")) for c in model.get("container", [])}
    known_keys = {"composes"}
    findings.extend(
        Finding(
            audit="design_gate",
            severity=severity,
            path=model_path,
            line=0,
            message=f"unknown [design_gate] key '{key}'",
        )
        for key in gate
        if key not in known_keys
    )
    for rule in gate.get("composes", []):
        reaches = [str(r) for r in rule.get("reaches", [])]
        findings.extend(
            Finding(
                audit="design_gate",
                severity=severity,
                path=model_path,
                line=0,
                message=f"composes reaches names undeclared container '{r}'",
            )
            for r in reaches
            if r not in known_containers
        )
        package = str(rule.get("package", ""))
        has_modules = any(
            str(mod) == package or str(mod).startswith(f"{package}.")
            for c in model.get("component", [])
            for mod in c.get("modules", [])
        )
        if package and not has_modules:
            findings.append(
                Finding(
                    audit="design_gate",
                    severity=severity,
                    path=model_path,
                    line=0,
                    message=(
                        f"composes package '{package}' has no modules in any "
                        "[[component]]"
                    ),
                )
            )
    return findings


def _skip_reason(root: Path) -> str | None:
    """Explain why the gate checks nothing here, or None when it applies.

    A table found in a repo that never enabled the step is named as
    unchecked, so the skip cannot be read as a clean verdict on it.

    Args:
        root: Repository root.

    Returns:
        The reason to report, or None when the gate should run.
    """
    has_table = model_design_gate(root) is not None
    if not step_opted_in(root, _STEP_NAME):
        found = "[design_gate] table found but NOT CHECKED" if has_table else "Skipped"
        return (
            f"{found}: design_gate is not enabled in this repo. Add it to "
            "[tool.forge.precommit].enable to adopt forge's gate."
        )
    if not has_table:
        return "No [design_gate] table in the C4 model — nothing to enforce."
    return None


def evaluate(
    root: Path,
    *,
    changed: bool,
    paths: list[str] | None = None,
) -> list[Finding]:
    """Evaluate every design-gate rule and return the findings.

    Writes nothing and decides nothing: a caller that wants the findings in
    another context (the review-time run) gets them without touching the
    log, which keeps describing the commit-step run it is read as. The
    caller has established that the gate applies — the step is enabled and
    the model declares a ``[design_gate]`` table.

    Args:
        root: Repository root.
        changed: When True, only findings in commit-touched paths block.
        paths: Caller-supplied changed-path set (e.g. staged files from a
            pre-commit hook). When given, overrides the git-derived set.

    Returns:
        Every finding, sorted; the blocking ones are ``Severity.HIGH``.
    """
    model = resolve_model_section(root) or {}
    gate = model[_GATE_TABLE]
    model_path = resolve_model_path(root)
    roots = [(root / r).resolve() for r in resolve_tool_roots(root, "design_gate")]
    modules, graph = build_module_graph(Scope.FULL, roots)
    if paths is not None:
        changed_paths = set(paths)
    elif changed:
        changed_paths = set(
            added_or_moved_files(
                repo_root=root, base_branch=load_config(root).base_branch
            )
        )
    else:
        changed_paths = set()
    strict = _gate_strict(root)
    validation = _validate_gate_table(gate, model, strict=strict, model_path=model_path)
    findings = edge_findings(
        model, modules, graph, changed_paths=changed_paths, model_path=model_path
    )
    findings += composes_findings(
        model, modules, graph, changed_paths=changed_paths, model_path=model_path
    )
    findings += classified_findings(
        model, modules, changed_paths=changed_paths, model_path=model_path
    )
    findings += validation
    findings.sort(key=lambda f: (f.path, f.message))
    return findings


def run(
    root: Path,
    *,
    changed: bool,
    paths: list[str] | None = None,
) -> int:
    """Run the design gate: evaluate, write its log, give the exit code.

    Args:
        root: Repository root.
        changed: When True, only findings in commit-touched paths block.
        paths: Caller-supplied changed-path set (e.g. staged files from a
            pre-commit hook). When given, overrides the git-derived set.

    Returns:
        Process exit code: 0 when clean, baseline-only or skipped (see
        :func:`_skip_reason`), 1 on blocking findings.
    """
    skip = _skip_reason(root)
    if skip is not None:
        logger.info(skip)
        _write_gate_log(root, [], skip, changed=changed)
        return 0
    findings = evaluate(root, changed=changed, paths=paths)
    blocking = [f for f in findings if f.severity is Severity.HIGH]
    summary = f"{len(blocking)} blocking, {len(findings) - len(blocking)} listed"
    _write_gate_log(root, findings, summary, changed=changed)
    return 1 if blocking else 0


def _write_gate_log(
    root: Path, findings: list[Finding], summary: str, *, changed: bool
) -> None:
    """Write ``design_gate.log`` for one gate run.

    Args:
        root: Repository root.
        findings: Findings of the run.
        summary: Wrap-up line, or the reason nothing was checked.
        changed: Whether the run was scoped to commit-touched paths.
    """
    write_log(
        "design_gate",
        findings,
        summary,
        output=code_health_dir(root) / "design_gate.log",
        scope=Scope.CHANGED if changed else Scope.FULL,
    )


def _gate_strict(root: Path) -> bool:
    """Read ``[tool.forge.design_gate].strict`` (default True).

    Args:
        root: Repository root.

    Returns:
        True when validation failures are blocking, False for REVIEW.
    """
    section = read_tool_forge_section(root, "design_gate")
    return bool(section.get("strict", True))


def main() -> int:
    """CLI entry point for ``forge-design-gate``.

    Returns:
        Process exit code.
    """
    configure_cli_logging()
    parser = argparse.ArgumentParser(
        prog="forge-design-gate",
        description=(
            "Enforce [design_gate] rules declared in the C4 model: declared "
            "container edges, composes reach rules, component classification. "
            "--changed limits blocking to commit-touched paths. Checks "
            "nothing unless design_gate is in [tool.forge.precommit].enable."
        ),
    )
    parser.add_argument(
        "--changed",
        action="store_true",
        help="only findings in added/moved paths refuse; older ones are listed",
    )
    parser.add_argument(
        "--paths",
        nargs="*",
        default=None,
        metavar="PATH",
        help=(
            "explicit changed-path set (e.g. staged files); overrides the "
            "git-derived added/moved set"
        ),
    )
    args = parser.parse_args()
    return run(repo_root(), changed=args.changed, paths=args.paths)


if __name__ == "__main__":
    sys.exit(main())
