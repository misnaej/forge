"""Generate a C4 architecture model as Structurizr DSL.

Forge already builds an internal Python import graph
(:func:`forge.audit.deps.build_module_graph`). This generator turns that
graph — plus a human-authored ``[tool.forge.c4]`` config — into a
`Structurizr DSL <https://docs.structurizr.com/dsl>`_ text artifact (the
DSL is Apache-2.0; the Structurizr Lite renderer is MIT). Forge emits the
DSL and renders nothing itself, staying deterministic and lock-in-free —
the Structurizr CLI re-exports the same model to PlantUML, Mermaid, etc.

The deterministic / reasoned split (see
``docs/c4-architecture.md``): the *human* declares the System
Context (people, external systems), Containers, and which modules form
which Component — all in ``[tool.forge.c4]``. The *machine* (this CLI)
derives the Component-to-Component relationships from the import graph:
an edge ``A -> B`` is drawn whenever any module in component ``A`` imports
any module in component ``B``.

Scope: the Code level is intentionally skipped. Components are
distributed across containers by each component's ``container`` field
(defaulting to the first declared container), and import-graph edges are
drawn between components regardless of which containers they live in.
Modules matching no component prefix are reported as a coverage warning,
never silently dropped.

Usage::

    forge-gen-c4                    # write Structurizr DSL
    forge-gen-c4 --format html      # write offline HTML view
    forge-gen-c4 --format pdf       # write a vector PDF (headless browser)
    forge-gen-c4 --format svg       # write one vector SVG per view (headless browser)
    forge-gen-c4 --format mermaid    # write raw Mermaid to stdout
    forge-gen-c4 --check            # verify committed artifact is in sync
    forge-gen-c4 --output -         # write to stdout

The ``--format html`` output is self-contained and offline: it renders the
model via Mermaid, referencing a vendored ``mermaid.min.js`` (MIT) sidecar
written next to the HTML — no Docker, Java, Graphviz, or network needed. The
``pdf`` and ``svg`` formats reuse that same offline page, driving an
already-installed headless Chromium-family browser (no new dependency): ``pdf``
via ``--print-to-pdf``, ``svg`` by serializing each view's rendered ``<svg>``.

Exit Codes:
    0: The artifact was written (or printed), or it is in sync (``--check``).
    1: ``--check`` detected drift, or ``[tool.forge.c4]`` is missing/empty.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field, fields, replace
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from forge.audit.common import Scope, under_module_prefix
from forge.audit.deps import build_module_graphs
from forge.config import resolve_model_section, resolve_tool_roots
from forge.gen_common import check_doc_drift, replace_region
from forge.git_utils import configure_cli_logging, repo_root
from forge.import_graph import transitive_closure
from forge.run_context import progress_logger


if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Protocol

    class _Grouped(Protocol):
        """Protocol for elements that can be banded by ``_banded_lines``.

        Any element passed to ``_banded_lines`` must have a ``group`` attribute
        that is a string (empty string = ungrouped).
        """

        @property
        def group(self) -> str:
            """Band name; empty string for ungrouped elements."""
            ...


configure_cli_logging()
logger = logging.getLogger(__name__)


DEFAULT_OUTPUT = "docs/architecture.dsl"
DEFAULT_HTML_OUTPUT = "docs/architecture.html"
DEFAULT_PDF_OUTPUT = "docs/architecture.pdf"
# Base path for `--format svg`; one file per view is written next to it as
# `<stem>.<view-slug>.svg` (SVG is inherently one-file-per-view, unlike the
# single-file PDF).
DEFAULT_SVG_OUTPUT = "docs/architecture.svg"
REGEN_CMD = "forge-gen-c4"
# Headless-browser print-to-PDF backend. Mermaid is a JS library, so a
# browser engine must execute it to produce a vector PDF; forge reuses the same
# offline HTML the `html` format emits, then drives an already-installed Chrome/
# Chromium/Edge/Brave with --headless --print-to-pdf. No new dependency, no
# network: the page and its sidecars are written to a temp dir and loaded over
# file://. FORGE_C4_BROWSER overrides the auto-detected executable.
_BROWSER_ENV = "FORGE_C4_BROWSER"
# macOS app-bundle binaries, tried before PATH commands.
_BROWSER_APP_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)
# Linux/Windows PATH command names for the same Chromium-family browsers.
_BROWSER_COMMANDS = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "brave-browser",
    "chrome",
)
# Shared by both headless-browser backends (PDF print + SVG dump). Mermaid's
# async render needs wall-clock to settle before the DOM is captured; Chrome's
# virtual-time budget (ms) advances time deterministically until it does.
# Generous so large models complete.
_HEADLESS_VIRTUAL_TIME_BUDGET_MS = 15000
# Hard ceiling (seconds) on a headless run so a wedged browser can't hang a
# commit or CI run.
_HEADLESS_TIMEOUT_S = 120
# Large headless viewport so a wide diagram lays out + measures at full size
# (Chrome's ~800px default would cram it and mis-measure the bounds).
_HEADLESS_WINDOW_SIZE = "5000,5000"
# PDF concatenation tools tried (in order) to stitch the per-view single-page
# PDFs (each tightly sized to its diagram) into one file. Optional: absent →
# forge falls back to a single-document print (fixed pages) so `--format pdf`
# still works, just without the tight per-view sizing.
_PDF_MERGERS = ("pdfunite", "qpdf")
# Portrait (short_edge_mm, long_edge_mm) for the supported `pdf_page_size` keys
# (uppercased on lookup). Landscape swaps the pair. Unknown sizes fall back to A4.
_PAGE_SIZES_MM = {
    "A4": (210, 297),
    "A3": (297, 420),
    "A5": (148, 210),
    "LETTER": (216, 279),
    "LEGAL": (216, 356),
    "TABLOID": (279, 432),
}
# CSS px per millimetre at the 96-dpi reference resolution browsers print at.
_PX_PER_MM = 96 / 25.4
# Vertical px the per-page view title + its gap consume, reserved out of the
# printable height so the fit-to-page scale leaves room for the heading.
_PDF_TITLE_RESERVE_PX = 34
# Vendored Mermaid UMD bundle (MIT), shipped as forge package data. The HTML
# output references it by relative path so the diagram renders fully offline
# with no external tool — see docs/c4-architecture.md.
MERMAID_JS_NAME = "mermaid.min.js"
# Pre-bundled (esbuild IIFE) mermaid v11 ELK layout loader — a classic-script
# global, so it loads from file:// (the ESM build's dynamic import() does not).
# ELK lays out the Container view's cross-cluster edges cleanly where dagre
# tangles them; the HTML registers it and falls back to dagre if absent.
MERMAID_ELK_JS_NAME = "mermaid-layout-elk.iife.min.js"
# Edge-source modes for which relationships render. Declared [[relationship]]
# edges always render (explicit authorship); the mode gates only the
# import-derived edges: "imports"/"both" include them, "declared" excludes them.
_EDGE_MODES = ("imports", "declared", "both")
# Global Mermaid/DSL graph direction. "LR" (left-to-right) is the default and
# keeps the byte-identical baseline; "TB" lays the diagram out top-to-bottom.
_DIRECTIONS = ("LR", "TB")
# HTML/PDF layout engines forge supports. Only hierarchy-aware, cluster-correct
# engines are allowed: the layered ELK layout ("elk"/"elk.layered") and dagre
# preserve C4's subgraph containment (system boundary, Actors band, group bands)
# and route every edge. The non-hierarchical force layouts ("elk.stress",
# "elk.force", "elk.radial") silently drop cross-cluster edges and overlap nodes
# on any multi-cluster view, so they are rejected rather than shipped as a
# footgun. See docs/c4-architecture.md.
_LAYOUTS = ("elk", "elk.layered", "dagre")

# Generic type parameter for _banded_lines, bound to elements with a group attribute.
_T = TypeVar("_T", bound="_Grouped")


def _resolve_direction(value: str) -> str:
    """Validate a graph-direction string, failing loudly on an unknown value.

    Args:
        value: Candidate direction from the config.

    Returns:
        *value* unchanged when it is a recognized direction.

    Raises:
        ValueError: When *value* is not one of :data:`_DIRECTIONS`.
    """
    if value not in _DIRECTIONS:
        msg = f"unknown direction {value!r}; expected one of {_DIRECTIONS}"
        raise ValueError(msg)
    return value


def _resolve_layout(value: str) -> str:
    """Validate the HTML/PDF layout engine, rejecting the broken organic ones.

    Only the hierarchy-aware engines in :data:`_LAYOUTS` are accepted. The
    force-based ELK layouts (``elk.stress`` / ``elk.force`` / ``elk.radial``) are
    rejected loudly: Mermaid's ELK integration does not preserve subgraph
    containment or route edges through them, so a clustered C4 diagram silently
    loses cross-cluster edges and overlaps nodes — a footgun, not a valid choice.

    Args:
        value: Candidate ``[tool.forge.c4.render].layout`` value.

    Returns:
        *value* unchanged when it is a supported engine.

    Raises:
        ValueError: When *value* is not one of :data:`_LAYOUTS` (the organic
            engines get a message naming why they are unsupported).
    """
    if value in _LAYOUTS:
        return value
    if value.startswith("elk."):
        msg = (
            f"layout {value!r} is unsupported: the non-layered ELK engines "
            "(elk.stress / elk.force / elk.radial) are non-hierarchical and drop "
            "edges + overlap nodes on multi-cluster C4 views. Use one of "
            f"{_LAYOUTS}."
        )
        raise ValueError(msg)
    msg = f"unknown layout {value!r}; expected one of {_LAYOUTS}"
    raise ValueError(msg)


def _includes_derived(mode: str) -> bool:
    """Return whether *mode* includes the import-derived edges.

    Args:
        mode: A validated edge mode from :data:`_EDGE_MODES`.

    Returns:
        True for ``"imports"`` / ``"both"``; False for ``"declared"`` (which
        renders only the human-declared edges).
    """
    return mode != "declared"


def _resolve_edge_mode(value: str) -> str:
    """Validate an edge-mode string, failing loudly on an unknown value.

    Args:
        value: Candidate mode from the config.

    Returns:
        *value* unchanged when it is a recognized mode.

    Raises:
        ValueError: When *value* is not one of :data:`_EDGE_MODES`.
    """
    if value not in _EDGE_MODES:
        msg = f"unknown edges mode {value!r}; expected one of {_EDGE_MODES}"
        raise ValueError(msg)
    return value


@dataclass(frozen=True)
class Person:
    """A C4 actor — someone who uses the system (System Context level).

    Attributes:
        name: Display name (e.g. ``"Forge developer"``).
        description: One-line role description.
        uses: Label for this person's relationship to the system.
        container: Display name of a specific container this person targets
            in the Container view. Empty string anchors the person to the
            system boundary instead (back-compat default).
        active: When False (or *hidden* True), the element and its dangling
            edges are omitted from every generated output (default: shown).
        hidden: Alternative spelling of ``active`` — an element is shown only
            when ``active`` is true AND ``hidden`` is false, so either
            ``hidden = true`` or ``active = false`` hides it.
        tags: Labels for bulk include/exclude-by-tag view slimming; each a
            single ``[A-Za-z0-9_-]`` token.
    """

    name: str
    description: str
    uses: str
    container: str = ""
    active: bool = True
    hidden: bool = False
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class External:
    """An external software system the system depends on.

    Attributes:
        name: Display name (e.g. ``"GitHub"``).
        description: One-line description.
        relationship: Label for the system → external relationship.
        active: When False (or *hidden* True), the element and its dangling
            edges are omitted from every generated output (default: shown).
        hidden: Alternative spelling of ``active`` — an element is shown only
            when ``active`` is true AND ``hidden`` is false, so either
            ``hidden = true`` or ``active = false`` hides it.
        tags: Labels for bulk include/exclude-by-tag view slimming; each a
            single ``[A-Za-z0-9_-]`` token.
        group: Optional band name; elements sharing a ``group`` cluster into one
            labelled band in the Container view (empty = ungrouped).
        owned: True for **infrastructure the team owns and operates** (a DB /
            compute / storage / runtime) rather than a third-party system.
            C4's external test is ownership, so owned infra doesn't belong in the
            third-party lane: ``owned = true`` gets the reserved ``infrastructure``
            tag (a distinct palette colour) and, when ungrouped, defaults to an
            "Our infrastructure" band — separating it visually from real
            externals. Relationships are unaffected; default ``False`` is
            byte-identical.
    """

    name: str
    description: str
    relationship: str
    active: bool = True
    hidden: bool = False
    tags: tuple[str, ...] = ()
    group: str = ""
    owned: bool = False


@dataclass(frozen=True)
class Container:
    """A deployable unit inside the system (Container level).

    Attributes:
        name: Display name (e.g. ``"forge-scripts"``).
        technology: Technology tag (e.g. ``"Python pip package"``).
        description: One-line description.
        active: When False (or *hidden* True), the container, the components it
            owns, and their dangling edges are omitted from every output
            (default: shown).
        hidden: Alternative spelling of ``active`` — an element is shown only
            when ``active`` is true AND ``hidden`` is false, so either
            ``hidden = true`` or ``active = false`` hides it.
        tags: Labels for bulk include/exclude-by-tag view slimming; each a
            single ``[A-Za-z0-9_-]`` token.
        group: Optional band name; elements sharing a ``group`` cluster into one
            labelled band in the Container view (empty = ungrouped).
    """

    name: str
    technology: str
    description: str
    active: bool = True
    hidden: bool = False
    tags: tuple[str, ...] = ()
    group: str = ""


@dataclass(frozen=True)
class Component:
    """A named component and the module prefixes that constitute it.

    Attributes:
        name: Display name (e.g. ``"Audit suite"``).
        prefixes: Dotted module prefixes whose modules belong here.
        description: One-line description of the component's responsibility
            (C4 wants every box to carry meaning). Empty when unspecified.
        technology: Technology tag shown in the box (e.g. ``"Python"``).
            Empty when unspecified.
        container: Display name of the owning container. Empty string means
            "attach to the first declared container" (back-compat default).
        active: When False (or *hidden* True), the component and its dangling
            edges are omitted from every generated output (default: shown).
        hidden: Alternative spelling of ``active`` — an element is shown only
            when ``active`` is true AND ``hidden`` is false, so either
            ``hidden = true`` or ``active = false`` hides it.
        tags: Labels for bulk include/exclude-by-tag view slimming; each a
            single ``[A-Za-z0-9_-]`` token.
    """

    name: str
    prefixes: tuple[str, ...]
    description: str = ""
    technology: str = ""
    container: str = ""
    active: bool = True
    hidden: bool = False
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relationship:
    """A human-declared relationship between two model elements.

    Captures runtime/subprocess "uses" edges that the import graph cannot
    see — e.g. the pre-commit dispatcher shelling out to each verifier.

    Attributes:
        source: Source element display name.
        destination: Destination element display name.
        description: Relationship label.
        required: When True, the edge is a contract rather than a drawing:
            ``forge-gen-c4 --check`` fails unless the source component's
            modules reach the destination component's in the import graph.
            Because it is answered from imports, it is meaningless on the
            runtime and subprocess edges above, and both endpoints must be
            components — the check rejects anything else at model load.
    """

    source: str
    destination: str
    description: str
    required: bool = False


@dataclass(frozen=True)
class RenderConfig:
    """Consumer-tunable knobs for the offline HTML view (``[tool.forge.c4.render]``).

    Each field maps to a key the generated page feeds into
    ``mermaid.initialize(...)`` — see :func:`_mermaid_init_options` for the
    key→Mermaid-scope mapping. The consumer-facing reference for these keys
    (default, mapping and prose) is generated from
    :data:`forge.forge_config.CONFIG_KEYS`, so a new field here needs its
    registry entry there; ``tests/test_gen_config_doc.py`` fails until it
    has one. Defaults reproduce forge's shipped look (ELK
    layout tuning plus the label-wrap fix), so an absent section renders the
    bug-fixed default with no configuration. Pass-through fields default to a
    sentinel (``None`` / ``""`` / empty) that omits the key, leaving Mermaid's
    own default untouched rather than pinning it.

    Attributes:
        wrapping_width: ``flowchart.wrappingWidth`` — px width Mermaid wraps a
            label at. Descriptions arrive pre-wrapped
            (:data:`_LABEL_WRAP_CHARS`), so this only catches lines still wider.
        html_labels: ``htmlLabels`` — render labels as HTML; ``None`` omits the
            key. Set ``False`` to avoid a Firefox rendering bug where certain
            nodes show empty labels.
        font_family: ``fontFamily`` — empty omits (keeps Mermaid's stack).
        font_size: ``fontSize`` — ``None`` omits.
        node_spacing: ``flowchart.nodeSpacing`` — ``None`` omits.
        rank_spacing: ``flowchart.rankSpacing`` — ``None`` omits.
        padding: ``flowchart.padding`` — ``None`` omits.
        diagram_padding: ``flowchart.diagramPadding`` — ``None`` omits.
        custom_css: ``themeCSS`` — raw-CSS escape hatch; empty omits.
        layout: top-level ``layout`` — one of :data:`_LAYOUTS`: ``"elk"`` (=
            ``elk.layered``, the default) or ``"dagre"``. Both are hierarchy-aware
            and keep C4's clusters (system boundary, Actors band, group bands)
            separated with every edge routed. The organic ELK engines
            (``elk.stress`` / ``elk.force`` / ``elk.radial``) are **rejected** at
            config-load: they are non-hierarchical and silently drop cross-cluster
            edges + overlap nodes. ``elk`` attempts the vendored ELK loader with a
            dagre fallback.
        node_placement_strategy: ``elk.nodePlacementStrategy``.
        force_node_model_order: ``elk.forceNodeModelOrder``.
        merge_edges: ``elk.mergeEdges``.
        consider_model_order: ``elk.considerModelOrder`` — empty omits.
        cycle_breaking_strategy: ``elk.cycleBreakingStrategy`` — empty omits.
        elk_node_spacing: ELK within-layer node gap (``spacing.nodeNode``) — the
            ELK counterpart of ``node_spacing`` (which reaches dagre only). The
            vendored ELK bundle hardcodes spacing unless this is set; ``None``
            omits, leaving the bundle default.
        elk_layer_spacing: ELK between-layer gap
            (``elk.layered.spacing.nodeNodeBetweenLayers``) — the ELK counterpart
            of ``rank_spacing``. ``None`` omits.
        elk_base_value: ELK master spacing (``spacing.baseValue``) all unset
            per-pair spacings derive from — raises every gap proportionally.
            ``None`` omits (bundle keeps its 35/30 defaults).
        theme: ``theme`` — must be ``base`` for ``theme_colors`` to apply.
        theme_colors: ``themeVariables`` (hex values) — applied only when
            ``theme == "base"``; empty omits.
        pdf_page_size: fixed-page size for ``pdf_fit = "contain"`` / ``"width"``
            — ``"A4"`` / ``"A3"`` / ``"Letter"`` / ``"Legal"`` (unknown → A4).
            Ignored by the default ``"auto"``, which sizes each page to its
            diagram.
        pdf_orientation: ``"landscape"`` (default) or ``"portrait"`` — fixed-page
            modes only (``"auto"`` follows each diagram's own shape).
        pdf_fit: ``"auto"`` (default) prints **each view to its own tight page**
            sized exactly to that diagram (no letterbox, no title/diagram break
            desync, no trailing sheet) — one page per view. This renders each view
            separately and concatenates with ``pdfunite`` / ``qpdf``; if neither is
            installed it falls back to a single-document print (all views in one
            browser pass via the full tabbed HTML). ``"contain"`` scales every
            diagram to fit one **fixed** page (uniform pages, may letterbox);
            ``"width"`` fits a fixed page's width only.
        pdf_margin: page margin in millimetres (default 10).
        include_tags: when non-empty, the rendered **HTML/PDF views** keep only
            elements carrying at least one of these tags. The DSL, the README
            Mermaid block, and ``--format mermaid`` are canonical and unaffected.
        exclude_tags: the rendered **HTML/PDF views** drop elements carrying any
            of these tags (applied after ``include_tags``). The DSL / README /
            ``--format mermaid`` are unaffected.
        route_views: names of components to generate a per-route sub-view for.
            Each adds one extra HTML/PDF tab scoped to that component and the
            components one edge hop away — isolating a single relationship path
            out of a dense Container view. Empty (default) adds no tab, so the
            canonical view set is unchanged. A name matching no connected
            component warns and is skipped.
    """

    wrapping_width: int = 220
    html_labels: bool | None = None
    font_family: str = ""
    font_size: int | None = None
    node_spacing: int | None = None
    rank_spacing: int | None = None
    padding: int | None = None
    diagram_padding: int | None = None
    custom_css: str = ""
    layout: str = "elk"
    node_placement_strategy: str = "NETWORK_SIMPLEX"
    force_node_model_order: bool = True
    merge_edges: bool = False
    consider_model_order: str = ""
    cycle_breaking_strategy: str = ""
    elk_node_spacing: int | None = None
    elk_layer_spacing: int | None = None
    elk_base_value: int | None = None
    theme: str = "neutral"
    theme_colors: dict[str, str] = field(default_factory=dict)
    pdf_page_size: str = "A4"
    pdf_orientation: str = "landscape"
    pdf_fit: str = "auto"
    pdf_margin: float = 10
    include_tags: tuple[str, ...] = ()
    exclude_tags: tuple[str, ...] = ()
    route_views: tuple[str, ...] = ()


@dataclass(frozen=True)
class C4Config:
    """The human-authored ``[tool.forge.c4]`` model skeleton.

    Attributes:
        system: System name (System Context level).
        description: One-line system description.
        output: Repo-relative path for the emitted DSL.
        system_technology: Technology label for the System-Context box; empty
            keeps the C4 default ``"Software System"`` (byte-identical output).
        persons: External actors.
        externals: External software systems.
        containers: Deployable units. Each component attaches to the
            container its ``container`` field names, or the first declared
            container when that field is empty.
        components: Named components with their module prefixes.
        relationships: Human-declared component edges (runtime/subprocess
            "uses" the import graph cannot derive).
        readme: Repo-relative path to a README that carries the managed
            Mermaid C4 block; empty string when not configured.
        edges: Global edge-source mode (:data:`_EDGE_MODES`) — whether
            import-derived edges render. Declared edges always render.
        container_edges: Per-view override of ``edges`` for the Container
            view; empty string inherits ``edges``.
        component_edges: Per-view override of ``edges`` for the Component
            views; empty string inherits ``edges``.
        direction: Global graph layout direction (:data:`_DIRECTIONS`) —
            ``"LR"`` (left-to-right, default) or ``"TB"`` (top-to-bottom).
        render: Offline-HTML rendering knobs from ``[tool.forge.c4.render]``;
            defaults reproduce the shipped look (see :class:`RenderConfig`).
        strict_coverage: When ``True``, ``forge-gen-c4 --check`` fails on any
            unmapped module or any declared component prefix matching zero
            real modules — turning the component table into an "every module
            accounted for" gate. Default ``False`` keeps the warn-only
            behaviour (a non-exhaustive map stays valid).
    """

    system: str
    description: str
    output: str
    system_technology: str = ""
    persons: tuple[Person, ...] = ()
    externals: tuple[External, ...] = ()
    containers: tuple[Container, ...] = ()
    components: tuple[Component, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    readme: str = ""
    edges: str = "imports"
    container_edges: str = ""
    component_edges: str = ""
    direction: str = "LR"
    render: RenderConfig = field(default_factory=RenderConfig)
    strict_coverage: bool = False


@dataclass(frozen=True)
class _IdMaps:
    """Maps display names to unique DSL-safe identifiers.

    Attributes:
        sys_id: Identifier for the in-scope software system.
        person_ids: Person name → DSL identifier.
        external_ids: External-system name → DSL identifier.
        container_ids: Container name → DSL identifier.
        component_ids: Component name → DSL identifier.
    """

    sys_id: str
    person_ids: dict[str, str]
    external_ids: dict[str, str]
    container_ids: dict[str, str]
    component_ids: dict[str, str]


@dataclass
class _IdAllocator:
    """Allocates unique, DSL-safe identifiers from display names.

    Attributes:
        used: Identifiers already handed out, for collision suffixing.
    """

    used: set[str] = field(default_factory=set)

    def allocate(self, name: str, fallback: str) -> str:
        """Return a unique identifier derived from *name*.

        Args:
            name: Display name to slugify.
            fallback: Stem used when *name* slugifies to empty.

        Returns:
            A unique ``[a-z0-9_]`` identifier not starting with a digit.
        """
        stem = _slug(name) or fallback
        candidate = stem
        suffix = 2
        while candidate in self.used:
            candidate = f"{stem}_{suffix}"
            suffix += 1
        self.used.add(candidate)
        return candidate


def _safe_out_path(root: Path, relpath: str) -> Path:
    """Resolve *relpath* under *root*, rejecting paths that escape the repo.

    Args:
        root: Repository root directory.
        relpath: Repository-relative path (may be relative or absolute).

    Returns:
        Absolute path inside the repository.

    Raises:
        ValueError: When the resolved path escapes the repository root.
    """
    candidate = (root / relpath).resolve()
    if not candidate.is_relative_to(root.resolve()):
        msg = f"output path {relpath!r} escapes the repository root"
        raise ValueError(msg)
    return candidate


def _slug(name: str) -> str:
    """Slugify *name* into a DSL-safe identifier fragment.

    Args:
        name: Arbitrary display name.

    Returns:
        Lowercased ``[a-z0-9_]`` string with a leading letter guaranteed
        (an ``x`` is prefixed when the slug would start with a digit), or
        an empty string when *name* has no alphanumeric content.
    """
    out = "".join(ch if ch.isalnum() else "_" for ch in name.lower())
    out = "_".join(part for part in out.split("_") if part)
    if out and out[0].isdigit():
        out = f"x{out}"
    return out


def _q(text: str) -> str:
    """Quote *text* as a Structurizr DSL string literal.

    Args:
        text: Raw text that may contain double quotes.

    Returns:
        The text wrapped in double quotes with inner quotes escaped.
    """
    return '"' + text.replace('"', '\\"') + '"'


def _coerce_list(raw: object) -> list[dict]:
    """Return *raw* as a list of dicts, tolerating a single table.

    Args:
        raw: A value from the parsed TOML (list, dict, or missing).

    Returns:
        A list of dict entries; ``[]`` when *raw* is absent or malformed.
    """
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        return [raw]
    return []


# A tag becomes a Mermaid ``class`` statement and a CSS class name, so it has
# to be one token: anything else either malforms the statement or silently
# styles nothing.
_TAG_RE = re.compile(r"[A-Za-z0-9_-]+")


# A tag becomes the last token of a ``class <id> <tag>`` statement, so a tag
# equal to a statement keyword makes Mermaid fail to parse the whole view: it
# draws its error graphic instead of the diagram. The SVG export notices and
# logs one warning while writing one fewer file; the committed Mermaid block
# gets the broken statement written in, where `--check` compares text and so
# stays green and a reader meets the error in place of the picture. Each word
# here was verified to lose a view by rendering; the collision is
# case-sensitive, so ``End`` and ``CLASS`` are fine and this set matches
# exactly.
_MERMAID_STATEMENT_KEYWORDS = frozenset(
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


def _validated_tags(entry: dict) -> tuple[str, ...]:
    """Return *entry*'s tags, refusing any that cannot be a CSS class.

    Validated at load because the failure is silent downstream: a bad tag
    renders a malformed diagram with no error, and ``--check`` stays green.
    ``fullmatch``, so a trailing newline is refused too.

    Args:
        entry: One element's TOML table.

    Returns:
        The declared tags, in order; empty when none are declared.

    Raises:
        ValueError: When a tag equals a Mermaid statement keyword, or is not
            a single ``[A-Za-z0-9_-]`` token. Such a tag reaches the generated
            diagram as a broken ``class`` statement, and the drift check
            cannot catch it because the committed copy carries the same break.
    """
    raw = entry.get("tags", [])
    if not isinstance(raw, list):
        return ()
    tags = tuple(t for t in raw if isinstance(t, str))
    reserved = [t for t in tags if t in _MERMAID_STATEMENT_KEYWORDS]
    if reserved:
        msg = (
            f"element {entry.get('name', '?')!r} declares tag(s) "
            f"{', '.join(repr(t) for t in reserved)}, which Mermaid reads as a "
            "statement keyword: Mermaid cannot parse the view and draws an "
            "error in place of the diagram. Rename the tag — capitalising it "
            "is enough, since the collision is case-sensitive."
        )
        raise ValueError(msg)
    bad = [t for t in tags if not _TAG_RE.fullmatch(t)]
    if bad:
        msg = (
            f"element {entry.get('name', '?')!r} declares tag(s) "
            f"{', '.join(repr(t) for t in bad)}, which cannot be a CSS class: "
            "a tag must be letters, digits, hyphen or underscore, with no "
            "spaces. It is emitted as a Mermaid `class` statement, so a tag "
            "like this corrupts the diagram instead of styling it."
        )
        raise ValueError(msg)
    return tags


def _visibility_fields(entry: dict) -> dict:
    """Extract the shared ``active`` / ``hidden`` / ``tags`` flags.

    Every element kind takes these three. The ``group`` band is not among
    them: only containers and externals are banded, and they add it through
    :func:`_bandable_fields`, while the kinds that are never banded refuse it
    through :func:`_reject_group`.

    Args:
        entry: One element's TOML table.

    Returns:
        Keyword args (``active``, ``hidden``, ``tags``) for an element
        dataclass; defaults (shown, no tags) when the keys are absent. Only
        ``tags`` is validated; ``active`` and ``hidden`` are coerced to
        ``bool``.

    Raises:
        ValueError: Propagated from :func:`_validated_tags` when a declared
            tag is not a single token.
    """
    return {
        "active": bool(entry.get("active", True)),
        "hidden": bool(entry.get("hidden", False)),
        "tags": _validated_tags(entry),
    }


def _bandable_fields(entry: dict) -> dict:
    """Build the shared flags plus the band, for an element that is banded.

    Args:
        entry: One element's TOML table.

    Returns:
        Keyword args for a :class:`Container` or :class:`External`, which are
        the only kinds a renderer bands.
    """
    return {**_visibility_fields(entry), "group": str(entry.get("group", ""))}


def _reject_group(entry: dict, kind: str) -> None:
    """Refuse a band on an element no renderer bands.

    A ``group`` here would be stored and never read, so a model setting one
    would believe it has a band it does not. The hint differs per kind because
    the remedy does: a component sits in a container that *can* band, while
    every person is placed in one fixed band regardless.

    Args:
        entry: One element's TOML table.
        kind: The table name, for the error message.

    Raises:
        ValueError: When the table carries a non-empty ``group``.
    """
    if not entry.get("group"):
        return
    remedy = (
        "band the [[container]] it sits in instead"
        if kind == "[[component]]"
        else "every person is placed in the one fixed Actors band"
    )
    msg = (
        f"{kind} {entry.get('name', '?')!r} sets group="
        f"{entry.get('group')!r}, which is never rendered: banding applies to "
        f"[[container]] and [[external]] only. Drop the key — {remedy}."
    )
    raise ValueError(msg)


# Reserved tag + default band name applied to `owned = true` externals, so
# team-operated infrastructure gets a distinct palette colour (see
# _DEFAULT_TAG_PALETTE) and visual separation from real third-party systems
# instead of blending into the external lane.
_OWNED_INFRA_TAG = "infrastructure"
_OWNED_INFRA_GROUP = "Our infrastructure"


def _external_fields(entry: dict) -> dict:
    """Build the :class:`External` keyword args, applying ``owned`` semantics.

    Extends :func:`_visibility_fields` for externals: when ``owned = true``, the
    element is team-operated infrastructure, not a third party, so it gains the
    reserved ``infrastructure`` tag (distinct palette colour) and — if the author
    set no explicit ``group`` — an "Our infrastructure" band, keeping it out of
    the third-party lane. A ``False`` (default) / absent ``owned`` returns exactly
    the base visibility fields, so existing models are byte-identical.

    Args:
        entry: One ``[[external]]`` TOML table.

    Returns:
        Keyword args for :class:`External` (base visibility fields plus ``owned``,
        with ``tags`` / ``group`` adjusted when owned).
    """
    fields = _bandable_fields(entry)
    owned = bool(entry.get("owned", False))
    if owned:
        if _OWNED_INFRA_TAG not in fields["tags"]:
            fields["tags"] = (*fields["tags"], _OWNED_INFRA_TAG)
        if not fields["group"]:
            fields["group"] = _OWNED_INFRA_GROUP
    return {**fields, "owned": owned}


def _parse_components(section: dict) -> tuple[Component, ...]:
    """Parse components from rich ``[[component]]`` tables + the simple map.

    Two forms are accepted. The rich array-of-tables (``[[component]]`` with
    ``name``/``description``/``technology``/``modules``) carries the
    meaningful box content C4 wants. The shorthand ``[components]`` map
    (``"Name" = [prefixes]``) is a quick start where the description falls
    back to the module-prefix list. Rich entries win on name collision.

    Args:
        section: The model table.

    Returns:
        Components in declaration order: rich entries first, then map-only
        entries whose names no rich entry already claimed.
    """
    entries = _coerce_list(section.get("component"))
    for entry in entries:
        _reject_group(entry, "[[component]]")
    rich = [
        Component(
            c.get("name", "?"),
            tuple(c.get("modules", [])),
            c.get("description", ""),
            c.get("technology", ""),
            c.get("container", ""),
            **_visibility_fields(c),
        )
        for c in entries
    ]
    named = {c.name for c in rich}
    simple = [
        Component(name, tuple(prefixes))
        for name, prefixes in section.get("components", {}).items()
        if isinstance(prefixes, list) and name not in named
    ]
    return tuple(rich + simple)


def _validate_component_containers(
    components: tuple[Component, ...], containers: tuple[Container, ...]
) -> None:
    """Fail loudly on a duplicate container name or an undeclared reference.

    Args:
        components: Parsed components.
        containers: Declared containers.

    Raises:
        ValueError: When two containers share a name (which would silently
            merge in the name→id map and render a component into both), or
            when a component's non-empty ``container`` is not among the
            declared names. (An empty ``container`` is valid — it means the
            first declared container.)
    """
    seen: set[str] = set()
    for container in containers:
        if container.name in seen:
            msg = f"duplicate container name {container.name!r}"
            raise ValueError(msg)
        seen.add(container.name)
    declared = seen
    for comp in components:
        if comp.container and comp.container not in declared:
            names = ", ".join(sorted(declared)) or "(none)"
            msg = (
                f"component {comp.name!r} names unknown container "
                f"{comp.container!r}; declared containers: {names}"
            )
            raise ValueError(msg)


def _parse_render_config(section: dict) -> RenderConfig:
    """Build the HTML :class:`RenderConfig` from the model's ``render`` table.

    The ``[tool.forge.c4.render]`` keys are named identically to the
    :class:`RenderConfig` fields, so each matching key is passed straight through
    and the **dataclass field defaults are the single source of defaults** (no
    second copy to drift). Unknown keys are dropped (tolerant); a malformed
    (non-table) ``theme_colors`` is dropped so its ``{}`` default stands.

    Args:
        section: The resolved ``[tool.forge.c4]`` model table.

    Returns:
        A populated :class:`RenderConfig`; defaults when ``render`` is absent or
        not a table.
    """
    raw = section.get("render")
    if not isinstance(raw, dict):
        return RenderConfig()
    known = {f.name for f in fields(RenderConfig)}
    kwargs = {key: value for key, value in raw.items() if key in known}
    if not isinstance(kwargs.get("theme_colors"), dict):
        kwargs.pop("theme_colors", None)
    for list_key in ("include_tags", "exclude_tags", "route_views"):
        value = kwargs.get(list_key)
        if value is not None:
            kwargs[list_key] = (
                tuple(t for t in value if isinstance(t, str))
                if isinstance(value, list)
                else ()
            )
    if "layout" in kwargs:
        kwargs["layout"] = _resolve_layout(str(kwargs["layout"]))
    return RenderConfig(**kwargs)


def load_c4_config(root: Path) -> C4Config | None:
    """Load the C4 model skeleton for the repo.

    Reads the model table from an external ``c4.toml`` (preferred) with any
    inline ``[tool.forge.c4]`` keys overlaid on it, or from the inline table
    alone — see :func:`resolve_model_section`.

    Args:
        root: Repository root directory.

    Returns:
        A populated :class:`C4Config`, or ``None`` when C4 generation is
        not opted into or the model declares no ``system`` name.

    Raises:
        ValueError: When a component names a container that is not declared,
            or a ``required`` relationship names an endpoint that is not a
            declared component.
    """
    section = resolve_model_section(root)
    if not section or not section.get("system"):
        return None
    person_entries = _coerce_list(section.get("person"))
    for entry in person_entries:
        _reject_group(entry, "[[person]]")
    persons = tuple(
        Person(
            p.get("name", "?"),
            p.get("description", ""),
            p.get("uses", "uses"),
            p.get("container", ""),
            **_visibility_fields(p),
        )
        for p in person_entries
    )
    externals = tuple(
        External(
            e.get("name", "?"),
            e.get("description", ""),
            e.get("relationship", "uses"),
            **_external_fields(e),
        )
        for e in _coerce_list(section.get("external"))
    )
    containers = tuple(
        Container(
            c.get("name", "?"),
            c.get("technology", ""),
            c.get("description", ""),
            **_bandable_fields(c),
        )
        for c in _coerce_list(section.get("container"))
    )
    components = _parse_components(section)
    _validate_component_containers(components, containers)
    relationships = tuple(
        Relationship(
            r.get("source", "?"),
            r.get("destination", "?"),
            r.get("description", "uses"),
            required=bool(r.get("required", False)),
        )
        for r in _coerce_list(section.get("relationship"))
    )
    _validate_required_relationships(relationships, components)
    edges = _resolve_edge_mode(section.get("edges", "imports"))
    direction = _resolve_direction(section.get("direction", "LR"))
    return C4Config(
        system=section["system"],
        description=section.get("description", ""),
        output=section.get("output", DEFAULT_OUTPUT),
        system_technology=section.get("system_technology", ""),
        persons=persons,
        externals=externals,
        containers=containers,
        components=components,
        relationships=relationships,
        readme=section.get("readme", ""),
        edges=edges,
        container_edges=_resolve_edge_mode(section.get("container_edges", edges)),
        component_edges=_resolve_edge_mode(section.get("component_edges", edges)),
        direction=direction,
        render=_parse_render_config(section),
        strict_coverage=bool(section.get("strict_coverage", False)),
    )


def _validate_required_relationships(
    relationships: tuple[Relationship, ...],
    components: tuple[Component, ...],
) -> None:
    """Reject a ``required`` relationship the import graph cannot answer.

    A required edge is satisfied from module reachability, which exists only
    between components. Naming a person, container, external system or the
    system itself would make the assertion unanswerable, and a self-edge
    would make it vacuously true — both pass silently if not caught here,
    which is worse than a drawn edge going missing.

    Args:
        relationships: Declared relationships, already parsed.
        components: Declared components, supplying the legal endpoint names.

    Raises:
        ValueError: When a required relationship names an endpoint that is
            not a declared component, or names one component twice.
    """
    names = {comp.name for comp in components}
    for rel in relationships:
        if not rel.required:
            continue
        unknown = [end for end in (rel.source, rel.destination) if end not in names]
        if unknown:
            msg = (
                f"required relationship {rel.source!r} -> {rel.destination!r} "
                f"names {', '.join(repr(end) for end in unknown)}, which is not "
                "a declared [[component]]. Reachability is only defined between "
                "components, so drop `required` or name components."
            )
            raise ValueError(msg)
        if rel.source == rel.destination:
            msg = (
                f"required relationship names {rel.source!r} as both ends; a "
                "component always reaches itself, so the assertion is vacuous."
            )
            raise ValueError(msg)


def _visible_config(
    config: C4Config,
    edges: set[tuple[str, str]],
    *,
    include_tags: tuple[str, ...] = (),
    exclude_tags: tuple[str, ...] = (),
) -> tuple[C4Config, set[tuple[str, str]]]:
    """Drop deactivated / tag-filtered elements and their dangling edges.

    An element is shown when it is ``active`` and not ``hidden`` and survives the
    tag filter (``exclude_tags`` removes any match; a non-empty ``include_tags``
    keeps only matches). Deactivating a container also drops the components it
    owns (computed from the full model, so the default first-container ownership
    is stable). Declared relationships and import-derived edges that reference a
    removed element are pruned, so no view, the DSL, the README block, or the PDF
    shows a dangling edge. With nothing flagged and no tag filter the model's
    content is returned unchanged (fresh but equal tuples), keeping default
    output byte-identical.

    Args:
        config: The full authored model.
        edges: Import-derived component-to-component edges.
        include_tags: Keep only elements with at least one of these tags (when
            non-empty).
        exclude_tags: Drop elements carrying any of these tags.

    Returns:
        A ``(filtered config, filtered edges)`` pair.
    """
    inc, exc = set(include_tags), set(exclude_tags)

    def shown(elem: Person | External | Container | Component) -> bool:
        """Check if element is active, visible, and matches tag filters.

        Args:
            elem: The element to filter.

        Returns:
            True if the element passes all filters.
        """
        if not elem.active or elem.hidden:
            return False
        etags = set(elem.tags)
        if exc and (etags & exc):
            return False
        return not (inc and not (etags & inc))

    persons = tuple(p for p in config.persons if shown(p))
    externals = tuple(e for e in config.externals if shown(e))
    containers = tuple(c for c in config.containers if shown(c))
    kept_containers = {c.name for c in containers}
    owner = _component_owner(config)
    components = tuple(
        c
        for c in config.components
        if shown(c) and owner.get(c.name) in kept_containers
    )
    kept_components = {c.name for c in components}
    kept_names = (
        {config.system}
        | {p.name for p in persons}
        | {e.name for e in externals}
        | kept_containers
        | kept_components
    )
    relationships = tuple(
        r
        for r in config.relationships
        if r.source in kept_names and r.destination in kept_names
    )
    visible_edges = {
        (src, dst)
        for src, dst in edges
        if src in kept_components and dst in kept_components
    }
    filtered = replace(
        config,
        persons=persons,
        externals=externals,
        containers=containers,
        components=components,
        relationships=relationships,
    )
    return filtered, visible_edges


def assign_components(
    modules: list[str],
    components: tuple[Component, ...],
) -> tuple[dict[str, str], list[str]]:
    """Map each module to a component by longest-prefix match.

    Args:
        modules: Dotted module names discovered in the import graph.
        components: Configured components with their prefixes.

    Returns:
        Tuple of (module → component name for matched modules, sorted list
        of unmatched module names).
    """
    pairs = sorted(
        ((prefix, comp.name) for comp in components for prefix in comp.prefixes),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    assigned: dict[str, str] = {}
    unmatched: list[str] = []
    for module in modules:
        match = next(
            (name for prefix, name in pairs if under_module_prefix(module, prefix)),
            None,
        )
        if match is None:
            unmatched.append(module)
        else:
            assigned[module] = match
    return assigned, sorted(unmatched)


def derive_component_edges(
    graph: dict[str, set[str]],
    assigned: dict[str, str],
) -> set[tuple[str, str]]:
    """Collapse module-level import edges to component-level edges.

    Args:
        graph: Module → imported-modules adjacency map.
        assigned: Module → component-name mapping.

    Returns:
        Set of ``(source-component, target-component)`` pairs, excluding
        self-edges and any edge touching an unassigned module.
    """
    edges: set[tuple[str, str]] = set()
    for src, targets in graph.items():
        src_comp = assigned.get(src)
        if src_comp is None:
            continue
        for target in targets:
            dst_comp = assigned.get(target)
            if dst_comp is not None and dst_comp != src_comp:
                edges.add((src_comp, dst_comp))
    return edges


def _resolve_endpoint(name: str, ids: _IdMaps, system: str) -> str | None:
    """Resolve a relationship endpoint name to its DSL/Mermaid identifier.

    An endpoint may name *any* declared element, not only a component. The id
    maps are consulted in precedence order — component, container, external,
    person — so a component wins a name collision; finally the in-scope system
    itself matches by name.

    Args:
        name: Endpoint display name from a ``[[relationship]]`` or a person's
            ``container`` target.
        ids: All identifier mappings for the view.
        system: The in-scope software system's display name.

    Returns:
        The matching element's identifier, or ``None`` when *name* names no
        declared element.
    """
    for mapping in (
        ids.component_ids,
        ids.container_ids,
        ids.external_ids,
        ids.person_ids,
    ):
        if name in mapping:
            return mapping[name]
    if name == system:
        return ids.sys_id
    return None


def _externals_with_declared_incoming(config: C4Config) -> set[str]:
    """Return external names that are the destination of a declared edge.

    The generic ``primary -> external`` ("uses") arrow is auto-emitted per
    external. In the flat single diagram every declared edge renders in the
    same picture, so when a ``[[relationship]]`` already targets that external
    the generic arrow would double the specific one; this set marks which
    externals to suppress it for. Per-view renderers that show only a subset of
    declared edges (the Container view) compute their own narrower suppression
    set instead — see :func:`_container_view_declared`.

    Args:
        config: The model skeleton.

    Returns:
        Display names of externals that appear as the ``destination`` of at
        least one declared relationship.
    """
    return {
        e.name
        for e in config.externals
        if any(r.destination == e.name for r in config.relationships)
    }


def _declared_edges(config: C4Config, ids: _IdMaps) -> list[tuple[str, str, str]]:
    """Resolve each declared relationship to a rendered ``(src, dst, label)``.

    Both endpoints are resolved against all element id maps via
    :func:`_resolve_endpoint`; an edge is produced only when both resolve to a
    rendered node (a falsy id — e.g. the system in a view with no system node —
    counts as unresolved). The unresolved-name case is already reported by
    :func:`_warn_unknown_relationships`.

    Args:
        config: The model skeleton.
        ids: The view's identifier mappings.

    Returns:
        ``(source id, destination id, description)`` triples in relationship-
        declaration order, skipping relationships whose endpoints don't both
        resolve.
    """
    out: list[tuple[str, str, str]] = []
    for r in config.relationships:
        src = _resolve_endpoint(r.source, ids, config.system)
        dst = _resolve_endpoint(r.destination, ids, config.system)
        if src and dst:
            out.append((src, dst, r.description))
    return out


def _person_node(target: str, ids: _IdMaps, *, fallback: str) -> str:
    """Resolve a person's relationship target to a rendered node id.

    A person points at the component or container named in their ``container``
    field; an empty or otherwise-typed field falls back to *fallback* (the
    system or its boundary, depending on the view). Components are tried before
    containers, mirroring :func:`_resolve_endpoint`'s precedence.

    Args:
        target: The person's ``container`` field — a component or container
            display name, or an empty string.
        ids: The view's identifier mappings.
        fallback: Node id to use when *target* is empty or names neither a
            component nor a container in this view.

    Returns:
        The resolved component / container node id, or *fallback*.
    """
    if target in ids.component_ids:
        return ids.component_ids[target]
    if target in ids.container_ids:
        return ids.container_ids[target]
    return fallback


def _warn_unknown_relationships(config: C4Config, ids: _IdMaps) -> None:
    """Warn for [[relationship]] endpoints naming no declared element.

    A relationship endpoint may name any declared element — a person,
    container, component, external system, or the system itself. Each endpoint
    that resolves against none of those is warned and its edge skipped at
    render time.

    Args:
        config: The C4 model skeleton.
        ids: All identifier mappings for the model.
    """
    for r in config.relationships:
        for name in (r.source, r.destination):
            if _resolve_endpoint(name, ids, config.system) is None:
                logger.warning(
                    "Declared relationship %r -> %r references unknown element "
                    "%r — edge skipped",
                    r.source,
                    r.destination,
                    name,
                )


def render_dsl(
    config: C4Config,
    edges: set[tuple[str, str]],
) -> str:
    """Render the full Structurizr DSL workspace text.

    Args:
        config: The human-authored model skeleton.
        edges: Derived component-to-component relationships.

    Returns:
        Deterministic multi-line DSL ending in a trailing newline.
    """
    alloc = _IdAllocator()
    sys_id = alloc.allocate(config.system, "system")
    person_ids = {p.name: alloc.allocate(p.name, "person") for p in config.persons}
    external_ids = {e.name: alloc.allocate(e.name, "system") for e in config.externals}
    container_ids = {
        c.name: alloc.allocate(c.name, "container") for c in config.containers
    }
    component_ids = {
        c.name: alloc.allocate(c.name, "component") for c in config.components
    }
    ids = _IdMaps(sys_id, person_ids, external_ids, container_ids, component_ids)
    _warn_unknown_relationships(config, ids)

    lines = [
        f"workspace {_q(config.system)} {_q(config.description)} {{",
        "",
        "    model {",
    ]
    lines += _render_model(config, ids)
    lines += _render_relationships(config, ids, edges)
    lines.append("    }")
    lines.append("")
    lines += _render_views(config, ids.sys_id, ids.container_ids)
    lines.append("}")
    return "\n".join(lines) + "\n"


def _render_model(config: C4Config, ids: _IdMaps) -> list[str]:
    """Render the ``model`` block's element declarations.

    Args:
        config: The model skeleton.
        ids: All DSL identifier mappings.

    Returns:
        Indented DSL lines declaring persons, the system with its
        containers and components, and external systems.
    """
    lines = [
        f"        {ids.person_ids[p.name]} = person {_q(p.name)} {_q(p.description)}"
        for p in config.persons
    ]
    lines.append(
        f"        {ids.sys_id} = softwareSystem {_q(config.system)} "
        f"{_q(config.description)} {{"
    )
    for idx, container in enumerate(config.containers):
        cid = ids.container_ids[container.name]
        lines.append(
            f"            {cid} = container {_q(container.name)} "
            f"{_q(container.description)} {_q(container.technology)} {{"
        )
        lines += [
            f"                {ids.component_ids[c.name]} = component "
            f"{_q(c.name)} {_q(_component_description(c))} {_q(c.technology)}"
            for c in _components_for_container(config, container, idx)
        ]
        lines.append("            }")
    lines.append("        }")
    lines += [
        f"        {ids.external_ids[e.name]} = softwareSystem {_q(e.name)} "
        f"{_q(e.description)}"
        for e in config.externals
    ]
    return lines


def _components_for_container(
    config: C4Config, container: Container, idx: int
) -> list[Component]:
    """Return the components owned by *container*, in declaration order.

    A component is owned by the container its ``container`` field names; an
    empty field means the first declared container. So with no ``container``
    keys anywhere, every component lands in the first container exactly as
    before — byte-identical output.

    Args:
        config: The model skeleton.
        container: The container being rendered.
        idx: The container's index in ``config.containers`` (``0`` is the
            default owner for components with no explicit ``container``).

    Returns:
        Components whose owning container is *container*, preserving
        ``config.components`` order.
    """
    return [
        c
        for c in config.components
        if c.container == container.name or (not c.container and idx == 0)
    ]


def _component_description(component: Component) -> str:
    """Return a component's box description for C4 rendering.

    Prefers the human-authored description; falls back to the module-prefix
    list so a shorthand ``[components]`` entry still labels its box.

    Args:
        component: The component to describe.

    Returns:
        The description, or a comma-joined prefix list when none was given.
    """
    return component.description or ", ".join(component.prefixes)


def _render_relationships(
    config: C4Config,
    ids: _IdMaps,
    edges: set[tuple[str, str]],
) -> list[str]:
    """Render the relationship statements of the ``model`` block.

    Args:
        config: The model skeleton.
        ids: All DSL identifier mappings.
        edges: Derived component-to-component relationships.

    Returns:
        Indented DSL relationship lines (person→component/container/system,
        system→external, then any declared edge whose endpoints both resolve,
        then derived component→component imports). The derived import edges are
        omitted when ``config.edges`` is ``"declared"``.
    """
    lines = ["", "        # relationships"]
    lines += [
        f"        {ids.person_ids[p.name]} -> "
        f"{_person_node(p.container, ids, fallback=ids.sys_id)} {_q(p.uses)}"
        for p in config.persons
    ]
    # The DSL is the full model, not a single view: the generic system ->
    # external arrow and any specific declared edge to that external coexist
    # here, and Structurizr scopes each to the views that render it. Emit the
    # generic for every external; per-view suppression is a Mermaid concern.
    lines += [
        f"        {ids.sys_id} -> {ids.external_ids[e.name]} {_q(e.relationship)}"
        for e in config.externals
    ]
    # Human-declared edges (runtime/subprocess "uses"). Each endpoint may name
    # any declared element — component, container, external, person, or the
    # system; only edges whose endpoints both resolve are emitted. Rendered
    # first; any derived import edge with the same (source, destination) is
    # suppressed so the diagram shows one arrow with the richer label.
    declared_pairs = {(r.source, r.destination) for r in config.relationships}
    lines += [
        f"        {src} -> {dst} {_q(desc)}"
        for src, dst, desc in _declared_edges(config, ids)
    ]
    if _includes_derived(config.edges):
        lines += [
            f"        {ids.component_ids[src]} -> "
            f"{ids.component_ids[dst]} {_q('imports')}"
            for src, dst in sorted(edges)
            if (src, dst) not in declared_pairs
        ]
    return lines


def _render_views(
    config: C4Config,
    sys_id: str,
    container_ids: dict[str, str],
) -> list[str]:
    """Render the ``views`` block.

    Args:
        config: The model skeleton.
        sys_id: Identifier for the in-scope software system.
        container_ids: Container name → DSL identifier.

    Returns:
        DSL lines for the systemContext, container, and one component view
        per declared container (each scoped to that container), plus the
        default theme.
    """
    layout = f"            autolayout {config.direction.lower()}"
    lines = [
        "    views {",
        f"        systemContext {sys_id} {_q('SystemContext')} {{",
        "            include *",
        layout,
        "        }",
        f"        container {sys_id} {_q('Containers')} {{",
        "            include *",
        layout,
        "        }",
    ]
    for container in config.containers:
        cid = container_ids[container.name]
        lines += [
            f"        component {cid} {_q(f'{container.name} Components')} {{",
            "            include *",
            layout,
            "        }",
        ]
    lines += ["        theme default", "    }"]
    return lines


@dataclass(frozen=True)
class BuiltModel:
    """Everything one model build produces, for every consumer of it.

    Attributes:
        config: The loaded model skeleton.
        edges: Derived component-to-component edges (one hop).
        unmatched: Sorted module names matching no component prefix.
        modules: Sorted full discovered-module list, backing the
            strict-coverage dead-prefix check.
        assigned: Module name → owning component display name.
        graph: Module-level import adjacency as the diagram is drawn, counting
            imports that exist only for type checkers.
        runtime_graph: The same adjacency with those type-only imports left
            out. A contract asserting that code is built on other code must
            not be satisfiable by an import erased at runtime, so the check
            answers over this graph while the drawing uses the one above.
    """

    config: C4Config
    edges: set[tuple[str, str]]
    unmatched: list[str]
    modules: list[str]
    assigned: dict[str, str]
    graph: dict[str, set[str]]
    runtime_graph: dict[str, set[str]]


def build_model(root: Path, roots: list[Path]) -> BuiltModel | None:
    """Assemble the C4 model: config, edges, module assignment and import graph.

    The shared seam behind every output format — it loads the human model
    skeleton and derives the component-to-component edges from the import
    graph, so the DSL and HTML renderers operate on identical inputs.

    Args:
        root: Repository root directory.
        roots: Source-root directories to scan for the import graph.

    Returns:
        The :class:`BuiltModel`, or ``None`` when C4 generation is not opted
        into.

    Raises:
        ValueError: When the config is invalid (propagated from
            :func:`load_c4_config`), e.g. a component naming an unknown
            container or a ``required`` relationship naming a non-component.
    """
    config = load_c4_config(root)
    if config is None:
        return None
    modules, graph, runtime_graph = build_module_graphs(Scope.FULL, roots)
    sorted_modules = sorted(modules)
    assigned, unmatched = assign_components(sorted_modules, config.components)
    edges = derive_component_edges(graph, assigned)
    return BuiltModel(
        config=config,
        edges=edges,
        unmatched=unmatched,
        modules=sorted_modules,
        assigned=assigned,
        graph=graph,
        runtime_graph=runtime_graph,
    )


def generate(root: Path, roots: list[Path]) -> tuple[str, list[str]] | None:
    """Build the DSL text and unmatched-module list for the repo.

    Args:
        root: Repository root directory.
        roots: Source-root directories to scan for the import graph.

    Returns:
        Tuple of (DSL text, sorted unmatched module names), or ``None``
        when ``[tool.forge.c4]`` is absent (the opt-in signal).
    """
    built = build_model(root, roots)
    if built is None:
        return None
    return render_dsl(built.config, built.edges), built.unmatched


def _m(text: str) -> str:
    """Escape label *text* for safe embedding in a Mermaid node label.

    The Mermaid block lives inside an HTML ``<pre>``, so the browser decodes
    HTML entities before Mermaid parses the text. Escaping ``&``/``<``/``>``
    keeps both layers happy. The two delimiters need Mermaid's own entities
    instead, since an HTML-escaped one would still close its label: ``"``
    becomes ``#quot;``, and a backtick — which would end a markdown-string
    label's fence — becomes ``#96;``. Both render as the literal character.

    Args:
        text: Raw label text (a name, description, or relationship phrase).

    Returns:
        HTML-entity-escaped text safe inside a quoted Mermaid label.
    """
    # ``quote=False`` leaves ``"`` alone, and a label is delimited by ``"`` —
    # so one in the text closes the label early and corrupts the diagram.
    # ``#quot;`` is Mermaid's own entity and renders as a literal quote.
    return html.escape(text, quote=False).replace('"', "#quot;").replace("`", "#96;")


def _external_node_line(
    node_id: str, ext: External, *, indent: str = "    ", markdown: bool = False
) -> str:
    """Render the flat ``[[...]]`` node line for one external system.

    Single source of truth for the external-node representation — the doubled
    bracket shape and the ``"External system"`` technology tag — shared by every
    view that draws externals as flat nodes (System Context, the flat renderer,
    Container, per-container Component peripherals).

    Args:
        node_id: The allocated Mermaid node id for the external.
        ext: The external system to render.
        indent: Leading whitespace for the view's nesting level.
        markdown: Forwarded to :func:`_mermaid_box` so HTML callers get
            markdown-string labels; the flat renderer keeps HTML-tag labels.

    Returns:
        A single Mermaid node-declaration line (no trailing newline).
    """
    box = _mermaid_box(ext.name, "External system", ext.description, markdown=markdown)
    return f'{indent}{node_id}[["{box}"]]'


def render_mermaid(config: C4Config, edges: set[tuple[str, str]]) -> str:
    """Render the model as a Mermaid flowchart (offline-renderable).

    A flowchart (``graph LR``) — not Mermaid's experimental C4 diagram type —
    is used deliberately: it is core, non-experimental, and bundled in the
    UMD build, so it renders reliably offline. The container becomes a
    subgraph, components become nodes, and persons/external systems sit
    outside it; the same human-declared + import-derived edges as the DSL.

    Args:
        config: The human-authored model skeleton.
        edges: Derived component-to-component relationships.

    Returns:
        Deterministic Mermaid source ending in a trailing newline.
    """
    alloc = _IdAllocator()
    person_ids = {p.name: alloc.allocate(p.name, "person") for p in config.persons}
    external_ids = {e.name: alloc.allocate(e.name, "ext") for e in config.externals}
    container_ids = {
        c.name: alloc.allocate(c.name, "container") for c in config.containers
    }
    component_ids = {
        c.name: alloc.allocate(c.name, "component") for c in config.components
    }

    lines = [f"graph {config.direction}"]
    lines += [
        f'    {person_ids[p.name]}(["{_mermaid_box(p.name, "Person", p.description)}"])'
        for p in config.persons
    ]
    lines += [_external_node_line(external_ids[e.name], e) for e in config.externals]
    for idx, container in enumerate(config.containers):
        lines.append(
            f'    subgraph {container_ids[container.name]}["{_m(container.name)}"]'
        )
        lines += [
            f'        {component_ids[c.name]}["'
            f'{_mermaid_box(c.name, c.technology, _component_description(c))}"]'
            for c in _components_for_container(config, container, idx)
        ]
        lines.append("    end")
    ids = {
        "person": person_ids,
        "external": external_ids,
        "container": container_ids,
        "component": component_ids,
    }
    lines += _mermaid_edges(config, ids, edges)
    lines += _tag_classdef_lines(config)
    lines += _tag_class_lines(config, ids)
    return "\n".join(lines) + "\n"


# Reference palette for the reserved kind/modifier tags — the colours the
# hand-authored agent-architecture doc uses, so both diagrams read the same.
# Emitted as ``classDef`` only for tags actually present, so a tagless model
# stays byte-identical; ``render.custom_css`` still overrides any of these.
_DEFAULT_TAG_PALETTE: dict[str, str] = {
    # kinds
    "person": "fill:#fef9c3,stroke:#ca8a04,color:#713f12",
    "agent": "fill:#ede9fe,stroke:#7c3aed,color:#4c1d95",
    "skill": "fill:#ffedd5,stroke:#ea580c,color:#7c2d12",
    "hook": "fill:#fee2e2,stroke:#dc2626,color:#7f1d1d",
    "cli": "fill:#dcfce7,stroke:#15803d,color:#14532d",
    "module": "fill:#ecfccb,stroke:#65a30d,color:#365314",
    "policy": "fill:#f1f5f9,stroke:#64748b,color:#334155",
    "container": "fill:#dbeafe,stroke:#2563eb,color:#1e3a8a",
    "component": "fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e",
    "external": "fill:#f3e8ff,stroke:#9333ea,color:#581c87",
    "infrastructure": "fill:#ccfbf1,stroke:#0d9488,color:#134e4a",
    # modifiers
    "reporter": "stroke-dasharray:5 3",
    "mutator": "stroke-width:3px",
    "orchestrator": "fill:#c7d2fe,stroke:#4338ca,color:#1e1b4b,stroke-width:2px",
}


def _palette_lines(
    config: C4Config,
    *,
    person_ids: dict[str, str] | None = None,
    external_ids: dict[str, str] | None = None,
    container_ids: dict[str, str] | None = None,
    component_ids: dict[str, str] | None = None,
) -> list[str]:
    """Emit the tag palette for whichever elements a view actually rendered.

    Each levelled view draws a subset, and :func:`_tag_class_lines` styles only
    the names it is given — so a view passes the maps it allocated and omits
    the kinds it never drew.

    Args:
        config: The model whose elements carry the tags.
        person_ids: Person name → node id, when the view drew persons.
        external_ids: External name → node id, when it drew externals.
        container_ids: Container name → node id, when it drew containers.
        component_ids: Component name → node id, when it drew components.

    Returns:
        The ``classDef`` palette followed by one ``class`` line per rendered
        tagged element; empty when nothing rendered is tagged.
    """
    ids = {
        "person": person_ids or {},
        "external": external_ids or {},
        "container": container_ids or {},
        "component": component_ids or {},
    }
    return _tag_classdef_lines(config) + _tag_class_lines(config, ids)


def _tag_classdef_lines(config: C4Config) -> list[str]:
    """Emit a ``classDef`` for each reserved tag the model actually uses.

    Pairs with :func:`_tag_class_lines`: the ``class`` assignments target a CSS
    class, and this defines that class's look from :data:`_DEFAULT_TAG_PALETTE`
    (the same colours as ``docs/agent-architecture.md``), so a tagged diagram is
    coloured out of the box on GitHub. Only reserved tags that appear are
    defined — an untagged model emits nothing (byte-identical) — and a repo's
    ``render.custom_css`` still overrides any class.

    Args:
        config: The model whose elements carry the tags.

    Returns:
        One ``classDef <tag> <style>`` line per reserved tag present, sorted;
        empty when nothing carries a reserved tag.
    """
    used: set[str] = set()
    for elements in (
        config.persons,
        config.externals,
        config.containers,
        config.components,
    ):
        for element in elements:
            used.update(element.tags)
    return [
        f"    classDef {tag} {_DEFAULT_TAG_PALETTE[tag]}"
        for tag in sorted(used)
        if tag in _DEFAULT_TAG_PALETTE
    ]


def _tag_class_lines(config: C4Config, ids: dict[str, dict[str, str]]) -> list[str]:
    """Emit Mermaid ``class`` assignments carrying each element's tags.

    The styling hook behind the C4 tag vocabulary (see
    ``docs/c4-architecture.md`` — *Element tag vocabulary*): every element that
    declares ``tags`` gets its node id assigned those tags as Mermaid CSS
    classes, so ``render.custom_css`` or a theme can target ``.agent`` etc. to
    tell an AI agent apart from a human ``person``. :func:`_tag_classdef_lines`
    supplies a reference palette for the reserved tags (overridable via
    ``custom_css``); a tagless model emits neither and stays byte-identical.

    Args:
        config: The model whose elements carry the tags.
        ids: The ``{kind: {name: node-id}}`` map the caller allocated; an
            element is styled only when its name is present here (so a view that
            renders a subset skips the rest).

    Returns:
        One ``class <id> <tag>`` line per (rendered element, tag) pair — a
        separate statement per tag so each is an independently targetable CSS
        class — in person → external → container → component order; empty when
        nothing is tagged.
    """
    lines: list[str] = []
    for elements, kind in (
        (config.persons, "person"),
        (config.externals, "external"),
        (config.containers, "container"),
        (config.components, "component"),
    ):
        id_map = ids.get(kind, {})
        # One `class <id> <tag>` line PER tag: Mermaid treats a comma-joined
        # `class a x,y` as a single literal class token `x,y`, so `.x` / `.y`
        # would never match. Repeated `class` statements accumulate, yielding
        # independently targetable CSS classes.
        lines.extend(
            f"    class {id_map[element.name]} {tag}"
            for element in elements
            if element.tags and element.name in id_map
            for tag in element.tags
        )
    return lines


# A description is one sentence, and a box as wide as that sentence makes a
# diagram nobody can read. Mermaid's own ``flowchart.wrappingWidth`` only wraps
# labels it lays out itself: a markdown-string label (the backtick form, which
# carries the bold name) is rendered by default as embedded HTML in a
# ``foreignObject``, so its wrapping depends on the viewer honouring inline CSS
# — and a viewer that does not shows one long line. Wrapping here instead puts
# the line breaks in the text, where every renderer and every viewer obeys
# them. Measured in characters, not pixels, because the text is what we own.
#
# The width is chosen by measurement over forge's own six views, not by eye: at
# 30 every view is narrower and the whole set shorter than at 34 or 40, because
# a wider wrap buys longer lines and then spends the gain on taller boxes. 26
# is narrower still (widest view 835px against 922) at the cost of ~3% total
# height, so the knob is worth re-measuring rather than guessing if it moves.
_LABEL_WRAP_CHARS = 30


def _wrapped_description(description: str) -> list[str]:
    """Split *description* into display lines short enough to read in a box.

    Wrapping runs on the raw text and escaping happens per line afterwards, so
    an entity never counts toward the width and can never be split across
    lines. Long words and hyphenated names (a path, a CLI flag, a dotted
    module) stay whole even when that overruns the width — breaking them would
    make the label wrong, not merely wide.

    Args:
        description: One-line description text, unescaped.

    Returns:
        The description as one or more lines; empty when *description* is
        empty.
    """
    if not description.strip():
        # textwrap returns [] for whitespace-only text, and the fallback below
        # would then put the raw string — a newline included — into the label.
        return []
    return textwrap.wrap(
        description,
        width=_LABEL_WRAP_CHARS,
        break_long_words=False,
        break_on_hyphens=False,
    ) or [description]


def _wrapped_edge(description: str) -> str:
    """Return a relationship label with its text wrapped for the diagram.

    Args:
        description: The relationship phrase, unescaped.

    Returns:
        The phrase escaped and joined with ``<br/>``; empty when there is no
        description.
    """
    return "<br/>".join(_m(line) for line in _wrapped_description(description))


def _mermaid_box(
    name: str, technology: str, description: str, *, markdown: bool = False
) -> str:
    """Build a multi-line Mermaid box label: bold name, technology, description.

    Two forms share one escaping primitive (:func:`_m`, which entity-escapes
    ``<``/``>``/``&`` so text like "code_health/<step>.log" survives both the
    Mermaid parse and :func:`render_html`'s ``<pre>`` re-escape):

    * **HTML tags** (``markdown=False``, the default) — ``<b>``/``<br/>`` are
      literal. This canonical form drops straight into a GitHub ```` ```mermaid
      ```` block and feeds the README managed block + ``--format mermaid``.
    * **Markdown string** (``markdown=True``) — a backtick-fenced label
      (``**name**`` + newline-separated lines), used only by the per-view HTML
      renderers. Mermaid renders it by default as embedded HTML, so its own
      ``flowchart.wrappingWidth`` governs the box only where the viewer honours
      the inline CSS; both forms therefore arrive pre-wrapped
      (:func:`_wrapped_description`).

    Args:
        name: Element display name (bolded).
        technology: Technology/type tag shown in brackets; omitted if empty.
        description: One-line description; omitted if empty.
        markdown: Emit a Mermaid markdown-string label instead of HTML tags.

    Returns:
        The label: a ``<br/>``-separated HTML-tag string, or a backtick-fenced
        newline-separated markdown string, both with entity-escaped text and
        the description already wrapped.
    """
    wrapped = [_m(line) for line in _wrapped_description(description)]
    if markdown:
        parts = [f"**{_m(name)}**"]
        if technology:
            parts.append(f"[{_m(technology)}]")
        parts.extend(wrapped)
        return "`" + "\n".join(parts) + "`"
    parts = [f"<b>{_m(name)}</b>"]
    if technology:
        parts.append(f"[{_m(technology)}]")
    parts.extend(wrapped)
    return "<br/>".join(parts)


def _mermaid_edges(
    config: C4Config,
    ids: dict[str, dict[str, str]],
    edges: set[tuple[str, str]],
) -> list[str]:
    """Render the Mermaid relationship lines.

    Args:
        config: The model skeleton.
        ids: Bundled ID mappings: person, external, container, and component
            name → node id.
        edges: Derived component-to-component relationships.

    Returns:
        Mermaid edge lines: person→container/component, container→external, and
        the declared (endpoints resolved against every element) + derived
        component edges (declared suppress duplicates). The derived edges are
        omitted when ``config.edges`` is ``"declared"``.
    """
    person_ids = ids["person"]
    external_ids = ids["external"]
    container_ids = ids["container"]
    component_ids = ids["component"]
    primary = container_ids[config.containers[0].name] if config.containers else None
    # The flat diagram has no system node, so sys_id is empty: a relationship
    # naming the system resolves to a falsy id and is skipped by _declared_edges.
    maps = _IdMaps("", person_ids, external_ids, container_ids, component_ids)
    lines: list[str] = []
    if primary is not None:
        lines += [
            f'    {person_ids[p.name]} -->|"{_wrapped_edge(p.uses)}"| '
            f"{_person_node(p.container, maps, fallback=primary)}"
            for p in config.persons
        ]
        declared_targets = _externals_with_declared_incoming(config)
        lines += [
            f'    {primary} -->|"{_wrapped_edge(e.relationship)}"| '
            f"{external_ids[e.name]}"
            for e in config.externals
            if e.name not in declared_targets
        ]
    declared = {(r.source, r.destination) for r in config.relationships}
    lines += [
        f'    {src} -->|"{_wrapped_edge(desc)}"| {dst}'
        for src, dst, desc in _declared_edges(config, maps)
    ]
    if _includes_derived(config.edges):
        lines += [
            f'    {component_ids[src]} -->|"imports"| {component_ids[dst]}'
            for src, dst in sorted(edges)
            if (src, dst) not in declared
        ]
    return lines


def _actors_subgraph(
    config: C4Config, person_ids: dict[str, str], alloc: _IdAllocator
) -> list[str]:
    """Wrap the person nodes in a top-level ``Actors`` subgraph block.

    Groups a view's actors into one labelled subgraph so they cluster
    visually instead of scattering across the canvas (per-view HTML only).
    The group id is allocated from the view's own allocator so it never
    collides with a person or container id.

    Args:
        config: The model skeleton.
        person_ids: Person name → node id for this view.
        alloc: The view's id allocator, extended in place with the group id.

    Returns:
        Mermaid lines for the actors subgraph, or ``[]`` when there are no
        persons. The person edge lines stay with their caller, outside this
        block.
    """
    if not config.persons:
        return []
    actors_id = alloc.allocate("Actors", "actors")
    lines = [f'    subgraph {actors_id}["Actors"]']
    lines += [
        f"        {person_ids[p.name]}"
        f'(["{_mermaid_box(p.name, "Person", p.description, markdown=True)}"])'
        for p in config.persons
    ]
    lines.append("    end")
    return lines


def _render_mermaid_system_context(config: C4Config) -> str:
    """Render the System Context view: persons, the system, external systems.

    The top C4 level — no containers, no components. Persons (stadium nodes)
    use the system (rounded node); the system relates out to external systems
    (subroutine nodes).

    Args:
        config: The human-authored model skeleton.

    Returns:
        Deterministic Mermaid source ending in a trailing newline.
    """
    alloc = _IdAllocator()
    person_ids = {p.name: alloc.allocate(p.name, "person") for p in config.persons}
    sys_id = alloc.allocate(config.system, "system")
    external_ids = {e.name: alloc.allocate(e.name, "ext") for e in config.externals}
    lines = [f"graph {config.direction}"]
    lines += _actors_subgraph(config, person_ids, alloc)
    box_label = _mermaid_box(
        config.system,
        config.system_technology or "Software System",
        config.description,
        markdown=True,
    )
    lines.append(f'    {sys_id}("{box_label}")')
    lines += [
        _external_node_line(external_ids[e.name], e, markdown=True)
        for e in config.externals
    ]
    lines += [
        f'    {person_ids[p.name]} -->|"{_wrapped_edge(p.uses)}"| {sys_id}'
        for p in config.persons
    ]
    # The System Context view renders no specific declared edges (no
    # container/component nodes exist here), so the generic system -> external
    # arrow is the only incoming edge an external can have — emit it for every
    # external, even a declared destination. Per-view suppression lives in the
    # views that actually render the specific edge (flat + Container).
    lines += [
        f'    {sys_id} -->|"{_wrapped_edge(e.relationship)}"| {external_ids[e.name]}'
        for e in config.externals
    ]
    lines += _palette_lines(config, person_ids=person_ids, external_ids=external_ids)
    return "\n".join(lines) + "\n"


def _component_owner(config: C4Config) -> dict[str, str]:
    """Map each component name to the display name of its owning container.

    A component is owned by the container its ``container`` field names, or the
    first declared container when that field is empty (see
    :func:`_components_for_container`).

    Args:
        config: The model skeleton.

    Returns:
        Component name → owning container name for every declared component.
    """
    owner: dict[str, str] = {}
    for idx, container in enumerate(config.containers):
        for component in _components_for_container(config, container, idx):
            owner[component.name] = container.name
    return owner


def _derive_container_edges(
    config: C4Config, edges: set[tuple[str, str]], *, include_derived: bool = True
) -> set[tuple[str, str]]:
    """Collapse component-level edges to cross-container pairs.

    Maps each component relationship to its endpoints' owning containers,
    keeping only pairs that cross a container boundary. Declared edges always
    contribute; derived import edges contribute only when *include_derived* is
    True. This is the Container view's relationship summary — never the union
    of component edges (#116).

    Args:
        config: The model skeleton.
        edges: Derived component-to-component import relationships.
        include_derived: Whether to fold the derived import edges into the
            summary; declared edges are always folded in.

    Returns:
        ``(source container, destination container)`` pairs, cross-container
        only (same-container pairs dropped).
    """
    owner = _component_owner(config)
    component_edges = {(r.source, r.destination) for r in config.relationships}
    if include_derived:
        component_edges |= set(edges)
    pairs: set[tuple[str, str]] = set()
    for src, dst in component_edges:
        src_owner, dst_owner = owner.get(src), owner.get(dst)
        if src_owner and dst_owner and src_owner != dst_owner:
            pairs.add((src_owner, dst_owner))
    return pairs


def _container_level_maps(
    config: C4Config,
    *,
    sys_id: str,
    person_ids: dict[str, str],
    external_ids: dict[str, str],
    container_ids: dict[str, str],
) -> _IdMaps:
    """Build id maps that resolve every endpoint to its Container-view node.

    The Container view has no component nodes, so a component endpoint must
    anchor to its owning container. This is expressed by mapping each component
    name to its owning container's node id under ``component_ids`` — letting
    :func:`_resolve_endpoint` route components to containers transparently
    while containers, externals, persons, and the system map to themselves.

    Args:
        config: The model skeleton.
        sys_id: The system boundary's node id.
        person_ids: Person name → node id.
        external_ids: External-system name → node id.
        container_ids: Container name → node id.

    Returns:
        An :class:`_IdMaps` whose ``component_ids`` point at owning containers.
    """
    owner = _component_owner(config)
    component_to_container = {
        name: container_ids[cont]
        for name, cont in owner.items()
        if cont in container_ids
    }
    return _IdMaps(
        sys_id, person_ids, external_ids, container_ids, component_to_container
    )


def _container_view_declared(
    config: C4Config, ids: _IdMaps
) -> tuple[list[str], set[str]]:
    """Render Container-view declared edges and the externals they target.

    One pass over ``config.relationships`` yields both outputs the Container
    view needs, so the relationship list is traversed once rather than twice.

    Each endpoint maps to the node representing it here: a component to its
    owning container, a container/external/person/system to itself. Pure
    component→component pairs are skipped — those already summarize into the
    Container view's ``uses`` arrows (:func:`_derive_container_edges`); their
    same-container case would self-loop and their cross-container case would
    double the summary. Self-loops are dropped. This surfaces the
    container↔container, container/component↔external, and actor↔container/
    component edges the summary cannot express. The second element drives
    per-view suppression of the generic ``system -> external`` arrow: only
    externals that receive a specific edge *here* are suppressed, so an external
    whose specific edge lives in another view keeps its radial arrow.

    Args:
        config: The model skeleton.
        ids: Container-view id maps from :func:`_container_level_maps`.

    Returns:
        A tuple of (Mermaid edge lines in relationship-declaration order,
        display names of externals that are the resolved destination of a
        rendered edge).
    """
    components = {c.name for c in config.components}
    externals = {e.name for e in config.externals}
    lines: list[str] = []
    external_targets: set[str] = set()
    for r in config.relationships:
        if r.source in components and r.destination in components:
            continue
        src = _resolve_endpoint(r.source, ids, config.system)
        dst = _resolve_endpoint(r.destination, ids, config.system)
        if not (src and dst and src != dst):
            continue
        lines.append(f'    {src} -->|"{_wrapped_edge(r.description)}"| {dst}')
        if r.destination in externals:
            external_targets.add(r.destination)
    return lines, external_targets


def _banded_lines(
    elements: list[_T],
    line_for: Callable[[_T], str],
    alloc: _IdAllocator,
    *,
    base_indent: str,
) -> list[str]:
    """Wrap elements sharing a ``group`` in labelled band subgraphs.

    Groups and their members render in declaration order; an element with an
    empty ``group`` stays flat (un-banded) after the bands. When no element is
    grouped the output is the plain flat list — byte-identical to the
    pre-grouping rendering, so ungrouped models are unaffected.

    Args:
        elements: Elements to render, each exposing a ``group`` attribute.
        line_for: Renders one element's node line *without* leading indent.
        alloc: The view's id allocator, extended in place with band ids.
        base_indent: Indent for un-banded lines and the ``subgraph``/``end``
            band wrappers; members sit one level deeper.

    Returns:
        Mermaid lines for the (optionally banded) elements.
    """
    grouped: dict[str, list] = {}
    order: list[str] = []
    ungrouped: list = []
    for element in elements:
        if element.group:
            if element.group not in grouped:
                grouped[element.group] = []
                order.append(element.group)
            grouped[element.group].append(element)
        else:
            ungrouped.append(element)
    if not order:
        return [f"{base_indent}{line_for(e)}" for e in elements]
    member_indent = base_indent + "    "
    lines: list[str] = []
    for group in order:
        band_id = alloc.allocate(group, "group")
        lines.append(f'{base_indent}subgraph {band_id}["{_m(group)}"]')
        lines += [f"{member_indent}{line_for(e)}" for e in grouped[group]]
        lines.append(f"{base_indent}end")
    lines += [f"{base_indent}{line_for(e)}" for e in ungrouped]
    return lines


def _render_mermaid_containers(
    config: C4Config, container_edges: set[tuple[str, str]]
) -> str:
    """Render the Container view: containers inside the system boundary.

    Shows only the system's containers (plus persons, externals, and their
    relationships) — no component-level boxes or edges. Actor edges anchor at
    container granularity: a person targeting a component routes to that
    component's owning container, a person targeting a container routes there,
    else the system boundary. The system relates out to each external.
    Cross-container component summaries arrive in *container_edges*; richer
    declared edges (container↔container, container/component↔external,
    actor↔container/component) are rendered here at container granularity
    (#116).

    Args:
        config: The model skeleton.
        container_edges: Cross-container pairs from
            :func:`_derive_container_edges`.

    Returns:
        Deterministic Mermaid source ending in a trailing newline.
    """
    alloc = _IdAllocator()
    person_ids = {p.name: alloc.allocate(p.name, "person") for p in config.persons}
    external_ids = {e.name: alloc.allocate(e.name, "ext") for e in config.externals}
    sys_id = alloc.allocate(config.system, "system")
    container_ids = {
        c.name: alloc.allocate(c.name, "container") for c in config.containers
    }
    maps = _container_level_maps(
        config,
        sys_id=sys_id,
        person_ids=person_ids,
        external_ids=external_ids,
        container_ids=container_ids,
    )
    lines = [f"graph {config.direction}"]
    lines += _actors_subgraph(config, person_ids, alloc)
    lines.append(f'    subgraph {sys_id}["{_m(config.system)}"]')
    # Containers cluster into labelled bands when they share a `group` (e.g.
    # "Capabilities" vs "Our infrastructure"); ungrouped models render flat.
    lines += _banded_lines(
        list(config.containers),
        lambda c: (
            f'{container_ids[c.name]}["'
            f'{_mermaid_box(c.name, c.technology, c.description, markdown=True)}"]'
        ),
        alloc,
        base_indent="        ",
    )
    lines.append("    end")
    # Externals as FLAT nodes (no system subgraph), exactly as the System Context
    # view emits them — wrapping them all in one cluster gave dagre a third
    # sibling subgraph to mis-rank. They still band by `group` (e.g.
    # "Third-party") when grouped; ungrouped externals stay flat.
    lines += _banded_lines(
        list(config.externals),
        lambda e: _external_node_line(
            external_ids[e.name], e, indent="", markdown=True
        ),
        alloc,
        base_indent="    ",
    )
    lines += [
        f'    {person_ids[p.name]} -->|"{_wrapped_edge(p.uses)}"| '
        f"{_person_node(p.container, maps, fallback=sys_id)}"
        for p in config.persons
    ]
    # Suppress the generic arrow only for externals that get a specific edge in
    # THIS view; keep it for externals targeted only in other views (or not at
    # all) so they retain an incoming edge here.
    declared_edges, declared_targets = _container_view_declared(config, maps)
    lines += [
        f'    {sys_id} -->|"{_wrapped_edge(e.relationship)}"| {external_ids[e.name]}'
        for e in config.externals
        if e.name not in declared_targets
    ]
    lines += [
        f'    {container_ids[src]} -->|"uses"| {container_ids[dst]}'
        for src, dst in sorted(container_edges)
    ]
    lines += declared_edges
    lines += _palette_lines(
        config,
        person_ids=person_ids,
        external_ids=external_ids,
        container_ids=container_ids,
    )
    return "\n".join(lines) + "\n"


def _component_view_peripherals(
    config: C4Config,
    names: set[str],
    component_ids: dict[str, str],
    alloc: _IdAllocator,
) -> tuple[list[str], list[str]]:
    """Render external/person peripherals + edges for one container's view.

    For a declared relationship with one endpoint a component owned by this
    container and the other an external system or a person, the peripheral is
    drawn as a node here and connected — the publish/consume-to-external-store
    data flow and the actor→component flow that belong in this view. Pairs
    where the other endpoint is a component in another container are excluded
    (they summarize to the Container view). Peripheral nodes are allocated from
    the view's own *alloc* and rendered once even when referenced repeatedly.

    Args:
        config: The model skeleton.
        names: Display names of the components owned by this container.
        component_ids: Component name → node id for this view.
        alloc: The view's id allocator, extended in place with peripheral ids.

    Returns:
        Tuple of (peripheral node-declaration lines, edge lines), each in
        relationship-declaration order and deduplicated by node.
    """
    externals = {e.name: e for e in config.externals}
    persons = {p.name: p for p in config.persons}
    node_lines: list[str] = []
    edge_lines: list[str] = []
    peripheral_ids: dict[str, str] = {}

    def _peripheral(name: str) -> str | None:
        """Return the node id for external/person *name*, allocating once.

        Args:
            name: The external or person name to allocate.

        Returns:
            The allocated node id, or None if name matches neither.
        """
        if name in peripheral_ids:
            return peripheral_ids[name]
        if name in externals:
            pid = alloc.allocate(name, "ext")
            node_lines.append(_external_node_line(pid, externals[name], markdown=True))
        elif name in persons:
            pid = alloc.allocate(name, "person")
            person = persons[name]
            box = _mermaid_box(person.name, "Person", person.description, markdown=True)
            node_lines.append(f'    {pid}(["{box}"])')
        else:
            return None
        peripheral_ids[name] = pid
        return pid

    for r in config.relationships:
        if r.source in names and r.destination not in names:
            other = _peripheral(r.destination)
            if other is not None:
                edge_lines.append(
                    f"    {component_ids[r.source]} "
                    f'-->|"{_wrapped_edge(r.description)}"| {other}'
                )
        elif r.destination in names and r.source not in names:
            other = _peripheral(r.source)
            if other is not None:
                edge_lines.append(
                    f'    {other} -->|"{_wrapped_edge(r.description)}"| '
                    f"{component_ids[r.destination]}"
                )
    return node_lines, edge_lines


def _render_mermaid_components_for(
    config: C4Config,
    container: Container,
    idx: int,
    edges: set[tuple[str, str]],
    *,
    include_derived: bool = True,
) -> str:
    """Render one container's Component view: its components and their edges.

    Shows the components owned by *container* and the relationships whose
    **both** endpoints sit in it — declared relationships first, then derived
    imports when *include_derived* is True. A declared relationship between one
    of these components and an external system or a person is also drawn, with
    that external/person rendered as a peripheral node (the publish/consume-to-
    external and actor→component flows); cross-container component→component
    pairs are excluded — they summarize to the Container view (#116).

    Args:
        config: The model skeleton.
        container: The container whose components are rendered.
        idx: The container's index in ``config.containers``.
        edges: Derived component-to-component import relationships.
        include_derived: Whether to render the derived import edges; declared
            relationships always render.

    Returns:
        Deterministic Mermaid source ending in a trailing newline.
    """
    components = _components_for_container(config, container, idx)
    names = {c.name for c in components}
    alloc = _IdAllocator()
    component_ids = {c.name: alloc.allocate(c.name, "component") for c in components}
    container_id = alloc.allocate(container.name, "container")
    lines = [
        f"graph {config.direction}",
        f'    subgraph {container_id}["{_m(container.name)}"]',
    ]

    def _component_line(c: Component) -> str:
        box_label = _mermaid_box(
            c.name, c.technology, _component_description(c), markdown=True
        )
        return f'        {component_ids[c.name]}["{box_label}"]'

    lines += [_component_line(c) for c in components]
    lines.append("    end")
    peripheral_nodes, peripheral_edges = _component_view_peripherals(
        config, names, component_ids, alloc
    )
    lines += peripheral_nodes
    declared = {(r.source, r.destination) for r in config.relationships}
    # Both endpoints are components of THIS container, so the id is a direct
    # dict hit — no _resolve_endpoint/_declared_edges indirection needed here.
    # `names` and `component_ids` are co-built from the same component list, so
    # the membership test and the lookup cannot diverge.
    lines += [
        f'    {component_ids[r.source]} -->|"{_wrapped_edge(r.description)}"| '
        f"{component_ids[r.destination]}"
        for r in config.relationships
        if r.source in names and r.destination in names
    ]
    lines += peripheral_edges
    if include_derived:
        lines += [
            f'    {component_ids[src]} -->|"imports"| {component_ids[dst]}'
            for src, dst in sorted(edges)
            if src in names and dst in names and (src, dst) not in declared
        ]
    lines += _palette_lines(config, component_ids=component_ids)
    return "\n".join(lines) + "\n"


def _mermaid_elk_options(render: RenderConfig) -> dict[str, object]:
    """Build the elk sub-dict for mermaid.initialize (see _mermaid_init_options).

    Constructs the ELK layout options with always-present keys plus optional keys
    grouped by predicate: is not None (0 is valid) for spacing/base values, and
    truthy (empty omits) for model-order and cycle-breaking settings.

    Args:
        render: The resolved render config.

    Returns:
        ELK configuration dict ready to embed in mermaid options.
    """
    return {
        "nodePlacementStrategy": render.node_placement_strategy,
        "forceNodeModelOrder": render.force_node_model_order,
        "mergeEdges": render.merge_edges,
        **{
            key: value
            for key, value in (
                ("nodeSpacing", render.elk_node_spacing),
                ("layerSpacing", render.elk_layer_spacing),
                ("baseValue", render.elk_base_value),
            )
            if value is not None
        },
        **{
            key: value
            for key, value in (
                ("considerModelOrder", render.consider_model_order),
                ("cycleBreakingStrategy", render.cycle_breaking_strategy),
            )
            if value
        },
    }


def _mermaid_root_options(
    render: RenderConfig,
    *,
    flowchart: dict[str, object],
    elk: dict[str, object],
) -> dict[str, object]:
    """Build the root sub-dict for mermaid.initialize (see _mermaid_init_options).

    Constructs the root Mermaid options with always-present keys (security, theme,
    markdown wrap) plus optional keys grouped by predicate: is not None (False/0
    are valid) for html labels and font size, and truthy (empty omits) for font
    family and custom CSS. Theme variables apply only under theme=="base".

    Args:
        render: The resolved render config.
        flowchart: The pre-built flowchart configuration dict.
        elk: The pre-built ELK configuration dict.

    Returns:
        Root configuration dict ready to serialize to JSON for mermaid.initialize.
    """
    root: dict[str, object] = {
        "startOnLoad": False,
        "securityLevel": "loose",
        "theme": render.theme,
        "markdownAutoWrap": True,
        "flowchart": flowchart,
        "elk": elk,
        **{
            key: value
            for key, value in (
                ("htmlLabels", render.html_labels),
                ("fontSize", render.font_size),
            )
            if value is not None
        },
        **{
            key: value
            for key, value in (
                ("fontFamily", render.font_family),
                ("themeCSS", render.custom_css),
            )
            if value
        },
    }
    if render.theme == "base" and render.theme_colors:
        root["themeVariables"] = render.theme_colors
    return root


def _embed_json(obj: object) -> str:
    """Serialize ``obj`` to JSON safe to embed inside an inline ``<script>``.

    ``json.dumps`` does not escape the literal ``</script>``, so a string
    value containing it would terminate the surrounding inline script element
    early. Escaping every ``<`` as its ``u003c`` JSON unicode escape (which
    parses back to ``<``), removing all ``</script>`` / ``<!--`` breakouts, leaving
    the decoded data byte-identical. Defense-in-depth: the C4 render model is
    built from the repo's own ``[tool.forge.c4]`` config, not untrusted
    input, but a stray ``<`` in a ``custom_css`` / ``font_family`` /
    ``theme_colors`` value must never be able to break the page (#175).

    Args:
        obj: Any JSON-serializable object destined for a ``<script>`` blob.

    Returns:
        The ``json.dumps`` output with every ``<`` rewritten to its
        ``u003c`` JSON unicode escape.
    """
    return json.dumps(obj).replace("<", "\\u003c")


def _mermaid_init_options(render: RenderConfig, *, layout_var: str) -> str:
    """Build the ``mermaid.initialize(...)`` options object for the HTML view.

    Single source of truth for the ``[tool.forge.c4.render]`` key → Mermaid-scope
    mapping (root / ``flowchart`` / ``elk`` / ``themeVariables``). Always-emitted
    keys reproduce forge's shipped look plus the wrap settings (``securityLevel``,
    ``theme``, ``useMaxWidth:false``, ``wrappingWidth``, ``markdownAutoWrap``, and
    the ELK layout tuning); pass-through keys are emitted only when set, leaving
    Mermaid's own default in place otherwise. ``themeVariables`` apply only under
    ``theme:"base"`` (Mermaid ignores them otherwise).

    Args:
        render: The resolved render config.
        layout_var: Name of the in-page JS variable holding the resolved layout
            (a variable reference, not a string literal, so the dagre fallback
            the page computes at runtime wins).

    Returns:
        A JS object literal (braces included) ready to drop into
        ``mermaid.initialize(...)``.
    """
    flowchart: dict[str, object] = {
        "useMaxWidth": False,
        "wrappingWidth": render.wrapping_width,
        **{
            key: value
            for key, value in (
                ("nodeSpacing", render.node_spacing),
                ("rankSpacing", render.rank_spacing),
                ("padding", render.padding),
                ("diagramPadding", render.diagram_padding),
            )
            if value is not None
        },
    }
    elk = _mermaid_elk_options(render)
    root = _mermaid_root_options(render, flowchart=flowchart, elk=elk)
    inner = _embed_json(root)[1:-1]
    return f'{{{inner}, "layout": {layout_var}}}'


def _pdf_page_geometry(render: RenderConfig) -> tuple[int, int, float, int, int]:
    """Resolve the print page box + printable pixel area from the PDF config.

    Validates ``pdf_page_size`` / ``pdf_orientation`` / ``pdf_margin`` (unknown
    size → A4, unknown orientation → landscape) and converts the printable area
    to CSS px at the 96-dpi print reference, reserving room for the per-page
    title. The px area feeds the in-page fit-to-page scale (the browser maps the
    ``@page`` mm box to those px when printing).

    Args:
        render: The resolved render config.

    Returns:
        ``(page_w_mm, page_h_mm, margin_mm, printable_w_px, printable_h_px)``.
    """
    short, long_ = _PAGE_SIZES_MM.get(
        render.pdf_page_size.upper(), _PAGE_SIZES_MM["A4"]
    )
    if render.pdf_orientation == "portrait":
        page_w, page_h = short, long_
    else:
        page_w, page_h = long_, short
    margin = render.pdf_margin if render.pdf_margin >= 0 else 10
    printable_w_px = round((page_w - 2 * margin) * _PX_PER_MM)
    printable_h_px = round((page_h - 2 * margin) * _PX_PER_MM) - _PDF_TITLE_RESERVE_PX
    return page_w, page_h, margin, max(printable_w_px, 1), max(printable_h_px, 1)


def _print_page_css(render: RenderConfig) -> str:
    """Build the ``@page`` + ``@media print`` rules for the PDF layout.

    Every view prints one-per-page. In the default ``auto`` fit there is **no**
    fixed ``@page`` size — the interaction script injects a per-pane
    ``@page`` sized to that diagram, so each page adapts to its own diagram
    rather than forcing a uniform sheet. ``contain`` fits every diagram to a
    fixed page via the JS-measured ``--c4-print-scale`` (``zoom``, so the layout
    box reflows and the title stays on the diagram's page); ``width`` caps the
    SVG to a fixed page's width only.

    Args:
        render: The resolved render config.

    Returns:
        A CSS string for the page's ``<style>`` block, covering ``@page``
        size and ``@media print`` layout rules for the configured fit mode.
    """
    # Fixed-page modes need an explicit break between panes (they all share one
    # @page). In auto mode each pane has a distinct named @page, and a change of
    # `page` forces the break on its own — an explicit break would add a spurious
    # trailing blank page.
    break_rule = (
        ""
        if render.pdf_fit == "auto"
        else "    .views .pane + .pane { page-break-before: always;\n"
        "      break-before: page; }\n"
    )
    if render.pdf_fit == "auto":
        # Per-pane @page rules are injected by the JS. Chrome emits one trailing
        # page after the last named page; a near-zero default @page keeps it from
        # becoming a full blank Letter sheet. (WIP: eliminating it entirely.)
        page_rule = "  @page { size: 1px 1px; margin: 0; }\n"
        diagram_rule = (
            "    .diagram-scroll svg { max-width: none !important;\n"
            "      width: auto !important; height: auto !important; }"
        )
    elif render.pdf_fit == "width":
        page_w, page_h, margin, _pw, _ph = _pdf_page_geometry(render)
        page_rule = f"  @page {{ size: {page_w}mm {page_h}mm; margin: {margin}mm; }}\n"
        diagram_rule = (
            "    .diagram-scroll svg { max-width: 100% !important;\n"
            "      width: auto !important; height: auto !important; }"
        )
    else:
        page_w, page_h, margin, _pw, _ph = _pdf_page_geometry(render)
        page_rule = f"  @page {{ size: {page_w}mm {page_h}mm; margin: {margin}mm; }}\n"
        diagram_rule = (
            "    .diagram-scroll svg {\n"
            "      zoom: var(--c4-print-scale, 1); max-width: none !important;\n"
            "      width: auto !important; height: auto !important; }"
        )
    msg = (
        "Print / PDF: drop the interactive chrome, show every view "
        "(Mermaid renders all panes before the tab script hides them), "
        "one per page (each page sized to its diagram in the default 'auto' fit)."
    )
    return f"""  /* {msg} */
{page_rule}  @media print {{
    body {{ margin: 0; }}
    .tabbar, h1, p.desc {{ display: none; }}
    /* `display: contents` dissolves the .views box so each pane paginates as a
       direct child of body — a wrapper box otherwise emits a trailing blank
       page after the last named page. */
    .views {{ display: contents; }}
    .views.ready .pane,
    .views.ready .pane.active {{ display: block; }}
    /* Keep a view's title and its own diagram on the same page — never break
       between them, and never split a pane across pages. */
    .pane {{ margin: 0; break-inside: avoid; page-break-inside: avoid; }}
{break_rule}    .view-title {{ display: block; margin: 0 0 0.5rem; font-size: 1rem;
      break-after: avoid; page-break-after: avoid; }}
    .diagram-scroll {{ overflow: visible; max-height: none; border: none;
      padding: 0; margin: 0; }}
    /* Reset the <pre>'s default 1em margins — otherwise the pane is taller than
       the measured SVG and overflows onto a second same-sized page. */
    .diagram-scroll pre.mermaid {{ margin: 0; padding: 0; }}
{diagram_rule}
    svg.c4-focus-mode g.node, svg.c4-focus-mode path.flowchart-link,
    svg.c4-focus-mode g.edgeLabel {{ opacity: 1 !important; }}
  }}"""


def _html_interaction_css() -> str:
    """Return the inline CSS for the hover-highlight focus state.

    While a node is hovered (``c4-focus-mode``) every node, edge path, and edge
    *label* dims except those marked ``c4-on`` — so only the hovered node's
    connections, their neighbours, and *their* relationship text stay readable.

    Returns:
        CSS rules (no ``<style>`` wrapper) for the ``c4-focus-mode`` state.
    """
    return """
  .diagram-scroll svg g.node, .diagram-scroll svg path.flowchart-link,
  .diagram-scroll svg g.edgeLabel { transition: opacity .15s ease; }
  svg.c4-focus-mode g.node { opacity: 0.18; }
  svg.c4-focus-mode path.flowchart-link { opacity: 0.08; }
  svg.c4-focus-mode g.edgeLabel { opacity: 0.1; }
  svg.c4-focus-mode g.node.c4-on { opacity: 1; }
  svg.c4-focus-mode path.flowchart-link.c4-on { opacity: 1; }
  svg.c4-focus-mode g.edgeLabel.c4-on { opacity: 1; }"""


def _html_interaction_script() -> str:
    """Return the inline JS wiring hover-highlight + click-to-open-tab interactivity.

    Operates on Mermaid's post-``run()`` SVG DOM. Edge incidence is resolved by
    **exact node id**, never by name: ``window.c4Edges`` carries the precise
    ``[srcId, tgtId]`` pairs per pane (emitted by Python in edge-render order),
    so the i-th ``path.flowchart-link`` maps to the i-th pair — the rendered edge
    DOM id (``L_<src>_<tgt>_…``) is ambiguous because node slugs contain the same
    ``_`` separator. Hovering a node reveals it, its incident edges, those edges'
    relationship labels, and their neighbours while dimming everything else (edge
    labels carry no id, so they map to edges by document order). Clicking a node
    whose **id** matches a container view (``window.c4Tabs`` →
    ``window.c4ShowPane``) switches to that tab; other nodes have no click
    action. Every selector is guarded, so a missing node/edge degrades to a
    no-op.

    Returns:
        A JS snippet defining ``window.c4WireView(svg)`` for embedding in a
        classic ``<script>``.
    """
    return r"""
window.c4WireView = (function () {
  "use strict";
  function logicalId(node) {
    return (node.id || "").replace(/^flowchart-/, "").replace(/-\d+$/, "");
  }
  function paneEdges(svg) {
    // Exact [srcId, tgtId] pairs for this pane, emitted by Python in the same
    // order Mermaid renders the edge paths — keyed by id, never by name.
    var pane = svg.closest(".pane");
    var idx = pane ? Number(pane.getAttribute("data-pane")) : -1;
    return (window.c4Edges || [])[idx] || [];
  }
  function tabFor(node) {
    var tabs = window.c4Tabs || [];
    var id = logicalId(node);
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].id === id) { return tabs[i].pane; }
    }
    return null;
  }
  return function wire(svg) {
    if (!svg) { return; }
    var nodes = svg.querySelectorAll("g.node");
    var edges = svg.querySelectorAll("path.flowchart-link");
    if (!nodes.length) { return; }
    // Edge labels carry no id; Mermaid emits them in the same order as the
    // edge paths, so the i-th label belongs to the i-th edge.
    var labels = svg.querySelectorAll("g.edgeLabels g.edgeLabel");
    var endpoints = paneEdges(svg);
    function focus(id) {
      svg.classList.add("c4-focus-mode");
      var keepNodes = {}; keepNodes[id] = true;
      edges.forEach(function (edge, i) {
        var ends = endpoints[i];
        var on = !!ends && (ends[0] === id || ends[1] === id);
        edge.classList.toggle("c4-on", on);
        if (labels[i]) { labels[i].classList.toggle("c4-on", on); }
        if (on) { keepNodes[ends[0]] = true; keepNodes[ends[1]] = true; }
      });
      nodes.forEach(function (g) {
        g.classList.toggle("c4-on", keepNodes[logicalId(g)] === true);
      });
    }
    function clear() {
      svg.classList.remove("c4-focus-mode");
      nodes.forEach(function (g) { g.classList.remove("c4-on"); });
      edges.forEach(function (edge) { edge.classList.remove("c4-on"); });
      labels.forEach(function (label) { label.classList.remove("c4-on"); });
    }
    nodes.forEach(function (g) {
      var id = logicalId(g);
      g.addEventListener("mouseenter", function () { focus(id); });
      g.addEventListener("mouseleave", function () { clear(); });
      var target = tabFor(g);
      if (target !== null) {
        g.style.cursor = "pointer";
        g.addEventListener("click", function (ev) {
          ev.stopPropagation();
          if (typeof window.c4ShowPane === "function") { window.c4ShowPane(target); }
        });
      }
    });
    // PDF page sizing, measured here while the pane is still visible.
    preparePrintPage(svg);
  };
  function printStyle() {
    if (!window.c4PrintStyle) {
      window.c4PrintStyle = document.createElement("style");
      document.head.appendChild(window.c4PrintStyle);
    }
    return window.c4PrintStyle;
  }
  function preparePrintPage(svg) {
    var cfg = window.c4Print;
    if (!cfg) { return; }
    var rect = svg.getBoundingClientRect();
    if (!(rect.width > 0 && rect.height > 0)) { return; }
    if (cfg.fit === "contain") {
      // Scale the diagram down to a fixed page (via @media print zoom).
      var scale = Math.min(cfg.w / rect.width, cfg.h / rect.height);
      svg.style.setProperty("--c4-print-scale", String(scale));
      return;
    }
    if (cfg.fit === "auto") {
      // Size THIS page to THIS diagram — no forced uniform sheet.
      var paneEl = svg.closest(".pane");
      var idx = paneEl ? paneEl.getAttribute("data-pane") : null;
      if (idx === null) { return; }
      var m = cfg.margin;
      var w = Math.ceil(rect.width);
      var h = Math.ceil(rect.height);
      var paneSel = ' .views .pane[data-pane="' + idx + '"]';
      printStyle().appendChild(document.createTextNode(
        "@page c4p" + idx + " { size: " + (w + 2 * m) + "px " +
        (h + cfg.titleReserve + 2 * m) + "px; margin: " + m + "px; }" +
        paneSel + " { page: c4p" + idx + "; }" +
        // Pin the SVG to its exact measured size in print, so the print layout
        // matches the page we computed and can never overflow onto an extra
        // sheet (auto width/height can differ subtly between screen and print).
        paneSel + " .diagram-scroll svg { width: " + w + "px !important;" +
        " height: " + h + "px !important; max-width: none !important; }"
      ));
    }
  }
})();
"""


_EDGE_LINE = re.compile(
    r'^\s*([A-Za-z0-9_]+)\s+-->(?:\|"[^"]*"\|)?\s+([A-Za-z0-9_]+)\s*$'
)


def _edge_endpoints(mermaid_text: str) -> list[list[str]]:
    """Extract the ordered ``[source_id, target_id]`` pairs from a view's source.

    Each edge line is ``<src> -->|"label"| <dst>`` with the *exact* allocated
    node ids as separate tokens, so the endpoints are unambiguous here — unlike
    the rendered edge DOM id (``L_<src>_<tgt>_…``), which concatenates the ids
    with the same ``_`` that appears inside them. Mermaid emits edge paths in
    source order, so the i-th pair maps to the i-th ``path.flowchart-link`` and
    the interaction script can resolve incidence by exact id, never by name.

    Args:
        mermaid_text: One view's Mermaid source.

    Returns:
        ``[source_id, target_id]`` pairs in edge-declaration order.
    """
    pairs: list[list[str]] = []
    for line in mermaid_text.splitlines():
        match = _EDGE_LINE.match(line)
        if match:
            pairs.append([match.group(1), match.group(2)])
    return pairs


def _elk_loader_js(requested_layout: str) -> str:
    """Return the JS that seeds ``c4layout`` and registers the vendored ELK loader.

    Any ``elk.*`` layout registers the vendored ELK loader (a classic-script
    global that works from ``file://``) and falls back to ``dagre`` if it is
    missing or errors. Shared by the tabbed HTML and the per-view PDF page so the
    two never drift.

    Args:
        requested_layout: The JSON-encoded ``config.render.layout`` value.

    Returns:
        A JS snippet defining ``var c4layout``, for embedding in a ``<script>``.
    """
    return (
        f"var requestedLayout = {requested_layout};\n"
        "var c4layout = requestedLayout;\n"
        'if (requestedLayout.indexOf("elk") === 0) {\n'
        '  c4layout = "dagre";\n'
        "  try {\n"
        "    if (window.elkLayouts) {\n"
        "      mermaid.registerLayoutLoaders("
        "window.elkLayouts.default || window.elkLayouts);\n"
        "      c4layout = requestedLayout;\n"
        "    }\n"
        "  } catch (err) {\n"
        '    console.warn("c4: ELK layout unavailable — dagre:", err);\n'
        "  }\n"
        "}"
    )


def render_html(config: C4Config, views: list[tuple[str, str]]) -> str:
    """Wrap the C4 views in a self-contained, offline, tabbed HTML page.

    Each emitted view (System Context, Containers, one per container's
    Components) becomes its own navigable tab mirroring the DSL views, so a
    reader zooms in deliberately instead of facing one flattened diagram.
    References the vendored ``mermaid.min.js`` sidecar by relative path, so it
    renders with no network.

    Mermaid renders every pane while it is still visible, then the tab script
    hides the inactive ones — rendering a Mermaid block inside a
    ``display:none`` element would otherwise produce a zero-size diagram.

    The Mermaid setup is driven by ``[tool.forge.c4.render]``
    (:func:`_mermaid_init_options`); its defaults wrap box labels, fixing the
    node-label overflow. Hover-highlight and click-to-open-tab interactivity
    (:func:`_html_interaction_script`) is wired onto each pane's SVG after
    render.

    Args:
        config: The model skeleton (page title/description + render config).
        views: ``(tab label, Mermaid source)`` pairs, in display order.

    Returns:
        A complete HTML document ending in a trailing newline.
    """
    buttons = "\n".join(
        f'  <button class="tab" data-pane="{i}">{html.escape(label)}</button>'
        for i, (label, _text) in enumerate(views)
    )
    panes = "\n".join(
        f'  <div class="pane" data-pane="{i}">\n'
        f'<h2 class="view-title">{html.escape(label)}</h2>\n'
        f'<div class="diagram-scroll"><pre class="mermaid">\n'
        f"{html.escape(text)}</pre></div>\n  </div>"
        for i, (label, text) in enumerate(views)
    )
    init_options = _mermaid_init_options(config.render, layout_var="c4layout")
    elk_loader = _elk_loader_js(_embed_json(config.render.layout))
    interaction_css = _html_interaction_css()
    interaction_script = _html_interaction_script()
    print_css = _print_page_css(config.render)
    _w, _h, _m, print_w_px, print_h_px = _pdf_page_geometry(config.render)
    print_config = _embed_json(
        {
            "w": print_w_px,
            "h": print_h_px,
            "fit": config.render.pdf_fit,
            "margin": round(config.render.pdf_margin * _PX_PER_MM),
            "titleReserve": _PDF_TITLE_RESERVE_PX,
        }
    )
    # Exact per-pane edge endpoints (allocated ids), so hover incidence is keyed
    # by id, never by parsing the ambiguous edge DOM id or matching names.
    edge_config = _embed_json([_edge_endpoints(text) for _label, text in views])
    # Click-to-open-tab map: each container's Component view, keyed by the exact
    # node id (slug) of the container — an id equality test, immune to one
    # container name being a prefix/substring of another.
    suffix = " Components"
    tab_targets = [
        {"id": _slug(label[: -len(suffix)]), "pane": i}
        for i, (label, _t) in enumerate(views)
        if label.endswith(suffix)
    ]
    tab_config = _embed_json(tab_targets)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(config.system)} — C4 views</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1a1a1a; }}
  h1 {{ margin-bottom: 0.25rem; }}
  p.desc {{ color: #555; margin-top: 0; }}
  .tabbar {{ margin-top: 1.5rem; border-bottom: 1px solid #ccc; }}
  button.tab {{ font: inherit; padding: 0.4rem 0.8rem; border: none;
    background: none; cursor: pointer; color: #555;
    border-bottom: 2px solid transparent; }}
  button.tab.active {{ color: #1a1a1a; border-bottom-color: #1a1a1a; }}
  .views.ready .pane {{ display: none; }}
  .views.ready .pane.active {{ display: block; }}
  .pane {{ margin-top: 1.5rem; }}
  .view-title {{ display: none; }}
  .diagram-scroll {{ overflow: auto; max-height: 82vh;
    border: 1px solid #eee; padding: 0.5rem; }}
  .diagram-scroll svg {{ max-width: none !important; height: auto; }}
{interaction_css}
{print_css}
</style>
</head>
<body>
<h1>{html.escape(config.system)}</h1>
<p class="desc">{html.escape(config.description)}</p>
<div class="tabbar">
{buttons}
</div>
<div class="views">
{panes}
</div>
<script src="{MERMAID_JS_NAME}"></script>
<script src="{MERMAID_ELK_JS_NAME}"></script>
<script>{interaction_script}</script>
<script>
// securityLevel 'loose' lets the markdown box labels (and the ELK layout
// loader) run; safe here because the model is generated locally from the
// repo's own config. The requested layout (default "elk") attempts the
// vendored ELK loader — a classic-script global, so it works from file:// —
// which untangles the Container view's cross-cluster edges that dagre
// mis-ranks; if the loader is missing or errors, it falls back to dagre.
{elk_loader}
// Printable page area (px @96dpi) + fit mode, consumed by c4WireView to set each
// SVG's --c4-print-scale so the diagram fits its page when printed to PDF.
window.c4Print = {print_config};
// Per-pane exact edge endpoints [[srcId, tgtId], ...] in edge-render order.
window.c4Edges = {edge_config};
// Container node id -> Component-view pane index, for click-to-open-tab.
window.c4Tabs = {tab_config};
mermaid.initialize({init_options});
(async function () {{
  // Render each diagram with an explicit unique id via mermaid.render() rather
  // than mermaid.run(): run() stamps svg ids from Date.now(), and fast
  // back-to-back ELK layouts land in the same millisecond, so two panes get the
  // SAME id — an invalid duplicate that leaves one view unrendered (#150).
  var pres = document.querySelectorAll(".views .pane pre.mermaid");
  for (var i = 0; i < pres.length; i++) {{
    try {{
      var out = await mermaid.render("c4-view-" + i, pres[i].textContent);
      var holder = document.createElement("div");
      holder.innerHTML = out.svg;
      var svg = holder.querySelector("svg");
      pres[i].replaceWith(svg);
      if (out.bindFunctions) {{ out.bindFunctions(svg); }}
    }} catch (err) {{ console.warn("c4: render failed for view " + i, err); }}
  }}
  var views = document.querySelector(".views");
  var tabs = document.querySelectorAll("button.tab");
  var panes = document.querySelectorAll(".pane");
  function show(i) {{
    tabs.forEach(function (t, j) {{ t.classList.toggle("active", j === i); }});
    panes.forEach(function (p, j) {{ p.classList.toggle("active", j === i); }});
  }}
  tabs.forEach(function (t) {{
    t.addEventListener("click", function () {{ show(Number(t.dataset.pane)); }});
  }});
  window.c4ShowPane = show;  // let a node click open its drill-down tab
  // Wire + measure every pane's SVG while all panes are still visible — a
  // display:none pane reports a zero box, which would break the print scale.
  document.querySelectorAll(".views .pane svg").forEach(function (svg) {{
    try {{ if (window.c4WireView) {{ window.c4WireView(svg); }} }}
    catch (err) {{ console.warn("c4: interactivity wiring failed:", err); }}
  }});
  views.classList.add("ready");
  show(0);
}})();
</script>
</body>
</html>
"""


def _copy_vendored_mermaid(dest_dir: Path) -> None:
    """Write the vendored Mermaid + ELK-layout bundles next to an emitted HTML.

    Both are classic-script globals copied as sidecars so the HTML renders
    fully offline from ``file://`` — Mermaid for the diagrams and the
    pre-bundled ELK layout loader the Container view uses (with a dagre
    fallback baked into the page if the loader is absent).

    Args:
        dest_dir: Directory the HTML was written to; the sidecar JS files land
            here as ``mermaid.min.js`` and ``mermaid-layout-elk.iife.min.js``.
    """
    for name in (MERMAID_JS_NAME, MERMAID_ELK_JS_NAME):
        src = resources.files("forge").joinpath(f"data/{name}")
        (dest_dir / name).write_bytes(src.read_bytes())


def _warn_unmatched(unmatched: list[str]) -> None:
    """Log a coverage warning naming modules in no component.

    Args:
        unmatched: Module names that matched no component prefix.
    """
    if unmatched:
        logger.warning(
            "%d module(s) match no [tool.forge.c4.components] prefix and are "
            "absent from the diagram: %s",
            len(unmatched),
            ", ".join(unmatched),
        )


def _dead_prefixes(
    components: tuple[Component, ...], modules: list[str]
) -> list[tuple[str, str]]:
    """Find declared component prefixes that match zero discovered modules.

    The mirror of ``unmatched`` (modules with no component): here a prefix a
    ``[[component]]`` declares — a typo or a since-deleted module — matches
    nothing in the real import graph. Undetectable from rendered-text drift
    (a dead prefix simply contributes no box), so it only surfaces under the
    strict-coverage gate.

    Args:
        components: Declared components with their prefixes.
        modules: All discovered module names (the import-graph universe).

    Returns:
        ``(component name, dead prefix)`` pairs in declaration order, one per
        prefix matching no module.
    """
    return [
        (comp.name, prefix)
        for comp in components
        for prefix in comp.prefixes
        if not any(under_module_prefix(module, prefix) for module in modules)
    ]


def _check_strict_coverage(
    config: C4Config, modules: list[str], unmatched: list[str]
) -> int:
    """Fail ``--check`` on incomplete or dead component coverage.

    Enforces the two gaps rendered-text drift cannot catch: a real module
    mapped to no component (the map silently rots as modules are added), and
    a declared prefix that matches no real module (a typo / dead prefix). Both
    are logged as errors so the fix is actionable.

    Args:
        config: The loaded model (its ``components`` are validated).
        modules: All discovered module names (the import-graph universe).
        unmatched: Modules matching no component prefix.

    Returns:
        ``1`` when any unmapped module or dead prefix is found, else ``0``.
    """
    rc = 0
    if unmatched:
        logger.error(
            "strict_coverage: %d module(s) map to no [[component]] and would "
            "silently rot out of the map: %s",
            len(unmatched),
            ", ".join(unmatched),
        )
        rc = 1
    dead = _dead_prefixes(config.components, modules)
    if dead:
        logger.error(
            "strict_coverage: %d declared component prefix(es) match no real "
            "module (typo or dead prefix): %s",
            len(dead),
            ", ".join(f"{name!r} → {prefix!r}" for name, prefix in dead),
        )
        rc = 1
    return rc


def _check_required_relationships(built: BuiltModel) -> int:
    """Fail ``--check`` on a ``required`` relationship the imports do not back.

    The model's must-reach half: a declared edge marked ``required`` asserts
    that the source component's code really is built on the destination's,
    and this is what turns the assertion into a finding when it is not.
    Reach is transitive and answered over the **runtime** import graph, with
    imports that exist only for type checkers left out: a contract claiming
    code is built on other code must not be satisfied by an import erased at
    runtime. That is the same graph the layering audit answers
    ``composes_all_of`` over, so the two agree.

    Args:
        built: The assembled model, for its relationships, module→component
            assignment and import graph.

    Returns:
        ``1`` when any required relationship is unsatisfied, else ``0``.
    """
    required = [rel for rel in built.config.relationships if rel.required]
    if not required:
        return 0
    runtime = built.runtime_graph
    modules_of: dict[str, set[str]] = {}
    for module, name in built.assigned.items():
        modules_of.setdefault(name, set()).add(module)
    rc = 0
    for rel in required:
        sources = modules_of.get(rel.source, set())
        targets = modules_of.get(rel.destination, set())
        if not sources or not targets:
            empty = rel.source if not sources else rel.destination
            logger.error(
                "required relationship %r -> %r: component %r matches no real "
                "module, so the contract cannot be checked.",
                rel.source,
                rel.destination,
                empty,
            )
            rc = 1
            continue
        if not transitive_closure(runtime, sources) & targets:
            logger.error(
                "required relationship unsatisfied: no module of %r imports %r, "
                "directly or transitively. Either the dependency is missing or "
                "the contract is wrong.",
                rel.source,
                rel.destination,
            )
            rc = 1
    return rc


README_C4_START = "<!-- forge:c4:start -->"
README_C4_END = "<!-- forge:c4:end -->"


def _readme_block_body(views: list[tuple[str, str]]) -> str:
    """Render what sits between the README C4 markers.

    One heading and one fence per C4 level, overview first, so the page is read
    as progressive zoom rather than as a single diagram holding every element
    at once — which is the shape the levels exist to avoid.

    Args:
        views: Ordered ``(label, Mermaid source)`` pairs, from
            :func:`_build_views` in canonical mode.

    Returns:
        The region text, newline-delimited from both markers.
    """
    parts = [
        (
            "\n<!-- Generated by forge-gen-c4 — do not edit by hand; "
            "regenerate with `forge-gen-c4`. -->\n"
        )
    ]
    for label, source in views:
        # A source without its trailing newline would swallow the closing
        # fence and corrupt the page silently, so never trust it to carry one.
        body = source if source.endswith("\n") else f"{source}\n"
        parts.append(f"\n### {label}\n\n```mermaid\n{body}```\n")
    return "".join(parts)


def render_readme_block(views: list[tuple[str, str]]) -> str:
    """Render the managed README block embedding one diagram per C4 level.

    Args:
        views: Ordered ``(label, Mermaid source)`` pairs, from
            :func:`_build_views` in canonical mode.

    Returns:
        The full marker-delimited block, ready to splice into the README.
    """
    return f"{README_C4_START}{_readme_block_body(views)}{README_C4_END}"


def _readme_path(root: Path, config: C4Config) -> Path:
    """Return the configured README path under *root*.

    Args:
        root: Repository root directory.
        config: The model config (its ``readme`` key names the file).

    Returns:
        Absolute path to the README the C4 block is managed in.
    """
    return _safe_out_path(root, config.readme)


def sync_readme(
    root: Path, config: C4Config, views: list[tuple[str, str]], *, check: bool
) -> int:
    """Write or verify the managed C4 block inside the configured README.

    Args:
        root: Repository root directory.
        config: The model config (must have a non-empty ``readme``).
        views: Ordered ``(label, Mermaid source)`` pairs to embed, one per
            C4 level.
        check: When ``True``, verify the block is in sync without writing.

    Returns:
        ``0`` on success / in-sync; ``1`` when the README or its markers are
        missing, or (in check mode) the embedded block has drifted.
    """
    path = _readme_path(root, config)
    if not path.is_file():
        logger.error("README %s not found for C4 block.", config.readme)
        return 1
    current = path.read_text()
    updated = replace_region(
        current, README_C4_START, README_C4_END, _readme_block_body(views)
    )
    if updated is None:
        logger.error(
            "README %s lacks the %s / %s markers — add them where the diagram "
            "should appear.",
            config.readme,
            README_C4_START,
            README_C4_END,
        )
        return 1
    if check:
        if updated != current:
            logger.error(
                "README %s C4 block is out of sync — run `%s`.",
                config.readme,
                REGEN_CMD,
            )
            return 1
        return 0
    path.write_text(updated)
    logger.info("Updated C4 block in %s.", config.readme)
    return 0


def _emit_mermaid(
    root: Path, config: C4Config, edges: set[tuple[str, str]], output: str | None
) -> int:
    """Print or write the canonical Mermaid source.

    Args:
        root: Repository root directory (bounds a file write).
        config: The model skeleton.
        edges: Derived component edges.
        output: Output path, ``"-"``/``None`` for stdout.

    Returns:
        Always ``0`` (a pure render with no drift semantics).
    """
    # Canonical Mermaid — same content as the README block. `active`/`hidden`
    # (applied in main) affects it; the view-only tag filter deliberately does
    # not, so `--format mermaid` and the committed README diagram never diverge.
    mermaid = render_mermaid(config, edges)
    if not output or output == "-":
        sys.stdout.write(mermaid)
    else:
        _safe_out_path(root, output).write_text(mermaid)
    return 0


def _route_view(
    config: C4Config, edges: set[tuple[str, str]], focus: str
) -> str | None:
    """Render a component graph scoped to one element and its direct neighbours.

    Isolates a single relationship path out of a dense Container view: keeps the
    focus component plus every component one edge hop away (either direction),
    drops persons / externals, and keeps only the containers that still own a
    kept component. Reuses :func:`render_mermaid` on the pruned model. Adjacency
    honours the Component view's edge-source mode (``component_edges`` falling
    back to ``edges``): under a ``"declared"`` mode, import-derived edges neither
    scope the view nor render, so a neighbour is pulled in only when an edge to
    it will actually be drawn — no orphan boxes.

    Args:
        config: The (already tag-filtered) model skeleton.
        edges: Derived component-to-component edges for the visible set.
        focus: Component display name the sub-view centres on.

    Returns:
        Deterministic Mermaid source, or ``None`` when *focus* names no component
        that participates in a scoped edge (nothing to route).
    """
    component_mode = config.component_edges or config.edges
    include_derived = _includes_derived(component_mode)
    adjacency = {(r.source, r.destination) for r in config.relationships}
    if include_derived:
        adjacency |= set(edges)
    if not any(focus in pair for pair in adjacency):
        return None
    keep = (
        {focus}
        | {dst for src, dst in adjacency if src == focus}
        | {src for src, dst in adjacency if dst == focus}
    )
    components = tuple(c for c in config.components if c.name in keep)
    if not components:
        return None
    owner = _component_owner(config)
    kept_containers = {owner.get(c.name) for c in components}
    containers = tuple(c for c in config.containers if c.name in kept_containers)
    kept_edges = (
        {(src, dst) for src, dst in edges if src in keep and dst in keep}
        if include_derived
        else set()
    )
    relationships = tuple(
        r for r in config.relationships if r.source in keep and r.destination in keep
    )
    scoped = replace(
        config,
        persons=(),
        externals=(),
        containers=containers,
        components=components,
        relationships=relationships,
        edges=component_mode,
    )
    return render_mermaid(scoped, kept_edges)


def _build_views(
    config: C4Config, edges: set[tuple[str, str]], *, canonical: bool = False
) -> list[tuple[str, str]]:
    """Build the ``(view label, Mermaid source)`` pairs for the levelled outputs.

    Single source of truth for the view set every levelled surface renders:
    System Context, Containers, then one Component view per container that *owns*
    components — an empty container (e.g. an infrastructure unit) is skipped so it
    produces no blank tab/page — honouring each view's edge-source mode.

    Args:
        config: The model skeleton.
        edges: Derived component edges.
        canonical: Skip the view-level tag filters and the ``route_views``
            extras. The committed README block is documented as the
            unfiltered picture, so two repos sharing a model commit the same
            diagrams; the browsable HTML and PDF are the surfaces a consumer
            slims.

    Returns:
        Ordered ``(label, Mermaid source)`` pairs.
    """
    if not canonical:
        # View-level tag filtering (the DSL is left canonical); active/hidden
        # was already applied model-wide in main().
        config, edges = _visible_config(
            config,
            edges,
            include_tags=config.render.include_tags,
            exclude_tags=config.render.exclude_tags,
        )
    container_mode = config.container_edges or config.edges
    component_mode = config.component_edges or config.edges
    container_edges = _derive_container_edges(
        config, edges, include_derived=_includes_derived(container_mode)
    )
    views = [
        ("System Context", _render_mermaid_system_context(config)),
        ("Containers", _render_mermaid_containers(config, container_edges)),
    ]
    views += [
        (
            f"{container.name} Components",
            _render_mermaid_components_for(
                config,
                container,
                idx,
                edges,
                include_derived=_includes_derived(component_mode),
            ),
        )
        for idx, container in enumerate(config.containers)
        if _components_for_container(config, container, idx)
    ]
    if canonical:
        return views
    for focus in config.render.route_views:
        source = _route_view(config, edges, focus)
        if source is None:
            logger.warning(
                "route_views: %r matches no connected component; skipped", focus
            )
            continue
        views.append((f"{focus} — Route", source))
    return views


def _render_view_pdf_html(config: C4Config, label: str, mermaid_src: str) -> str:
    """Build a minimal single-view HTML that self-sizes its ``@page`` to the diagram.

    One title + one diagram, using the same ``mermaid.initialize`` options as the
    tabbed HTML (so the layout/aspect matches). After Mermaid renders, inline JS
    measures the SVG (and the title, which is *visible* here — unlike the tabbed
    page where it is hidden until print) and sets a single ``@page`` that exactly
    bounds title + diagram + margin. The browser then prints it to **one tight
    page** — no letterbox, no title/diagram break desync, no trailing sheet. One
    file per view; the pages are concatenated afterwards.

    Args:
        config: The model skeleton (for the render options + margin).
        label: The view's title.
        mermaid_src: The view's Mermaid source.

    Returns:
        A complete single-view HTML document.
    """
    init_options = _mermaid_init_options(config.render, layout_var="c4layout")
    elk_loader = _elk_loader_js(_embed_json(config.render.layout))
    margin_px = round(config.render.pdf_margin * _PX_PER_MM)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(config.system)}</title>
<style>
  html, body {{ margin: 0; padding: 0; }}
  body {{ font-family: system-ui, sans-serif; color: #1a1a1a; }}
  #c4t {{ font-weight: bold; font-size: 14px; margin: 0 0 8px; padding: 0; }}
  /* Reset the <pre>/div default margins so the tight @page can't overflow onto
     a second same-sized sheet. */
  #c4d, #c4d pre.mermaid {{ margin: 0; padding: 0; }}
  #c4d svg {{ max-width: none !important; display: block; }}
</style>
</head>
<body>
<div id="c4t">{html.escape(label)}</div>
<div id="c4d"><pre class="mermaid">
{html.escape(mermaid_src)}</pre></div>
<script src="{MERMAID_JS_NAME}"></script>
<script src="{MERMAID_ELK_JS_NAME}"></script>
<script>
{elk_loader}
mermaid.initialize({init_options});
// Single diagram, rendered with an explicit id via mermaid.render() (never
// mermaid.run(), whose Date.now() ids collide across fast ELK renders — #150).
var pre = document.querySelector("#c4d pre.mermaid");
mermaid.render("c4-view", pre.textContent).then(function (out) {{
  var holder = document.createElement("div");
  holder.innerHTML = out.svg;
  var svg = holder.querySelector("svg");
  pre.replaceWith(svg);
  if (out.bindFunctions) {{ out.bindFunctions(svg); }}
  var title = document.getElementById("c4t");
  var r = svg.getBoundingClientRect();
  var th = Math.ceil(title.getBoundingClientRect().height) + 8;
  var w = Math.ceil(r.width);
  var h = Math.ceil(r.height);
  // Pin the SVG so the print layout matches what we measured.
  svg.setAttribute("width", w);
  svg.setAttribute("height", h);
  svg.style.maxWidth = "none";
  var m = {margin_px};
  var st = document.createElement("style");
  st.textContent =
    "@page {{ size: " + (w + 2 * m) + "px " + (h + th + 2 * m + 4) +
    "px; margin: " + m + "px; }}";
  document.head.appendChild(st);
  document.title = "c4-ready";
}}).catch(function (err) {{
  console.warn("c4: view render failed:", err);
  document.title = "c4-ready";
}});
</script>
</body>
</html>
"""


def _find_pdf_merger() -> str | None:
    """Locate a PDF concatenation tool for stitching the per-view PDFs.

    Returns:
        The path to the first available tool in :data:`_PDF_MERGERS`, or ``None``
        when none is installed (the caller falls back to a single-document print).
    """
    for name in _PDF_MERGERS:
        found = shutil.which(name)
        if found:
            return found
    return None


def _merge_pdfs(merger: str, parts: list[Path], out_path: Path) -> None:
    """Concatenate *parts* into *out_path* with the detected *merger*.

    Args:
        merger: Path to ``pdfunite`` or ``qpdf``.
        parts: The per-view single-page PDFs, in display order.
        out_path: Destination combined PDF.

    Raises:
        subprocess.CalledProcessError: If the merge tool exits non-zero.
        subprocess.TimeoutExpired: If the merge exceeds the hard timeout.
    """
    part_paths = [os.fspath(p) for p in parts]
    if Path(merger).name.startswith("qpdf"):
        cmd = [merger, "--empty", "--pages", *part_paths, "--", os.fspath(out_path)]
    else:  # pdfunite: pdfunite in1.pdf in2.pdf ... out.pdf
        cmd = [merger, *part_paths, os.fspath(out_path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=_HEADLESS_TIMEOUT_S)


def _render_pdf_per_view(
    browser: str,
    merger: str,
    config: C4Config,
    views: list[tuple[str, str]],
    out_path: Path,
) -> None:
    """Print each view to its own tight single-page PDF, then merge them.

    This is the default backend: each diagram is measured and sized in isolation
    (its title is visible, its page bounds it exactly), so there is no letterbox,
    no title/diagram break desync, and no trailing sheet — one page per view.

    Args:
        browser: Chromium-family executable.
        merger: PDF concatenation tool (``pdfunite`` / ``qpdf``).
        config: The model skeleton.
        views: ``(label, Mermaid source)`` pairs.
        out_path: Destination combined PDF.

    Raises:
        subprocess.CalledProcessError: If the browser or merge tool exits non-zero.
        subprocess.TimeoutExpired: If any print or merge step exceeds the hard timeout.
    """
    with tempfile.TemporaryDirectory(prefix="forge-c4-") as workdir:
        work = Path(workdir)
        _copy_vendored_mermaid(work)
        parts: list[Path] = []
        with progress_logger("c4: per-view PDF"):
            for index, (label, src) in enumerate(views):
                view_html = work / f"view{index}.html"
                view_html.write_text(_render_view_pdf_html(config, label, src))
                view_pdf = work / f"view{index}.pdf"
                _print_html_to_pdf(browser, view_html, view_pdf)
                parts.append(view_pdf)
        _merge_pdfs(merger, parts, out_path)


def _render_pdf_single_doc(
    browser: str, config: C4Config, views: list[tuple[str, str]], out_path: Path
) -> None:
    """Print the whole tabbed HTML to a PDF in one browser pass.

    The fallback used when no merge tool is available, or when the consumer picks
    an explicit fixed-page ``pdf_fit`` (``contain`` / ``width``). The page layout
    is determined by the CSS that ``render_html`` emits for ``config.render.pdf_fit``.

    Args:
        browser: Chromium-family executable.
        config: The model skeleton.
        views: ``(label, Mermaid source)`` pairs.
        out_path: Destination PDF.

    Raises:
        subprocess.CalledProcessError: If the browser exits non-zero.
        subprocess.TimeoutExpired: If the print exceeds the hard timeout.
    """
    with tempfile.TemporaryDirectory(prefix="forge-c4-") as workdir:
        work = Path(workdir)
        html_path = work / "architecture.html"
        html_path.write_text(render_html(config, views))
        _copy_vendored_mermaid(work)
        _print_html_to_pdf(browser, html_path, out_path)


def _emit_html(
    root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace
) -> int:
    """Write or verify the offline HTML view (+ vendored Mermaid sidecar).

    Args:
        root: Repository root directory.
        config: The model skeleton.
        edges: Derived component edges.
        args: Parsed CLI args (``check``, ``output``).

    Returns:
        Exit code from the write or the drift check.
    """
    content = render_html(config, _build_views(config, edges))
    out_relpath = args.output or DEFAULT_HTML_OUTPUT
    if args.check:
        return check_doc_drift(root, out_relpath, content, f"{REGEN_CMD} --format html")
    if out_relpath == "-":
        sys.stdout.write(content)
        return 0
    out_path = _safe_out_path(root, out_relpath)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content)
    _copy_vendored_mermaid(out_path.parent)
    logger.info(
        "Wrote %s + %s sidecar (renders offline).", out_relpath, MERMAID_JS_NAME
    )
    return 0


def _find_headless_browser() -> str | None:
    """Locate an installed Chromium-family browser for headless PDF printing.

    Resolution order: the ``FORGE_C4_BROWSER`` override, then the known macOS
    app-bundle paths, then PATH command names (Linux/Windows). Any of Chrome,
    Chromium, Edge, or Brave works — they share the ``--headless
    --print-to-pdf`` interface.

    Returns:
        An executable path, or ``None`` when no supported browser is found.
    """
    override = os.environ.get(_BROWSER_ENV)
    if override:
        if Path(override).is_file() and os.access(override, os.X_OK):
            return override
        logger.warning(
            "%s=%r is not an executable file; ignoring it and auto-detecting.",
            _BROWSER_ENV,
            override,
        )
        return None
    for path in _BROWSER_APP_PATHS:
        if Path(path).exists():
            return path
    for command in _BROWSER_COMMANDS:
        found = shutil.which(command)
        if found:
            return found
    return None


def _headless_base_cmd(browser: str) -> list[str]:
    """Return the argv prefix shared by the PDF-print and SVG-dump backends.

    The offline / non-interactive flag set both :func:`_print_html_to_pdf` and
    :func:`_render_view_svg` rely on lives here in one place, so a new safety or
    offline flag cannot be added to one backend and silently forgotten in the
    other. Each caller appends its format-specific flags (``--print-to-pdf`` /
    ``--dump-dom``) and the ``file://`` page URI.

    Args:
        browser: Path to the Chromium-family executable.

    Returns:
        The executable followed by the shared headless flags.
    """
    return [
        browser,
        "--headless",
        # --no-sandbox: the Chromium sandbox needs a writable user-data dir /
        # namespaces forge can't assume in CI containers, and the only input is
        # forge's own locally generated file:// page — no untrusted web content.
        "--no-sandbox",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        "--disable-extensions",
        "--hide-scrollbars",
        # A large viewport so a wide diagram lays out + measures at full size
        # (Chrome's ~800px default would cram it and mis-measure the bounds).
        f"--window-size={_HEADLESS_WINDOW_SIZE}",
        f"--virtual-time-budget={_HEADLESS_VIRTUAL_TIME_BUDGET_MS}",
    ]


def _print_html_to_pdf(browser: str, html_path: Path, pdf_path: Path) -> None:
    """Drive *browser* headlessly to print *html_path* to *pdf_path*.

    Mermaid renders the diagrams client-side, so the browser engine — not forge
    — produces the vector PDF; the ``@media print`` rules in the page lay every
    view out one-per-page. The shared offline/non-interactive flags come from
    :func:`_headless_base_cmd`.

    Args:
        browser: Path to the Chromium-family executable.
        html_path: The offline HTML to render (loaded over ``file://``).
        pdf_path: Destination PDF path.

    Raises:
        subprocess.CalledProcessError: If the browser exits non-zero.
        subprocess.TimeoutExpired: If the print exceeds the hard timeout.
    """
    cmd = [
        *_headless_base_cmd(browser),
        "--no-pdf-header-footer",
        f"--print-to-pdf={os.fspath(pdf_path)}",
        html_path.as_uri(),
    ]
    subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        timeout=_HEADLESS_TIMEOUT_S,
    )


def _emit_pdf(
    root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace
) -> int:
    """Render the C4 views to a vector PDF via a headless browser.

    In the default ``auto`` mode (with a merge tool available), renders each
    view to its own minimal HTML file, prints each to a single-page PDF, then
    concatenates. Falls back to printing the full tabbed HTML in one browser
    pass when no merge tool is found or when the consumer sets an explicit
    fixed-page ``pdf_fit``. The PDF is a binary, non-deterministic artifact,
    so ``--check`` has nothing to verify — it is a no-op (never writes) rather
    than silently regenerating.

    Args:
        root: Repository root directory.
        config: The model skeleton.
        edges: Derived component edges.
        args: Parsed CLI args (``check``, ``output``).

    Returns:
        ``0`` on a successful write (or a skipped ``--check``); ``1`` when no
        browser is found or the headless print fails.
    """
    if args.check:
        logger.info(
            "PDF output has no drift check (binary, non-deterministic); "
            "--check skips it. Regenerate with `%s --format pdf`.",
            REGEN_CMD,
        )
        return 0
    browser = _find_headless_browser()
    if browser is None:
        logger.error(
            "No headless-capable browser found for PDF export. Install Chrome / "
            "Chromium / Edge / Brave, set %s=/path/to/browser, or open the "
            "`--format html` page and Print → Save as PDF.",
            _BROWSER_ENV,
        )
        return 1
    out_relpath = args.output or DEFAULT_PDF_OUTPUT
    out_path = _safe_out_path(root, out_relpath)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    views = _build_views(config, edges)
    # Default (`pdf_fit="auto"`): one tight page per view via per-view render +
    # merge — needs a merge tool. An explicit fixed-page fit, or a missing merge
    # tool, uses the single-document print instead.
    merger = _find_pdf_merger()
    want_per_view = config.render.pdf_fit == "auto" and bool(views)
    if want_per_view and merger is None:
        logger.warning(
            "No PDF merge tool (pdfunite/qpdf) found — falling back to a "
            "single-document print (fixed pages, may letterbox). Install poppler "
            "(pdfunite) for tight one-page-per-view output.",
        )
    try:
        if want_per_view and merger is not None:
            _render_pdf_per_view(browser, merger, config, views, out_path)
        else:
            _render_pdf_single_doc(browser, config, views, out_path)
    except subprocess.TimeoutExpired:
        logger.exception("PDF render timed out after %ss.", _HEADLESS_TIMEOUT_S)
        return 1
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip()
        logger.exception("Headless browser / merge failed for the PDF: %s", detail)
        return 1
    logger.info("Wrote %s (via %s).", out_relpath, Path(browser).name)
    return 0


_SVG_RE = re.compile(r'<pre id="c4svg">(.*)</pre>', re.DOTALL)
_SVG_XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>\n'


def _render_view_svg_html(config: C4Config, label: str, mermaid_src: str) -> str:
    """Build a single-view HTML that emits its rendered SVG as serialized XML.

    Unlike :func:`_render_view_pdf_html` (which lays the SVG out for printing),
    this renders the diagram, pins its intrinsic ``width``/``height`` so the
    standalone file opens at natural size, then replaces the page body with a
    ``<pre id="c4svg">`` holding ``XMLSerializer``'s output. Serializing in the
    browser yields **well-formed XML** (proper self-closing tags, namespaces) —
    which a raw ``--dump-dom`` HTML serialization of the live ``<svg>`` does not
    guarantee (Mermaid's ``foreignObject`` labels carry HTML void elements).
    :func:`_extract_svg` reads that ``<pre>`` back and HTML-unescapes it.

    Args:
        config: The model skeleton (for the render/layout options).
        label: The view's title, set as the page's initial ``<title>``; the
            script overwrites it to the ``"c4-ready"`` readiness marker once the
            render settles, so it never reaches the dumped DOM
            :func:`_extract_svg` reads. Kept to match
            :func:`_render_view_pdf_html`'s signature so the caller's view loop
            stays symmetric.
        mermaid_src: The view's Mermaid source.

    Returns:
        A complete single-view HTML document.
    """
    init_options = _mermaid_init_options(config.render, layout_var="c4layout")
    elk_loader = _elk_loader_js(_embed_json(config.render.layout))
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{html.escape(label)}</title></head>
<body>
<pre class="mermaid" style="display:none">
{html.escape(mermaid_src)}</pre>
<script src="{MERMAID_JS_NAME}"></script>
<script src="{MERMAID_ELK_JS_NAME}"></script>
<script>
{elk_loader}
mermaid.initialize({init_options});
var src = document.querySelector("pre.mermaid").textContent;
// Explicit id (never mermaid.run(), whose Date.now() ids collide — #150).
mermaid.render("c4-view", src).then(function (out) {{
  var holder = document.createElement("div");
  holder.innerHTML = out.svg;
  var svg = holder.querySelector("svg");
  // Attach to the document first so it lays out — a detached node measures 0.
  // Mermaid's own max-width style caps width:100% at the intrinsic size, so
  // the measured rect is the natural diagram size.
  document.body.replaceChildren(svg);
  var r = svg.getBoundingClientRect();
  // Pin intrinsic size so the standalone file isn't width:100%/zero-height.
  svg.setAttribute("width", Math.ceil(r.width));
  svg.setAttribute("height", Math.ceil(r.height));
  var xml = new XMLSerializer().serializeToString(svg);
  var pre = document.createElement("pre");
  pre.id = "c4svg";
  pre.textContent = xml;
  document.body.replaceChildren(pre);
  document.title = "c4-ready";
}}).catch(function (err) {{
  console.warn("c4: svg render failed:", err);
  document.title = "c4-ready";
}});
</script>
</body>
</html>
"""


def _extract_svg(dom: str) -> str | None:
    """Pull the serialized SVG XML back out of the dumped page DOM.

    :func:`_render_view_svg_html` parks ``XMLSerializer``'s output inside a
    ``<pre id="c4svg">`` (so it survives ``--dump-dom``'s HTML serialization as
    escaped text); this reads that text node and HTML-unescapes it into the
    well-formed SVG document, with an XML declaration prepended.

    Args:
        dom: The full serialized DOM emitted by the headless browser's
            ``--dump-dom`` after Mermaid finished rendering.

    Returns:
        The standalone SVG document text, or ``None`` when the marker ``<pre>``
        is absent (the render failed or had not settled).
    """
    match = _SVG_RE.search(dom)
    if match is None or not match.group(1).strip():
        return None
    return _SVG_XML_DECL + html.unescape(match.group(1).strip()) + "\n"


def _render_view_svg(browser: str, html_path: Path) -> str | None:
    """Drive *browser* headlessly to render one view's HTML and return its SVG.

    Mermaid renders client-side, so the browser engine — not forge — produces the
    vector SVG; ``--dump-dom`` serializes the post-render DOM and
    ``--virtual-time-budget`` gives Mermaid's async render wall-clock to settle
    first (the same wait the PDF backend relies on). The extracted ``<svg>`` is
    self-contained, so it needs no external CSS. Flags keep the run offline and
    non-interactive, mirroring :func:`_print_html_to_pdf`.

    Args:
        browser: Path to the Chromium-family executable.
        html_path: The offline single-view HTML to render (loaded over
            ``file://``).

    Returns:
        The standalone SVG text, or ``None`` when the page produced no ``<svg>``.

    Raises:
        subprocess.CalledProcessError: If the browser exits non-zero.
        subprocess.TimeoutExpired: If the render exceeds the hard timeout.
    """
    cmd = [*_headless_base_cmd(browser), "--dump-dom", html_path.as_uri()]
    proc = subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
        timeout=_HEADLESS_TIMEOUT_S,
    )
    return _extract_svg(proc.stdout)


def _svg_view_path(base: Path, label: str) -> Path:
    """Return the per-view SVG file path for *label* next to *base*.

    Args:
        base: The base output path (e.g. ``docs/architecture.svg``).
        label: The view's display title.

    Returns:
        ``<base-dir>/<base-stem>.<slug>.svg`` — one deterministic file per view.
    """
    stem = base.name[: -len(base.suffix)] if base.suffix else base.name
    return base.parent / f"{stem}.{_slug(label)}.svg"


def _report_svg_outcome(browser: str, written: list[str], failed: list[str]) -> int:
    """Log the SVG run's result and map it to an exit code.

    Args:
        browser: Path of the headless browser that rendered the views.
        written: Repo-relative paths of the SVG files written.
        failed: Labels of the views that yielded no ``<svg>``.

    Returns:
        ``1`` when nothing was written or any view failed, else ``0``.
    """
    if not written:
        logger.error("No SVG views were written (no renderable views).")
        return 1
    logger.info(
        "Wrote %d SVG view(s) (via %s): %s",
        len(written),
        Path(browser).name,
        ", ".join(written),
    )
    if failed:
        # A view Mermaid could not draw used to warn and leave the exit code at
        # 0, so a diagram went missing while the command reported success. The
        # run is only as good as its worst view.
        logger.error(
            "%d view(s) did not render, so the diagram is incomplete: %s. "
            "Mermaid could not parse them — check the model's labels and tags.",
            len(failed),
            ", ".join(repr(label) for label in failed),
        )
        return 1
    return 0


def _emit_svg(
    root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace
) -> int:
    """Render each C4 view to its own standalone vector SVG via a headless browser.

    One ``.svg`` per view (System Context, Containers, each Component / route
    view), written next to ``--output`` as ``<stem>.<view-slug>.svg``. Reuses the
    same offline HTML + installed Chromium-family browser as ``--format pdf`` (no
    new dependency, no network), capturing Mermaid's rendered ``<svg>`` via
    ``--dump-dom``. Like PDF, the SVG is a browser-rendered artifact whose exact
    coordinates are not reproducible across engines, so ``--check`` is a no-op
    rather than a drift gate.

    Args:
        root: Repository root directory.
        config: The model skeleton.
        edges: Derived component edges.
        args: Parsed CLI args (``check``, ``output``).

    Returns:
        ``0`` on a successful write (or a skipped ``--check``); ``1`` when no
        browser is found, the headless render fails, or any view yields no
        ``<svg>`` (the other views are still written).
    """
    if args.check:
        logger.info(
            "SVG output has no drift check (browser-rendered, non-reproducible "
            "coordinates); --check skips it. Regenerate with `%s --format svg`.",
            REGEN_CMD,
        )
        return 0
    browser = _find_headless_browser()
    if browser is None:
        logger.error(
            "No headless-capable browser found for SVG export. Install Chrome / "
            "Chromium / Edge / Brave, or set %s=/path/to/browser.",
            _BROWSER_ENV,
        )
        return 1
    base = _safe_out_path(root, args.output or DEFAULT_SVG_OUTPUT)
    base.parent.mkdir(parents=True, exist_ok=True)
    views = _build_views(config, edges)
    written: list[str] = []
    failed: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="forge-c4-") as workdir:
            work = Path(workdir)
            _copy_vendored_mermaid(work)
            with progress_logger("c4: per-view SVG"):
                for index, (label, src) in enumerate(views):
                    view_html = work / f"view{index}.html"
                    view_html.write_text(_render_view_svg_html(config, label, src))
                    svg = _render_view_svg(browser, view_html)
                    if svg is None:
                        failed.append(label)
                        continue
                    out_path = _svg_view_path(base, label)
                    out_path.write_text(svg, encoding="utf-8")
                    written.append(os.path.relpath(out_path, root))
    except subprocess.TimeoutExpired:
        logger.exception("SVG render timed out after %ss.", _HEADLESS_TIMEOUT_S)
        return 1
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()
        logger.exception("Headless browser failed for the SVG: %s", detail)
        return 1
    return _report_svg_outcome(browser, written, failed)


def _emit_dsl(
    root: Path, config: C4Config, edges: set[tuple[str, str]], args: argparse.Namespace
) -> int:
    """Write or verify the canonical DSL artifact and the README C4 block.

    The DSL is the committed source of truth; when ``[tool.forge.c4].readme``
    is set, the README's managed Mermaid block is kept in lockstep — so a
    structural change that is not regenerated fails ``--check`` at the next
    commit / PR.

    Args:
        root: Repository root directory.
        config: The model skeleton.
        edges: Derived component edges.
        args: Parsed CLI args (``check``, ``output``).

    Returns:
        Exit code: non-zero if the DSL or the README block is missing or
        (in check mode) has drifted.
    """
    dsl = render_dsl(config, edges)
    out_relpath = args.output or (config.output or DEFAULT_OUTPUT)
    if out_relpath == "-":
        sys.stdout.write(dsl)
        return 0
    if args.check:
        rc = check_doc_drift(root, out_relpath, dsl, REGEN_CMD)
        if config.readme:
            rc = max(
                rc,
                sync_readme(
                    root,
                    config,
                    _build_views(config, edges, canonical=True),
                    check=True,
                ),
            )
        return rc
    out_path = _safe_out_path(root, out_relpath)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dsl)
    logger.info("Wrote %s (%d component edges).", out_relpath, dsl.count(" -> "))
    if config.readme:
        return sync_readme(
            root, config, _build_views(config, edges, canonical=True), check=False
        )
    return 0


def main() -> int:
    """Generate or verify the C4 artifacts (DSL + README block, or HTML).

    Returns:
        Exit code: ``0`` on a successful write/print or in-sync check;
        ``1`` on drift, a missing artifact, absent ``[tool.forge.c4]``,
        an invalid model configuration (e.g. an unknown container name),
        or — under ``--check`` with ``strict_coverage`` enabled — an
        unmapped module or a dead component prefix. Under ``--check`` an
        unsatisfied ``required`` relationship also returns ``1``, with no
        config gate.
    """
    args = _parse_args()
    root = repo_root()
    try:
        built = build_model(root, _resolve_roots(root, args.roots))
    except ValueError:
        logger.exception("Invalid C4 model")
        return 1
    if built is None:
        logger.error(
            "No [tool.forge.c4] config found — add it to pyproject.toml (or a "
            "c4.toml) to enable C4 generation (see docs/c4-architecture.md).",
        )
        return 1
    config, edges = built.config, built.edges
    _warn_unmatched(built.unmatched)
    # The strict-coverage gate is a --check-only concern and format-agnostic:
    # it validates the model↔import-graph mapping, not any rendered artifact.
    # Run it against the full (pre-visibility) module set so hidden elements
    # still count toward "every module accounted for".
    strict_rc = (
        _check_strict_coverage(config, built.modules, built.unmatched)
        if args.check and config.strict_coverage
        else 0
    )
    # Same reasoning, but no config gate: `required` is already per-edge
    # opt-in, the finest gate there is. Hidden and tag-filtered components
    # still carry their contracts, so this runs pre-visibility too.
    required_rc = _check_required_relationships(built) if args.check else 0
    # active/hidden filtering is model-level — it slims every output (DSL,
    # README, mermaid, HTML, PDF). Tag filtering is view-level and applied per
    # view emitter, so the committed DSL stays canonical.
    config, edges = _visible_config(config, edges)

    if args.format == "mermaid":
        emit_rc = _emit_mermaid(root, config, edges, args.output)
    elif args.format == "html":
        emit_rc = _emit_html(root, config, edges, args)
    elif args.format == "pdf":
        emit_rc = _emit_pdf(root, config, edges, args)
    elif args.format == "svg":
        emit_rc = _emit_svg(root, config, edges, args)
    else:
        emit_rc = _emit_dsl(root, config, edges, args)
    return max(strict_rc, required_rc, emit_rc)


def _parse_args() -> argparse.Namespace:
    """Parse the ``forge-gen-c4`` command-line arguments.

    Returns:
        Parsed arguments with ``format``, ``roots``, ``check``, ``output``.
    """
    parser = argparse.ArgumentParser(
        prog="forge-gen-c4",
        description=(
            "Generate a C4 architecture model from the import graph + a "
            "[tool.forge.c4] / c4.toml model. Emits Structurizr DSL (default), "
            "a self-contained offline HTML view, a vector PDF, per-view SVG "
            "files, or raw Mermaid."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("dsl", "html", "pdf", "svg", "mermaid"),
        default="dsl",
        help=(
            "Output: 'dsl' (Structurizr + README block, default), "
            "'html' (offline view), 'pdf' (vector PDF via a headless browser), "
            "'svg' (one vector SVG file per view, via a headless browser), "
            "or 'mermaid' (raw Mermaid to stdout)."
        ),
    )
    parser.add_argument(
        "--roots",
        nargs="*",
        default=None,
        help="Source dirs to scan. Defaults to the repo's configured source roots.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed artifact is in sync; do not write.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Override the output path. Use '-' to write to stdout.",
    )
    return parser.parse_args()


def _resolve_roots(root: Path, explicit: list[str] | None) -> list[Path]:
    """Resolve the source roots to scan for the import graph.

    Args:
        root: Repository root directory.
        explicit: Roots passed via ``--roots``, or ``None`` to use the
            repo's configured source roots.

    Returns:
        Existing source-root directories inside the repo.
    """
    if explicit:
        return [root / r for r in explicit if (root / r).is_dir()]
    return [root / d for d in resolve_tool_roots(root, "c4")]


if __name__ == "__main__":
    raise SystemExit(main())
