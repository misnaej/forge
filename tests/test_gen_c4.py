"""Tests for the forge-gen-c4 C4 / Structurizr DSL generator."""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from forge.gen_c4 import (
    _BROWSER_APP_PATHS,
    _BROWSER_ENV,
    _DEFAULT_TAG_PALETTE,
    _EDGE_MODES,
    _LABEL_WRAP_CHARS,
    _MERMAID_STATEMENT_KEYWORDS,
    DEFAULT_PDF_OUTPUT,
    DEFAULT_SVG_OUTPUT,
    MERMAID_ELK_JS_NAME,
    MERMAID_JS_NAME,
    README_C4_END,
    README_C4_START,
    BuiltModel,
    C4Config,
    Component,
    Container,
    External,
    Person,
    Relationship,
    RenderConfig,
    _bandable_fields,
    _build_views,
    _check_required_relationships,
    _check_strict_coverage,
    _copy_vendored_mermaid,
    _dead_prefixes,
    _derive_container_edges,
    _edge_endpoints,
    _embed_json,
    _emit_pdf,
    _emit_svg,
    _external_fields,
    _external_node_line,
    _externals_with_declared_incoming,
    _extract_svg,
    _find_headless_browser,
    _html_interaction_css,
    _html_interaction_script,
    _IdMaps,
    _includes_derived,
    _m,
    _mermaid_box,
    _mermaid_init_options,
    _parse_render_config,
    _pdf_page_geometry,
    _print_html_to_pdf,
    _print_page_css,
    _render_mermaid_components_for,
    _render_mermaid_containers,
    _render_mermaid_system_context,
    _render_view_pdf_html,
    _render_view_svg,
    _render_view_svg_html,
    _resolve_direction,
    _resolve_edge_mode,
    _resolve_endpoint,
    _resolve_layout,
    _route_view,
    _safe_out_path,
    _slug,
    _svg_view_path,
    _tag_class_lines,
    _tag_classdef_lines,
    _validated_tags,
    _visibility_fields,
    _visible_config,
    _warn_unknown_relationships,
    _wrapped_description,
    _wrapped_edge,
    assign_components,
    build_model,
    derive_component_edges,
    generate,
    load_c4_config,
    main,
    render_dsl,
    render_html,
    render_mermaid,
    render_readme_block,
    resolve_model_section,
    sync_readme,
)


# A minimal standalone c4.toml model used across the file-loading tests.
SAMPLE_MODEL = """\
system = "Demo"
description = "A demo system"
output = "docs/architecture.dsl"

[[person]]
name = "User"
description = "Uses the system"
uses = "operates"

[[external]]
name = "GitHub"
description = "Hosts repos"
relationship = "reads via gh"

[[container]]
name = "app"
technology = "Python"
description = "The app"

[components]
"Core" = ["demo.core"]
"IO" = ["demo.io"]

[[relationship]]
source = "Core"
destination = "IO"
description = "writes via subprocess"
"""


def _write_pyproject(root: Path, body: str) -> None:
    """Write a ``pyproject.toml`` with *body* under the repo root.

    Args:
        root: Temporary repo root directory.
        body: TOML text to write verbatim.
    """
    (root / "pyproject.toml").write_text(body)


def test_slug_makes_safe_identifiers() -> None:
    """_slug lowercases, replaces non-alphanumerics, and avoids leading digits."""
    assert _slug("Pre-commit dispatcher") == "pre_commit_dispatcher"
    assert _slug("Config + shared") == "config_shared"
    assert _slug("4 horsemen").startswith("x")
    assert _slug("***") == ""


def test_assign_components_longest_prefix_wins() -> None:
    """A more specific prefix claims a module over a broader one."""
    components = (
        Component("Broad", ("demo",)),
        Component("Specific", ("demo.io",)),
    )
    assigned, unmatched = assign_components(
        ["demo.io.reader", "demo.core", "other.thing"],
        components,
    )
    assert assigned["demo.io.reader"] == "Specific"
    assert assigned["demo.core"] == "Broad"
    assert unmatched == ["other.thing"]


def test_derive_component_edges_collapses_module_graph() -> None:
    """Module edges collapse to component edges, dropping self and unassigned."""
    graph = {
        "demo.core": {"demo.io", "demo.core.util"},
        "demo.io": set(),
        "demo.core.util": {"demo.io"},
    }
    assigned = {
        "demo.core": "Core",
        "demo.core.util": "Core",
        "demo.io": "IO",
    }
    edges = derive_component_edges(graph, assigned)
    assert edges == {("Core", "IO")}


def test_resolve_model_section_prefers_external_file(tmp_path: Path) -> None:
    """An explicit config path is read instead of the inline section."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    section = resolve_model_section(tmp_path)
    assert section is not None
    assert section["system"] == "Demo"


def test_resolve_model_section_none_when_unconfigured(tmp_path: Path) -> None:
    """No [tool.forge.c4], no c4.toml → not opted in."""
    _write_pyproject(tmp_path, "[tool.forge]\n")
    assert resolve_model_section(tmp_path) is None


@pytest.mark.parametrize(
    "pyproject",
    [
        '[tool.forge.c4]\nconfig = "c4.toml"\ndescription = "inline"\n',
        '[tool.forge.c4]\ndescription = "inline"\n',
    ],
    ids=["explicit-config", "conventional-c4-toml"],
)
def test_resolve_model_section_inline_scalar_overrides_file(
    tmp_path: Path,
    pyproject: str,
) -> None:
    """An inline key wins over the model file's, for both file-selection branches.

    Args:
        pyproject: pyproject body, with or without an explicit ``config`` path.
    """
    _write_pyproject(tmp_path, pyproject)
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    section = resolve_model_section(tmp_path)
    assert section is not None
    assert section["description"] == "inline"
    assert section["system"] == "Demo"


def test_resolve_model_section_deep_merges_nested_tables_and_replaces_arrays(
    tmp_path: Path,
) -> None:
    """Nested tables merge key by key; arrays are replaced whole; ``config`` drops.

    BEHAVIOR: overriding one ``[render]`` knob inline keeps its file siblings,
    while an inline ``[[component]]`` array replaces the file's rather than
    merging element-wise. ``config`` only selects the file, so it is not part
    of the resolved model.
    """
    _write_pyproject(
        tmp_path,
        '[tool.forge.c4]\nconfig = "c4.toml"\n\n'
        '[tool.forge.c4.render]\nlayout = "dagre"\n\n'
        '[[tool.forge.c4.component]]\nname = "Only"\n',
    )
    (tmp_path / "c4.toml").write_text(
        'system = "Demo"\n\n'
        '[render]\nlayout = "elk"\nfont_size = 14\n\n'
        '[[component]]\nname = "A"\n\n[[component]]\nname = "B"\n',
    )
    section = resolve_model_section(tmp_path)
    assert section is not None
    assert section["render"] == {"layout": "dagre", "font_size": 14}
    assert section["component"] == [{"name": "Only"}]
    assert "config" not in section


def test_resolve_model_section_inline_system_ignores_file(tmp_path: Path) -> None:
    """An inline ``system`` makes the inline table the model; no file is merged."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nsystem = "Inline"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    assert resolve_model_section(tmp_path) == {"system": "Inline"}


def test_resolve_model_section_none_when_file_absent_without_inline_system(
    tmp_path: Path,
) -> None:
    """Inline keys with no model file and no ``system`` do not opt the repo in.

    BEHAVIOR: an overlay-only table must not masquerade as a model, or every
    caller would flip from skipped to opted-in.
    """
    _write_pyproject(
        tmp_path,
        '[tool.forge.c4]\nconfig = "missing.toml"\nstrict_coverage = true\n',
    )
    assert resolve_model_section(tmp_path) is None


def _repo_and_outside_model(tmp_path: Path) -> tuple[Path, Path]:
    """Create a repo dir and a sibling model file outside it.

    Args:
        tmp_path: Temporary directory holding both.

    Returns:
        The repo root and the outside model file path.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside" / "evil.toml"
    outside.parent.mkdir()
    outside.write_text('system = "Evil"\n')
    return repo, outside


def test_resolve_model_section_refuses_conventional_c4_toml_symlinked_outside(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A root ``c4.toml`` symlinked to a file outside the repo is not read.

    BEHAVIOR: the filename is fixed but a symlink at it is followed, so the
    resolved target must be checked; the refusal is logged.
    """
    repo, outside = _repo_and_outside_model(tmp_path)
    (repo / "c4.toml").symlink_to(outside)
    _write_pyproject(repo, "[tool.forge]\n")
    with caplog.at_level(logging.ERROR):
        assert resolve_model_section(repo) is None
    assert "escapes the repository root" in caplog.text


def test_resolve_model_section_refuses_explicit_config_escaping_root(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An explicit ``config`` path leaving the repo is refused and logged."""
    repo, _outside = _repo_and_outside_model(tmp_path)
    _write_pyproject(repo, '[tool.forge.c4]\nconfig = "../outside/evil.toml"\n')
    with caplog.at_level(logging.ERROR):
        assert resolve_model_section(repo) is None
    assert "escapes the repository root" in caplog.text


def test_resolve_model_section_logs_overridden_key_names_once(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One DEBUG record names every key the inline table overrides, sorted.

    BEHAVIOR: no record when nothing collides.
    """

    def overrides() -> list[str]:
        return [
            r.getMessage()
            for r in caplog.records
            if r.name == "forge.config" and "overrides" in r.getMessage()
        ]

    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    _write_pyproject(
        tmp_path,
        '[tool.forge.c4]\nconfig = "c4.toml"\n'
        'output = "x.dsl"\ndescription = "inline"\n',
    )
    with caplog.at_level(logging.DEBUG):
        resolve_model_section(tmp_path)
    assert len(overrides()) == 1
    assert "'description', 'output'" in overrides()[0]

    caplog.clear()
    _write_pyproject(
        tmp_path,
        '[tool.forge.c4]\nconfig = "c4.toml"\nstrict_coverage = true\n',
    )
    with caplog.at_level(logging.DEBUG):
        resolve_model_section(tmp_path)
    assert overrides() == []


def test_load_c4_config_parses_external_file(tmp_path: Path) -> None:
    """load_c4_config builds the full skeleton from a standalone c4.toml."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.system == "Demo"
    assert [p.name for p in config.persons] == ["User"]
    assert config.relationships == (
        Relationship("Core", "IO", "writes via subprocess"),
    )
    assert {c.name for c in config.components} == {"Core", "IO"}


def test_render_dsl_emits_valid_workspace_skeleton(tmp_path: Path) -> None:
    """render_dsl produces a workspace with model, relationships, and views."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    dsl = render_dsl(config, {("IO", "Core")})
    assert dsl.startswith('workspace "Demo"')
    assert "model {" in dsl
    assert "views {" in dsl
    # Human-declared edge present with its rich label.
    assert "writes via subprocess" in dsl
    assert dsl.endswith("}\n")


def test_render_dsl_suppresses_derived_edge_duplicating_declared(
    tmp_path: Path,
) -> None:
    """A derived edge equal to a declared (source,dest) pair is not doubled."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    # Declared Core->IO; a derived Core->IO must not add a second arrow.
    dsl = render_dsl(config, {("Core", "IO")})
    assert dsl.count("-> io ") == 1 or dsl.count("core -> io") == 1


# --- #106: per-component container assignment ---

_TWO_CONTAINERS = (
    Container("Applications", "Python", ""),
    Container("Domain libraries", "Python", ""),
)


def _two_container_config(components: tuple[Component, ...]) -> C4Config:
    """Build a 2-container C4Config with the given components.

    Args:
        components: Components to place in the model.

    Returns:
        A minimal two-container :class:`C4Config`.
    """
    return C4Config(
        system="Demo",
        description="",
        output="docs/architecture.dsl",
        containers=_TWO_CONTAINERS,
        components=components,
    )


def test_components_render_in_their_named_container() -> None:
    """Each component renders inside the container its ``container`` field names."""
    config = _two_container_config(
        (
            Component("Leaderboards", ("demo.app",), container="Applications"),
            Component("Core data", ("demo.core",), container="Domain libraries"),
        )
    )
    dsl = render_dsl(config, set())
    app = dsl.index('container "Applications"')
    dom = dsl.index('container "Domain libraries"')
    lead = dsl.index('component "Leaderboards"')
    core = dsl.index('component "Core data"')
    # Leaderboards nests under Applications (before Domain libraries opens);
    # Core data nests under Domain libraries — N populated containers, not one.
    assert app < lead < dom < core


def test_component_without_container_defaults_to_first() -> None:
    """A component with no ``container`` attaches to the first declared container."""
    config = _two_container_config((Component("Orphan", ("demo.x",)),))
    dsl = render_dsl(config, set())
    app = dsl.index('container "Applications"')
    dom = dsl.index('container "Domain libraries"')
    orphan = dsl.index('component "Orphan"')
    assert app < orphan < dom  # inside the first (Applications) block


def test_empty_container_equals_explicit_first_byte_identical() -> None:
    """Omitting ``container`` is byte-identical to naming the first container."""
    omitted = _two_container_config(
        (Component("A", ("demo.a",)), Component("B", ("demo.b",)))
    )
    explicit = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Applications"),
        )
    )
    assert render_dsl(omitted, set()) == render_dsl(explicit, set())


def test_empty_container_equals_explicit_first_mermaid_byte_identical() -> None:
    """The Mermaid renderers default ``container`` exactly like the DSL path.

    Guards the per-view + flat Mermaid output against a refactor that inlines
    the first-container defaulting instead of routing through
    ``_components_for_container`` — a divergence the DSL-only byte-identical
    test would miss.
    """
    omitted = _two_container_config(
        (Component("A", ("demo.a",)), Component("B", ("demo.b",)))
    )
    explicit = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Applications"),
        )
    )
    assert render_mermaid(omitted, set()) == render_mermaid(explicit, set())
    first = explicit.containers[0]
    assert _render_mermaid_components_for(
        omitted, first, 0, set()
    ) == _render_mermaid_components_for(explicit, first, 0, set())


def test_cross_container_edge_renders() -> None:
    """An import edge between components in different containers still renders."""
    config = _two_container_config(
        (
            Component("App", ("demo.app",), container="Applications"),
            Component("Core", ("demo.core",), container="Domain libraries"),
        )
    )
    dsl = render_dsl(config, {("App", "Core")})
    assert "app -> core" in dsl


def test_unknown_container_fails_loudly(tmp_path: Path) -> None:
    """A component naming an undeclared container raises a clear ValueError."""
    model = (
        'system = "Demo"\n'
        "[[container]]\n"
        'name = "Applications"\n'
        "[[component]]\n"
        'name = "Stray"\n'
        'container = "Nope"\n'
        'modules = ["demo.x"]\n'
    )
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    with pytest.raises(ValueError, match=r"Stray.*Nope"):
        load_c4_config(tmp_path)


def test_duplicate_container_name_fails_loudly(tmp_path: Path) -> None:
    """Two containers sharing a name raise a clear ValueError (no silent merge)."""
    model = (
        'system = "Demo"\n[[container]]\nname = "Dup"\n[[container]]\nname = "Dup"\n'
    )
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    with pytest.raises(ValueError, match=r"duplicate container.*Dup"):
        load_c4_config(tmp_path)


def test_render_dsl_emits_a_component_view_per_container() -> None:
    """Each declared container gets its own component view, not just the first."""
    config = _two_container_config(
        (
            Component("App", ("demo.app",), container="Applications"),
            Component("Lib", ("demo.lib",), container="Domain libraries"),
        )
    )
    dsl = render_dsl(config, set())
    assert "component applications " in dsl
    assert "component domain_libraries " in dsl


def test_render_mermaid_routes_components_to_correct_subgraph() -> None:
    """Mermaid places each component inside its own container's subgraph."""
    config = _two_container_config(
        (
            Component("App", ("demo.app",), container="Applications"),
            Component("Lib", ("demo.lib",), container="Domain libraries"),
        )
    )
    mermaid = render_mermaid(config, set())
    apps = mermaid.index("subgraph applications")
    dom = mermaid.index("subgraph domain_libraries")
    app_node = mermaid.index('app["')
    lib_node = mermaid.index('lib["')
    assert apps < app_node < dom < lib_node


def test_generate_returns_none_without_config(tmp_path: Path) -> None:
    """Generate signals opt-out by returning None when unconfigured."""
    _write_pyproject(tmp_path, "[tool.forge]\n")
    assert generate(tmp_path, []) is None


def test_main_writes_then_checks_in_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Main writes the DSL, and a subsequent --check reports in sync.

    SCENARIO: a tiny two-module package with a configured C4 model.
    EXPECTED BEHAVIOR: first run writes docs/architecture.dsl (exit 0),
    and --check on the unchanged file also exits 0.
    """
    pkg = tmp_path / "src" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("from demo import io\n")
    (pkg / "io.py").write_text("X = 1\n")
    _write_pyproject(
        tmp_path,
        '[tool.forge]\nsource_dirs = ["src"]\n\n[tool.forge.c4]\nconfig = "c4.toml"\n',
    )
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])

    assert main() == 0
    assert (tmp_path / "docs" / "architecture.dsl").is_file()

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    assert main() == 0


# --- strict_coverage gate (issue #132) ------------------------------------


def test_dead_prefixes_flags_prefix_matching_no_module() -> None:
    """A declared prefix matching no module is reported; live ones are not."""
    components = (
        Component("Core", ("demo.core",)),
        Component("Ghost", ("demo.ghost",)),
    )
    dead = _dead_prefixes(components, ["demo.core", "demo.io"])
    assert dead == [("Ghost", "demo.ghost")]


def test_dead_prefixes_empty_when_every_prefix_lives() -> None:
    """No dead prefixes when each prefix matches at least one module."""
    components = (Component("Core", ("demo.core",)), Component("IO", ("demo.io",)))
    assert _dead_prefixes(components, ["demo.core", "demo.io.reader"]) == []


def test_check_strict_coverage_flags_unmapped_and_dead() -> None:
    """Both an unmapped module and a dead prefix drive a non-zero return."""
    components = (
        Component("Core", ("demo.core",)),
        Component("Ghost", ("demo.ghost",)),
    )
    cfg = _config_with_components(components)
    assert _check_strict_coverage(cfg, ["demo.core", "demo.io"], ["demo.io"]) == 1


def test_check_strict_coverage_clean_returns_zero() -> None:
    """A fully-mapped model with no dead prefix returns 0."""
    cfg = _config_with_components((Component("Core", ("demo.core",)),))
    assert _check_strict_coverage(cfg, ["demo.core"], []) == 0


def _config_with_components(components: tuple[Component, ...]) -> C4Config:
    """Build a minimal C4Config carrying *components* for coverage tests.

    Args:
        components: Components to attach to the config.

    Returns:
        A C4Config with the given components and otherwise-empty model.
    """
    return C4Config(
        system="Demo",
        description="",
        output="docs/architecture.dsl",
        components=components,
    )


def _strict_repo(root: Path, model: str) -> None:
    """Write a two-module demo repo (``demo.core`` + ``demo.io``) with *model*.

    Args:
        root: Temporary repo root.
        model: The c4.toml model text to write.
    """
    pkg = root / "src" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("from demo import io\n")
    (pkg / "io.py").write_text("X = 1\n")
    _write_pyproject(
        root,
        '[tool.forge]\nsource_dirs = ["src"]\n\n[tool.forge.c4]\nconfig = "c4.toml"\n',
    )
    (root / "c4.toml").write_text(model)


_STRICT_HEADER = 'system = "Demo"\noutput = "docs/architecture.dsl"\n'
_STRICT_CONTAINER = '\n[[container]]\nname = "app"\n'


def test_main_check_strict_coverage_fails_on_unmapped_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """strict_coverage=true + an unmapped module makes --check exit 1, naming it.

    SCENARIO: Core maps demo.core; demo.io is left unmapped.
    MOCK SETUP: repo_root patched to tmp_path; DSL written first, then --check.
    EXPECTED BEHAVIOR: --check returns 1 and the error names demo.io.
    """
    model = (
        _STRICT_HEADER
        + "strict_coverage = true\n"
        + _STRICT_CONTAINER
        + '\n[components]\n"Core" = ["demo.core"]\n'
    )
    _strict_repo(tmp_path, model)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])
    assert main() == 0  # write still succeeds (unmapped only warns at write)

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    assert any("demo.io" in r.getMessage() for r in caplog.records)


def test_main_check_strict_coverage_fails_on_dead_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """strict_coverage=true + a dead prefix makes --check exit 1, naming it.

    SCENARIO: every real module is mapped, but a Ghost component declares the
    non-existent prefix demo.ghost.
    EXPECTED BEHAVIOR: --check returns 1 and the error names Ghost + demo.ghost.
    """
    model = (
        _STRICT_HEADER
        + "strict_coverage = true\n"
        + _STRICT_CONTAINER
        + '\n[components]\n"Core" = ["demo.core"]\n"IO" = ["demo.io"]\n'
        '"Ghost" = ["demo.ghost"]\n'
    )
    _strict_repo(tmp_path, model)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])
    assert main() == 0

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    with caplog.at_level(logging.ERROR):
        assert main() == 1
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "Ghost" in messages
    assert "demo.ghost" in messages


def _required_model(source: str, destination: str, *, required: bool = True) -> str:
    """Build a c4.toml with one person, one container, two components, one edge.

    Args:
        source: Relationship source element name.
        destination: Relationship destination element name.
        required: Whether the relationship carries ``required = true``.

    Returns:
        The model text.
    """
    return (
        _STRICT_HEADER
        + '\n[[person]]\nname = "User"\n'
        + _STRICT_CONTAINER
        + '\n[components]\n"Core" = ["demo.core"]\n"IO" = ["demo.io"]\n'
        + f'\n[[relationship]]\nsource = "{source}"\ndestination = "{destination}"\n'
        + f"required = {str(required).lower()}\n"
    )


@pytest.mark.parametrize(
    ("source", "destination"),
    [("User", "IO"), ("Core", "app")],
    ids=["person-as-source", "container-as-destination"],
)
def test_required_relationship_rejects_non_component_endpoint(
    tmp_path: Path,
    source: str,
    destination: str,
) -> None:
    """A required edge naming a non-component is refused at model load.

    Args:
        source: Relationship source element name.
        destination: Relationship destination element name.
    """
    _strict_repo(tmp_path, _required_model(source, destination))
    with pytest.raises(ValueError, match="not a declared"):
        load_c4_config(tmp_path)


def test_required_relationship_rejects_same_component_both_ends(
    tmp_path: Path,
) -> None:
    """A required self-edge is refused: a component trivially reaches itself."""
    _strict_repo(tmp_path, _required_model("Core", "Core"))
    with pytest.raises(ValueError, match="both ends"):
        load_c4_config(tmp_path)


def test_non_required_relationship_to_non_component_still_loads(
    tmp_path: Path,
) -> None:
    """Endpoint rule applies only to required edges; a drawn edge may name a person."""
    _strict_repo(tmp_path, _required_model("User", "IO", required=False))
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.relationships == (Relationship("User", "IO", "uses"),)


@pytest.mark.parametrize(
    ("table", "kind"),
    [("component", "[[component]]"), ("person", "[[person]]")],
)
def test_group_on_unbandable_element_is_rejected_at_load(
    tmp_path: Path,
    table: str,
    kind: str,
) -> None:
    """A ``group`` on a component or person is refused, naming the table kind.

    BEHAVIOR: banding applies to containers and externals only, so the key
    would be silently dropped; each parser must refuse it independently.

    Args:
        table: TOML array-of-tables name carrying the ``group``.
        kind: The table notation the error message must name.
    """
    _strict_repo(
        tmp_path,
        _STRICT_HEADER
        + _STRICT_CONTAINER
        + f'\n[[{table}]]\nname = "Alpha"\ngroup = "Gates"\n',
    )
    with pytest.raises(ValueError, match=re.escape(kind) + ".*group"):
        load_c4_config(tmp_path)


def test_group_on_container_and_external_still_bands(tmp_path: Path) -> None:
    """A ``group`` on a container or external still renders a band subgraph.

    BEHAVIOR: the rejection of inert groups must not touch the elements that
    banding really applies to; asserted on the Container view, the renderer
    that bands.
    """
    _strict_repo(
        tmp_path,
        _STRICT_HEADER
        + '\n[[container]]\nname = "app"\ngroup = "Zone"\n'
        + '\n[[external]]\nname = "GH"\ngroup = "Outside"\n',
    )
    config = load_c4_config(tmp_path)
    assert config is not None
    result = _render_mermaid_containers(config, set())
    assert 'subgraph zone["Zone"]' in result
    assert 'subgraph outside["Outside"]' in result


_TYPE_ONLY_CORE = (
    "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from demo import io\n"
)


@pytest.mark.parametrize(
    ("core_source", "expected_rc"),
    [(_TYPE_ONLY_CORE, 1), ("from demo import io\n", 0)],
    ids=["type-only-import-fails", "runtime-import-passes"],
)
def test_main_check_required_relationship_ignores_type_checking_imports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    core_source: str,
    expected_rc: int,
) -> None:
    """A required edge backed only by an ``if TYPE_CHECKING:`` import is unsatisfied.

    BEHAVIOR: ``required`` asserts real runtime dependence, so an import erased
    at runtime cannot satisfy it; the identical import at module level does.
    Real tmp repo and import scan, no hand-built graph.

    Args:
        core_source: Source of ``demo.core``, the required edge's source.
        expected_rc: ``--check`` exit code the contract must produce.
    """
    _strict_repo(tmp_path, _required_model("Core", "IO"))
    (tmp_path / "src" / "demo" / "core.py").write_text(core_source)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])
    assert main() == 0

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    with caplog.at_level(logging.ERROR):
        assert main() == expected_rc
    assert ("unsatisfied" in caplog.text) is (expected_rc == 1)


def test_type_only_import_is_still_drawn_as_a_diagram_edge(tmp_path: Path) -> None:
    """Design-time edges keep a type-only dependency; only the contract ignores it."""
    _strict_repo(tmp_path, _required_model("Core", "IO"))
    (tmp_path / "src" / "demo" / "core.py").write_text(_TYPE_ONLY_CORE)
    built = build_model(tmp_path, [tmp_path / "src"])
    assert built is not None
    assert ("Core", "IO") in built.edges


def _built_with_required(
    graph: dict[str, set[str]],
    assigned: dict[str, str],
) -> BuiltModel:
    """Build a ``BuiltModel`` requiring ``Alpha -> Beta`` over a hand-made graph.

    Args:
        graph: Module import adjacency.
        assigned: Module name to owning component name.

    Returns:
        A model with no filesystem or import scan behind it.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="docs/architecture.dsl",
        components=(Component("Alpha", ("alpha",)), Component("Beta", ("beta",))),
        relationships=(Relationship("Alpha", "Beta", "uses", required=True),),
    )
    return BuiltModel(
        config=config,
        edges=set(),
        unmatched=[],
        modules=sorted(graph),
        assigned=assigned,
        graph=graph,
        # A hand-made graph has no type-only imports, so the drawn and runtime
        # views are the same adjacency here.
        runtime_graph=graph,
    )


def test_check_required_relationships_satisfied_transitively() -> None:
    """Reach through an intermediate component satisfies the contract."""
    built = _built_with_required(
        {"alpha.a": {"middle.m"}, "middle.m": {"beta.b"}, "beta.b": set()},
        {"alpha.a": "Alpha", "middle.m": "Middle", "beta.b": "Beta"},
    )
    assert _check_required_relationships(built) == 0


def test_check_required_relationships_unsatisfied_fails_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No import path from source to destination returns 1 and says so."""
    built = _built_with_required(
        {"alpha.a": set(), "beta.b": set()},
        {"alpha.a": "Alpha", "beta.b": "Beta"},
    )
    with caplog.at_level(logging.ERROR):
        assert _check_required_relationships(built) == 1
    assert "unsatisfied" in caplog.text


def test_check_required_relationships_component_without_modules_is_distinct(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A component matching no module reports that, not a misleading 'unsatisfied'."""
    built = _built_with_required({"alpha.a": set()}, {"alpha.a": "Alpha"})
    with caplog.at_level(logging.ERROR):
        assert _check_required_relationships(built) == 1
    assert "matches no real module" in caplog.text
    assert "unsatisfied" not in caplog.text


def test_check_required_relationships_names_empty_source_component(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Empty component as source: the message names it, not the destination."""
    built = _built_with_required({"beta.b": set()}, {"beta.b": "Beta"})
    with caplog.at_level(logging.ERROR):
        assert _check_required_relationships(built) == 1
    assert "component 'Alpha' matches no real module" in caplog.text


def test_check_required_relationships_checks_every_edge_after_a_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A passing edge then two failing ones: every failure is reported, result 1.

    BEHAVIOR: a failure must not stop the loop, so a later unsatisfied edge is
    still reported.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="docs/architecture.dsl",
        components=(
            Component("Alpha", ("alpha",)),
            Component("Beta", ("beta",)),
            Component("Gamma", ("gamma",)),
        ),
        relationships=(
            Relationship("Alpha", "Beta", "uses", required=True),
            Relationship("Alpha", "Gamma", "uses", required=True),
            Relationship("Beta", "Gamma", "uses", required=True),
        ),
    )
    graph = {"alpha.a": {"beta.b"}, "beta.b": set(), "gamma.g": set()}
    built = BuiltModel(
        config=config,
        edges=set(),
        unmatched=[],
        modules=sorted(graph),
        assigned={"alpha.a": "Alpha", "beta.b": "Beta", "gamma.g": "Gamma"},
        graph=graph,
        runtime_graph=graph,
    )
    with caplog.at_level(logging.ERROR):
        assert _check_required_relationships(built) == 1
    assert caplog.text.count("unsatisfied") == 2


def test_main_check_fails_on_unsatisfied_required_relationship_without_strict_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unsatisfied required edge fails --check with no strict_coverage set.

    SCENARIO: demo.core imports demo.io, but the model requires IO -> Core.
    MOCK SETUP: repo_root patched to tmp_path; no strict_coverage key.
    EXPECTED BEHAVIOR: write mode exits 0; --check exits 1 (the check is wired
    into main, not config-gated, and feeds its exit code).
    """
    _strict_repo(tmp_path, _required_model("IO", "Core"))
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])
    assert main() == 0

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    assert main() == 1


def test_main_check_without_strict_coverage_only_warns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Flag absent → an unmapped module warns but --check still passes.

    EXPECTED BEHAVIOR: with demo.io unmapped and no strict_coverage, --check
    exits 0 (back-compatible warn-only behaviour).
    """
    model = (
        _STRICT_HEADER + _STRICT_CONTAINER + '\n[components]\n"Core" = ["demo.core"]\n'
    )
    _strict_repo(tmp_path, model)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4"])
    assert main() == 0

    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    assert main() == 0


RICH_MODEL = """\
system = "Demo"
output = "docs/architecture.dsl"
readme = "README.md"

[[container]]
name = "app"
technology = "Python"
description = "The app"

[[component]]
name = "Core"
technology = "Python"
description = "Does the core work"
modules = ["demo.core"]

[[component]]
name = "IO"
description = "Reads and writes"
modules = ["demo.io"]
"""


TWO_CONTAINER_MODEL = """\
system = "Demo"
description = "A demo system"
output = "docs/architecture.dsl"

[[container]]
name = "Applications"
technology = "Python"
description = "Application layer"

[[container]]
name = "Domain libraries"
technology = "Python"
description = "Library layer"

[[component]]
name = "App"
modules = ["demo.app"]
container = "Applications"

[[component]]
name = "Lib"
modules = ["demo.lib"]
container = "Domain libraries"
"""


def test_rich_component_carries_description_and_technology(tmp_path: Path) -> None:
    """A [[component]] table populates description + technology on the box."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(RICH_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    core = next(c for c in config.components if c.name == "Core")
    assert core.description == "Does the core work"
    assert core.technology == "Python"
    assert core.prefixes == ("demo.core",)


def test_render_mermaid_is_canonical_with_labeled_edges(tmp_path: Path) -> None:
    """Mermaid uses literal tags, bold boxes, and labels every edge."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    mermaid = render_mermaid(config, {("IO", "Core")})
    assert mermaid.startswith("graph LR")
    assert "<b>Core</b>" in mermaid  # literal tag, not entity-escaped
    assert '-->|"imports"|' in mermaid  # derived edge labeled
    assert '-->|"writes via subprocess"|' in mermaid  # declared edge label


def test_render_html_escapes_mermaid_for_pre_block(tmp_path: Path) -> None:
    """The HTML <pre> double-escapes the Mermaid so textContent decodes back."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    page = render_html(config, [("System Context", render_mermaid(config, set()))])
    assert '<pre class="mermaid">' in page
    assert 'src="mermaid.min.js"' in page
    assert "&lt;b&gt;" in page  # literal <b> escaped for the <pre>


def test_render_html_has_one_tab_per_view() -> None:
    """render_html emits one button and one pane per view, indexed from 0."""
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("A", "graph LR\n"), ("B", "graph LR\n")])
    assert 'data-pane="0">A</button>' in page
    assert 'data-pane="1">B</button>' in page
    assert page.count('<pre class="mermaid">') == 2
    # One button + one pane div per view (the interaction script also mentions
    # data-pane, so count the concrete markup attributes only).
    assert page.count('class="tab" data-pane=') == 2
    assert page.count('class="pane" data-pane=') == 2


def test_render_mermaid_system_context_excludes_containers_and_components(
    tmp_path: Path,
) -> None:
    """System Context renders persons, system, and externals; no containers.

    The Actors subgraph is expected (Feature E), but container and component
    boxes must not appear at this level.
    """
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    config = load_c4_config(tmp_path)
    assert config is not None
    result = _render_mermaid_system_context(config)
    assert "User" in result  # person name present
    assert "GitHub" in result  # external name present
    assert '["Actors"]' in result  # actors subgraph bands persons (Feature E)
    assert "Core" not in result  # component name absent from system context
    assert "IO" not in result  # component name absent from system context
    assert "app" not in result  # container node absent from system context


def test_render_mermaid_containers_excludes_components() -> None:
    """Container view renders containers; excludes components and nested subgraph."""
    config = _two_container_config(
        (
            Component("CoreModule", ("demo.app",), container="Applications"),
            Component("LibModule", ("demo.lib",), container="Domain libraries"),
        )
    )
    mermaid = _render_mermaid_containers(config, set())
    assert "Applications" in mermaid
    assert "Domain libraries" in mermaid
    assert "CoreModule" not in mermaid
    assert "LibModule" not in mermaid
    assert mermaid.count("subgraph") == 1  # only the system boundary


def test_derive_container_edges_collapses_cross_container_component_edges() -> None:
    """Component edges map to container pairs; same-container edges are dropped."""
    components = (
        Component("Alpha", ("demo.alpha",), container="Applications"),
        Component("Beta", ("demo.beta",), container="Applications"),
        Component("Gamma", ("demo.gamma",), container="Domain libraries"),
    )
    config = _two_container_config(components)
    # Derived import edge crosses containers → mapped to container pair.
    cross = _derive_container_edges(config, {("Alpha", "Gamma")})
    assert cross == {("Applications", "Domain libraries")}
    # Same-container derived edge is dropped.
    same = _derive_container_edges(config, {("Alpha", "Beta")})
    assert same == set()
    # Declared Relationship spanning containers contributes the pair even when edges={}.
    config_with_rel = C4Config(
        system="Demo",
        description="",
        output="docs/architecture.dsl",
        containers=_TWO_CONTAINERS,
        components=components,
        relationships=(Relationship("Alpha", "Gamma", "calls"),),
    )
    declared = _derive_container_edges(config_with_rel, set())
    assert declared == {("Applications", "Domain libraries")}


def test_render_mermaid_components_for_shows_only_container_scope() -> None:
    """Component view for a container renders only that container's nodes and edges."""
    config = _two_container_config(
        (
            Component("CoreModule", ("demo.app",), container="Applications"),
            Component("CoreModule2", ("demo.app2",), container="Applications"),
            Component("LibModule", ("demo.lib",), container="Domain libraries"),
        )
    )
    # Nodes: container-0's own components appear; container-1's are absent.
    result_base = _render_mermaid_components_for(config, config.containers[0], 0, set())
    assert "CoreModule" in result_base
    assert "LibModule" not in result_base
    # Cross-container derived edge excluded; LibModule out of container scope.
    result_cross = _render_mermaid_components_for(
        config, config.containers[0], 0, {("CoreModule", "LibModule")}
    )
    assert "imports" not in result_cross
    # Intra-container derived edge is included (both endpoints in Applications).
    result_intra = _render_mermaid_components_for(
        config, config.containers[0], 0, {("CoreModule", "CoreModule2")}
    )
    assert "imports" in result_intra


def test_main_html_writes_multi_tab_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Main with --format html produces a tabbed HTML file with a pane per C4 view.

    SCENARIO: two-container repo with one component in each container.
    MOCK SETUP: repo_root patched to tmp_path; sys.argv set to --format html.
    EXPECTED BEHAVIOR: main() exits 0, writes docs/architecture.html containing
    tab labels for all four views and exactly four mermaid diagram blocks, plus
    the vendored mermaid.min.js sidecar next to the HTML.
    """
    pkg = tmp_path / "src" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "app.py").write_text("X = 1\n")
    (pkg / "lib.py").write_text("X = 1\n")
    _write_pyproject(
        tmp_path,
        '[tool.forge]\nsource_dirs = ["src"]\n\n[tool.forge.c4]\nconfig = "c4.toml"\n',
    )
    (tmp_path / "c4.toml").write_text(TWO_CONTAINER_MODEL)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--format", "html"])

    assert main() == 0

    html_path = tmp_path / "docs" / "architecture.html"
    assert html_path.is_file()
    content = html_path.read_text()
    assert "System Context" in content
    assert "Containers" in content
    assert "Applications Components" in content
    assert "Domain libraries Components" in content
    assert content.count('<pre class="mermaid">') == 4
    assert (tmp_path / "docs" / "mermaid.min.js").is_file()


_TWO_LEVEL_VIEWS = [
    ("System Context", "graph LR\n"),
    ("Containers", "graph TB\n"),
]


def test_render_readme_block_wraps_mermaid_in_markers() -> None:
    """The README block is marker-delimited and fences the Mermaid."""
    block = render_readme_block(_TWO_LEVEL_VIEWS)
    assert block.startswith(README_C4_START)
    assert block.endswith(README_C4_END)
    assert "```mermaid" in block


def test_render_readme_block_has_one_headed_fence_per_view_in_order() -> None:
    """Each view gets its own ``### <label>`` heading and fence, in given order."""
    labels = ["Alpha", "Beta", "Gamma"]
    views = [(label, f"graph LR\n  {label}\n") for label in labels]
    block = render_readme_block(views)
    assert block.count("```mermaid") == len(views)
    assert re.findall(r"^### (.+)$", block, re.MULTILINE) == labels
    positions = [block.index(f"### {label}") for label in labels]
    assert positions == sorted(positions)
    for label in labels:
        heading_at = block.index(f"### {label}")
        assert block.index("```mermaid", heading_at) < block.index(
            f"  {label}\n", heading_at
        )


def _readme_repo(root: Path, readme_body: str) -> C4Config:
    """Build a repo with the rich model and the given README body.

    Args:
        root: Directory to write ``pyproject.toml``, ``c4.toml`` and ``README.md`` into.
        readme_body: Full text written to ``README.md``.

    Returns:
        The loaded C4 config for the repo.
    """
    _write_pyproject(root, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (root / "c4.toml").write_text(RICH_MODEL)
    (root / "README.md").write_text(readme_body)
    config = load_c4_config(root)
    assert config is not None
    return config


def test_sync_readme_writes_then_checks(tmp_path: Path) -> None:
    """sync_readme splices the levelled block in, and a re-check reports in sync."""
    config = _readme_repo(
        tmp_path, f"# Demo\n\n{README_C4_START}\n{README_C4_END}\n\nrest\n"
    )
    views = _build_views(config, set(), canonical=True)
    assert len(views) > 1
    assert sync_readme(tmp_path, config, views, check=False) == 0
    text = (tmp_path / "README.md").read_text()
    assert text.count("```mermaid") == len(views)
    assert sync_readme(tmp_path, config, views, check=True) == 0
    changed = [*views[:-1], (views[-1][0], views[-1][1] + "  extra\n")]
    assert sync_readme(tmp_path, config, changed, check=True) == 1


def test_sync_readme_check_fails_on_missing_markers(tmp_path: Path) -> None:
    """A README without the markers is a configuration error (exit 1)."""
    config = _readme_repo(tmp_path, "# Demo\nno markers here\n")
    assert sync_readme(tmp_path, config, _TWO_LEVEL_VIEWS, check=True) == 1


def _tagged_config(**render: tuple[str, ...]) -> C4Config:
    """Two-container config whose second component carries the `noisy` tag.

    Args:
        **render: Keyword arguments forwarded to ``RenderConfig``.

    Returns:
        The two-container config with its ``render`` section replaced.
    """
    config = _two_container_config(
        (
            Component("Gadget", ("demo.a",), container="Applications"),
            Component(
                "Widget",
                ("demo.b",),
                container="Domain libraries",
                tags=("noisy",),
            ),
        )
    )
    return dataclasses.replace(config, render=RenderConfig(**render))


def test_build_views_canonical_ignores_exclude_tags() -> None:
    """Canonical mode keeps tag-excluded elements; the default call drops them."""
    config = _tagged_config(exclude_tags=("noisy",))
    edges = {("Gadget", "Widget")}
    filtered = "\n".join(src for _, src in _build_views(config, edges))
    canonical = "\n".join(src for _, src in _build_views(config, edges, canonical=True))
    assert "Widget" not in filtered
    assert "Widget" in canonical
    assert "Gadget" in canonical


def test_build_views_canonical_ignores_include_tags() -> None:
    """Canonical mode is not narrowed by ``include_tags`` either."""
    config = _tagged_config(include_tags=("noisy",))
    edges = {("Gadget", "Widget")}
    canonical = "\n".join(src for _, src in _build_views(config, edges, canonical=True))
    assert "Gadget" in canonical
    assert "Gadget" not in "\n".join(src for _, src in _build_views(config, edges))


def test_build_views_canonical_appends_no_route_views() -> None:
    """``route_views`` adds a trailing Route view by default, never in canonical."""
    config = _tagged_config(route_views=("Gadget",))
    edges = {("Gadget", "Widget")}
    default = _build_views(config, edges)
    canonical = _build_views(config, edges, canonical=True)
    assert default[-1][0] == "Gadget — Route"
    assert not any(label.endswith("— Route") for label, _ in canonical)
    assert canonical == default[:-1]


def test_main_check_detects_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--check returns 1 when the committed DSL has drifted.

    SCENARIO: the committed artifact is stale relative to the model.
    EXPECTED BEHAVIOR: --check exits 1 without rewriting the file.
    """
    pkg = tmp_path / "src" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("X = 1\n")
    (pkg / "io.py").write_text("X = 1\n")
    _write_pyproject(
        tmp_path,
        '[tool.forge]\nsource_dirs = ["src"]\n\n[tool.forge.c4]\nconfig = "c4.toml"\n',
    )
    (tmp_path / "c4.toml").write_text(SAMPLE_MODEL)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "architecture.dsl").write_text("stale\n")
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--check"])
    assert main() == 1


# --- CHANGE A: container view system-boundary anchoring ---


def test_container_view_anchors_person_edge_to_system_boundary() -> None:
    """Person with no container routes to system boundary, not first container."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates"),),
        externals=(External("GH", "Hosts", "reads via"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    # alloc order in _render_mermaid_containers: persons → "user", externals → "gh",
    # sys → "demo", containers → "applications"/"domain_libraries"
    person_lines = [ln for ln in result.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "demo" in person_lines[0]
    assert "applications" not in person_lines[0]


def test_container_view_external_edge_originates_from_system_boundary() -> None:
    """External relationship originates from system node, not first container."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates"),),
        externals=(External("GH", "Hosts", "reads via"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    # sys_id "demo" is allocated after "user" (person) and "gh" (external)
    assert "demo -->|" in result
    assert "applications -->|" not in result


# --- CHANGE B: Person.container routing ---


def test_load_c4_config_parses_person_container_field(tmp_path: Path) -> None:
    """The [[person]] container field is preserved on the parsed Person dataclass."""
    model = (
        'system = "Demo"\n'
        "[[container]]\n"
        'name = "Applications"\n'
        "[[person]]\n"
        'name = "User"\n'
        'description = "Uses"\n'
        'uses = "operates"\n'
        'container = "Applications"\n'
    )
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.persons[0].container == "Applications"


def test_container_view_routes_person_to_declared_container() -> None:
    """Person whose container names a real container targets it in view."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Domain libraries"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    # alloc: "user", "demo", "applications", "domain_libraries"
    person_lines = [ln for ln in result.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "domain_libraries" in person_lines[0]
    assert "applications" not in person_lines[0]
    assert "demo" not in person_lines[0]


def test_container_view_empty_person_container_falls_back_to_system_boundary() -> None:
    """Empty person container anchors to system boundary in container view."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container=""),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    person_lines = [ln for ln in result.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "demo" in person_lines[0]
    assert "applications" not in person_lines[0]


def test_dsl_routes_person_to_declared_container() -> None:
    """render_dsl emits the person edge targeting the declared container id."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Domain libraries"),),
        containers=_TWO_CONTAINERS,
    )
    dsl = render_dsl(config, set())
    # alloc: sys "demo", person "user", containers "applications"/"domain_libraries"
    assert "user -> domain_libraries" in dsl
    assert "user -> demo" not in dsl


def test_flat_mermaid_routes_person_to_non_first_declared_container() -> None:
    """render_mermaid routes a person to their declared (non-primary) container."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Domain libraries"),),
        containers=_TWO_CONTAINERS,
    )
    mermaid = render_mermaid(config, set())
    # render_mermaid has no system node; primary (fallback) is "applications".
    # "Domain libraries" → "domain_libraries" via container_ids lookup.
    person_lines = [ln for ln in mermaid.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "domain_libraries" in person_lines[0]
    assert "applications" not in person_lines[0]


def test_flat_mermaid_empty_person_container_falls_back_to_primary() -> None:
    """render_mermaid falls back to primary container when empty."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates"),),
        containers=_TWO_CONTAINERS,
    )
    mermaid = render_mermaid(config, set())
    person_lines = [ln for ln in mermaid.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "applications" in person_lines[0]


def test_system_context_ignores_person_container_always_routes_to_system() -> None:
    """System Context routes every person to system node regardless."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Applications"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_system_context(config)
    # alloc: "user" (person), "demo" (sys) — no containers rendered
    person_lines = [ln for ln in result.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "demo" in person_lines[0]
    # The Actors subgraph is now expected (Feature E); verify the declared container
    # target is not present as an edge target — system context never renders containers.
    assert (
        "applications" not in result
    )  # container node absent; person routes to system


# --- CHANGE C: edge-source control ---


def test_resolve_edge_mode_accepts_all_three_valid_modes() -> None:
    """All three edge modes round-trip through _resolve_edge_mode."""
    for mode in _EDGE_MODES:
        assert _resolve_edge_mode(mode) == mode


def test_resolve_edge_mode_raises_on_unknown_value() -> None:
    """An unrecognized mode raises ValueError naming the bad value."""
    for bad in ("mixed", ""):
        with pytest.raises(ValueError, match="unknown edges mode"):
            _resolve_edge_mode(bad)


def test_includes_derived_truth_table() -> None:
    """_includes_derived returns True for imports, False for declared."""
    assert _includes_derived("imports") is True
    assert _includes_derived("both") is True
    assert _includes_derived("declared") is False


def test_load_c4_config_parses_all_edge_mode_fields(tmp_path: Path) -> None:
    """All three edge-mode keys are parsed from the model file into the config."""
    model = (
        'system = "Demo"\n'
        'edges = "both"\n'
        'container_edges = "declared"\n'
        'component_edges = "imports"\n'
    )
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.edges == "both"
    assert config.container_edges == "declared"
    assert config.component_edges == "imports"


def test_load_c4_config_empty_per_view_edge_inherits_global_edges(
    tmp_path: Path,
) -> None:
    """Per-view edges inherit global edges when absent from model."""
    model = 'system = "Demo"\nedges = "both"\n'
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.edges == "both"
    assert config.container_edges == "both"
    assert config.component_edges == "both"


def test_load_c4_config_unknown_edge_mode_raises(tmp_path: Path) -> None:
    """An unrecognized edges value in the model file propagates as ValueError."""
    model = 'system = "Demo"\nedges = "bogus"\n'
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(model)
    with pytest.raises(ValueError, match="unknown edges mode"):
        load_c4_config(tmp_path)


def test_derive_container_edges_include_derived_false_drops_import_pairs() -> None:
    """include_derived=False keeps declared pairs, drops derived."""
    components = (
        Component("Alpha", ("demo.alpha",), container="Applications"),
        Component("Beta", ("demo.beta",), container="Domain libraries"),
    )
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=_TWO_CONTAINERS,
        components=components,
        relationships=(Relationship("Alpha", "Beta", "calls"),),
    )
    derived_edges: set[tuple[str, str]] = {("Beta", "Alpha")}
    # Declared Alpha→Beta + derived Beta→Alpha → both cross-container directions
    both = _derive_container_edges(config, derived_edges, include_derived=True)
    assert both == {
        ("Applications", "Domain libraries"),
        ("Domain libraries", "Applications"),
    }
    # include_derived=False: only the declared Alpha→Beta maps to Apps→Domain
    declared_only = _derive_container_edges(
        config, derived_edges, include_derived=False
    )
    assert declared_only == {("Applications", "Domain libraries")}


def test_render_mermaid_components_include_derived_false_behavior() -> None:
    """include_derived=False omits imports, keeps declared edges."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("Applications", "Python", ""),),
        components=(
            Component("Alpha", ("demo.alpha",), container="Applications"),
            Component("Beta", ("demo.beta",), container="Applications"),
        ),
        relationships=(Relationship("Alpha", "Beta", "calls"),),
    )
    container = config.containers[0]
    result_false = _render_mermaid_components_for(
        config, container, 0, {("Beta", "Alpha")}, include_derived=False
    )
    assert '"calls"' in result_false
    assert '"imports"' not in result_false

    result_true = _render_mermaid_components_for(
        config, container, 0, {("Beta", "Alpha")}, include_derived=True
    )
    assert '"calls"' in result_true
    assert '"imports"' in result_true


def test_render_dsl_declared_mode_omits_derived_import_edges() -> None:
    """render_dsl with edges='declared' suppresses the import-derived edge block."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        edges="declared",
        containers=(Container("app", "Python", ""),),
        components=(
            Component("Core", ("demo.core",)),
            Component("IO", ("demo.io",)),
        ),
        relationships=(Relationship("Core", "IO", "writes via subprocess"),),
    )
    dsl = render_dsl(config, {("IO", "Core")})
    assert "writes via subprocess" in dsl
    assert '"imports"' not in dsl


def test_render_mermaid_declared_mode_omits_derived_import_edges() -> None:
    """render_mermaid with edges='declared' suppresses the import-derived edge lines."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        edges="declared",
        containers=(Container("app", "Python", ""),),
        components=(
            Component("Core", ("demo.core",)),
            Component("IO", ("demo.io",)),
        ),
        relationships=(Relationship("Core", "IO", "writes via subprocess"),),
    )
    mermaid = render_mermaid(config, {("IO", "Core")})
    assert "writes via subprocess" in mermaid
    assert '"imports"' not in mermaid


def test_main_html_container_declared_suppresses_derived_in_container_pane(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Container pane suppresses derived edges when container_edges=declared.

    SCENARIO: two-container repo; Alpha and Beta in Applications, Gamma in Domain
    libraries; alpha.py imports beta.py and gamma.py; container_edges="declared"
    with no declared relationships in the model.
    MOCK SETUP: repo_root patched to tmp_path; sys.argv set to --format html.
    EXPECTED BEHAVIOR: main() exits 0; the Containers pane (data-pane="1") has
    no &quot;uses&quot; (derived cross-container edges suppressed by the declared
    mode); the Applications Components pane (data-pane="2") has &quot;imports&quot;
    because component_edges inherits the default "imports" global mode.
    """
    pkg = tmp_path / "src" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "alpha.py").write_text("from demo import beta, gamma\n")
    (pkg / "beta.py").write_text("X = 1\n")
    (pkg / "gamma.py").write_text("X = 1\n")
    model = (
        'system = "Demo"\n'
        'container_edges = "declared"\n'
        "[[container]]\n"
        'name = "Applications"\n'
        "[[container]]\n"
        'name = "Domain libraries"\n'
        "[[component]]\n"
        'name = "Alpha"\n'
        'modules = ["demo.alpha"]\n'
        'container = "Applications"\n'
        "[[component]]\n"
        'name = "Beta"\n'
        'modules = ["demo.beta"]\n'
        'container = "Applications"\n'
        "[[component]]\n"
        'name = "Gamma"\n'
        'modules = ["demo.gamma"]\n'
        'container = "Domain libraries"\n'
    )
    _write_pyproject(
        tmp_path,
        '[tool.forge]\nsource_dirs = ["src"]\n\n[tool.forge.c4]\nconfig = "c4.toml"\n',
    )
    (tmp_path / "c4.toml").write_text(model)
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--format", "html"])

    assert main() == 0

    content = (tmp_path / "docs" / "architecture.html").read_text()
    p1 = content.index('<div class="pane" data-pane="1">')
    p2 = content.index('<div class="pane" data-pane="2">')
    p3 = content.index('<div class="pane" data-pane="3">')
    container_pane = content[p1:p2]
    app_components_pane = content[p2:p3]

    assert "&quot;uses&quot;" not in container_pane
    assert "&quot;imports&quot;" in app_components_pane


# --- CHANGE D: generalized relationship endpoints ---


def test_resolve_endpoint_resolves_each_element_kind() -> None:
    """_resolve_endpoint resolves component, container, external, person."""
    ids = _IdMaps(
        sys_id="demo",
        person_ids={"User": "user"},
        external_ids={"GitHub": "github"},
        container_ids={"App": "app"},
        component_ids={"Core": "core"},
    )
    assert _resolve_endpoint("Core", ids, "Demo") == "core"
    assert _resolve_endpoint("App", ids, "Demo") == "app"
    assert _resolve_endpoint("GitHub", ids, "Demo") == "github"
    assert _resolve_endpoint("User", ids, "Demo") == "user"
    assert _resolve_endpoint("Demo", ids, "Demo") == "demo"
    assert _resolve_endpoint("Unknown", ids, "Demo") is None


def test_warn_unknown_relationships_only_warns_on_unmatched(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """_warn_unknown_relationships warns only on unmatched endpoints.

    SCENARIO: one config whose relationship names a valid container→external pair;
    another config whose relationship names a nonexistent element.
    MOCK SETUP: _IdMaps built inline; no I/O or monkeypatching.
    EXPECTED BEHAVIOR: the valid config produces no warning records; the invalid
    config produces exactly one WARNING whose message contains the unknown name.
    """
    ids_known = _IdMaps(
        sys_id="demo",
        person_ids={},
        external_ids={"GitHub": "github"},
        container_ids={"App": "app"},
        component_ids={},
    )
    config_valid = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        externals=(External("GitHub", "Hosts", "reads via"),),
        relationships=(Relationship("App", "GitHub", "calls"),),
    )
    with caplog.at_level(logging.WARNING, logger="forge.gen_c4"):
        _warn_unknown_relationships(config_valid, ids_known)
    assert not caplog.records

    caplog.clear()
    ids_partial = _IdMaps("demo", {}, {}, {"App": "app"}, {})
    config_invalid = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        relationships=(Relationship("App", "Phantom", "calls"),),
    )
    with caplog.at_level(logging.WARNING, logger="forge.gen_c4"):
        _warn_unknown_relationships(config_invalid, ids_partial)
    assert len(caplog.records) == 1
    assert "Phantom" in caplog.records[0].getMessage()


def test_dsl_renders_container_to_container_relationship() -> None:
    """render_dsl resolves and emits a declared relationship between two containers."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=_TWO_CONTAINERS,
        relationships=(Relationship("Applications", "Domain libraries", "builds on"),),
    )
    dsl = render_dsl(config, set())
    # alloc: sys "demo", containers "applications"/"domain_libraries"
    assert "applications -> domain_libraries" in dsl
    assert '"builds on"' in dsl


def test_dsl_renders_component_to_external_relationship() -> None:
    """render_dsl resolves and emits a declared component→external relationship."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
        externals=(External("GitHub", "Hosts", "reads via"),),
        relationships=(Relationship("Core", "GitHub", "publishes to"),),
    )
    dsl = render_dsl(config, set())
    # alloc: sys "demo", external "github", container "app", component "core"
    assert "core -> github" in dsl
    assert '"publishes to"' in dsl


def test_flat_mermaid_renders_generalized_relationship() -> None:
    """render_mermaid emits a declared container→container edge with the given label."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=_TWO_CONTAINERS,
        relationships=(Relationship("Applications", "Domain libraries", "builds on"),),
    )
    mermaid = render_mermaid(config, set())
    # render_mermaid sys_id is empty; container names resolve via container_ids
    assert 'applications -->|"builds on"| domain_libraries' in mermaid


def test_dsl_component_to_component_relationship_still_renders() -> None:
    """Component→component relationship renders in render_dsl."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("app", "Python", ""),),
        components=(
            Component("Core", ("demo.core",)),
            Component("IO", ("demo.io",)),
        ),
        relationships=(Relationship("Core", "IO", "writes via"),),
    )
    dsl = render_dsl(config, set())
    assert "core -> io" in dsl
    assert '"writes via"' in dsl


def test_dsl_person_target_resolves_to_component() -> None:
    """Person whose container names a component targets it in DSL."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Core"),),
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
    )
    dsl = render_dsl(config, set())
    # _person_node checks component_ids first; "Core" → "core", not sys "demo"
    assert "user -> core" in dsl
    assert "user -> demo" not in dsl


def test_container_view_person_to_component_routes_to_owning_container() -> None:
    """Person targeting component routes to owning container in view."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates", container="Core"),),
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
    )
    result = _render_mermaid_containers(config, set())
    # _container_level_maps maps component "Core" → owning container id "app";
    # _person_node("Core", maps, fallback=sys_id) → "app"
    person_lines = [ln for ln in result.splitlines() if "user -->" in ln]
    assert len(person_lines) == 1
    assert "app" in person_lines[0]
    assert "core" not in person_lines[0]
    assert "demo" not in person_lines[0]


def test_container_view_renders_declared_container_edge_not_duplicate_component() -> (
    None
):
    """Container view renders container edges; component edges skipped."""
    components = (
        Component("Alpha", ("demo.alpha",), container="Applications"),
        Component("Beta", ("demo.beta",), container="Domain libraries"),
    )
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=_TWO_CONTAINERS,
        components=components,
        relationships=(
            Relationship("Applications", "Domain libraries", "links"),
            Relationship("Alpha", "Beta", "calls"),
        ),
    )
    container_edges = _derive_container_edges(config, set())
    result = _render_mermaid_containers(config, container_edges)
    # container→container declared rel renders with its label
    assert '"links"' in result
    # component→component declared rel is skipped by _container_view_declared
    assert '"calls"' not in result


def test_component_view_renders_component_to_external_peripheral() -> None:
    """Component view draws external node and edge for component→external."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
        externals=(External("GitHub", "Hosts", "reads via"),),
        relationships=(Relationship("Core", "GitHub", "publishes to"),),
    )
    result = _render_mermaid_components_for(
        config, config.containers[0], 0, set(), include_derived=True
    )
    assert "GitHub" in result
    assert '"publishes to"' in result
    # Alloc order: component "Core"→"core", container "App"→"app",
    # then peripheral external "GitHub"→"github".  Edge direction is
    # component→external, not reversed.
    assert 'core -->|"publishes to"| github' in result


def test_component_view_renders_actor_to_component_peripheral() -> None:
    """Component view draws person node and edge for person→component."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        persons=(Person("User", "Uses", "operates"),),
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
        relationships=(Relationship("User", "Core", "submits to"),),
    )
    result = _render_mermaid_components_for(
        config, config.containers[0], 0, set(), include_derived=True
    )
    assert "User" in result
    assert '"submits to"' in result
    # Alloc order: component "Core"→"core", container "App"→"app",
    # then peripheral person "User"→"user".  Edge direction is
    # person→component, not reversed.
    assert 'user -->|"submits to"| core' in result


def test_unknown_relationship_endpoint_skipped_in_dsl() -> None:
    """Unresolvable relationship endpoint omitted from render_dsl."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Core", ("demo.core",)),),
        relationships=(Relationship("Core", "Phantom", "does stuff"),),
    )
    dsl = render_dsl(config, set())
    assert "does stuff" not in dsl


# --- FEATURE E: HTML layout + direction + actor banding ---


def test_render_html_sets_flowchart_usemaxwidth_false() -> None:
    """render_html sets mermaid flowchart useMaxWidth: false.

    The init options are emitted as JSON, so the key is double-quoted.
    """
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert '"useMaxWidth": false' in page


def test_render_html_wraps_panes_in_scroll_container() -> None:
    """render_html wraps each pane's mermaid block in a diagram-scroll container."""
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert 'class="diagram-scroll"' in page


def test_resolve_direction_accepts_lr_and_tb() -> None:
    """_resolve_direction returns LR and TB unchanged."""
    assert _resolve_direction("LR") == "LR"
    assert _resolve_direction("TB") == "TB"


def test_resolve_direction_raises_on_unknown() -> None:
    """_resolve_direction raises ValueError for unknown directions."""
    with pytest.raises(ValueError, match="unknown direction"):
        _resolve_direction("sideways")


def test_load_c4_config_parses_direction(tmp_path: Path) -> None:
    """load_c4_config parses the direction field and defaults to LR when absent."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text('system = "Demo"\ndirection = "TB"\n')
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.direction == "TB"

    (tmp_path / "c4.toml").write_text('system = "Demo"\n')
    config_default = load_c4_config(tmp_path)
    assert config_default is not None
    assert config_default.direction == "LR"


def test_load_c4_config_unknown_direction_raises(tmp_path: Path) -> None:
    """load_c4_config raises ValueError when the direction value is unrecognized."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text('system = "Demo"\ndirection = "diagonal"\n')
    with pytest.raises(ValueError, match="unknown direction"):
        load_c4_config(tmp_path)


def test_render_mermaid_uses_configured_direction() -> None:
    """render_mermaid uses graph TB when direction=TB and graph LR at default."""
    config_tb = C4Config(system="Demo", description="", output="", direction="TB")
    assert render_mermaid(config_tb, set()).splitlines()[0] == "graph TB"

    config_lr = C4Config(system="Demo", description="", output="")
    assert render_mermaid(config_lr, set()).splitlines()[0] == "graph LR"


def test_dsl_uses_configured_direction() -> None:
    """render_dsl emits autolayout tb when direction=TB and autolayout lr by default."""
    config_tb = C4Config(system="Demo", description="", output="", direction="TB")
    assert "autolayout tb" in render_dsl(config_tb, set())

    config_lr = C4Config(system="Demo", description="", output="")
    assert "autolayout lr" in render_dsl(config_lr, set())


def test_per_view_renderers_use_configured_direction() -> None:
    """Per-view renderers use configured direction in graph header."""
    config = C4Config(
        system="Demo",
        description="",
        output="",
        direction="TB",
        persons=(Person("User", "Uses", "operates"),),
        containers=_TWO_CONTAINERS,
    )
    assert _render_mermaid_system_context(config).splitlines()[0] == "graph TB"
    assert _render_mermaid_containers(config, set()).splitlines()[0] == "graph TB"


def test_container_view_groups_persons_in_actors_subgraph() -> None:
    """_render_mermaid_containers groups persons; flat render does not."""
    config = C4Config(
        system="Demo",
        description="",
        output="",
        persons=(Person("User", "Uses", "operates"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    assert "subgraph" in result
    assert '["Actors"]' in result
    # Person node id "user" must appear inside the Actors block, not scattered outside.
    actors_start = result.index('["Actors"]')
    end_marker = result.index("end", actors_start)
    actors_block = result[actors_start:end_marker]
    assert "user" in actors_block

    # The flat render_mermaid has no system node and does not use _actors_subgraph.
    flat = render_mermaid(config, set())
    assert '["Actors"]' not in flat


def test_system_context_groups_persons_in_actors_subgraph() -> None:
    """_render_mermaid_system_context groups persons in Actors."""
    config = C4Config(
        system="Demo",
        description="",
        output="",
        persons=(Person("User", "Uses", "operates"),),
    )
    result = _render_mermaid_system_context(config)
    assert '["Actors"]' in result
    # Person node id "user" must appear inside the Actors block, not scattered outside.
    # Alloc order: "user" (person), "demo" (sys), then actors_id "actors".
    actors_start = result.index('["Actors"]')
    end_marker = result.index("end", actors_start)
    actors_block = result[actors_start:end_marker]
    assert "user" in actors_block


# --- FEATURE G: externals band ---


def test_container_view_renders_externals_as_flat_nodes() -> None:
    """Externals are flat nodes (no extra subgraph) — one fewer cluster for dagre.

    Wrapping externals in an ``External Systems`` subgraph gave dagre a third
    sibling cluster to mis-rank and tangle; emitting them flat (as the System
    Context view does) keeps only the system-boundary subgraph in this view.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="",
        externals=(External("GitHub", "Hosts", "reads via gh"),),
        containers=_TWO_CONTAINERS,
    )
    result = _render_mermaid_containers(config, set())
    # The external node is rendered as a flat subroutine node, NOT inside any
    # "External Systems" subgraph. The only subgraph here is the system boundary.
    assert '["External Systems"]' not in result
    assert 'github[["' in result
    assert result.count("subgraph") == 1  # only the system-boundary cluster


# --- FEATURE F: generic external-edge suppression ---


def test_externals_with_declared_incoming_returns_targeted_only() -> None:
    """_externals_with_declared_incoming returns targeted externals."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        externals=(
            External("E1", "First external", "uses"),
            External("E2", "Second external", "uses"),
        ),
        relationships=(Relationship("SomeComp", "E1", "publishes to"),),
    )
    result = _externals_with_declared_incoming(config)
    assert result == {"E1"}


def test_dsl_keeps_generic_and_renders_specific_when_external_declared() -> None:
    """render_dsl emits both the generic sys→external and the specific declared edge.

    DSL is the full Structurizr model, not a single view. Structurizr scopes
    each relationship to the views that include it. The generic system→external
    edge and any specific declared edge to the same external therefore coexist
    in the DSL; neither suppresses the other.
    """
    config = C4Config(
        system="Sys",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Worker", ("demo.worker",)),),
        externals=(External("Store", "A data store", "uses"),),
        relationships=(Relationship("Worker", "Store", "publishes to"),),
    )
    dsl = render_dsl(config, set())
    # alloc: sys_id="sys", external_ids={"Store": "store"},
    # container_ids={"App": "app"}, component_ids={"Worker": "worker"}
    # Both the generic sys→store and the specific worker→store must be present.
    assert "worker -> store" in dsl
    assert '"publishes to"' in dsl
    assert "sys -> store" in dsl


def test_dsl_keeps_generic_system_edge_for_untargeted_external() -> None:
    """render_dsl keeps generic sys→external when untargeted."""
    config = C4Config(
        system="Sys",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Worker", ("demo.worker",)),),
        externals=(External("Store", "A data store", "uses"),),
    )
    dsl = render_dsl(config, set())
    # alloc: sys_id="sys", external "store"; no relationships → generic kept
    assert "sys -> store" in dsl
    assert '"uses"' in dsl


def test_container_view_suppresses_generic_external_edge_when_declared() -> None:
    """_render_mermaid_containers suppresses generic sys→external when declared."""
    config = C4Config(
        system="Sys",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Worker", ("demo.worker",)),),
        externals=(External("Store", "A data store", "uses"),),
        relationships=(Relationship("Worker", "Store", "publishes to"),),
    )
    result = _render_mermaid_containers(config, set())
    # alloc: persons (none), external "store", sys "sys", container "app"
    # component "Worker" maps to container "app"
    # declared edge: app -->|"publishes to"| store
    assert 'sys -->|"uses"| store' not in result
    assert 'app -->|"publishes to"| store' in result


def test_container_view_keeps_generic_external_edge_when_untargeted() -> None:
    """_render_mermaid_containers keeps generic sys→external when untargeted."""
    config = C4Config(
        system="Sys",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        components=(Component("Worker", ("demo.worker",)),),
        externals=(External("Store", "A data store", "uses"),),
    )
    result = _render_mermaid_containers(config, set())
    # alloc: external "store", sys_id "sys"; no declared targets → generic emitted
    assert 'sys -->|"uses"| store' in result


def test_default_no_declared_relationships_keeps_all_generic_external_edges() -> None:
    """Config with externals, no relationships emits generic edges."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        containers=(Container("App", "Python", ""),),
        externals=(External("GitHub", "Hosts repos", "reads via gh"),),
    )
    dsl = render_dsl(config, set())
    # alloc in render_dsl: sys_id "demo", external_ids={"GitHub": "github"}
    assert "demo -> github" in dsl

    result = _render_mermaid_containers(config, set())
    # alloc in _render_mermaid_containers: external "github", sys_id "demo"
    assert 'demo -->|"reads via gh"| github' in result


def test_system_context_keeps_generic_external_even_when_declared() -> None:
    """System Context view preserves generic edge when external is a declared target.

    The System Context view has no container or component nodes, so it never
    renders the specific declared edge (that belongs to the Component view
    peripherals). The generic sys→external arrow is therefore the only incoming
    edge an external can receive in this view and must always be emitted —
    suppression is not applied here.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        externals=(External("Store", "A data store", "uses"),),
        components=(Component("Worker", ("demo.worker",)),),
        relationships=(Relationship("Worker", "Store", "publishes to"),),
    )
    result = _render_mermaid_system_context(config)
    # Alloc order (no persons): sys_id "demo", external "store".
    # "Store" is a declared destination, but the context view keeps the generic
    # edge because no specific component→external edge is rendered here.
    assert 'demo -->|"uses"| store' in result


def test_system_context_keeps_generic_external_when_untargeted() -> None:
    """_render_mermaid_system_context keeps generic edge when untargeted."""
    config = C4Config(
        system="Demo",
        description="",
        output="out.dsl",
        externals=(External("Store", "A data store", "uses"),),
    )
    result = _render_mermaid_system_context(config)
    # Alloc: sys_id "demo", external "store"; no declared targets
    assert 'demo -->|"uses"| store' in result


# --- FEATURE G: ELK layout engine ---


def test_render_html_loads_and_registers_elk() -> None:
    """render_html output contains all three parts of the v11 ELK wiring.

    Pins the vendored loader script tag (MERMAID_ELK_JS_NAME), the
    registerLayoutLoaders call, and ``"layout": c4layout`` in mermaid.initialize
    together so a regression that drops any single piece (e.g. removing the
    script tag while keeping the init call) is caught immediately rather than
    silently degrading to dagre at runtime. The dagre-default string is also
    checked to confirm the init variable is visible before the try block runs.

    The ``"layout"`` key is double-quoted (JSON format) while ``c4layout`` is a
    bare JS variable reference, so the page-computed value wins at runtime.
    """
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert f'<script src="{MERMAID_ELK_JS_NAME}">' in page
    assert "registerLayoutLoaders" in page
    assert '"layout": c4layout' in page
    assert "NETWORK_SIMPLEX" in page
    # c4layout is declared as var c4layout = requestedLayout and then conditionally
    # set to "dagre" inside the ELK try-block; the bare assignment (not the var decl)
    # is the dagre fallback marker.
    assert 'c4layout = "dagre"' in page


def test_render_html_elk_has_dagre_fallback() -> None:
    """The ELK loader registration runs inside a try/catch with a dagre default.

    A missing or erroring ELK loader must not break the page — the try/catch
    leaves c4layout as "dagre" so mermaid.initialize still receives a valid
    layout value. Both the guard (try {) and the safe default ("dagre") must
    be present in the emitted HTML.
    """
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert "try {" in page
    assert '"dagre"' in page


def test_copy_vendored_writes_both_mermaid_and_elk_sidecars(tmp_path: Path) -> None:
    """_copy_vendored_mermaid writes non-empty files for both JS bundles.

    Exercises the real package-data copy via importlib.resources. Both the
    base Mermaid UMD bundle and the ELK IIFE layout loader must land as
    non-empty files next to the HTML so the page renders fully offline —
    a zero-byte or missing sidecar would silently break diagrams or ELK layout.
    """
    _copy_vendored_mermaid(tmp_path)
    assert (tmp_path / MERMAID_JS_NAME).is_file()
    assert (tmp_path / MERMAID_ELK_JS_NAME).is_file()
    assert (tmp_path / MERMAID_JS_NAME).stat().st_size > 0
    assert (tmp_path / MERMAID_ELK_JS_NAME).stat().st_size > 0


# --- #140: RenderConfig defaults and _parse_render_config ---


def test_parse_render_config_absent_render_key_returns_defaults() -> None:
    """_parse_render_config with no render key returns the all-defaults RenderConfig."""
    cfg = _parse_render_config({})
    assert cfg.wrapping_width == 220
    assert cfg.merge_edges is False
    assert cfg.force_node_model_order is True
    assert cfg.node_placement_strategy == "NETWORK_SIMPLEX"
    assert cfg.theme_colors == {}
    assert cfg.theme == "neutral"
    assert cfg.font_size is None
    assert cfg.route_views == ()


def test_parse_render_config_populated_keys_override_defaults() -> None:
    """_parse_render_config reads supplied keys, overriding defaults."""
    cfg = _parse_render_config(
        {"render": {"wrapping_width": 350, "font_size": 16, "theme": "base"}}
    )
    assert cfg.wrapping_width == 350
    assert cfg.font_size == 16
    assert cfg.theme == "base"


def test_parse_render_config_unknown_keys_ignored() -> None:
    """_parse_render_config silently ignores unrecognized keys; no exception raised."""
    cfg = _parse_render_config({"render": {"bogus_key": 99, "another": "value"}})
    assert cfg.wrapping_width == 220  # defaults preserved when unknowns are present


def test_parse_render_config_non_dict_render_returns_defaults() -> None:
    """_parse_render_config falls back to RenderConfig() when render is not a dict."""
    assert _parse_render_config({"render": "bogus"}) == RenderConfig()
    assert _parse_render_config({"render": 42}) == RenderConfig()


def test_parse_render_config_theme_colors_non_dict_returns_empty() -> None:
    """_parse_render_config coerces non-dict theme_colors to an empty dict."""
    assert _parse_render_config({"render": {"theme_colors": "red"}}).theme_colors == {}
    assert _parse_render_config({"render": {"theme_colors": [1, 2]}}).theme_colors == {}


def test_parse_render_config_theme_colors_dict_preserved() -> None:
    """_parse_render_config preserves a valid theme_colors mapping verbatim."""
    colors = {"primaryColor": "#ff0000", "lineColor": "#333"}
    cfg = _parse_render_config({"render": {"theme_colors": colors}})
    assert cfg.theme_colors == colors


def test_load_c4_config_parses_render_section(tmp_path: Path) -> None:
    """load_c4_config reads [render] keys into config.render."""
    toml_text = 'system = "Demo"\n[render]\nwrapping_width = 350\nfont_size = 16\n'
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(toml_text)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.render.wrapping_width == 350
    assert config.render.font_size == 16


def test_render_config_is_frozen() -> None:
    """RenderConfig raises FrozenInstanceError on attempted attribute mutation."""
    rc = RenderConfig()
    with pytest.raises(dataclasses.FrozenInstanceError):
        rc.wrapping_width = 999


# --- #140: _mermaid_init_options ---


def test_mermaid_init_options_always_emitted_keys_present() -> None:
    """_mermaid_init_options emits required always-on keys for default config."""
    out = _mermaid_init_options(RenderConfig(), layout_var="c4layout")
    assert '"wrappingWidth": 220' in out
    assert '"markdownAutoWrap": true' in out
    assert '"useMaxWidth": false' in out
    assert "NETWORK_SIMPLEX" in out
    assert '"forceNodeModelOrder": true' in out
    assert '"mergeEdges": false' in out


def test_mermaid_init_options_layout_var_is_bare_reference() -> None:
    """_mermaid_init_options emits layout as bare variable (not string).

    The dagre fallback in the HTML page sets `c4layout` at runtime; emitting the
    variable name unquoted lets the page-computed value win rather than hard-coding
    a string literal "c4layout" that would break the ELK / dagre switch.
    """
    out = _mermaid_init_options(RenderConfig(), layout_var="c4layout")
    assert '"layout": c4layout' in out
    assert '"layout": "c4layout"' not in out


def test_mermaid_init_options_optional_keys_absent_with_defaults() -> None:
    """Optional pass-through keys are absent from the output when at their defaults."""
    out = _mermaid_init_options(RenderConfig(), layout_var="c4layout")
    for key in (
        "fontSize",
        "nodeSpacing",
        "rankSpacing",
        "fontFamily",
        "htmlLabels",
        "themeCSS",
        "considerModelOrder",
        "cycleBreakingStrategy",
        "layerSpacing",
        "baseValue",
    ):
        assert key not in out, f"expected {key!r} absent with default RenderConfig"


def test_mermaid_init_options_font_size_emitted_when_set() -> None:
    """_mermaid_init_options emits fontSize when font_size is provided."""
    out = _mermaid_init_options(RenderConfig(font_size=14), layout_var="c4layout")
    assert '"fontSize": 14' in out


def test_mermaid_init_options_node_spacing_emitted_when_set() -> None:
    """_mermaid_init_options emits nodeSpacing when node_spacing is provided."""
    out = _mermaid_init_options(RenderConfig(node_spacing=50), layout_var="c4layout")
    assert '"nodeSpacing": 50' in out


def test_mermaid_init_options_rank_spacing_emitted_when_set() -> None:
    """_mermaid_init_options emits rankSpacing when rank_spacing is provided."""
    out = _mermaid_init_options(RenderConfig(rank_spacing=20), layout_var="c4layout")
    assert '"rankSpacing": 20' in out


def test_mermaid_init_options_elk_spacing_emitted_in_elk_block() -> None:
    """The elk_* spacing keys land in the ``elk`` block the vendored bundle reads.

    The vendored ELK adapter reads ``config.elk.nodeSpacing`` /
    ``.layerSpacing`` / ``.baseValue``; the ``flowchart`` block's own
    ``nodeSpacing`` reaches dagre only, so these must appear under ``elk``.
    """
    out = _mermaid_init_options(
        RenderConfig(elk_node_spacing=90, elk_layer_spacing=120, elk_base_value=70),
        layout_var="c4layout",
    )
    root = json.loads(out[: out.rfind(", ")] + "}")
    assert root["elk"]["nodeSpacing"] == 90
    assert root["elk"]["layerSpacing"] == 120
    assert root["elk"]["baseValue"] == 70
    # dagre-only flowchart spacing stays untouched when only elk_* keys are set.
    assert "nodeSpacing" not in root["flowchart"]


def test_mermaid_init_options_elk_spacing_absent_by_default() -> None:
    """The elk_* spacing keys are omitted from the elk block at their defaults."""
    out = _mermaid_init_options(RenderConfig(), layout_var="c4layout")
    root = json.loads(out[: out.rfind(", ")] + "}")
    for key in ("nodeSpacing", "layerSpacing", "baseValue"):
        assert key not in root["elk"], f"expected elk.{key} absent by default"


def test_mermaid_init_options_elk_base_value_zero_emitted() -> None:
    """``elk_base_value=0`` still emits — the ``is not None`` predicate is load-bearing.

    ``0`` is a legitimate "flatten all ELK spacing" value, so the omit-when-unset
    logic must key off ``is not None``, not truthiness (a ``if value:`` guard
    would silently drop it).
    """
    out = _mermaid_init_options(RenderConfig(elk_base_value=0), layout_var="c4layout")
    root = json.loads(out[: out.rfind(", ")] + "}")
    assert root["elk"]["baseValue"] == 0


def test_mermaid_init_options_font_family_emitted_when_set() -> None:
    """_mermaid_init_options emits fontFamily when font_family is provided."""
    out = _mermaid_init_options(
        RenderConfig(font_family="monospace"), layout_var="c4layout"
    )
    assert '"fontFamily": "monospace"' in out


def test_mermaid_init_options_html_labels_emitted_when_set() -> None:
    """_mermaid_init_options emits htmlLabels when html_labels is explicitly False."""
    out = _mermaid_init_options(RenderConfig(html_labels=False), layout_var="c4layout")
    assert '"htmlLabels": false' in out


def test_mermaid_init_options_custom_css_emitted_when_set() -> None:
    """_mermaid_init_options emits themeCSS when custom_css is provided."""
    out = _mermaid_init_options(
        RenderConfig(custom_css=".node{}"), layout_var="c4layout"
    )
    assert '"themeCSS": ".node{}"' in out


def test_mermaid_init_options_consider_model_order_emitted_when_set() -> None:
    """_mermaid_init_options emits considerModelOrder when set."""
    out = _mermaid_init_options(
        RenderConfig(consider_model_order="PREFER_EDGES"), layout_var="c4layout"
    )
    assert '"considerModelOrder": "PREFER_EDGES"' in out


def test_mermaid_init_options_theme_variables_only_when_base_and_colors() -> None:
    """ThemeVariables is emitted only when theme=='base' AND theme_colors is non-empty.

    Three sub-cases: neutral+colors (no emit), base+empty-colors (no emit),
    base+non-empty-colors (emit). Mermaid ignores themeVariables unless theme is
    'base', so emitting them under other themes would be misleading dead weight.
    """
    colors = {"primaryColor": "#ff0000"}
    # neutral theme with colors: NOT emitted (Mermaid ignores them anyway)
    out_neutral = _mermaid_init_options(
        RenderConfig(theme="neutral", theme_colors=colors), layout_var="c4layout"
    )
    assert "themeVariables" not in out_neutral
    # base theme with empty colors: NOT emitted (nothing to configure)
    out_base_empty = _mermaid_init_options(
        RenderConfig(theme="base", theme_colors={}), layout_var="c4layout"
    )
    assert "themeVariables" not in out_base_empty
    # base theme with non-empty colors: emitted
    out_base_colors = _mermaid_init_options(
        RenderConfig(theme="base", theme_colors=colors), layout_var="c4layout"
    )
    assert "themeVariables" in out_base_colors


# --- #140 / #124: _mermaid_box + regression guards ---


def test_mermaid_box_html_branch_exact() -> None:
    """_mermaid_box returns the canonical <b>/<br/> HTML-tag form by default."""
    assert (
        _mermaid_box("Core", "Python", "Does things")
        == "<b>Core</b><br/>[Python]<br/>Does things"
    )


def test_mermaid_box_markdown_branch_exact() -> None:
    """_mermaid_box(markdown=True) returns a backtick-fenced markdown-string label."""
    assert (
        _mermaid_box("Core", "Python", "Does things", markdown=True)
        == "`**Core**\n[Python]\nDoes things`"
    )


def test_mermaid_box_entity_escaping_html_branch() -> None:
    """_mermaid_box HTML form entity-escapes <, >, and & in all three fields."""
    result = _mermaid_box("A<B", "C&D", "x>y")
    assert "A&lt;B" in result
    assert "C&amp;D" in result
    assert "x&gt;y" in result


def test_mermaid_box_entity_escaping_markdown_branch() -> None:
    """_mermaid_box markdown form entity-escapes <, >, and & in all three fields."""
    result = _mermaid_box("A<B", "C&D", "x>y", markdown=True)
    assert "A&lt;B" in result
    assert "C&amp;D" in result
    assert "x&gt;y" in result


def test_mermaid_box_missing_technology_omits_bracket() -> None:
    """_mermaid_box omits the [technology] bracket when technology is empty."""
    assert "[" not in _mermaid_box("Core", "", "Desc")
    assert "[" not in _mermaid_box("Core", "", "Desc", markdown=True)


def test_mermaid_box_missing_description_two_part_label() -> None:
    """_mermaid_box produces a two-part label when description is empty."""
    assert _mermaid_box("Core", "Python", "") == "<b>Core</b><br/>[Python]"
    assert _mermaid_box("Core", "Python", "", markdown=True) == "`**Core**\n[Python]`"


def test_m_escapes_quote_as_mermaid_quot_and_keeps_other_escapes() -> None:
    """A ``"`` is ``#quot;``, a backtick ``#96;``; ``&``, ``<``, ``>`` stay escaped."""
    assert _m('the "single" gate') == "the #quot;single#quot; gate"
    assert _m("a & <b>") == "a &amp; &lt;b&gt;"
    assert _m("run `ls` now") == "run #96;ls#96; now"
    assert "`" not in _m("`")
    # A backtick in a description must not end the markdown-string fence early:
    # exactly the opening and closing fence remain.
    label = _mermaid_box("Alpha", "Python", "wraps `cmd` output", markdown=True)
    assert label.count("`") == 2
    assert label.startswith("`")
    assert label.endswith("`")
    assert "wraps #96;cmd#96; output" in label


def test_mermaid_box_description_with_quote_keeps_label_delimiters_balanced() -> None:
    """A quote in a description must not close the quoted node label early."""
    label = _mermaid_box("Alpha", "", 'The "single" gate')
    assert '"' not in label
    assert "The #quot;single#quot; gate" in label


@pytest.mark.parametrize("keyword", ["graph", "end", "classDef"])
def test_validated_tags_refuses_mermaid_statement_keyword(keyword: str) -> None:
    """A tag equal to a Mermaid statement keyword is refused, naming the element.

    Args:
        keyword: Mermaid statement keyword used as the element's tag.
    """
    with pytest.raises(ValueError, match=rf"'Alpha'.*'{keyword}'"):
        _validated_tags({"name": "Alpha", "tags": [keyword]})


def test_validated_tags_keyword_collision_is_case_sensitive() -> None:
    """``End`` and ``CLASS`` render fine, so they stay accepted.

    BEHAVIOR: pins the exact-match rule; a case-insensitive "simplification"
    would refuse tags Mermaid handles.
    """
    assert _validated_tags({"name": "Alpha", "tags": ["End", "CLASS"]}) == (
        "End",
        "CLASS",
    )


def test_mermaid_statement_keywords_are_exactly_the_rendered_set() -> None:
    """The refused-keyword set equals the nine words verified by rendering.

    BEHAVIOR: a literal, not a property, on purpose. The set is evidence from
    rendering each word in a headless browser (Mermaid fails to parse the
    view and draws an error graphic), not something derivable from the code.
    A silent addition would refuse a tag Mermaid handles; a silent removal
    would let a view vanish. Either must fail here and be re-verified.
    Verified not to collide, so they stay accepted: ``direction``, ``LR``,
    ``TB``, ``node``, ``default``, ``state``.
    """
    assert (
        frozenset(
            {
                "graph",
                "flowchart",
                "subgraph",
                "end",
                "class",
                "classDef",
                "style",
                "linkStyle",
                "click",
            }
        )
        == _MERMAID_STATEMENT_KEYWORDS
    )


def test_external_node_line_forwards_markdown_flag() -> None:
    """_external_node_line passes the markdown flag through to _mermaid_box.

    Default (markdown=False) produces a label with literal HTML <b> tags; the
    per-view HTML renderers pass markdown=True, which produces a backtick-fenced
    label so Mermaid's markdownAutoWrap can reflow long descriptions.
    """
    ext = External("GitHub", "Hosts repos", "reads via gh")
    default_result = _external_node_line("github", ext)
    assert "<b>" in default_result
    assert "`**" not in default_result
    md_result = _external_node_line("github", ext, markdown=True)
    assert "`**" in md_result
    assert "<b>" not in md_result


def test_flat_render_mermaid_uses_html_tags_not_markdown_strings() -> None:
    """render_mermaid uses literal HTML <b> tags; backtick markdown must not appear.

    Guards the flat (README/stdout) renderer against accidental migration to the
    markdown-string form, which is reserved for the per-view HTML renderers that
    pair with the markdownAutoWrap Mermaid option.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="",
        containers=(Container("App", "Python", "An app"),),
        components=(Component("Core", ("demo.core",), description="Core component"),),
    )
    mermaid = render_mermaid(config, set())
    assert "<b>" in mermaid
    assert "`**" not in mermaid


def test_per_view_renderers_use_markdown_strings_in_node_definitions() -> None:
    """Per-view renderers emit markdown strings; no HTML <b> in node-definition lines.

    Checks all three per-view renderers: _render_mermaid_system_context,
    _render_mermaid_containers, and _render_mermaid_components_for. Every line
    that defines a node (contains `["`) must carry a backtick markdown label and
    must not contain literal HTML <b> tags — a regression would silently break
    Mermaid's markdownAutoWrap label-overflow fix.
    """
    config = C4Config(
        system="Demo",
        description="",
        output="",
        persons=(Person("User", "Uses", "operates"),),
        externals=(External("GitHub", "Hosts", "reads via gh"),),
        containers=(Container("App", "Python", "An app"),),
        components=(Component("Core", ("demo.core",), description="Core component"),),
    )
    for label, source in [
        ("system_context", _render_mermaid_system_context(config)),
        ("containers", _render_mermaid_containers(config, set())),
        (
            "components",
            _render_mermaid_components_for(config, config.containers[0], 0, set()),
        ),
    ]:
        def_lines = [ln for ln in source.splitlines() if '["' in ln]
        assert def_lines, f"{label}: expected node-definition lines containing '[\"'"
        assert all("<b>" not in ln for ln in def_lines), (
            f"{label}: found literal '<b>' in a node-definition line"
        )
        assert any("`**" in ln for ln in def_lines), (
            f"{label}: expected backtick markdown '`**' in node-definition line"
        )


# --- #124: render_html new injections ---


def test_render_html_contains_init_options_and_interactivity() -> None:
    """render_html injects init options and c4-focus-mode."""
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert '"wrappingWidth": 220' in page
    assert "markdownAutoWrap" in page
    assert "c4WireView" in page
    assert "c4-focus-mode" in page
    assert "mermaid.initialize(" in page


# --- #175: _embed_json / </script> breakout escaping ---


def test_embed_json_escapes_script_close_tag() -> None:
    """_embed_json escapes </script> so a string value can't close the enclosing tag."""
    out = _embed_json({"themeCSS": "a{} </script><script>alert(1)</script>"})
    assert "</script>" not in out
    assert "\\u003c/script>" in out


def test_embed_json_escapes_html_comment_open() -> None:
    """_embed_json also escapes <!-- (an alternate HTML-parser breakout vector)."""
    out = _embed_json({"note": "<!-- injected -->"})
    assert "<!--" not in out
    assert "\\u003c!--" in out


def test_embed_json_escapes_bare_script_open() -> None:
    """A bare ``<script`` (no closing slash, no comment) is neutralized too.

    Escaping every ``<`` — not only the ``</script>`` / ``<!--`` shapes — means
    an opening ``<script`` tag in a value can never start a real element either.
    """
    out = _embed_json({"css": "x <script src=evil>"})
    assert "<script" not in out
    assert "\\u003cscript" in out


def test_embed_json_round_trips_through_json_loads() -> None:
    """The escaped output still json.loads back to the exact original object."""
    original = {"themeCSS": "a{} </script><script>alert(1)</script>", "n": 3}
    out = _embed_json(original)
    assert json.loads(out) == original


def test_embed_json_no_op_when_no_angle_brackets() -> None:
    """A value with no '<' round-trips through _embed_json unchanged (edge case)."""
    original = {"plain": "no special characters here"}
    assert _embed_json(original) == json.dumps(original)


def test_render_html_escapes_script_breakout_in_custom_css() -> None:
    """render_html embeds custom_css safely even when it contains a literal </script>.

    Regression test for #175: ``json.dumps`` alone does not escape
    ``</script>``, so an unescaped ``custom_css`` value could prematurely
    close the surrounding inline ``<script>`` element and inject arbitrary
    markup. Compares the injected-payload page against a payload-free
    baseline: an equal ``</script>`` count proves the payload's own
    ``</script>`` never became a real closing tag, and the value still
    round-trips through ``json.loads`` to the original string.
    """
    payload = "a{} </script><script>alert(1)</script>"
    render = RenderConfig(custom_css=payload)
    config = C4Config(system="Test", description="", output="", render=render)
    page = render_html(config, [("V", "graph LR\n")])
    baseline = render_html(
        C4Config(system="Test", description="", output=""),
        [("V", "graph LR\n")],
    )

    assert page.count("</script>") == baseline.count("</script>")
    assert "\\u003c/script>" in page

    prefix = '"themeCSS": "'
    start = page.index(prefix) + len(prefix)
    end = page.index('"', start)
    raw_json_string_body = page[start:end]
    assert json.loads(f'"{raw_json_string_body}"') == payload


# --- #137: _find_headless_browser ---


def test_find_headless_browser_env_existing_path_returns_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser returns FORGE_C4_BROWSER when it is an executable file.

    SCENARIO: FORGE_C4_BROWSER points to an executable file on disk.
    MOCK SETUP: a real stub file (chmod +x) is created under tmp_path; env var set.
    EXPECTED BEHAVIOR: _find_headless_browser returns that exact path string.
    """
    fake_browser = tmp_path / "my_browser"
    fake_browser.write_text("")
    fake_browser.chmod(0o755)
    monkeypatch.setenv(_BROWSER_ENV, str(fake_browser))
    assert _find_headless_browser() == str(fake_browser)


def test_find_headless_browser_env_non_executable_returns_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser rejects a FORGE_C4_BROWSER that is not executable.

    SCENARIO: the override names a real file that lacks the execute bit.
    MOCK SETUP: a stub file is created (mode 0o644) and pointed at by the env var.
    EXPECTED BEHAVIOR: returns None — a non-executable path is not a browser.
    """
    fake_browser = tmp_path / "not_exec"
    fake_browser.write_text("")
    fake_browser.chmod(0o644)
    monkeypatch.setenv(_BROWSER_ENV, str(fake_browser))
    assert _find_headless_browser() is None


def test_find_headless_browser_env_missing_path_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser returns None when FORGE_C4_BROWSER names a missing path.

    SCENARIO: FORGE_C4_BROWSER is set but the named file does not exist.
    MOCK SETUP: env var set to a path that does not exist on disk.
    EXPECTED BEHAVIOR: returns None; a missing override is not usable.
    """
    monkeypatch.setenv(_BROWSER_ENV, "/nonexistent/path/to/browser")
    assert _find_headless_browser() is None


def test_find_headless_browser_app_path_exists_returns_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser returns the first matching macOS app-bundle path.

    SCENARIO: no env override; one well-known app-bundle path exists.
    MOCK SETUP: FORGE_C4_BROWSER unset; Path.exists returns True only for the
        first entry of _BROWSER_APP_PATHS.
    EXPECTED BEHAVIOR: returns that first app-bundle path.
    """
    monkeypatch.delenv(_BROWSER_ENV, raising=False)
    target = _BROWSER_APP_PATHS[0]
    monkeypatch.setattr("forge.gen_c4.Path.exists", lambda self: str(self) == target)
    assert _find_headless_browser() == target


def test_find_headless_browser_shutil_which_returns_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser falls through to shutil.which when no app path exists.

    SCENARIO: no env override; no app-bundle paths present; shutil.which finds chrome.
    MOCK SETUP: Path.exists→False for all paths; shutil.which returns
        '/usr/bin/chrome' for the 'chrome' command name.
    EXPECTED BEHAVIOR: returns the path reported by shutil.which.
    """
    monkeypatch.delenv(_BROWSER_ENV, raising=False)
    monkeypatch.setattr("forge.gen_c4.Path.exists", lambda _self: False)
    monkeypatch.setattr(
        shutil, "which", lambda cmd: "/usr/bin/chrome" if cmd == "chrome" else None
    )
    assert _find_headless_browser() == "/usr/bin/chrome"


def test_find_headless_browser_nothing_found_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_find_headless_browser returns None when no browser is discoverable anywhere.

    SCENARIO: no env override, no app-bundle paths, shutil.which finds nothing.
    MOCK SETUP: FORGE_C4_BROWSER unset; Path.exists→False; shutil.which→None.
    EXPECTED BEHAVIOR: returns None.
    """
    monkeypatch.delenv(_BROWSER_ENV, raising=False)
    monkeypatch.setattr("forge.gen_c4.Path.exists", lambda _self: False)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert _find_headless_browser() is None


# --- #137: _emit_pdf ---


def test_emit_pdf_no_browser_returns_1_with_actionable_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """_emit_pdf returns 1 and logs an actionable error when no browser is found.

    SCENARIO: headless browser discovery finds nothing.
    MOCK SETUP: forge.gen_c4._find_headless_browser patched to return None.
    EXPECTED BEHAVIOR: _emit_pdf returns 1; the error log names FORGE_C4_BROWSER
        so the user knows how to provide an explicit override.
    """
    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: None)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    with caplog.at_level(logging.ERROR, logger="forge.gen_c4"):
        result = _emit_pdf(tmp_path, config, set(), args)
    assert result == 1
    assert _BROWSER_ENV in caplog.text


def test_emit_pdf_success_writes_pdf_and_returns_0(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_emit_pdf returns 0 and the PDF exists when the headless print succeeds.

    SCENARIO: browser found, no merge tool → single-document print succeeds.
    MOCK SETUP: _find_headless_browser → fake path; _find_pdf_merger → None (so
        the single-document path runs); _print_html_to_pdf → a stub that writes a
        minimal bytes file at its pdf_path arg.
    EXPECTED BEHAVIOR: _emit_pdf returns 0; docs/architecture.pdf exists under
        tmp_path (the DEFAULT_PDF_OUTPUT destination).
    """

    def _fake_print(browser: str, html_path: object, pdf_path: object) -> None:
        pdf_path.write_bytes(b"%PDF-1.4 stub")  # type: ignore[union-attr]

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    monkeypatch.setattr("forge.gen_c4._find_pdf_merger", lambda: None)
    monkeypatch.setattr("forge.gen_c4._print_html_to_pdf", _fake_print)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    result = _emit_pdf(tmp_path, config, set(), args)
    assert result == 0
    assert (tmp_path / DEFAULT_PDF_OUTPUT).is_file()


def test_emit_pdf_per_view_renders_each_view_and_merges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default (auto) fit renders one PDF per view and merges them.

    SCENARIO: browser + merge tool present; two views.
    MOCK SETUP: _find_headless_browser + _find_pdf_merger patched; _print_html_to_pdf
        stubs a per-view PDF; _merge_pdfs records the parts and writes the output.
    EXPECTED BEHAVIOR: one print per view, merge called with both parts, exit 0.
    """
    printed: list[str] = []
    merged: list[int] = []

    def _fake_print(browser: str, html_path: object, pdf_path: object) -> None:
        printed.append(str(html_path))
        pdf_path.write_bytes(b"%PDF-1.4 stub")  # type: ignore[union-attr]

    def _fake_merge(merger: str, parts: object, out_path: object) -> None:
        merged.append(len(parts))  # type: ignore[arg-type]
        out_path.write_bytes(b"%PDF-1.4 merged")  # type: ignore[union-attr]

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    monkeypatch.setattr("forge.gen_c4._find_pdf_merger", lambda: "/fake/pdfunite")
    monkeypatch.setattr("forge.gen_c4._print_html_to_pdf", _fake_print)
    monkeypatch.setattr("forge.gen_c4._merge_pdfs", _fake_merge)
    config = _two_container_config(
        (Component("Core", ("a",), container="Applications"),)
    )
    args = argparse.Namespace(output=None, check=False)
    result = _emit_pdf(tmp_path, config, set(), args)
    assert result == 0
    # One print per view (System Context, Containers, + one Component view each).
    assert len(printed) == 3
    assert merged == [3]  # merged once, with all three per-view PDFs
    assert (tmp_path / DEFAULT_PDF_OUTPUT).is_file()


def test_emit_pdf_subprocess_error_returns_1_and_logs_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """_emit_pdf returns 1 and logs the failure when the browser process errors.

    SCENARIO: browser found; headless print raises CalledProcessError.
    MOCK SETUP: _find_headless_browser patched to a fake path; _print_html_to_pdf
        raises subprocess.CalledProcessError(1, 'chrome', stderr=b'boom').
    EXPECTED BEHAVIOR: _emit_pdf returns 1; error referencing the browser failure
        is logged so the stderr detail is surfaced to the user.
    """

    def _raise_cpe(browser: str, html_path: object, pdf_path: object) -> None:
        raise subprocess.CalledProcessError(1, "chrome", stderr=b"boom")

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    monkeypatch.setattr("forge.gen_c4._print_html_to_pdf", _raise_cpe)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    with caplog.at_level(logging.ERROR, logger="forge.gen_c4"):
        result = _emit_pdf(tmp_path, config, set(), args)
    assert result == 1
    assert "Headless browser" in caplog.text


def test_emit_pdf_check_mode_is_noop_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_emit_pdf with --check writes nothing and never invokes the browser.

    SCENARIO: --check requested for the binary, non-deterministic PDF artifact.
    MOCK SETUP: _find_headless_browser patched to raise if called, proving the
        check path returns before any browser discovery or write.
    EXPECTED BEHAVIOR: returns 0; no PDF is written at DEFAULT_PDF_OUTPUT.
    """

    def _boom() -> str:
        msg = "browser discovery must not run in --check mode"
        raise AssertionError(msg)

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", _boom)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=True)
    assert _emit_pdf(tmp_path, config, set(), args) == 0
    assert not (tmp_path / DEFAULT_PDF_OUTPUT).exists()


# --- #137 A: SVG export ---


def test_extract_svg_unescapes_marker_pre() -> None:
    """_extract_svg reads the serialized SVG from the marker pre and unescapes it."""
    dom = (
        '<html><body><pre id="c4svg">'
        "&lt;svg&gt;&lt;rect/&gt;&lt;/svg&gt;"
        "</pre></body></html>"
    )
    out = _extract_svg(dom)
    assert out is not None
    assert out.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<svg><rect/></svg>" in out


def test_extract_svg_returns_none_when_marker_absent() -> None:
    """A DOM without the c4svg marker (render failed) yields None."""
    assert _extract_svg("<html><body>nothing here</body></html>") is None


def test_extract_svg_returns_none_when_marker_empty() -> None:
    """An empty marker pre (render not settled) yields None, not an empty file."""
    assert _extract_svg('<pre id="c4svg">   </pre>') is None


def test_svg_view_path_names_one_file_per_view(tmp_path: Path) -> None:
    """_svg_view_path derives `<stem>.<slug>.svg` next to the base output."""
    out = _svg_view_path(tmp_path / "architecture.svg", "System Context")
    assert out.name == "architecture.system_context.svg"
    assert out.parent == tmp_path


def test_render_view_svg_invokes_browser_with_dump_dom(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_render_view_svg drives the browser with --dump-dom and extracts the SVG.

    SCENARIO: subprocess.run is replaced so no real browser launches.
    MOCK SETUP: subprocess.run returns stdout carrying the marker pre.
    EXPECTED BEHAVIOR: the argv contains --dump-dom (not --print-to-pdf) and the
        returned SVG is the unescaped, XML-declared document.
    """
    captured: dict[str, list[str]] = {}

    class _Result:
        """Mock subprocess.run result with stdout containing the SVG DOM."""

        stdout = '<pre id="c4svg">&lt;svg&gt;&lt;/svg&gt;</pre>'

    def _fake_run(cmd: list[str], **_kwargs: object) -> _Result:
        captured["cmd"] = cmd
        return _Result()

    monkeypatch.setattr(subprocess, "run", _fake_run)
    out = _render_view_svg("/fake/chrome", tmp_path / "view.html")
    assert "--dump-dom" in captured["cmd"]
    assert not any("--print-to-pdf" in a for a in captured["cmd"])
    assert out is not None
    assert out.startswith("<?xml")


def test_render_view_svg_html_serializes_via_xmlserializer() -> None:
    """The SVG view HTML uses XMLSerializer + the c4svg marker (well-formed XML)."""
    html_doc = _render_view_svg_html(
        C4Config(system="T", description="", output=""), "System Context", "graph LR\n"
    )
    assert "XMLSerializer" in html_doc
    assert 'pre.id = "c4svg"' in html_doc


def test_emit_svg_no_browser_returns_1_with_actionable_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """_emit_svg returns 1 and names FORGE_C4_BROWSER when no browser is found."""
    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: None)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    with caplog.at_level(logging.ERROR, logger="forge.gen_c4"):
        result = _emit_svg(tmp_path, config, set(), args)
    assert result == 1
    assert _BROWSER_ENV in caplog.text


def test_emit_svg_check_mode_is_noop_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_emit_svg with --check writes nothing and never touches the browser."""

    def _boom() -> str:
        msg = "browser discovery must not run in --check mode"
        raise AssertionError(msg)

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", _boom)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=True)
    assert _emit_svg(tmp_path, config, set(), args) == 0
    assert not (tmp_path / DEFAULT_SVG_OUTPUT).exists()


def test_emit_svg_success_writes_one_file_per_view(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_emit_svg writes one SVG per view and returns 0 when rendering succeeds.

    MOCK SETUP: _find_headless_browser → fake path; _render_view_svg → a stub SVG
        string (so no real browser runs). The default two views (System Context,
        Containers) are produced by _build_views.
    EXPECTED BEHAVIOR: returns 0; the per-view SVG files exist under tmp_path.
    """
    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    monkeypatch.setattr(
        "forge.gen_c4._render_view_svg",
        lambda _browser, _html: '<?xml version="1.0"?>\n<svg/>\n',
    )
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    result = _emit_svg(tmp_path, config, set(), args)
    assert result == 0
    assert (tmp_path / "docs/architecture.system_context.svg").is_file()
    assert (tmp_path / "docs/architecture.containers.svg").is_file()


def test_emit_svg_subprocess_error_returns_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """_emit_svg returns 1 and logs when the headless browser process errors."""

    def _raise_cpe(_browser: str, _html: object) -> str:
        raise subprocess.CalledProcessError(1, "chrome", stderr="boom")

    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    monkeypatch.setattr("forge.gen_c4._render_view_svg", _raise_cpe)
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    with caplog.at_level(logging.ERROR, logger="forge.gen_c4"):
        result = _emit_svg(tmp_path, config, set(), args)
    assert result == 1
    assert "Headless browser" in caplog.text


def test_emit_svg_fails_when_a_view_does_not_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A view that does not render fails the run, is named, and the rest are kept.

    SCENARIO: one view cannot be drawn by Mermaid while the others render. A
        diagram going silently missing under exit 0 is the bug this pins.
    MOCK SETUP: _find_headless_browser → fake path; _render_view_svg returns
        None for the first view (System Context) and a stub SVG for the rest.
        A second run has every view render.
    EXPECTED BEHAVIOR: partial run returns 1 and the log names the failing
        view; the rendering views are still written, the failing one is not;
        the all-render run returns 0.
    """
    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: "/fake/chrome")
    config = C4Config(system="Test", description="", output="")
    args = argparse.Namespace(output=None, check=False)
    calls = {"n": 0}

    def _fail_first(_browser: str, _html: object) -> str | None:
        calls["n"] += 1
        return None if calls["n"] == 1 else '<?xml version="1.0"?>\n<svg/>\n'

    monkeypatch.setattr("forge.gen_c4._render_view_svg", _fail_first)
    with caplog.at_level(logging.ERROR, logger="forge.gen_c4"):
        result = _emit_svg(tmp_path, config, set(), args)
    assert result == 1
    assert "System Context" in caplog.text
    assert not (tmp_path / "docs/architecture.system_context.svg").exists()
    assert (tmp_path / "docs/architecture.containers.svg").is_file()

    monkeypatch.setattr(
        "forge.gen_c4._render_view_svg",
        lambda _browser, _html: '<?xml version="1.0"?>\n<svg/>\n',
    )
    assert _emit_svg(tmp_path, config, set(), args) == 0


# --- rendering contract: label wrap + documented-rule drift guard ---

_LONG_DESCRIPTION = (
    "Reads the model skeleton and derives every container and component "
    "edge from the runtime import graph before rendering each view"
)


_TWO_CONTAINERS_NAMED = (
    Container("Apps", "Python", ""),
    Container("Libs", "Python", ""),
)


def _label_lines(label: str, *, markdown: bool) -> list[str]:
    """Return the description lines of a box label (after name and technology).

    Args:
        label: Rendered box label, in markdown or HTML form.
        markdown: True when `label` is the backtick-wrapped markdown form with
            newline separators; False for the HTML form split on `<br/>`.

    Returns:
        The label's lines after the name and technology lines.
    """
    if markdown:
        return label.strip("`").split("\n")[2:]
    return label.split("<br/>")[2:]


def test_label_text_wraps_at_the_module_wrap_width() -> None:
    """Descriptions and relationship labels wrap at _LABEL_WRAP_CHARS, in every view.

    SCENARIO: a sentence longer than the wrap width, plus an unbreakable token;
        then a model whose person, external and component relationships are all
        long, rendered through every view and the flat graph.
    MOCK SETUP: none; pure functions and rendering.
    EXPECTED BEHAVIOR: a long description becomes several lines each within the
        width; an unbreakable token stays whole even though it overruns; the
        markdown and HTML box forms and the edge label all carry the wrapped
        lines; whitespace-only text yields no lines; no edge label line in any
        view exceeds the width.
    """
    assert len(_LONG_DESCRIPTION) > _LABEL_WRAP_CHARS
    lines = _wrapped_description(_LONG_DESCRIPTION)
    assert len(lines) > 1
    assert all(len(line) <= _LABEL_WRAP_CHARS for line in lines)
    assert " ".join(lines) == _LONG_DESCRIPTION

    token = "forge." + "very_long_module_segment." * 3 + "leaf"
    assert len(token) > _LABEL_WRAP_CHARS
    assert _wrapped_description(f"see {token} now") == ["see", token, "now"]
    assert _wrapped_description("") == []

    for markdown in (True, False):
        box = _mermaid_box("Name", "Tech", _LONG_DESCRIPTION, markdown=markdown)
        box_lines = _label_lines(box, markdown=markdown)
        assert box_lines == lines
        assert all(len(line) <= _LABEL_WRAP_CHARS for line in box_lines)

    edge = _wrapped_edge(_LONG_DESCRIPTION)
    edge_lines = edge.split("<br/>")
    assert edge_lines == lines
    assert _wrapped_edge("") == ""
    # Whitespace-only has no words; it must not leak a raw newline into a label.
    assert _wrapped_description("  \n ") == []
    assert _wrapped_edge("  \n ") == ""

    # Across views: every ``-->`` edge is labelled and no label line is wider
    # than the width, so an emitter that skips _wrapped_edge fails here. The
    # per-view counts below keep the check from passing vacuously.
    long = _LONG_DESCRIPTION
    config = C4Config(
        system="Demo",
        description="",
        output="o",
        persons=(
            Person("Dev", "d", long),
            Person("Ops", "d", long, container="Apps"),
        ),
        externals=(External("GitHub", "g", long),),
        containers=_TWO_CONTAINERS_NAMED,
        components=(
            Component("Alpha", ("demo.a",), container="Apps"),
            Component("Beta", ("demo.b",), container="Apps"),
            Component("Gamma", ("demo.c",), container="Libs"),
        ),
        relationships=(
            Relationship("Alpha", "Beta", long),
            Relationship("Alpha", "GitHub", long),
            Relationship("Dev", "Alpha", long),
            Relationship("Alpha", "Gamma", long),
        ),
    )
    views = _build_views(config, {("demo.a", "demo.b")}, canonical=True)
    views.append(("flat", render_mermaid(config, set())))
    labels_per_view = {
        name: re.findall(r'-->\|"([^"]*)"\|', src) for name, src in views
    }
    for name, src in views:
        # Every edge is labelled and matched: none escapes the check unseen.
        assert src.count("-->") == len(labels_per_view[name]), name
    assert [name for name, _ in views][:3] == [
        "System Context",
        "Containers",
        "Apps Components",
    ]
    assert all(labels_per_view[n] for n in ("System Context", "Containers", "flat"))
    assert labels_per_view["Apps Components"]
    for name, labels in labels_per_view.items():
        for label in labels:
            for line in label.split("<br/>"):
                assert len(line) <= _LABEL_WRAP_CHARS, (name, line)


_RENDERING_DOC = Path(__file__).parents[1] / "docs" / "c4-architecture.md"
_RENDERING_HEADING = "### Rendering rules (the readability contract)"


def _documented_rule_tests(doc_text: str) -> list[str]:
    """Return the test names in the `Enforced by` column of the rules table.

    Args:
        doc_text: Full text of the C4 architecture doc.

    Returns:
        Test names found in the rendering-rules table, in document order.
    """
    if _RENDERING_HEADING not in doc_text:
        pytest.fail(f"heading not found in {_RENDERING_DOC}: {_RENDERING_HEADING!r}")
    section = doc_text.split(_RENDERING_HEADING, 1)[1]
    # The section ends at the next heading, if any.
    section = re.split(r"^#{1,6} ", section, maxsplit=1, flags=re.MULTILINE)[0]
    rows = [ln for ln in section.splitlines() if ln.lstrip().startswith("|")]
    names: list[str] = []
    for row in rows:
        names.extend(re.findall(r"`(test_\w+)`", row.rsplit("|", 2)[-2]))
    return names


def test_every_documented_rendering_rule_names_a_live_test() -> None:
    """Each test named in the doc's rendering-rules table exists in tests/.

    SCENARIO: the doc states each rule once and names its enforcing test; a
        rename or deletion would leave the rule unenforced and unnoticed.
    MOCK SETUP: none; reads the doc and the test tree.
    EXPECTED BEHAVIOR: the table is found and non-empty (never vacuous), and
        every named test is defined as `def <name>(` somewhere under tests/.
    """
    names = _documented_rule_tests(_RENDERING_DOC.read_text(encoding="utf-8"))
    assert len(names) >= 1, "rules table yielded no test names; parser is stale"
    tests_dir = Path(__file__).parent
    sources = [p.read_text(encoding="utf-8") for p in tests_dir.rglob("test_*.py")]
    missing = [
        name
        for name in names
        if not any(re.search(rf"^\s*def {name}\(", s, re.MULTILINE) for s in sources)
    ]
    assert not missing, f"documented rules name tests that do not exist: {missing}"


def test_documented_rule_parser_fails_loudly_on_missing_section() -> None:
    """A doc without the rules section fails the guard instead of passing empty."""
    with pytest.raises(pytest.fail.Exception):
        _documented_rule_tests("# Title\n\nno rules here\n")
    names = _documented_rule_tests(
        f"{_RENDERING_HEADING}\n\n| Rule | Enforced by |\n|---|---|\n"
        "| a | `test_x` |\n\n## Next\n| b | `test_y` |\n"
    )
    assert names == ["test_x"]


# --- #159: _safe_out_path escape guard ---


def test_safe_out_path_accepts_in_repo_relpath(tmp_path: Path) -> None:
    """A repo-relative path resolves to an absolute path under the root."""
    out = _safe_out_path(tmp_path, "docs/architecture.svg")
    assert out == (tmp_path / "docs" / "architecture.svg").resolve()
    assert out.is_relative_to(tmp_path.resolve())


def test_safe_out_path_accepts_inward_traversal_that_stays_within_root(
    tmp_path: Path,
) -> None:
    """A `..` segment that still resolves inside root is accepted, not rejected."""
    out = _safe_out_path(tmp_path, "docs/../out.svg")
    assert out == (tmp_path / "out.svg").resolve()
    assert out.is_relative_to(tmp_path.resolve())


def test_safe_out_path_rejects_parent_traversal(tmp_path: Path) -> None:
    """A `..` path escaping the repo root raises ValueError (the dsl/pdf/svg guard)."""
    with pytest.raises(ValueError, match="escapes the repository root"):
        _safe_out_path(tmp_path, "../evil.svg")


def test_safe_out_path_rejects_absolute_escape(tmp_path: Path) -> None:
    """An absolute path outside the repo root raises ValueError."""
    with pytest.raises(ValueError, match="escapes the repository root"):
        _safe_out_path(tmp_path, "/etc/passwd")


# --- #137: _print_html_to_pdf ---


def test_print_html_to_pdf_invokes_browser_correctly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_print_html_to_pdf builds the correct subprocess argv for the headless browser.

    SCENARIO: subprocess.run is replaced so no real browser is launched.
    MOCK SETUP: subprocess.run replaced with a call-capturing no-op; html_path is
        a real tmp_path file so as_uri() produces a valid file:// URL.
    EXPECTED BEHAVIOR: captured argv[0] is the browser path; '--headless' is
        present; a '--print-to-pdf=<pdf_path>' token is present; the file:// URI
        of html_path appears as the last positional argument; check=True and a
        timeout kwarg are passed to subprocess.run.
    """
    calls: list[dict] = []

    def _fake_run(cmd: list, **kwargs: object) -> None:
        calls.append({"cmd": list(cmd), "kwargs": kwargs})

    monkeypatch.setattr(subprocess, "run", _fake_run)

    html_path = tmp_path / "arch.html"
    html_path.write_text("<html></html>")
    pdf_path = tmp_path / "arch.pdf"

    _print_html_to_pdf("/fake/browser", html_path, pdf_path)

    assert len(calls) == 1
    argv = calls[0]["cmd"]
    kwargs = calls[0]["kwargs"]
    assert argv[0] == "/fake/browser"
    assert "--headless" in argv
    assert f"--print-to-pdf={pdf_path}" in argv
    assert html_path.as_uri() in argv
    assert kwargs.get("check") is True
    assert "timeout" in kwargs


# --- #137: _build_views ---


def test_build_views_labels_and_graph_sources() -> None:
    """_build_views returns ordered tab labels with graph-starting sources."""
    config = _two_container_config(
        (
            Component("App", ("demo.app",), container="Applications"),
            Component("Lib", ("demo.lib",), container="Domain libraries"),
        )
    )
    views = _build_views(config, set())
    labels = [label for label, _ in views]
    assert labels == [
        "System Context",
        "Containers",
        "Applications Components",
        "Domain libraries Components",
    ]
    for label, source in views:
        assert source.startswith("graph "), (
            f"view '{label}' source does not start with 'graph '"
        )


# --- #137: print CSS surface ---


def test_render_html_has_print_media_rules() -> None:
    """render_html includes @media print, @page, and view-title CSS rules."""
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert "@media print" in page
    assert "@page" in page
    assert 'class="view-title"' in page


# --- #137: argparse / main wiring for the pdf format ---


def test_main_pdf_format_no_browser_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """main() with --format pdf exits 1 when no headless browser is found.

    SCENARIO: C4 config is present and valid; --format pdf is requested; browser
        discovery returns None.
    MOCK SETUP: repo_root patched to tmp_path; _find_headless_browser patched to
        return None; sys.argv set to ['forge-gen-c4', '--format', 'pdf'].
    EXPECTED BEHAVIOR: main() returns 1, confirming that the pdf format is wired
        through _parse_args and routed to _emit_pdf.
    """
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text('system = "Demo"\n')
    monkeypatch.setattr("forge.gen_c4.repo_root", lambda: tmp_path)
    monkeypatch.setattr("forge.gen_c4._find_headless_browser", lambda: None)
    monkeypatch.setattr("sys.argv", ["forge-gen-c4", "--format", "pdf"])
    assert main() == 1


# --- #137: tunable PDF page setup (pdf_* keys) + fit-to-page geometry ---


def test_parse_render_config_pdf_keys_default() -> None:
    """_parse_render_config defaults to tight per-view 'auto' at 10mm margin."""
    cfg = _parse_render_config({})
    assert cfg.pdf_page_size == "A4"
    assert cfg.pdf_orientation == "landscape"
    assert cfg.pdf_fit == "auto"
    assert cfg.pdf_margin == 10


def test_parse_render_config_pdf_keys_override() -> None:
    """_parse_render_config reads each pdf_* key from the render table."""
    cfg = _parse_render_config(
        {
            "render": {
                "pdf_page_size": "A3",
                "pdf_orientation": "portrait",
                "pdf_fit": "width",
                "pdf_margin": 20,
            }
        }
    )
    assert cfg.pdf_page_size == "A3"
    assert cfg.pdf_orientation == "portrait"
    assert cfg.pdf_fit == "width"
    assert cfg.pdf_margin == 20


def test_pdf_page_geometry_a4_landscape_default() -> None:
    """A4 landscape: 297x210mm page, 10mm margin, printable px at 96dpi."""
    page_w, page_h, margin, w_px, h_px = _pdf_page_geometry(RenderConfig())
    assert (page_w, page_h, margin) == (297, 210, 10)
    # (297 - 20) * 96/25.4 ~= 1047; height also loses the title reserve.
    assert w_px == 1047
    assert h_px < round((210 - 20) * 96 / 25.4)  # title reserve subtracted


def test_pdf_page_geometry_portrait_swaps_dimensions() -> None:
    """Portrait orientation makes the short edge the page width."""
    page_w, page_h, _margin, _w, _h = _pdf_page_geometry(
        RenderConfig(pdf_orientation="portrait")
    )
    assert (page_w, page_h) == (210, 297)


def test_pdf_page_geometry_unknown_size_falls_back_to_a4() -> None:
    """An unrecognized pdf_page_size resolves to A4 rather than raising."""
    assert _pdf_page_geometry(RenderConfig(pdf_page_size="Nonsense")) == (
        _pdf_page_geometry(RenderConfig())
    )


def test_pdf_page_geometry_margin_widens_when_smaller() -> None:
    """A smaller margin yields a larger printable width."""
    _w0 = _pdf_page_geometry(RenderConfig(pdf_margin=10))[3]
    _w1 = _pdf_page_geometry(RenderConfig(pdf_margin=5))[3]
    assert _w1 > _w0


def test_print_page_css_contain_uses_scale_var() -> None:
    """Contain fit drives the SVG off the JS-measured --c4-print-scale var."""
    css = _print_page_css(RenderConfig(pdf_fit="contain"))
    assert "--c4-print-scale" in css
    # `zoom` (not transform) so the layout box reflows and the title stays on
    # the diagram's own page.
    assert "zoom: var(--c4-print-scale" in css


def test_print_page_css_width_caps_to_page_width() -> None:
    """Width fit caps the SVG to the page width and uses no print scale var."""
    css = _print_page_css(RenderConfig(pdf_fit="width"))
    assert "--c4-print-scale" not in css
    assert "max-width: 100%" in css


def test_print_page_css_page_rule_reflects_size_and_margin() -> None:
    """A fixed-page fit carries the resolved @page size (mm) and margin."""
    css = _print_page_css(
        RenderConfig(
            pdf_fit="contain",
            pdf_page_size="Letter",
            pdf_orientation="portrait",
            pdf_margin=20,
        )
    )
    assert "@page { size: 216mm 279mm; margin: 20mm; }" in css


def test_print_page_css_contain_scales_to_one_fixed_page() -> None:
    """The 'contain' fit scales each view to one fixed A4 landscape page."""
    css = _print_page_css(RenderConfig(pdf_fit="contain"))
    assert "@page { size: 297mm 210mm; margin: 10mm; }" in css
    # contain fits each diagram to that page via the JS-measured print scale.
    assert "--c4-print-scale" in css


def test_print_page_css_auto_uses_near_zero_default_page() -> None:
    """The default 'auto' single-doc CSS uses only a near-zero default @page."""
    css = _print_page_css(RenderConfig())  # default fit == "auto"
    assert "@page { size: 1px 1px; margin: 0; }" in css
    assert "mm; }" not in css
    assert "--c4-print-scale" not in css  # no scaling; each page fits its diagram


def test_render_html_default_fit_is_auto() -> None:
    """render_html defaults to the tight per-view 'auto' fit."""
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("V", "graph LR\n")])
    assert "window.c4Print" in page
    assert '"fit": "auto"' in page
    assert "size: 297mm" not in page  # no fixed mm page in the auto fallback CSS


def test_render_view_pdf_html_self_sizes_its_page() -> None:
    """A single-view PDF HTML renders with a unique id and sets one tight @page."""
    config = C4Config(system="Sys", description="", output="")
    html_doc = _render_view_pdf_html(config, "System Context", "graph LR\n")
    assert '<div id="c4t">System Context</div>' in html_doc
    # Renders with an explicit id via mermaid.render (never mermaid.run — #150).
    assert 'mermaid.render("c4-view", pre.textContent)' in html_doc
    assert "mermaid.run().then" not in html_doc  # no run()-based call
    # It sets a single @page from the measured size (no fixed mm page).
    assert '"@page { size: "' in html_doc
    assert "getBoundingClientRect" in html_doc


def test_resolve_layout_accepts_hierarchical_rejects_organic() -> None:
    """_resolve_layout allows layered/dagre and rejects the organic ELK engines."""
    for good in ("elk", "elk.layered", "dagre"):
        assert _resolve_layout(good) == good
    for bad in ("elk.stress", "elk.force", "elk.radial", "nonsense"):
        with pytest.raises(ValueError, match=r"unsupported|unknown layout"):
            _resolve_layout(bad)


def test_parse_render_config_rejects_organic_layout() -> None:
    """A configured organic layout fails loudly at parse time, not silently."""
    with pytest.raises(ValueError, match="unsupported"):
        _parse_render_config({"render": {"layout": "elk.stress"}})


# --- #124: click-to-open-tab map + edge-id-based hover incidence ---


def test_render_html_emits_tab_map_by_container_id() -> None:
    """render_html maps each container's node id (slug) to its Component pane."""
    config = _two_container_config(
        (
            Component("Leaderboards", ("demo.app",), container="Applications"),
            Component("Core data", ("demo.core",), container="Domain libraries"),
        )
    )
    views = _build_views(config, set())
    page = render_html(config, views)
    # Containers occupy panes 2 and 3 (after System Context + Containers views).
    assert '"id": "applications", "pane": 2' in page
    assert '"id": "domain_libraries", "pane": 3' in page
    assert "window.c4ShowPane = show;" in page


def test_render_html_tab_map_prefix_names_get_distinct_ids() -> None:
    """A container whose name prefixes another's still maps to its own exact id."""
    config = C4Config(
        system="S",
        description="",
        output="",
        containers=(Container("Foo", "", ""), Container("Foo server", "", "")),
        components=(
            Component("A", ("a",), container="Foo"),
            Component("B", ("b",), container="Foo server"),
        ),
    )
    page = render_html(config, _build_views(config, set()))
    # Exact, distinct ids — never a substring/prefix match.
    assert '"id": "foo", "pane": 2' in page
    assert '"id": "foo_server", "pane": 3' in page


def test_build_views_skips_container_with_no_components() -> None:
    """A container that owns no components produces no Component view (no blank tab)."""
    config = C4Config(
        system="S",
        description="",
        output="",
        containers=(Container("App", "", ""), Container("Infra", "", "")),
        components=(Component("Core", ("demo.core",), container="App"),),
    )
    labels = [label for label, _text in _build_views(config, set())]
    assert "App Components" in labels
    assert "Infra Components" not in labels
    # System Context + Containers + App Components only — Infra is dropped.
    assert labels == ["System Context", "Containers", "App Components"]


def test_build_views_keeps_populated_containers_unchanged() -> None:
    """Containers that own components still each get their Component view."""
    config = _two_container_config(
        (
            Component("One", ("a",), container="Applications"),
            Component("Two", ("b",), container="Domain libraries"),
        )
    )
    labels = [label for label, _text in _build_views(config, set())]
    assert labels == [
        "System Context",
        "Containers",
        "Applications Components",
        "Domain libraries Components",
    ]


def test_edge_endpoints_extracts_exact_pairs() -> None:
    """_edge_endpoints reads exact [src, tgt] ids from the edge lines, in order."""
    text = (
        "graph LR\n"
        '    foo -->|"uses"| bar\n'
        '    foo_server -->|"reads"| foo\n'
        '    bar["label with --> arrow inside"]\n'
    )
    assert _edge_endpoints(text) == [["foo", "bar"], ["foo_server", "foo"]]


def test_edge_endpoints_prefix_ids_not_confused() -> None:
    """An edge between prefix-overlapping ids resolves to the exact endpoints.

    `foo` is a prefix of `foo_server`; parsing the rendered edge DOM id
    `L_foo_foo_server_0_0` would ambiguously split to foo->foo, but the source
    line carries the ids as separate tokens, so the endpoints are exact.
    """
    text = 'graph LR\n    foo -->|"calls"| foo_server\n'
    assert _edge_endpoints(text) == [["foo", "foo_server"]]


def test_html_interaction_script_resolves_edges_by_exact_id() -> None:
    """Hover incidence uses the Python-emitted exact endpoints, not id/name parsing."""
    script = _html_interaction_script()
    # Exact per-pane endpoints, keyed by id.
    assert "window.c4Edges" in script
    assert "endpoints[i]" in script
    assert "tabs[i].id === id" in script
    # The ambiguous edge-id parser and class hooks must be gone.
    assert "edgeEnds" not in script
    assert "replace(/^L_/" not in script
    assert "LS-" not in script


def test_interaction_has_no_magnify_and_scopes_edge_labels() -> None:
    """No click-magnify; hover dims edge labels except the highlighted ones."""
    script = _html_interaction_script()
    css = _html_interaction_css()
    # Click-magnify was removed: no scaling, scroll, or magnify class/handlers.
    assert "c4-magnify" not in script
    assert "c4-magnify" not in css
    assert "scrollIntoView" not in script
    # Only the hovered connection's text stays: non-incident labels dim, the
    # highlighted (c4-on) labels are restored to full opacity.
    assert "svg.c4-focus-mode g.edgeLabel { opacity: 0.1; }" in css
    assert "svg.c4-focus-mode g.edgeLabel.c4-on { opacity: 1; }" in css
    # The script maps labels to edges and toggles their highlight class.
    assert "g.edgeLabels g.edgeLabel" in script
    assert 'labels[i].classList.toggle("c4-on"' in script


# --- element activation / visibility + tag filtering ---


def test_visibility_fields_defaults_and_parsing() -> None:
    """_visibility_fields reads active/hidden/tags, and never the band."""
    assert _visibility_fields({}) == {"active": True, "hidden": False, "tags": ()}
    parsed = _visibility_fields(
        {"active": False, "hidden": True, "tags": ["a", "b", 3], "group": "Infra"}
    )
    assert parsed == {"active": False, "hidden": True, "tags": ("a", "b")}


def test_visibility_fields_keeps_single_token_tags_in_order() -> None:
    """Hyphen, underscore and digits are single-token tags and keep declared order."""
    parsed = _visibility_fields({"tags": ["web", "back-end", "db_1", "Z9"]})
    assert parsed["tags"] == ("web", "back-end", "db_1", "Z9")


@pytest.mark.parametrize("raw", ["component", 3, {"a": "b"}, None])
def test_visibility_fields_non_list_tags_yield_no_tags(raw: object) -> None:
    """A non-list ``tags`` is tolerated as no tags, never raised on.

    Args:
        raw: A ``tags`` value of the wrong type.
    """
    assert _visibility_fields({"name": "X", "tags": raw})["tags"] == ()


@pytest.mark.parametrize(
    "bad_tag",
    ["third party", "ok\nclass x y", "tab\there", "", "web\n", "\nweb"],
    ids=[
        "space",
        "newline-injection",
        "tab",
        "empty",
        "trailing-newline-only",
        "leading-newline-only",
    ],
)
def test_tag_that_is_not_a_single_token_is_rejected_at_load(
    tmp_path: Path,
    bad_tag: str,
) -> None:
    """A tag that cannot be one CSS class is refused at load, naming the element.

    BEHAVIOR: the tag is emitted raw as a Mermaid ``class`` statement, so a
    space or newline would malform or add statements, invisibly to the drift
    check.

    Args:
        bad_tag: A tag that is not a single ``[A-Za-z0-9_-]`` token.
    """
    _strict_repo(
        tmp_path,
        _STRICT_HEADER
        + '\n[[container]]\nname = "app"\n'
        + f"tags = [{json.dumps(bad_tag)}]\n",
    )
    with pytest.raises(ValueError, match=r"'app'.*cannot be a CSS class"):
        load_c4_config(tmp_path)


def test_bandable_fields_adds_the_band_on_top_of_the_shared_flags() -> None:
    """Only the banded kinds carry a group, and it defaults to ungrouped."""
    assert _bandable_fields({}) == {
        "active": True,
        "hidden": False,
        "tags": (),
        "group": "",
    }
    assert _bandable_fields({"group": "Infra"})["group"] == "Infra"


def test_external_fields_owned_adds_infrastructure_tag_and_band() -> None:
    """An owned external gains the reserved tag and the default infra band."""
    fields = _external_fields({"name": "DB", "owned": True})
    assert "infrastructure" in fields["tags"]
    assert fields["group"] == "Our infrastructure"
    assert fields["owned"] is True


def test_external_fields_owned_keeps_explicit_group() -> None:
    """An explicit group on an owned external is not overridden."""
    fields = _external_fields({"name": "DB", "owned": True, "group": "Data"})
    assert fields["group"] == "Data"
    assert "infrastructure" in fields["tags"]


def test_external_fields_not_owned_is_plain() -> None:
    """An external with no ``owned`` key parses to the byte-identical defaults."""
    fields = _external_fields({"name": "GitHub"})
    assert fields["owned"] is False
    assert fields["tags"] == ()
    assert fields["group"] == ""


def test_external_fields_owned_no_duplicate_tag() -> None:
    """An explicit "infrastructure" tag is not duplicated by the owned logic."""
    fields = _external_fields({"name": "DB", "owned": True, "tags": ["infrastructure"]})
    assert fields["tags"].count("infrastructure") == 1


def test_visible_config_default_is_unchanged() -> None:
    """With nothing flagged, _visible_config returns the model + edges unchanged."""
    config = _two_container_config(
        (Component("Core", ("a",), container="Applications"),)
    )
    edges = {("Core", "Core")}
    filtered, fedges = _visible_config(config, edges)
    assert filtered.containers == config.containers
    assert filtered.components == config.components
    assert filtered.persons == config.persons
    assert fedges == edges


def test_visible_config_drops_inactive_element_and_dangling_edges() -> None:
    """A hidden element, its owned components, and edges touching it are removed."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses"), Person("Ghost", "", "uses", hidden=True)),
        externals=(
            External("Live", "", "uses"),
            External("Dead", "", "x", active=False),
        ),
        containers=(
            Container("App", "", ""),
            Container("Legacy", "", "", active=False),
        ),
        components=(
            Component("Core", ("a",), container="App"),
            Component("Old", ("b",), container="Legacy"),
        ),
        relationships=(
            Relationship("Core", "Old", "calls"),
            Relationship("Dev", "Live", "via"),
        ),
    )
    filtered, fedges = _visible_config(config, {("Core", "Old")})
    assert [p.name for p in filtered.persons] == ["Dev"]
    assert [e.name for e in filtered.externals] == ["Live"]
    assert [c.name for c in filtered.containers] == ["App"]
    # Component owned by the inactive container is dropped with it.
    assert [c.name for c in filtered.components] == ["Core"]
    # The relationship and edge touching a removed element are pruned.
    assert [(r.source, r.destination) for r in filtered.relationships] == [
        ("Dev", "Live")
    ]
    assert fedges == set()


def test_visible_config_tag_exclude_and_include() -> None:
    """exclude_tags drops matches; a non-empty include_tags keeps only matches."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        containers=(
            Container("A", "", "", tags=("keep",)),
            Container("B", "", "", tags=("drop",)),
            Container("C", "", ""),
        ),
    )
    excluded, _ = _visible_config(config, set(), exclude_tags=("drop",))
    assert [c.name for c in excluded.containers] == ["A", "C"]
    included, _ = _visible_config(config, set(), include_tags=("keep",))
    assert [c.name for c in included.containers] == ["A"]


def test_inactive_element_omitted_from_dsl() -> None:
    """An inactive external never reaches the rendered DSL (model-level filter)."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        externals=(
            External("Shown", "", "uses"),
            External("Gone", "", "uses", active=False),
        ),
    )
    filtered, fedges = _visible_config(config, set())
    dsl = render_dsl(filtered, fedges)
    assert "Shown" in dsl
    assert "Gone" not in dsl


def test_load_c4_config_reads_visibility_and_tags(tmp_path: Path) -> None:
    """load_c4_config parses active/hidden/tags on elements + render tag filters.

    The standalone c4.toml carries both the model and the ``[render]`` table, so
    the visibility flags and the view tag filter are read from one place.
    """
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(
        'system = "S"\n'
        "[[container]]\n"
        'name = "Infra"\n'
        "active = false\n"
        'tags = ["infrastructure"]\n'
        "[[external]]\n"
        'name = "X"\n'
        "hidden = true\n"
        "[render]\n"
        'exclude_tags = ["infrastructure"]\n'
    )
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.containers[0].active is False
    assert config.containers[0].tags == ("infrastructure",)
    assert config.externals[0].hidden is True
    assert config.render.exclude_tags == ("infrastructure",)


def test_load_c4_config_parses_owned_external(tmp_path: Path) -> None:
    """load_c4_config wires ``owned = true`` through ``_external_fields``."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(
        'system = "S"\n'
        "[[external]]\n"
        'name = "DB"\n'
        'description = "The database"\n'
        "owned = true\n"
    )
    config = load_c4_config(tmp_path)
    assert config is not None
    db = config.externals[0]
    assert db.owned is True
    assert "infrastructure" in db.tags
    assert db.group == "Our infrastructure"


# --- visual groups / bands in the Container view ---


def test_containers_cluster_into_group_bands() -> None:
    """Containers sharing a group render inside one labelled band subgraph."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        containers=(
            Container("Auth", "", "", group="Capabilities"),
            Container("Billing", "", "", group="Capabilities"),
            Container("DB", "", "", group="Our infrastructure"),
        ),
    )
    text = _render_mermaid_containers(config, set())
    assert 'subgraph capabilities["Capabilities"]' in text
    assert 'subgraph our_infrastructure["Our infrastructure"]' in text
    # Both capability containers precede the band's `end`, inside it.
    cap = text.index('subgraph capabilities["Capabilities"]')
    end = text.index("end", cap)
    assert 0 < text.index("auth[", cap) < end
    assert 0 < text.index("billing[", cap) < end


def test_ungrouped_container_stays_flat_beside_bands() -> None:
    """A container with no group renders flat, not inside any band."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        containers=(
            Container("Banded", "", "", group="Zone"),
            Container("Loose", "", ""),
        ),
    )
    text = _render_mermaid_containers(config, set())
    assert 'subgraph zone["Zone"]' in text
    # `Loose` sits at the system-boundary indent (8 spaces), not the band's (12).
    assert "\n        loose[" in text
    assert "\n            loose[" not in text


def test_externals_cluster_into_group_bands() -> None:
    """Externals sharing a group render inside their own labelled band."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        externals=(
            External("GitHub", "", "uses", group="Third-party"),
            External("Datadog", "", "uses", group="Third-party"),
        ),
    )
    text = _render_mermaid_containers(config, set())
    assert 'subgraph third_party["Third-party"]' in text
    assert "github[[" in text
    assert "datadog[[" in text


def test_container_view_ungrouped_has_no_band_subgraph() -> None:
    """With no groups, the Container view emits only Actors + system subgraphs."""
    config = _two_container_config(
        (Component("Core", ("a",), container="Applications"),)
    )
    text = _render_mermaid_containers(config, set())
    subgraphs = [line for line in text.splitlines() if "subgraph" in line]
    # Only the system boundary (no persons in this config → no Actors band).
    assert all("group" not in s.lower() for s in subgraphs)
    assert any(
        "subgraph sys" in s or config.system.lower() in s.lower() for s in subgraphs
    )


def test_render_html_uses_unique_render_ids_not_run() -> None:
    """render_html renders each pane via mermaid.render('c4-view-'+i), not run() (#150).

    mermaid.run() stamps svg ids from Date.now(); fast back-to-back ELK layouts
    collide on the same millisecond, so two panes get the same id and one view
    never renders. Author-controlled ids via mermaid.render() avoid that.
    """
    config = C4Config(system="Test", description="", output="")
    page = render_html(config, [("A", "graph LR\n"), ("B", "graph LR\n")])
    assert 'mermaid.render("c4-view-" + i' in page
    assert "mermaid.run().then" not in page  # no run()-based call
    # The ELK loader is shared with the per-view page (one source of truth).
    assert "window.elkLayouts" in page


# --- #153: system_technology ---


def test_c4_config_system_technology_defaults_empty() -> None:
    """C4Config.system_technology defaults to the empty string."""
    config = C4Config(system="S", description="", output="")
    assert config.system_technology == ""


def test_load_c4_config_parses_system_technology(tmp_path: Path) -> None:
    """load_c4_config reads system_technology from the model table."""
    toml_text = 'system = "Demo"\nsystem_technology = "AWS Lambda"\n'
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(toml_text)
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.system_technology == "AWS Lambda"


def test_load_c4_config_system_technology_absent_defaults_empty(tmp_path: Path) -> None:
    """load_c4_config defaults system_technology to empty when the key is absent."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text('system = "Demo"\n')
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.system_technology == ""


def test_default_and_explicit_software_system_render_identically() -> None:
    """Omitting system_technology is byte-identical to naming 'Software System'."""
    config = C4Config(system="Demo", description="A demo", output="")
    explicit = dataclasses.replace(config, system_technology="Software System")
    assert _render_mermaid_system_context(config) == _render_mermaid_system_context(
        explicit
    )


def test_render_mermaid_system_context_uses_configured_technology_when_set() -> None:
    """A configured system_technology overrides the 'Software System' default label."""
    config = C4Config(
        system="Demo",
        description="",
        output="",
        system_technology="Serverless Platform",
    )
    source = _render_mermaid_system_context(config)
    assert "[Serverless Platform]" in source
    assert "[Software System]" not in source


def test_system_technology_is_html_escaped_in_system_context() -> None:
    """A configured system_technology is HTML-escaped like every other label."""
    config = C4Config(
        system="Demo",
        description="",
        output="",
        system_technology="<script>&danger",
    )
    source = _render_mermaid_system_context(config)
    assert "<script>" not in source
    assert "&lt;script&gt;&amp;danger" in source


# --- #153: RenderConfig.route_views / _parse_render_config coercion ---


def test_parse_render_config_route_views_list_of_str_coerced_to_tuple() -> None:
    """A list of strings for route_views coerces to a tuple, preserving order."""
    cfg = _parse_render_config({"render": {"route_views": ["API", "Worker"]}})
    assert cfg.route_views == ("API", "Worker")


def test_parse_render_config_route_views_non_list_value_becomes_empty_tuple() -> None:
    """A non-list route_views value coerces to an empty tuple rather than raising."""
    cfg = _parse_render_config({"render": {"route_views": "not-a-list"}})
    assert cfg.route_views == ()


def test_parse_render_config_route_views_filters_non_str_entries() -> None:
    """Non-string entries in a route_views list are dropped, not coerced."""
    cfg = _parse_render_config({"render": {"route_views": ["API", 42, None]}})
    assert cfg.route_views == ("API",)


def test_load_c4_config_parses_route_views(tmp_path: Path) -> None:
    """load_c4_config reads render.route_views into config.render.route_views."""
    _write_pyproject(tmp_path, '[tool.forge.c4]\nconfig = "c4.toml"\n')
    (tmp_path / "c4.toml").write_text(
        'system = "S"\n[render]\nroute_views = ["Core"]\n'
    )
    config = load_c4_config(tmp_path)
    assert config is not None
    assert config.render.route_views == ("Core",)


# --- #153: _route_view ---


def test_route_view_scopes_to_focus_and_one_hop_neighbours() -> None:
    """_route_view keeps focus and direct neighbours, dropping two-hop nodes."""
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Applications"),
            Component("C", ("demo.c",), container="Domain libraries"),
            Component("D", ("demo.d",), container="Domain libraries"),
        )
    )
    edges = {("A", "B"), ("B", "C"), ("C", "D")}
    source = _route_view(config, edges, "B")
    assert source is not None
    assert 'a["' in source
    assert 'b["' in source
    assert 'c["' in source
    assert 'd["' not in source


def test_route_view_none_when_focus_participates_in_no_edge() -> None:
    """_route_view returns None when focus is not an edge endpoint."""
    config = _two_container_config(
        (
            Component("Lonely", ("demo.lonely",), container="Applications"),
            Component("Other", ("demo.other",), container="Applications"),
        )
    )
    assert _route_view(config, set(), "Lonely") is None


def test_route_view_uses_relationships_union_with_edges() -> None:
    """_route_view considers declared relationships alongside derived edges."""
    config = _two_container_config(
        (
            Component("B", ("demo.b",), container="Applications"),
            Component("C", ("demo.c",), container="Domain libraries"),
        )
    )
    config = dataclasses.replace(
        config, relationships=(Relationship("B", "C", "calls"),)
    )
    source = _route_view(config, set(), "B")
    assert source is not None
    assert 'b["' in source
    assert 'c["' in source


def test_route_view_declared_mode_ignores_import_only_neighbour() -> None:
    """_route_view honours the Component edge-source mode when scoping.

    Under ``edges="declared"`` a purely import-derived edge is not drawn, so it
    must not pull a neighbour into the route view either (else the box would be
    an orphan). The same edge under ``"imports"`` mode does scope the view.
    """
    config = _two_container_config(
        (
            Component("B", ("demo.b",), container="Applications"),
            Component("C", ("demo.c",), container="Domain libraries"),
        )
    )
    declared = dataclasses.replace(config, edges="declared")
    # B and C are connected only by a derived import edge, never declared.
    assert _route_view(declared, {("B", "C")}, "B") is None
    imports = dataclasses.replace(config, edges="imports")
    source = _route_view(imports, {("B", "C")}, "B")
    assert source is not None
    assert 'c["' in source


def test_route_view_drops_persons_and_externals() -> None:
    """_route_view strips persons/externals even when focus/neighbour are populated."""
    config = C4Config(
        system="Sys",
        description="",
        output="",
        persons=(Person("Dev", "", "uses"),),
        externals=(External("GitHub", "", "uses"),),
        containers=(Container("App", "", ""),),
        components=(
            Component("A", ("demo.a",), container="App"),
            Component("B", ("demo.b",), container="App"),
        ),
    )
    source = _route_view(config, {("A", "B")}, "A")
    assert source is not None
    # Focus + neighbour still render; only the person/external are stripped.
    assert 'a["' in source
    assert 'b["' in source
    assert "Dev" not in source
    assert "GitHub" not in source


def test_route_view_none_when_keep_set_has_no_declared_component() -> None:
    """_route_view returns None when the focus edge names no declared component.

    Distinct from the no-edge guard: here ``focus`` participates in an edge, but
    neither endpoint is a declared ``Component`` (a stale/dangling edge), so the
    keep-set filters down to zero components and there is nothing to render.
    """
    config = C4Config(
        system="Sys",
        description="",
        output="",
        containers=(Container("App", "", ""),),
        components=(Component("A", ("demo.a",), container="App"),),
    )
    assert _route_view(config, {("Ghost", "Phantom")}, "Ghost") is None


def test_route_view_keeps_only_containers_owning_kept_components() -> None:
    """_route_view drops any container that owns none of the kept components."""
    config = C4Config(
        system="Sys",
        description="",
        output="",
        containers=(
            Container("One", "", ""),
            Container("Two", "", ""),
            Container("Three", "", ""),
        ),
        components=(
            Component("A", ("demo.a",), container="One"),
            Component("B", ("demo.b",), container="Two"),
            Component("C", ("demo.c",), container="Three"),
        ),
    )
    source = _route_view(config, {("A", "B")}, "A")
    assert source is not None
    assert 'subgraph one["One"]' in source
    assert 'subgraph two["Two"]' in source
    assert 'subgraph three["Three"]' not in source


# --- #153: _build_views route_views integration ---


def test_build_views_appends_route_view_tab_per_configured_name() -> None:
    """_build_views appends '{name} — Route' tab per route_views entry."""
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Domain libraries"),
        )
    )
    config = dataclasses.replace(config, render=RenderConfig(route_views=("A",)))
    labels = [label for label, _source in _build_views(config, {("A", "B")})]
    assert labels == [
        "System Context",
        "Containers",
        "Applications Components",
        "Domain libraries Components",
        "A — Route",
    ]


def test_build_views_route_view_unknown_name_logs_warning_and_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unmatched route_views name warns and adds no tab.

    SCENARIO: route_views names a component with no connected edge or
        relationship ("Ghost").
    MOCK SETUP: none — caplog captures the module logger directly.
    EXPECTED BEHAVIOR: exactly one WARNING mentioning "Ghost"; no "Ghost — Route"
        tab is appended; the base view labels are unaffected.
    """
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("Ghost", ("demo.ghost",), container="Domain libraries"),
        )
    )
    config = dataclasses.replace(config, render=RenderConfig(route_views=("Ghost",)))
    with caplog.at_level(logging.WARNING, logger="forge.gen_c4"):
        views = _build_views(config, set())
    labels = [label for label, _source in views]
    assert len(caplog.records) == 1
    assert "Ghost" in caplog.records[0].getMessage()
    assert "Ghost — Route" not in labels
    assert labels == [
        "System Context",
        "Containers",
        "Applications Components",
        "Domain libraries Components",
    ]


def test_build_views_multiple_route_views_preserve_config_order() -> None:
    """Multiple route_views entries append tabs in the configured order."""
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Domain libraries"),
        )
    )
    config = dataclasses.replace(config, render=RenderConfig(route_views=("B", "A")))
    labels = [label for label, _source in _build_views(config, {("A", "B")})]
    assert labels[-2:] == ["B — Route", "A — Route"]


def test_build_views_route_views_empty_default_adds_no_tabs() -> None:
    """The default empty route_views adds no extra tabs."""
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications"),
            Component("B", ("demo.b",), container="Domain libraries"),
        )
    )
    labels = [label for label, _source in _build_views(config, {("A", "B")})]
    assert not any(label.endswith(" — Route") for label in labels)
    assert labels == [
        "System Context",
        "Containers",
        "Applications Components",
        "Domain libraries Components",
    ]


# --- element tag vocabulary: Mermaid `class` styling hook ---


def test_render_mermaid_emits_class_line_for_tagged_element() -> None:
    """A tagged person/container/component each get a Mermaid class line."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses", tags=("person",)),),
        containers=(Container("App", "", "", tags=("skill",)),),
        components=(Component("A", ("demo.a",), tags=("agent", "reporter")),),
    )
    mermaid = render_mermaid(config, set())
    assert "class dev person" in mermaid
    assert "class app skill" in mermaid
    # A multi-tag element emits ONE class line per tag, never a comma-joined
    # token (Mermaid would treat `agent,reporter` as a single class, so neither
    # `.agent` nor `.reporter` would match).
    assert "class a agent" in mermaid
    assert "class a reporter" in mermaid
    assert "agent,reporter" not in mermaid


def test_render_mermaid_untagged_model_emits_no_class_lines() -> None:
    """No element carries tags -> the styling hook (palette + class) is inert.

    Byte-identity guard: with nothing tagged, neither the ``_tag_classdef_lines``
    palette lookup nor the ``_tag_class_lines`` assignments emit anything, so an
    untagged model's Mermaid output is unaffected by the tag vocabulary feature.
    """
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses"),),
        containers=(Container("App", "", ""),),
        components=(Component("A", ("demo.a",)),),
    )
    mermaid = render_mermaid(config, set())
    assert "classDef" not in mermaid
    assert "class " not in mermaid


def test_tag_class_lines_orders_person_external_container_component() -> None:
    """Class lines are emitted person -> external -> container -> component."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses", tags=("person",)),),
        externals=(External("GitHub", "", "uses", tags=("saas",)),),
        containers=(Container("App", "", "", tags=("skill",)),),
        components=(Component("A", ("demo.a",), tags=("agent",)),),
    )
    ids = {
        "person": {"Dev": "dev"},
        "external": {"GitHub": "github"},
        "container": {"App": "app"},
        "component": {"A": "a"},
    }
    lines = _tag_class_lines(config, ids)
    assert lines == [
        "    class dev person",
        "    class github saas",
        "    class app skill",
        "    class a agent",
    ]


def test_tag_class_lines_skips_element_absent_from_ids() -> None:
    """A tagged element missing from the ids map (a subset view) is skipped."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        components=(Component("A", ("demo.a",), tags=("agent",)),),
    )
    ids = {"person": {}, "external": {}, "container": {}, "component": {}}
    assert _tag_class_lines(config, ids) == []


def test_tag_class_lines_empty_when_no_tags() -> None:
    """No element in the model declares tags -> an empty list is returned."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        containers=(Container("App", "", ""),),
        components=(Component("A", ("demo.a",)),),
    )
    ids = {
        "person": {},
        "external": {},
        "container": {"App": "app"},
        "component": {"A": "a"},
    }
    assert _tag_class_lines(config, ids) == []


# --- default tag palette: reserved-tag `classDef` emission ---


def test_tag_classdef_lines_emits_for_present_reserved_tags() -> None:
    """A person tagged "person" and a component tagged "cli" each get a classDef."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses", tags=("person",)),),
        components=(Component("A", ("demo.a",), tags=("cli",)),),
    )
    lines = _tag_classdef_lines(config)
    assert lines == [
        "    classDef cli fill:#dcfce7,stroke:#15803d,color:#14532d",
        "    classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12",
    ]


def test_tag_classdef_lines_skips_unreserved_tags() -> None:
    """A tag absent from the palette (a bespoke label) emits no classDef line."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        components=(Component("A", ("demo.a",), tags=("bespoke",)),),
    )
    assert _tag_classdef_lines(config) == []


def test_tag_classdef_lines_empty_when_no_tags() -> None:
    """No element in the model declares tags -> an empty list is returned."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        containers=(Container("App", "", ""),),
        components=(Component("A", ("demo.a",)),),
    )
    assert _tag_classdef_lines(config) == []


# --- owned infrastructure: reserved "infrastructure" classDef/class emission ---


def test_render_mermaid_owned_external_emits_infrastructure_classdef() -> None:
    """An owned external's "infrastructure" tag drives a classDef + class line."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        externals=(External("DB", "", "uses", owned=True, tags=("infrastructure",)),),
    )
    mermaid = render_mermaid(config, set())
    assert "classDef infrastructure" in mermaid
    assert "class db infrastructure" in mermaid


def test_render_mermaid_plain_external_byte_identical() -> None:
    """An untagged, unowned external leaves the tag vocabulary inert.

    Mirrors :func:`test_render_mermaid_untagged_model_emits_no_class_lines`: the
    ``owned`` feature must be byte-identical for a model that never sets it.
    """
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        externals=(External("GitHub", "", "uses"),),
    )
    mermaid = render_mermaid(config, set())
    assert "classDef" not in mermaid
    assert "class " not in mermaid
    assert "infrastructure" not in mermaid


def test_tag_classdef_lines_deduplicates_across_elements() -> None:
    """Two components sharing a reserved tag emit ONE classDef, not one each."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        components=(
            Component("A", ("demo.a",), tags=("component",)),
            Component("B", ("demo.b",), tags=("component",)),
        ),
    )
    lines = _tag_classdef_lines(config)
    assert lines == ["    classDef component fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e"]


def test_render_mermaid_tagged_emits_classdef_then_class() -> None:
    """render_mermaid emits the palette classDef before the class assignment."""
    config = C4Config(
        system="Sys",
        description="",
        output="o",
        persons=(Person("Dev", "", "uses", tags=("person",)),),
    )
    mermaid = render_mermaid(config, set())
    assert "classDef person fill:#fef9c3,stroke:#ca8a04,color:#713f12" in mermaid
    assert "class dev person" in mermaid
    assert mermaid.index("classDef person") < mermaid.index("class dev person")


# --- design review gaps: palette<->doc consistency + route_view tag coverage ---

_CLASSDEF_RE = re.compile(r"^\s*classDef (\S+) (.+)$", re.MULTILINE)


def test_agent_doc_classdefs_match_default_palette() -> None:
    """Every ``classDef`` in docs/agent-architecture.md matches the live palette.

    The doc hand-copies ``_DEFAULT_TAG_PALETTE``'s colours so GitHub's static
    Mermaid render looks the same as the tool-generated one; this guards
    against silent drift between the two. The doc repeats the same classDef
    block once per subview, so matches are deduped into a dict before
    comparing.
    """
    doc_path = Path(__file__).parents[1] / "docs" / "agent-architecture.md"
    text = doc_path.read_text(encoding="utf-8")
    found = {tag: style.strip() for tag, style in _CLASSDEF_RE.findall(text)}
    shared = {tag: style for tag, style in found.items() if tag in _DEFAULT_TAG_PALETTE}
    # Not vacuous: the doc actually declares several reserved tags.
    assert len(shared) >= 3
    for tag, style in shared.items():
        assert style == _DEFAULT_TAG_PALETTE[tag]


def test_route_view_carries_tag_classes() -> None:
    """A route-view tab carries the palette classDef + class lines for its tags.

    Route-view tabs render via :func:`render_mermaid` on a pruned model (see
    ``_route_view``), so a tagged component's styling hook must survive the
    pruning — this is the documented v1 scope for per-view tag styling.
    """
    config = _two_container_config(
        (
            Component("A", ("demo.a",), container="Applications", tags=("cli",)),
            Component("B", ("demo.b",), container="Applications"),
        )
    )
    source = _route_view(config, {("A", "B")}, "A")
    assert source is not None
    assert "classDef cli" in source
    assert "class a cli" in source
