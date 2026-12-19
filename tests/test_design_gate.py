"""Tests for forge.design_gate — C4-model [design_gate] enforcement."""

import tomllib
from pathlib import Path
from types import SimpleNamespace

from forge.audit.common import Severity
from forge.design_gate import (
    classified_findings,
    composes_findings,
    edge_findings,
)


def _modules(*names: str) -> dict[str, object]:
    """Build a module map with fake ``path`` attributes for the given names.

    Args:
        *names: Dotted module names to include.

    Returns:
        Module name → SimpleNamespace(path=...) mapping.
    """
    return {n: SimpleNamespace(path=f"src/{n.replace('.', '/')}.py") for n in names}


def _model() -> dict:
    """Return a C4 model with two containers, one debt edge, one composes rule."""
    return {
        "container": [{"name": "cli"}, {"name": "core"}],
        "component": [
            {"name": "cli", "container": "cli", "modules": ["app.cli"]},
            {"name": "core", "container": "core", "modules": ["app.core"]},
        ],
        "relationship": [
            {"source": "cli", "destination": "core", "description": "allowed"},
            {
                "source": "core",
                "destination": "cli",
                "description": "debt: legacy call, tracked in #100",
            },
        ],
        "design_gate": {
            "composes": [{"package": "app", "reaches": ["core"], "exempt": ["legacy"]}]
        },
    }


def test_edge_finding_on_undeclared_cross_container_import() -> None:
    """Declared and debt edges produce no undeclared-edge finding."""
    modules = _modules("app.cli", "app.core")
    graph = {"app.cli": {"app.core"}, "app.core": {"app.cli"}}
    findings = edge_findings(_model(), modules, graph, changed_paths=set())
    # cli->core is declared; core->cli is declared debt — no undeclared edge.
    assert not [f for f in findings if "no declared" in f.message]


def test_undeclared_edge_blocks_only_when_touched() -> None:
    """Undeclared edges are LOW unless a touched path makes them HIGH."""
    model = _model()
    model["relationship"] = [
        r for r in model["relationship"] if r["destination"] == "core"
    ]
    modules = _modules("app.cli", "app.core")
    graph = {"app.core": {"app.cli"}, "app.cli": set()}
    listed = edge_findings(model, modules, graph, changed_paths=set())
    assert any(f.severity is Severity.LOW for f in listed)
    touched = edge_findings(model, modules, graph, changed_paths={"src/app/core.py"})
    assert any(f.severity is Severity.HIGH for f in touched)


def test_stale_debt_entry_is_reported() -> None:
    """A debt entry no import exercises is reported for deletion."""
    modules = _modules("app.cli", "app.core")
    graph = {"app.cli": {"app.core"}, "app.core": set()}
    findings = edge_findings(_model(), modules, graph, changed_paths=set())
    assert any("debt entry no import exercises" in f.message for f in findings)


def test_composes_reach_failure_and_exemption() -> None:
    """Unreached composes children are LOW; exempt children are REVIEW."""
    modules = _modules("app.feature", "app.legacy", "app.core")
    graph = {"app.feature": set(), "app.legacy": set(), "app.core": set()}
    findings = composes_findings(_model(), modules, graph, changed_paths=set())
    assert any(
        "app.feature" in f.message and f.severity is Severity.LOW for f in findings
    )
    assert any(
        "exempt" in f.message and f.severity is Severity.REVIEW for f in findings
    )


def test_classified_flags_unclaimed_top_level_package() -> None:
    """A top-level package no [[component]] claims yields one LOW finding."""
    modules = _modules("app.cli", "orphanpkg.mod")
    findings = classified_findings(_model(), modules)
    assert len(findings) == 1
    assert "orphanpkg" in findings[0].message


def test_repo_c4_toml_design_gate_contract_is_pinned() -> None:
    """Pin forge's own c4.toml [design_gate] so the dogfooded contract can't drift."""
    c4_path = Path(__file__).resolve().parents[1] / "c4.toml"
    model = tomllib.loads(c4_path.read_text(encoding="utf-8"))

    composes = model["design_gate"]["composes"]
    assert any(
        rule.get("package") == "forge.audit" and rule.get("reaches") == ["Audit seam"]
        for rule in composes
    )
    assert any(
        rule.get("package") == "forge.smart_test"
        and rule.get("reaches") == ["Import-graph seam"]
        and rule.get("exempt")
        == ["coverage", "git_helpers", "runner", "lifecycle", "run_log"]
        for rule in composes
    )

    components = model["component"]
    assert any(
        c.get("modules") == ["forge.audit.common"]
        and c.get("container") == "Audit seam"
        for c in components
    )
    assert any(
        c.get("modules") == ["forge.import_graph"]
        and c.get("container") == "Import-graph seam"
        for c in components
    )
