# C4 architecture-diagram generator — design & rationale

> **Status:** Implemented (shipped in #99). This is the design-rationale
> doc for `forge-gen-c4` + the `/forge-c4` skill — why it works the way it does,
> what was deliberately left out, and the deferred future work in
> [§9](#9-future-work). For *how to configure it* see
> [`forge-docs/configuration.md`](../forge-docs/configuration.md) (`[tool.forge.c4]`); for the
> interactive build flow see [`skills/c4/SKILL.md`](../skills/c4/SKILL.md).
> Whether forge keeps growing it is the decision gate in
> [§8](#8-decision-gate-is-this-worth-forges-while).

## 1. Problem & motivation

Forge already understands a consumer's code structure — it builds an
internal Python import graph (`forge-audit-deps`), a public-symbol index
(`docs/api-digest.md`), and a directory map (`REPO_STRUCTURE.md`). None
of that is *visual*. The [C4 model](https://c4model.com/) is the
de-facto-standard way to describe software architecture at four zoom
levels (System Context → Container → Component → Code).

The question this RFC answers: **can forge ship a config-driven tool
that turns what it already knows into a C4 diagram, without reinventing
a diagramming engine and without locking consumers into one vendor?**

The honest framing up front (see §8): forge's *need* for this is
limited — it is one small Python package, not a sprawling system. The
value is (a) a genuinely reusable consumer feature and (b) a forcing
function that dogfoods forge's own analysis artifacts.

## 2. Research summary — don't reinvent the wheel

A multi-source survey (see the companion research in the PR thread)
established:

- **C4 is notation- and tooling-independent by design**
  ([c4model.com/introduction](https://c4model.com/introduction)). Only
  the bottom two levels are derivable from source: **Component**
  dependencies come from an import graph, **Code** from class structure.
  **System Context and Container are human-authored** — they encode
  intent, ownership, and runtime topology that source code does not
  contain.
- **No tool auto-derives clean C4 Components from Python.** C4InterFlow
  (MIT) does source→C4 but is **C#/.NET only**. `pyreverse` (pylint)
  emits **UML, not C4**. `grimp` exposes a Python import graph but no C4
  mapping. The unfilled gap is *clustering import-graph modules into
  named Components* — which needs human declaration.
- **Diagram-as-code target — Structurizr DSL is the safest bet.** The
  DSL repo is **Apache-2.0**; the Structurizr Lite renderer is **MIT**.
  It cleanly separates *model* (content) from *views* (presentation),
  stores an open JSON format, is git-diffable, and the Structurizr CLI
  re-exports one model to PlantUML, Mermaid, and others — so emitting it
  is **not** lock-in.
  - **Mermaid C4** is officially *experimental* ("syntax can change") —
    fine as a secondary export, wrong as the primary target.
  - **C4-PlantUML** is mature but single-renderer.
- **Python model-builders (`pystructurizr`, `buildzr`, both MIT)** are
  *manual* — they let you write a model in Python but do **no** source
  analysis. Adopting one buys a fluent builder and a dependency, while
  forge already has the graph and can emit DSL text directly.

**Conclusion:** forge should **emit a Structurizr DSL text artifact**
from its existing analysis + a config block, and **render nothing
itself** — exactly mirroring `forge-gen-api-digest` /
`forge-gen-cli-reference`. Consumers render with Structurizr Lite (MIT)
or the Structurizr CLI.

## 3. The deterministic / reasoned split

The core design insight: C4 maps cleanly onto "what a machine can derive"
vs. "what a human must declare".

| C4 element | Source | Owner |
|---|---|---|
| System Context (actors, external systems) | not in code | **human** → `[tool.forge.c4]` config |
| Containers (deployable units) | not in code | **human** → config |
| Component **membership** (which modules form a component) | ambiguous | **human** → config (with directory-default heuristic) |
| Component **dependencies** (`A -> B`) | import graph | **machine** → `forge-audit-deps` graph |
| Component internals (Code level) | class/symbol structure | machine (`api-digest`) — out of scope for v1 |

So the system is two pieces:

1. **`forge-gen-c4`** — *deterministic* CLI. Given the config + the
   import graph, it emits Structurizr DSL. Pure function of inputs; has a
   `--check` drift mode like the other generators. **Ships in v1.**
2. **`/forge-c4` skill** — *reasoned* layer. An agent digs into the repo
   (`REPO_STRUCTURE.md`, `api-digest.md`, the dep tree, the source) and
   **proposes the human half**: the system context, containers, and
   component groupings, written into `[tool.forge.c4]`. Then it runs the
   CLI. **Ships in v1 as a simple skill** (no sub-agents yet — see §8).

The division is the whole point: the boring, drift-prone half (component
edges) is automated and deterministic; the judgement half (what *is* a
component here, who are the actors) is where reasoning adds value.

## 4. Config schema (`[tool.forge.c4]`)

Mirrors every other `[tool.forge.*]` tool — read via the canonical
`read_pyproject_raw`. Human-declared:

```toml
[tool.forge.c4]
system = "Forge"
description = "Python CI/CD & code-quality foundation"
output = "docs/architecture.dsl"   # default
# system_technology = "Python platform"  # System-Context box label; unset → "Software System"

# External actors (C4 "person") and systems — the System Context level.
[[tool.forge.c4.person]]
name = "Forge developer"
description = "Maintains forge"
uses = "develops + runs pre-commit"

[[tool.forge.c4.external]]
name = "GitHub"
description = "Hosts repos, PRs, issues, labels"
relationship = "reads/writes via gh"

# One or more Containers (deployable units).
[[tool.forge.c4.container]]
name = "forge-scripts"
technology = "Python pip package"
description = "Deterministic CLIs + pre-commit dispatcher"

# Component membership: name -> module prefixes. Dependencies between
# these are auto-derived from the import graph.
[tool.forge.c4.components]
"Pre-commit dispatcher" = ["forge.precommit"]
"Audit suite"           = ["forge.audit"]
"Installers"            = ["forge.install_bootstrap", "forge.install_githooks"]
"Doc generators"        = ["forge.gen_api_digest", "forge.gen_cli_reference", "forge.gen_c4"]
```

Machine-derived (no config): the `->` edges between components, computed
by mapping each import-graph edge `m1 -> m2` to `component(m1) ->
component(m2)` when they differ.

## 5. What v1 emits

A single deterministic `.dsl` file: a `workspace` with a `model`
(persons, the system, its containers, the components, and all
relationships) and `views` (systemContext, container, and one component
view per container, each `autolayout`). Identifiers are slugified from
names; output is sorted so the file is diff-stable and `--check`-able.

Scope boundaries for v1:
- **Code level is skipped** — C4 calls it optional, and verification
  showed Structurizr DSL does not cleanly cover it; leave it to
  `pyreverse` if ever wanted.
- **One import graph → components across containers.** Components are
  distributed across containers by each component's `container` key
  (default: the first container); import edges are derived globally and
  render across container boundaries.
- Modules matching no component prefix are **reported, not silently
  dropped** (a coverage warning), so the picture can't quietly lie.

### Output formats (v1, implemented)

`forge-gen-c4 --format`:

- **`dsl`** (default) — writes `docs/architecture.dsl` (canonical,
  committed) and, when `[tool.forge.c4].readme` is set, keeps a managed
  Mermaid block in the README (`<!-- forge:c4:start/end -->`) in sync.
- **`html`** — a self-contained **offline** view: each C4 view (System
  Context, Containers, one Component view per container) on its own
  scrollable tab, mirroring the DSL views and the managed README block, so a
  reader zooms in deliberately instead of facing one flattened diagram. References two
  vendored classic-script bundles copied next to the HTML —
  `mermaid.min.js` and `mermaid-layout-elk.iife.min.js` (both MIT, shipped
  as forge package data). Needs only `pip install` — no Docker, Java,
  Graphviz, or network. The generated HTML + sidecars are gitignored
  (on-demand). See "Per-view HTML & the ELK layout engine" below.
- **`pdf`** — a multi-page **vector** PDF, **one tight page per view** (each page
  sized to its own diagram), printed from the offline HTML by an auto-detected
  headless browser (Chrome / Chromium / Edge / Brave; `FORGE_C4_BROWSER`
  overrides). No new Python dependency and no network — Mermaid is a JS library,
  so a browser engine produces the vector output. The default `pdf_fit = "auto"`
  renders each view in isolation (so the diagram + title measure cleanly) and
  concatenates the single pages with `pdfunite` / `qpdf`; without a merge tool it
  falls back to a fixed-page `contain` print. Fails loudly (manual Print →
  Save-as-PDF fallback) when no browser is present. See "Legible labels &
  interactivity" below.
- **`mermaid`** — raw canonical Mermaid to stdout (for embedding).

Every relationship line carries a label: derived import edges read
**"imports"**; human-declared `[[relationship]]` edges carry their own
phrase (the runtime/subprocess "uses" the import graph can't see). Boxes
carry **description + technology** via the rich `[[component]]` config
(the simple `[components]` map remains a quick-start shorthand).

**Multiple containers.** A rich `[[component]]` may name its owning
container with a `container = "<container display name>"` key; every
declared container then renders with its own components. A component that
omits `container` attaches to the **first** declared container (so models
with no `container` keys render byte-identically). An unknown `container`
fails loudly; import-graph edges still render across container boundaries.

```toml
[[tool.forge.c4.container]]
name = "Applications"

[[tool.forge.c4.container]]
name = "Domain libraries"

[[tool.forge.c4.component]]
name = "Leaderboards"
container = "Applications"
modules = ["benchmarks"]

[[tool.forge.c4.component]]
name = "Core data"
container = "Domain libraries"
modules = ["mylib"]
```

### Drift wiring (the diagram updates at each PR)

The opt-in **`c4` pre-commit step** runs `forge-gen-c4 --check`,
verifying both `docs/architecture.dsl` and the README block against the
current import graph. A structural change that isn't regenerated fails
the commit — so the diagram refreshes at each PR exactly when the
architecture actually changed. Self-skips when no `[tool.forge.c4]`.

### Per-view HTML & the ELK layout engine

The DSL already declares **separate views** (systemContext, container, one
component view per container). The HTML renderer mirrors that: each view is its
own navigable tab, so legibility no longer degrades with model size. Within a
view, the renderer keeps the **system-boundary subgraph** but emits persons in
an "Actors" band and externals as **flat nodes**.

**Why flat externals, and why ELK.** Mermaid's default **dagre** engine ranks by
directed-edge paths and has *experimental, documented* trouble with edges that
cross a subgraph/cluster boundary (dagrejs/dagre#13, #196): it mis-ranks the
external "sink" nodes that many containers point at, stacking them below the
boundary with crossing edges, and Mermaid exposes no rank/same-rank control to
correct it (mermaid-js/mermaid#3723, #1736). The System Context view is clean
only because it is effectively flat (no cross-boundary cluster edges). Wrapping
externals in their *own* subgraph made it worse — a third sibling cluster for
dagre to mis-place. The real fix is the **ELK** layout engine, which is built for
hierarchical/clustered graphs and routes inter-cluster edges cleanly.

**Offline ELK is non-trivial** and the reason is worth recording. In Mermaid
v11, ELK is a separate package (`@mermaid-js/layout-elk`) that is **ESM-only**
and uses dynamic `import()` for the heavy elkjs chunk — neither works from
`file://` (browsers block module + dynamic imports there), so the upstream build
can never load in an offline double-clicked page, and Mermaid then *silently*
falls back to dagre. forge therefore **re-bundles it to a classic-script IIFE**
(via esbuild, all chunks inlined, zero dynamic imports — see
`src/forge/data/VENDORED.md`), loads it with a plain `<script>`, registers it the
v11 way (`mermaid.registerLayoutLoaders` + top-level `layout: elk`), and **falls
back to dagre** if the global is absent. The page logs `c4: layout engine = …`
so the active engine is verifiable. Diagrams also render at intrinsic size
(`useMaxWidth: false` + a CSS cap override) inside scrollable panes, so large
graphs pan rather than shrink. `[tool.forge.c4].direction` (`LR` default / `TB`)
threads into both the Mermaid `graph` header and the DSL `autolayout`.

### Legible labels & interactivity

**Wrapped, auto-sized labels.** Descriptions are wrapped by forge before Mermaid
sees them (`_LABEL_WRAP_CHARS`, in both label forms and on relationship labels),
so the line breaks are in the text and no viewer can ignore them. Node labels
in the HTML view are emitted as Mermaid **markdown strings**
(``` `**Name**`/`[Type]`/description ```) rather than the HTML `<b>…</b><br/>`
form, which sizes the box to the wrapped lines and dodges the Firefox v11
empty-HTML-label bug (mermaid-js/mermaid#5785). The page also sets
`flowchart.wrappingWidth` with `markdownAutoWrap`, a backstop for any line still
wider than that width. The markdown form is
HTML-only: the flat `render_mermaid` (`--format mermaid`, DSL `--check`) keeps
the canonical HTML-tag labels, so that output stays byte-identical. The README
block is no longer that flat render — it carries one diagram per level, each
from the same per-view renderers the HTML tabs use.

**Consumer-configurable rendering.** The whole `mermaid.initialize(...)` setup is
driven by `[tool.forge.c4.render]` (see
[`forge-docs/configuration.md`](../forge-docs/configuration.md)); defaults reproduce the look above,
so a repo only sets a key to deviate (fonts, spacing, colors, ELK tuning).

**Hover + click interactivity.** Inline JS wires onto Mermaid's post-render SVG.
Edge incidence is resolved by **exact node id**: the renderer emits each pane's
precise `[sourceId, targetId]` pairs (in edge-render order) as `window.c4Edges`,
so the i-th edge path maps to the i-th pair. This deliberately avoids parsing the
rendered edge DOM id (`L_<source>_<target>_…`), which is ambiguous because node
slugs contain the same `_` separator — a node whose id is a prefix of another's
would otherwise cross-highlight. Hovering a node reveals it, its incident edges
and *their* relationship labels (labels carry no id, so they map to edges by
document order), and the neighbour nodes, dimming everything else; clicking a node
whose id matches a container jumps to its Components tab. It is additive, per-tab,
fully offline (no network, no deps), and degrades to a no-op if a selector is
missing.

### Modeling reach (any-element relationships)

`[[relationship]]` endpoints resolve against **every** element kind — person,
container, component, external system, and the system itself — not only
components, warning only when a name matches nothing. This unlocks
container↔container edges, container/component → external-system edges
(produce/consume data flows such as "publishes results to" / "reads results
from" a shared store), and actor → component/container. `[[person]].container`
likewise resolves to a container *or* component. `[tool.forge.c4].edges`
(`imports` default / `declared` / `both`, with per-view `container_edges` /
`component_edges` overrides) chooses whether import-**derived** edges are drawn
or only the hand-authored flow — declared edges always render. The generic
`system → external` edge is suppressed **per view** (only where a specific edge
to that external actually renders), so the System Context view keeps its clean
radial edges while detailed views show the specific flow. Every default — no new
config, no non-component relationships, no person targets — is **byte-identical**
to the prior output, locked by the existing DSL/flat tests.

### Required edges (must-reach contracts)

A `[[relationship]]` normally *permits* an edge: it draws a connection the
import graph cannot see. Adding `required = true` inverts that — the edge
becomes an assertion, and `forge-gen-c4 --check` fails when the source
component's modules do not reach the destination component's in the import
graph, directly or transitively.

This is the component-level counterpart of `composes_all_of` in
`[tool.forge.layering]`, which says the same thing about a layer's children:
both answer "reaches" from the module import closure, via the one shared
`forge.import_graph.transitive_closure`, and over the same **runtime** graph —
so the two agree on what counts as an import — not on their verdicts, since
layering also scopes by direct child and honours `exempt`. An import that
exists only under `if TYPE_CHECKING:`
satisfies neither: it is erased at runtime, so it cannot show that one
component is built on another. The drawn diagram does count those imports,
because a type-only dependency is still a real coupling worth seeing; the
contract does not, because it is an assertion about what runs.

Because the answer comes from imports, a required edge's endpoints must both be
components. Naming a person, container, external system or the system itself
fails at model load, as does naming one component at both ends (a component
always reaches itself, so the assertion would pass vacuously). For the same
reason the flag is meaningless on runtime and subprocess edges — exactly the
edges `[[relationship]]` exists for — so reach for it only where the dependency
ought to be a real import.

There is no config key to enable required edges: `required` is per-edge opt-in
already, which is the finest gate available. `[tool.forge.c4].blocking = false`
downgrades an unsatisfied contract to an advisory warning along with every
other finding of the `c4` pre-commit step.

### Slimming & grouping (activation, tags, bands)

A full model can render as leaner views without maintaining copies. Each element
carries `active` / `hidden` (drop it and its dangling edges from **every** output
while it stays in `c4.toml`), `tags` (with `[tool.forge.c4.render].include_tags` /
`exclude_tags` slimming the rendered views only — the DSL stays canonical), and
`group` (containers and externals sharing a group cluster into one labelled band
in the Container view — containers inside the system boundary, externals beside
it — via nested Mermaid subgraphs). All three are additive: with nothing flagged
the output is byte-identical.

`group` belongs to those two element kinds only. A `[[component]]` or a
`[[person]]` carrying one is **refused at model load**: components are never
banded inside their container, and every person is placed in one fixed `Actors`
band, so the key would be stored and never read. Thin a dense Component view
with `direction`, `tags` or `render.route_views` instead.

### Owned infrastructure vs. third-party externals

C4's test for an `[[external]]` is **ownership** — a system you do *not* build or
operate. But `[[container]]` (your app code) + `[[external]]` (third party) leave
no home for **infrastructure the team owns and runs** (a DB, compute cluster,
object store, tool runtime): it isn't app code, and it isn't third-party. Model
it as an `[[external]]` with **`owned = true`**:

```toml
[[tool.forge.c4.external]]
name = "Results DB"
description = "Team-operated Postgres"
relationship = "reads/writes"
owned = true
```

`owned = true` is a shortcut: the element gains the reserved `infrastructure`
tag (a distinct teal palette colour, not third-party purple) and — unless you
set an explicit `group` — an **"Our infrastructure"** band, keeping it apart
from genuine third parties while its relationships stay intact. The two markers
land in different views (colour in every levelled view; band in the Containers
view) — same per-view coverage as any tag/group. Default (`owned` unset) is byte-identical.

### Element tag vocabulary (naming standard)

C4's four stock element kinds — Person, Software System, Container, Component —
don't name what a modern repo actually contains: **AI agents, slash-command
skills, git/CI hooks, CLIs, code modules, policy docs**. An agent in particular
is an *actor* (it acts on the system) but is not a human, and C4 has one
`Person` shape for both — so a diagram can't tell a developer from an agent.

Rather than invent new element types (new dataclasses, new render shapes), forge
standardises a **controlled `tags` vocabulary**. Any repo — forge or a consumer —
tags its C4 elements from the same set, so views can filter and (later) style by
role, and agents are separable from people. This is the C4 analogue of the
canonical issue-label schema (FOUNDATION §14): a shared vocabulary, not a
per-repo invention.

**Kind tags — exactly one per element, required (reserved names).** The kind is
what separates a human `person` from an `agent` (both ride C4's `Person`), so it
is mandatory on every element:

| Tag | Marks | Rides on C4 type |
|---|---|---|
| `person` | a human actor (developer, reviewer) | Person |
| `agent` | an AI subagent / worker | Person |
| `skill` | an invocable entry point (e.g. a slash command) | Container |
| `hook` | a git / CI / editor hook that guards an action | Container |
| `cli` | a shipped command-line tool | Component |
| `module` | a code package / module | Component |
| `policy` | a foundational rule or governing doc | External |

**Structural tags** — `container`, `component`, `external`, `infrastructure`
(and `person`, above) name a C4 element's own stock type rather than a domain
role. They exist so a plain code model (no agents/skills) can still be coloured
by the reference palette below; the reference palette defines them alongside the
kind tags. Use a domain kind (`agent` / `skill` / …) when one fits; fall back to
a structural tag otherwise. `infrastructure` marks **team-owned infrastructure**
(a DB / compute / storage / runtime you operate) — distinct from a third-party
`external`; set it via the `owned = true` shortcut on an `[[external]]` (below),
which also bands it under "Our infrastructure".

**Modifier tags — zero or more (open set).** Refine a kind without changing it:

| Tag | Meaning | Typically on |
|---|---|---|
| `reporter` / `mutator` | read-only vs. can modify files/state | `agent` |
| `blocking` / `advisory` | failure halts vs. only warns | `hook`, pre-commit step |
| `foundation` / `local` | shipped to consumers vs. repo-only | any |
| `orchestrator` | the driving main agent (a distinct look) | the top-level agent |

**Relationship verbs — controlled edge labels.** Declared `[[relationship]]`
edges (which connect *any* element to any other) use a small verb set as their
`description`, so the graph reads consistently:

- `triggers` (person → skill) · `delegates` (agent → agent) ·
  `invokes` (agent/skill → cli) · `guards` (hook → action) ·
  `enforces` (policy → agent/hook) · `reads` (→ policy/doc)

**Rules.**

1. **One kind tag per element, required.** `person` vs `agent` is the only thing
   distinguishing a human from an AI actor — never omit it.
2. **Kind tags are reserved.** Consumers add their own *domain* tags freely
   (`frontend`, `data-pipeline`) but never redefine a kind. A tag is one token
   of letters, digits, `-` or `_` (it becomes a CSS class); a space or other
   separator is refused at model load. So is a Mermaid statement keyword
   (`graph`, `flowchart`, `subgraph`, `end`, `class`, `classDef`, `style`,
   `linkStyle`, `click`), which would make the view fail to render; the match
   is case-sensitive, so `End` is accepted.
3. **Filtering is free today.** `[tool.forge.c4.render].include_tags = ["agent"]`
   already yields an agent-only rendering (the DSL stays canonical).
4. **Styling is tag-driven.** Each of an element's tags is emitted as a
   separate Mermaid `class` statement on its node, so every tag becomes an
   independently targetable CSS class (a two-tag `agent` + `reporter` element
   matches both `.agent` and `.reporter`). Forge also ships a **reference
   palette**: for each reserved tag actually used, `forge-gen-c4` emits a
   `classDef` (`person` / `agent` / `skill` / `hook` / `cli` / `module` /
   `policy` / `container` / `component` / `external` / `infrastructure` + the
   `reporter` / `mutator` / `orchestrator` modifiers), so a tagged diagram is
   coloured out of the box —
   the same palette `docs/agent-architecture.md` uses, so the two diagrams read
   alike. A tagless model emits neither `classDef` nor `class` (byte-identical),
   and `[tool.forge.c4.render].custom_css` overrides any class.
   **Coverage:** classes + palette are emitted on every surface — the flat
   `--format mermaid`/`dsl` render, the `route_views` tabs, and the
   **System Context**, **Containers** and per-container **Component** views
   that the README block and `--format html` / `--format pdf` share. Wiring
   the three per-view renderers was
   tracked follow-up.
5. **Single source of truth.** This table is canonical here; other docs point
   back rather than restating it.

The vocabulary drives styling: any consumer that tags its C4 model elements gets
those tags emitted as CSS classes on the rendered nodes (see *Styling is
tag-driven* above), so `[tool.forge.c4.render].custom_css` can colour a diagram
by role — e.g. `.agent { fill: … }` to set agents apart from a human `person`.

### Rendering rules (the readability contract)

A generated diagram can be well-formed text and still be unreadable, or fail to
draw altogether, and both failures have reached a merge-ready PR. These are the
rules the generator holds itself to. Each is stated once here and enforced by
the named test, so the rule and its enforcement cannot drift apart; a test
named below that no longer exists fails
`test_every_documented_rendering_rule_names_a_live_test`.

| Rule | Enforced by |
|---|---|
| Label text wraps, so a box is never as wide as its sentence. Both label forms and every relationship label wrap at the same width. | `test_label_text_wraps_at_the_module_wrap_width` |
| A description cannot end its own label: `"` becomes Mermaid's `#quot;` and a backtick becomes `#96;`, while `<`, `>`, `&` are entity-escaped. | `test_m_escapes_quote_as_mermaid_quot_and_keeps_other_escapes` |
| A tag is one token, so it can be a CSS class. | `test_tag_that_is_not_a_single_token_is_rejected_at_load` |
| A tag is never a Mermaid statement keyword, which would stop the view parsing. | `test_validated_tags_refuses_mermaid_statement_keyword` |
| The keyword set is exactly the words verified to break a render. | `test_mermaid_statement_keywords_are_exactly_the_rendered_set` |
| A view that does not render fails the run and is named, rather than leaving a diagram quietly missing. | `test_emit_svg_fails_when_a_view_does_not_render` |

Two things the contract deliberately does **not** do. It is not a pre-commit
step: rendering needs a headless browser, which CI and many consumer machines
lack, and a gate that cannot run is not a gate — `forge-gen-c4 --check` stays a
text-drift check. And the wrap width is a module constant rather than a config
key, because a shipped default every consumer gets beats a knob nobody turns;
wrapping lives behind one helper, so a key can be added if a real model needs
one.

Where the rules came from: a tag equal to a Mermaid statement keyword was found
to make a whole view fail to parse, while `forge-gen-c4 --format svg` wrote one
fewer file and still exited 0. Verifying a diagram drew therefore meant reading
output by hand, which is exactly the check nobody remembers to run.

### Route views (isolating one relationship path)

When a Container view is too dense to follow a single flow,
`[tool.forge.c4.render].route_views` names one or more components; each adds an
extra HTML/PDF tab scoped to that component plus the components one edge hop
away — a focused sub-view of one relationship path rather than the whole
container. Scoping honours the Component view's edge-source mode (a
`declared`-mode model never pulls in an import-only neighbour), and a name that
matches no connected component warns and is skipped. Like the mechanisms above
it is per-view-only (the DSL / README / `--format mermaid` stay canonical) and
adds no tab when unset. See [`configuration.md`](../forge-docs/configuration.md) for the field
reference.

## 6. Why this fits forge's existing patterns

- **Reuses `forge.audit.deps`** via a new public `build_module_graph`
  seam (single source of truth for the graph; `forge-audit-deps` uses
  the same function).
- **Generator + `--check` drift** mirrors `gen_api_digest` /
  `gen_cli_reference` (shared `gen_common.check_doc_drift`).
- **`[tool.forge.c4]` config** read the canonical way; surfaced by
  `forge-config`.
- **Opt-in bootstrap step** — self-skips when `[tool.forge.c4]` is
  absent, like `readme-badges`.
- **`/forge-c4` skill** generated into the harness like every other skill.

## 7. Risks & limitations

- **Component clustering is only as good as the config.** A bad grouping
  yields a misleading diagram. The skill mitigates by proposing a
  sensible default from package structure, but a human must review.
- **Structurizr Lite is in maintenance mode** (consolidating into
  "Structurizr vNext"). The **DSL/JSON format it consumes is stable**
  and Apache-2.0, so the emitted artifact stays renderable; forge stays
  renderer-agnostic and does not depend on Lite.
- **Forge itself barely needs this** (§8). The feature is justified by
  consumer value, not forge's own size.

## 8. Decision gate: is this worth forge's while?

Keep + grow this only if **a real consumer wants architecture diagrams
from their code**. For forge's own one-package repo the diagram is a
toy. The v1 spike exists to (a) prove the deterministic/reasoned split
works end-to-end and (b) dogfood the analysis artifacts. If no consumer
demand materialises, the honest call is to keep `forge-gen-c4` as a
small, self-skipping opt-in and **not** invest in multi-container
inference, Code-level views, or a sub-agent reasoning fleet.

## 9. Future work

Deferred enhancements (the feature shipped without these by design):

1. Directory/package-boundary auto-clustering (cheap, from
   `REPO_STRUCTURE`) vs. fully explicit config groupings — how much
   manual config before the tool stops saving effort?
2. Should forge depend on the external Structurizr CLI (a Java tool) for
   downstream PlantUML/Mermaid conversion, or emit DSL only and leave
   rendering entirely to the user? (v1: **DSL only**.)
3. Is "Structurizr vNext" fully free/OSS and DSL-compatible long-term?
4. Should the `/forge-c4` skill grow into a skill + sub-agent fleet (one
   agent per C4 level) or stay a single reasoning pass? (v1: single.)
5. **Shape/style per element type** — C4's reference notation uses
   distinct shapes/colors for person vs. system vs. container vs.
   component vs. external. v1's Mermaid flowchart uses simple boxes
   (persons as stadiums, externals as subroutine boxes) without the full
   C4 visual vocabulary. **Shipped:** the [element tag
   vocabulary](#element-tag-vocabulary-naming-standard) emits each element's
   tags as CSS classes **and** a reference `classDef` palette, so a tagged model
   is coloured by role out of the box (`custom_css` still overrides). Per-view
   coverage is complete: the palette reaches the flat render, the `route_views`
   tabs, and the System Context / Containers / Component views shared by the
   README block and `--format html` / `--format pdf`. Still open: distinct
   per-kind **shapes**, or switching the HTML view to
   Mermaid's C4 diagram type (once its experimental status settles).
