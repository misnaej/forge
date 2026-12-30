"""Tests for forge.design_gate — C4-model [design_gate] enforcement."""

import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from forge.audit.common import Severity
from forge.design_gate import (
    _claimed_prefixes,
    _exempt_tables,
    _validate_gate_table,
    classified_findings,
    composes_findings,
    edge_findings,
    evaluate,
    run,
)
from forge.git_utils import code_health_dir
from forge.precommit import step_design_gate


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
            "composes": [
                {
                    "package": "app",
                    "reaches": ["core"],
                    "exempt": [{"child": "legacy", "reason": "grandfathered"}],
                }
            ]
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


def test_stale_debt_uses_model_path() -> None:
    """Stale-debt findings anchor at the resolved model path."""
    modules = _modules("app.cli", "app.core")
    graph = {"app.cli": {"app.core"}, "app.core": set()}
    findings = edge_findings(
        _model(), modules, graph, changed_paths=set(), model_path="custom_model.toml"
    )
    debt = [f for f in findings if "debt entry" in f.message]
    assert debt
    assert debt[0].path == "custom_model.toml"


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


def test_exempt_table_includes_reason() -> None:
    """Exempt entries as {child, reason} tables include the reason in the message."""
    modules = _modules("app.legacy", "app.core")
    graph = {"app.legacy": set(), "app.core": set()}
    findings = composes_findings(_model(), modules, graph, changed_paths=set())
    exempt = [f for f in findings if "exempt" in f.message]
    assert exempt
    assert "grandfathered" in exempt[0].message


def test_stale_exemption_reported() -> None:
    """An exempt entry naming a non-existent child yields a LOW finding."""
    model = _model()
    model["design_gate"]["composes"][0]["exempt"] = [
        {"child": "ghost", "reason": "removed module"}
    ]
    modules = _modules("app.feature", "app.core")
    graph = {"app.feature": set(), "app.core": set()}
    findings = composes_findings(model, modules, graph, changed_paths=set())
    stale = [f for f in findings if "no longer exists" in f.message]
    assert len(stale) == 1
    assert "ghost" in stale[0].message


def test_exempt_tables_parses_string_and_table_forms() -> None:
    """_exempt_tables accepts both legacy strings and {child, reason} tables."""
    rule = {"exempt": ["legacy", {"child": "runner", "reason": "no graph"}]}
    result = _exempt_tables(rule)
    assert result == {"legacy": "", "runner": "no graph"}


def test_classified_flags_unclaimed_top_level_package() -> None:
    """A top-level package no [[component]] claims yields one finding."""
    modules = _modules("app.cli", "orphanpkg.mod")
    findings = classified_findings(_model(), modules, changed_paths=set())
    assert len(findings) == 1
    assert "orphanpkg" in findings[0].message


def test_classified_high_when_touched() -> None:
    """An unclassified package whose path is in changed_paths yields HIGH."""
    modules = _modules("app.cli", "orphanpkg.mod")
    findings = classified_findings(
        _model(), modules, changed_paths={"src/orphanpkg/mod.py"}
    )
    assert len(findings) == 1
    assert findings[0].severity is Severity.HIGH


def test_classified_low_when_not_touched() -> None:
    """An unclassified package not in changed_paths yields LOW."""
    modules = _modules("app.cli", "orphanpkg.mod")
    findings = classified_findings(_model(), modules, changed_paths=set())
    assert findings[0].severity is Severity.LOW


def test_namespace_root_does_not_claim_children() -> None:
    """A component prefix with no real module doesn't claim dotted children."""
    model = _model()
    # "pml" is declared as a module but only pml.foo exists — namespace root.
    model["component"].append({"name": "ns", "container": "core", "modules": ["pml"]})
    modules = _modules("app.cli", "app.core", "pml.foo")
    # pml is NOT in modules — it's a namespace root, should not claim pml.foo.
    claimed = _claimed_prefixes(
        modules, {"pml": "core", "app.cli": "cli", "app.core": "core"}
    )
    assert "pml" not in claimed
    assert "app.cli" in claimed


def test_namespace_root_claims_when_real_package() -> None:
    """A prefix that exists as a module claims its dotted children."""
    modules = _modules("pml", "pml.foo", "app.cli")
    claimed = _claimed_prefixes(modules, {"pml": "core", "app.cli": "cli"})
    assert "pml" in claimed


def test_validate_gate_table_rejects_unknown_key() -> None:
    """Unknown [design_gate] keys are rejected."""
    gate = {"composes": [], "bogus_key": 1}
    findings = _validate_gate_table(gate, _model(), strict=True)
    assert any("bogus_key" in f.message for f in findings)
    assert all(f.severity is Severity.HIGH for f in findings)


def test_validate_gate_table_rejects_undeclared_container() -> None:
    """Reaches naming an undeclared container is rejected."""
    gate = {"composes": [{"package": "app", "reaches": ["ghost_container"]}]}
    findings = _validate_gate_table(gate, _model(), strict=True)
    assert any("ghost_container" in f.message for f in findings)


def test_validate_gate_table_non_strict_is_review() -> None:
    """With strict=False, validation findings are REVIEW not HIGH."""
    gate = {"bogus": 1}
    findings = _validate_gate_table(gate, _model(), strict=False)
    assert findings
    assert all(f.severity is Severity.REVIEW for f in findings)


def test_validate_gate_table_clean_passes() -> None:
    """A well-formed gate table yields no validation findings."""
    gate = _model()["design_gate"]
    findings = _validate_gate_table(gate, _model(), strict=True)
    assert not findings


def test_validation_findings_name_the_configured_model() -> None:
    """Every validation finding points at the model file actually read."""
    gate = {"typo": 1, "composes": [{"package": "ghost", "reaches": ["nowhere"]}]}

    findings = _validate_gate_table(
        gate, _model(), strict=True, model_path="docs/model.toml"
    )

    fragments = ("key 'typo'", "undeclared container 'nowhere'", "package 'ghost'")
    assert len(findings) == len(fragments)
    for finding, fragment in zip(findings, fragments, strict=True):
        assert fragment in finding.message
        assert finding.path == "docs/model.toml"


def test_repo_c4_toml_design_gate_contract_is_pinned() -> None:
    """Pin forge's own c4.toml [design_gate] so the dogfooded contract can't drift."""
    c4_path = Path(__file__).resolve().parents[1] / "c4.toml"
    model = tomllib.loads(c4_path.read_text(encoding="utf-8"))

    composes = model["design_gate"]["composes"]
    assert any(
        rule.get("package") == "forge.audit" and rule.get("reaches") == ["Audit seam"]
        for rule in composes
    )
    smart_test = next(
        (r for r in composes if r.get("package") == "forge.smart_test"), None
    )
    assert smart_test is not None
    assert smart_test.get("reaches") == ["Import-graph seam"]
    exempt_children = {e.get("child") for e in smart_test.get("exempt", [])}
    assert exempt_children == {
        "coverage",
        "git_helpers",
        "runner",
        "lifecycle",
        "run_log",
    }
    assert all(e.get("reason") for e in smart_test.get("exempt", []))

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


_GATED_MODEL = """
[[container]]
name = "Core"

[[component]]
name = "app"
container = "Core"
modules = ["app"]

[design_gate]
typo = true
"""


def _gated_repo(tmp_path: Path, precommit: str) -> Path:
    """Write a repo whose ``[design_gate]`` table fails validation if read.

    Args:
        tmp_path: Directory to populate.
        precommit: Body of the ``[tool.forge.precommit]`` table.

    Returns:
        The repo root.
    """
    (tmp_path / "src" / "app").mkdir(parents=True)
    (tmp_path / "src" / "app" / "__init__.py").write_text("")
    (tmp_path / "c4.toml").write_text(_GATED_MODEL)
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.forge]\nsource_dirs = ["src"]\n[tool.forge.precommit]\n{precommit}\n'
    )
    return tmp_path


@pytest.mark.parametrize(
    "precommit",
    ["", 'enable = ["c4"]', 'enable = ["design_gate"]\ndisable = ["design_gate"]'],
)
def test_table_without_opt_in_is_reported_unchecked(
    tmp_path: Path, precommit: str
) -> None:
    """A consumer-owned table never arms the gate, and never reads as clean.

    Args:
        precommit: Parametrized body of the ``[tool.forge.precommit]`` table,
            none of which leaves the gate armed.
    """
    root = _gated_repo(tmp_path, precommit)

    assert run(root, changed=False) == 0
    log = (code_health_dir(root) / "design_gate.log").read_text()
    assert "table found but NOT CHECKED" in log
    step = step_design_gate(root)
    assert step.skipped
    assert "nothing checked" in step.output


def test_opted_in_table_is_enforced(tmp_path: Path) -> None:
    """The enable list is what arms the gate on the same table."""
    root = _gated_repo(tmp_path, 'enable = ["design_gate"]')

    assert run(root, changed=False) == 1
    log = (code_health_dir(root) / "design_gate.log").read_text()
    assert "unknown [design_gate] key 'typo'" in log


def test_gate_evaluate_writes_no_log(tmp_path: Path) -> None:
    """Evaluating gives the findings ``run`` judges by, and leaves no log.

    The review-time run asks for the findings alone; the log must keep
    describing the commit-step run, so only ``run`` writes it.
    """
    root = _gated_repo(tmp_path, 'enable = ["design_gate"]')
    log = code_health_dir(root) / "design_gate.log"

    findings = evaluate(root, changed=False)

    assert any(f.severity is Severity.HIGH for f in findings)
    assert not log.exists()
    assert run(root, changed=False) == 1
    assert log.exists()


def test_gate_run_skipped_still_logs_the_reason(tmp_path: Path) -> None:
    """A gate that is not enabled exits 0 and says why in its log."""
    root = _gated_repo(tmp_path, "")
    log = code_health_dir(root) / "design_gate.log"

    assert run(root, changed=False) == 0
    assert "NOT CHECKED" in log.read_text()


def test_opted_in_without_table_says_nothing_to_enforce(tmp_path: Path) -> None:
    """An enabled step with no table keeps its own distinct skip message."""
    root = _gated_repo(tmp_path, 'enable = ["design_gate"]')
    (root / "c4.toml").write_text(_GATED_MODEL.split("[design_gate]", maxsplit=1)[0])

    assert run(root, changed=False) == 0
    log = (code_health_dir(root) / "design_gate.log").read_text()
    assert "No [design_gate] table" in log
