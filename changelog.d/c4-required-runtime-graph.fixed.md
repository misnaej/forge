bump: patch

- A `required` relationship is answered over the runtime import graph, not the drawn one
- An `if TYPE_CHECKING:` import no longer satisfies a contract: import it at runtime, or drop `required`
- The drawn diagram still shows a type-only dependency as an edge
- `forge-gen-c4` and `forge-audit-layering` now agree on what counts as an import
