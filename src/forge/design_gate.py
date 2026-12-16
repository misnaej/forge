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
free on day one. Without it, every HIGH finding blocks. Self-skips (exit 0)
when the model declares no ``[design_gate]`` table.
"""

from __future__ import annotations

import argparse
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
from forge.config import load_config, resolve_model_section, resolve_tool_roots
from forge.git_utils import added_or_moved_files, configure_cli_logging, repo_root
from forge.import_graph import transitive_closure


if TYPE_CHECKING:
    from pathlib import Path


_GATE_TABLE = "design_gate"
_DEBT_PREFIX = "debt:"


def _model_design_gate(root: Path) -> dict | None:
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


def _container_of(model: dict) -> dict[str, str]:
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


def _module_container(module: str, prefixes: dict[str, str]) -> str | None:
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


def _declared_edges(model: dict) -> dict[tuple[str, str], str]:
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
) -> list[Finding]:
    """Find imports between containers no ``[[relationship]]`` declares.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.
        graph: Internal adjacency map.
        changed_paths: Repo-relative paths added/moved by the commit; findings
            touching them are HIGH (blocking), older ones LOW (listed).

    Returns:
        Edge findings plus one LOW finding per stale ``debt:`` entry.
    """
    prefixes = _container_of(model)
    declared = _declared_edges(model)
    findings: list[Finding] = []
    seen_debt: set[tuple[str, str]] = set()
    for src, targets in sorted(graph.items()):
        src_container = _module_container(src, prefixes)
        if src_container is None:
            continue
        for dst in sorted(targets):
            dst_container = _module_container(dst, prefixes)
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
            elif description.startswith(_DEBT_PREFIX):
                seen_debt.add(pair)
    for pair, description in sorted(declared.items()):
        if description.startswith(_DEBT_PREFIX) and pair not in seen_debt:
            findings.append(
                Finding(
                    audit="design_gate",
                    severity=Severity.LOW,
                    path="c4.toml",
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


def composes_findings(
    model: dict,
    modules: dict[str, ModuleNode],
    graph: dict[str, set[str]],
    *,
    changed_paths: set[str],
) -> list[Finding]:
    """Enforce ``[[design_gate.composes]]`` reach rules.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.
        graph: Internal adjacency map.
        changed_paths: Repo-relative paths added/moved by the commit.

    Returns:
        One finding per child that fails to reach a required container,
        plus REVIEW findings for visible exemptions.
    """
    gate = model.get(_GATE_TABLE, {})
    prefixes = _container_of(model)
    findings: list[Finding] = []
    for rule in gate.get("composes", []):
        package = str(rule.get("package", ""))
        reaches = [str(r) for r in rule.get("reaches", [])]
        exempt = {str(e) for e in rule.get("exempt", [])}
        for child, mods in sorted(_direct_children(package, modules).items()):
            anchor = getattr(modules[min(mods)], "path", package)
            if child in exempt:
                findings.append(
                    Finding(
                        audit="design_gate",
                        severity=Severity.REVIEW,
                        path=str(anchor),
                        line=0,
                        message=f"'{package}.{child}' is exempt from composes reach",
                    )
                )
                continue
            closure = transitive_closure(graph, mods)
            missing = [
                r
                for r in reaches
                if not any(_module_container(m, prefixes) == r for m in closure)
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
    return findings


def classified_findings(model: dict, modules: dict[str, ModuleNode]) -> list[Finding]:
    """Find top-level packages no ``[[component]]`` claims.

    Args:
        model: Parsed C4 model table.
        modules: Discovered modules keyed by dotted name.

    Returns:
        One LOW finding per unclassified top-level package.
    """
    prefixes = _container_of(model)
    top = {m.split(".", 1)[0] for m in modules}
    return [
        Finding(
            audit="design_gate",
            severity=Severity.LOW,
            path="c4.toml",
            line=0,
            message=f"top-level package '{pkg}' is claimed by no [[component]]",
        )
        for pkg in sorted(top)
        if not any(p == pkg or p.startswith(f"{pkg}.") for p in prefixes)
    ]


def run(root: Path, *, changed: bool) -> int:
    """Evaluate all design-gate rules over the module graph.

    Args:
        root: Repository root.
        changed: When True, only findings in commit-touched paths block.

    Returns:
        Process exit code: 0 when clean or baseline-only, 1 on blocking
        findings or when no gate is configured it exits 0 as a skip.
    """
    gate = _model_design_gate(root)
    if gate is None:
        write_log(
            "design_gate",
            [],
            "No [design_gate] table in the C4 model — nothing to enforce.",
            output=root / "code_health" / "design_gate.log",
            scope=Scope.CHANGED if changed else Scope.FULL,
        )
        return 0
    model = resolve_model_section(root) or {}
    roots = [(root / r).resolve() for r in resolve_tool_roots(root, "design_gate")]
    modules, graph = build_module_graph(Scope.FULL, roots)
    changed_paths = (
        set(
            added_or_moved_files(
                repo_root=root, base_branch=load_config(root).base_branch
            )
        )
        if changed
        else set()
    )
    findings = edge_findings(model, modules, graph, changed_paths=changed_paths)
    findings += composes_findings(model, modules, graph, changed_paths=changed_paths)
    findings += classified_findings(model, modules)
    findings.sort(key=lambda f: (f.path, f.message))
    blocking = [f for f in findings if f.severity is Severity.HIGH]
    write_log(
        "design_gate",
        findings,
        f"{len(blocking)} blocking, {len(findings) - len(blocking)} listed",
        output=root / "code_health" / "design_gate.log",
        scope=Scope.CHANGED if changed else Scope.FULL,
    )
    return 1 if blocking else 0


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
            "--changed limits blocking to commit-touched paths."
        ),
    )
    parser.add_argument(
        "--changed",
        action="store_true",
        help="only findings in added/moved paths refuse; older ones are listed",
    )
    args = parser.parse_args()
    return run(repo_root(), changed=args.changed)


if __name__ == "__main__":
    sys.exit(main())
