bump: patch

- A `required` relationship is answered over the runtime import graph: an import that exists only under `if TYPE_CHECKING:` no longer satisfies a contract; a `required` edge that passed only through such an import now fails `forge-gen-c4 --check`, so import it at runtime or drop `required`
- The drawn diagram still shows a type-only dependency as an edge; only the contract ignores it
- `forge-gen-c4` and `forge-audit-layering` now agree on what counts as an import
