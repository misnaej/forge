# A model with contracts scans the source twice, because one graph cannot carry both edge sets

- surface: src/forge/audit/deps.py build_module_graph
- release: forge 18.0.0
- seen: 2026-12-01
- branch: fix/c4-required-runtime-graph

## Evidence

`build_module_graph(scope, roots, *, include_type_checking=False)`
(`src/forge/audit/deps.py:546`) decides at scan time whether type-only imports
are edges, so one call yields one view. A C4 model that declares a `required`
relationship needs both: the drawn diagram counts type-only imports, the
contract must not. `build_model` therefore calls it twice
(`src/forge/gen_c4.py:1587` and `:1594`).

Measured by the design review: a full scan is **0.41s** for forge's 110
modules, the same with either flag, because read-and-parse dominates. So a
model with contracts pays about 0.4s extra per `forge-gen-c4` run.

Forge's own model declares no `required` edge, so forge pays nothing today —
which is also why no run here will surface it.

## What it costs

0.4s per `forge-gen-c4` invocation, only for consumers who use contracts, and
only until a model grows. It also forces `BuiltModel.runtime_graph` to be
`dict | None`: an optional field on a frozen dataclass, and the thing that made
the check fail open until the guard was split.

## What would fix it

Return both edge sets from one pass: project each module's imports onto the
known-module set twice, once including type-only imports and once not. One
read, one parse, two adjacency maps. `BuiltModel.runtime_graph` then becomes
total and the `None` branch disappears.

Why not done here: `build_module_graph` is a shared seam, so the return shape
change reaches `forge-audit-deps` and `forge-audit-layering` as well as
`forge-gen-c4` and their tests. Countable call sites, but the benefit lands
only on contract users while the risk lands on every audit.

Not filed as an issue: FOUNDATION §1 keeps a hypothetical with no incident out
of the backlog. File when a consumer reports the second scan hurting.
