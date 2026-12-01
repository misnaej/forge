"""Tests for ``forge.audit.deps`` dependency-analysis pipeline."""

from __future__ import annotations

import ast
from pathlib import PurePath
from typing import TYPE_CHECKING

import pytest

from forge import git_utils
from forge.audit import common
from forge.audit.common import Scope
from forge.audit.deps import (
    DepsConfig,
    ModuleNode,
    _abstractness,
    _build_cycle_findings,
    _build_distance_findings,
    _build_internal_graph,
    _compute_couplings,
    _instability,
    _tarjan_scc,
    build_module_graph,
    build_module_graphs,
    render_dependency_tree,
    run,
)
from tests.conftest import PRODUCED_AT_RE, commit_all
from tests.conftest import init_git_repo as _init_git_repo


if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def fake_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a src-layout repo and point common at it.

    Returns:
        The repo root path.
    """
    (tmp_path / "src").mkdir()
    monkeypatch.setattr(common, "repo_root", lambda: tmp_path)
    return tmp_path


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` after stripping leading whitespace.

    Args:
        path: Destination file path.
        text: Source text to write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.lstrip(), encoding="utf-8")


def test_abstractness_counts_abc_base() -> None:
    """A class inheriting from ``ABC`` counts as abstract."""
    tree = ast.parse(
        "from abc import ABC\nclass A(ABC): pass\nclass B: pass\n",
    )
    abs_count, total = _abstractness(tree)
    assert (abs_count, total) == (1, 2)


def test_abstractness_counts_abstractmethod_decorator() -> None:
    """A class with ``@abstractmethod`` is abstract even without ``ABC`` base."""
    tree = ast.parse(
        "class A:\n"
        "    @abstractmethod\n"
        "    def foo(self): ...\n"
        "class B:\n"
        "    def foo(self): ...\n",
    )
    abs_count, total = _abstractness(tree)
    assert (abs_count, total) == (1, 2)


def test_tarjan_scc_finds_two_node_cycle() -> None:
    """A simple A↔B cycle is reported as a single 2-node SCC."""
    graph = {"a": {"b"}, "b": {"a"}, "c": set()}
    sccs = _tarjan_scc(graph)
    cycle_components = [s for s in sccs if len(s) >= 2]
    assert len(cycle_components) == 1
    assert set(cycle_components[0]) == {"a", "b"}


def test_tarjan_scc_handles_acyclic_graph() -> None:
    """A DAG produces only singleton SCCs."""
    graph = {"a": {"b"}, "b": {"c"}, "c": set()}
    sccs = _tarjan_scc(graph)
    assert all(len(s) == 1 for s in sccs)


def test_compute_couplings_assigns_ca_and_ce() -> None:
    """``Ce`` is fan-out from the source; ``Ca`` is fan-in to the target."""
    graph = {"a": {"b", "c"}, "b": {"c"}, "c": set()}
    ca, ce = _compute_couplings(graph)
    assert ce["a"] == 2
    assert ce["b"] == 1
    assert ca["c"] == 2
    assert ca["b"] == 1


def test_instability_zero_when_no_couplings() -> None:
    """A module with no Ca or Ce is treated as stable (I=0)."""
    assert _instability(0, 0) == pytest.approx(0.0)


def test_instability_one_when_only_efferent() -> None:
    """A module with only outgoing dependencies is maximally unstable."""
    assert _instability(0, 4) == pytest.approx(1.0)


def test_instability_half_when_balanced() -> None:
    """Equal Ca/Ce produces I=0.5."""
    assert _instability(2, 2) == pytest.approx(0.5)


def test_build_internal_graph_filters_externals() -> None:
    """External imports (no matching module) are dropped from the graph."""
    modules = {
        "pkg.a": ModuleNode("pkg.a", "src/pkg/a.py", 0, 0),
        "pkg.b": ModuleNode("pkg.b", "src/pkg/b.py", 0, 0),
    }
    raw = {"pkg.a": {"pkg.b", "external.lib"}, "pkg.b": set()}
    graph = _build_internal_graph(modules, raw)
    assert graph["pkg.a"] == {"pkg.b"}
    assert graph["pkg.b"] == set()


def test_build_module_graph_excludes_type_checking_only_import(
    fake_repo: Path,
) -> None:
    """TYPE_CHECKING-only imports do not create cyclic dependencies.

    A's runtime import of B creates an edge; B's TYPE_CHECKING-only import
    of A does not — so the pair is not reported as a cyclic dependency.
    Regression guard for the issue framing: counting a guarded-only import
    as a runtime edge would invent a false A<->B cycle that can never
    actually execute.
    """
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "a.py", "from pkg import b\nclass A: pass\n")
    _write(
        fake_repo / "src" / "pkg" / "b.py",
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from pkg import a\n"
        "class B: pass\n",
    )
    _modules, graph = build_module_graph(Scope.FULL, [fake_repo / "src"])
    assert "pkg.b" in graph["pkg.a"]
    assert "pkg.a" not in graph["pkg.b"]


def test_build_module_graphs_projects_both_views_from_one_scan(
    fake_repo: Path,
) -> None:
    """A TYPE_CHECKING-only import is in the design graph, not the runtime one."""
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "a.py", "class A: pass\n")
    _write(
        fake_repo / "src" / "pkg" / "b.py",
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from pkg import a\n"
        "class B: pass\n",
    )
    _modules, design, runtime = build_module_graphs(Scope.FULL, [fake_repo / "src"])
    assert "pkg.a" in design["pkg.b"]
    assert "pkg.a" not in runtime["pkg.b"]


def test_both_graph_builders_give_the_same_repo_relative_module_path(
    fake_repo: Path,
) -> None:
    """``ModuleNode.path`` is identical across builders and never absolute.

    Consumers such as the layering audit compare ``.path`` against
    repo-relative changed-file sets; an absolute path in either builder
    matches nothing, silently.
    """
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "a.py", "class A: pass\n")
    single, _graph = build_module_graph(Scope.FULL, [fake_repo / "src"])
    multi, _design, _runtime = build_module_graphs(Scope.FULL, [fake_repo / "src"])
    assert single.keys() == multi.keys()
    assert "pkg.a" in single
    for name, node in single.items():
        assert node.path == multi[name].path
        assert not PurePath(node.path).is_absolute()


def test_run_reports_cycle_as_critical(fake_repo: Path) -> None:
    """Two modules importing each other are flagged CRITICAL."""
    _write(
        fake_repo / "src" / "pkg" / "__init__.py",
        "",
    )
    _write(
        fake_repo / "src" / "pkg" / "a.py",
        "from pkg import b\nclass A: pass\n",
    )
    _write(
        fake_repo / "src" / "pkg" / "b.py",
        "from pkg import a\nclass B: pass\n",
    )
    code = run(Scope.FULL, [fake_repo / "src"], DepsConfig())
    log_path = git_utils.code_health_dir(fake_repo) / "audit_deps.log"
    log_text = log_path.read_text(encoding="utf-8")
    assert "[CRITICAL]" in log_text
    assert "cyclic dependency" in log_text
    assert code == 1


def test_run_clean_graph_returns_zero(fake_repo: Path) -> None:
    """A DAG with no D outliers yields exit 0 and no findings."""
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "a.py", "x = 1\n")
    _write(fake_repo / "src" / "pkg" / "b.py", "from pkg import a\n")
    code = run(
        Scope.FULL,
        [fake_repo / "src"],
        DepsConfig(distance_threshold=2.0),
    )
    log_path = git_utils.code_health_dir(fake_repo) / "audit_deps.log"
    log_text = log_path.read_text(encoding="utf-8")
    assert "# findings: 0" in log_text
    assert code == 0


def test_run_distance_threshold_flags_outliers(fake_repo: Path) -> None:
    """A purely concrete module imported by nothing has D=1, above 0.5."""
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(
        fake_repo / "src" / "pkg" / "a.py",
        "from pkg import b\nclass A: pass\n",
    )
    _write(fake_repo / "src" / "pkg" / "b.py", "x = 1\n")
    run(
        Scope.FULL,
        [fake_repo / "src"],
        DepsConfig(distance_threshold=0.5),
    )
    log_path = git_utils.code_health_dir(fake_repo) / "audit_deps.log"
    log_text = log_path.read_text(encoding="utf-8")
    assert "[LOW]" in log_text
    assert "main sequence" in log_text


def test_run_skips_files_with_syntax_errors(fake_repo: Path) -> None:
    """Parse failures are silently dropped, not propagated."""
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "good.py", "x = 1\n")
    _write(fake_repo / "src" / "pkg" / "bad.py", "def !!! broken !!!\n")
    code = run(Scope.FULL, [fake_repo / "src"], DepsConfig(distance_threshold=2.0))
    assert code in {0, 1}


def test_build_cycle_findings_key_is_sorted_members() -> None:
    """Cycle key joins sorted member names, independent of SCC discovery order."""
    modules = {
        "pkg.b": ModuleNode("pkg.b", "src/pkg/b.py", 0, 0),
        "pkg.a": ModuleNode("pkg.a", "src/pkg/a.py", 0, 0),
    }
    findings_forward = _build_cycle_findings([["pkg.b", "pkg.a"]], modules)
    findings_reversed = _build_cycle_findings([["pkg.a", "pkg.b"]], modules)
    assert findings_forward[0].key == "cycle:pkg.a|pkg.b"
    assert findings_reversed[0].key == "cycle:pkg.a|pkg.b"


def test_build_distance_findings_key_is_module_name_not_d_value() -> None:
    """Distance key names the module; the message's D value is excluded.

    Two modules with different D values (via different Ca/Ce) must still
    produce keys that key off the module name alone, so the key survives
    edits that shift coupling counts elsewhere.
    """
    modules = {
        "pkg.a": ModuleNode("pkg.a", "src/pkg/a.py", 0, 0),
    }
    findings_low_d = _build_distance_findings(
        modules, ca={"pkg.a": 1}, ce={"pkg.a": 4}, threshold=0.1
    )
    findings_high_d = _build_distance_findings(
        modules, ca={"pkg.a": 4}, ce={"pkg.a": 1}, threshold=0.1
    )
    assert findings_low_d[0].key == "distance:pkg.a"
    assert findings_high_d[0].key == "distance:pkg.a"
    assert findings_low_d[0].message != findings_high_d[0].message


def test_render_dependency_tree_is_sorted_and_stable() -> None:
    """Modules and their dependencies render in deterministic sorted order."""
    graph = {
        "pkg.b": {"pkg.a"},
        "pkg.a": set(),
        "pkg.c": {"pkg.b", "pkg.a"},
    }
    tree = render_dependency_tree(graph, [])
    assert tree == ("pkg.a\npkg.b\n└─ pkg.a\npkg.c\n├─ pkg.a\n└─ pkg.b\n")
    assert render_dependency_tree(graph, []) == tree


def test_render_dependency_tree_marks_leaf_module() -> None:
    """A module with no internal dependencies renders as a bare leaf."""
    tree = render_dependency_tree({"pkg.solo": set()}, [])
    assert tree == "pkg.solo\n"


def test_render_dependency_tree_marks_cycle_members() -> None:
    """Modules in a multi-node SCC are tagged ``[cycle]`` wherever they appear."""
    graph = {"pkg.a": {"pkg.b"}, "pkg.b": {"pkg.a"}, "pkg.c": {"pkg.a"}}
    sccs = [["pkg.a", "pkg.b"], ["pkg.c"]]
    tree = render_dependency_tree(graph, sccs)
    assert "pkg.a [cycle]" in tree
    assert "pkg.b [cycle]" in tree
    assert "└─ pkg.a [cycle]" in tree
    # pkg.c is a singleton SCC and must not be tagged.
    assert "pkg.c\n" in tree
    assert "pkg.c [cycle]" not in tree


def test_run_writes_dependency_tree_log(fake_repo: Path) -> None:
    """``run()`` writes ``code_health/audit_deps_tree.log`` on every run.

    Also pins the header order (FOUNDATION §13): line 1 is the
    ``# produced-at:`` provenance stamp and line 2 is the
    ``# forge-audit-deps dependency tree`` marker that used to open the
    file. The stamp's ``tree=`` is asserted against *this* fixture
    repo's real ``HEAD^{tree}`` — ``deps.py`` binds its own
    ``repo_root`` alongside ``common``'s (only the latter is patched by
    the ``fake_repo`` fixture), so a stamp computed via the wrong,
    unpatched binding would read some other (real) repo's tree and fail
    this exact-value assertion rather than slip through a looser
    hex-or-unknown pattern.
    """
    _write(fake_repo / "src" / "pkg" / "__init__.py", "")
    _write(fake_repo / "src" / "pkg" / "a.py", "x = 1\n")
    _write(fake_repo / "src" / "pkg" / "b.py", "from pkg import a\n")
    _init_git_repo(fake_repo)
    commit_all(fake_repo, "seed")
    run(Scope.FULL, [fake_repo / "src"], DepsConfig(distance_threshold=2.0))
    tree_path = git_utils.code_health_dir(fake_repo) / "audit_deps_tree.log"
    assert tree_path.exists()
    tree_text = tree_path.read_text(encoding="utf-8")
    lines = tree_text.splitlines()
    match = PRODUCED_AT_RE.match(lines[0])
    assert match is not None
    assert match["tree"] == git_utils.get_tree_sha(fake_repo, "HEAD")
    assert lines[1] == "# forge-audit-deps dependency tree"
    assert "# generated:" not in tree_text
    assert "pkg.b" in tree_text
    assert "└─ pkg.a" in tree_text
