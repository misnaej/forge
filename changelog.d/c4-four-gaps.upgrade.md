bump: major

- A tag equal to a Mermaid statement keyword is refused at load
- Mermaid cannot parse such a view and draws an error instead
- Keywords: `graph`, `flowchart`, `subgraph`, `end`, `class`, `classDef`, `style`, `linkStyle`, `click`
- **Action:** rename the tag; capitalising suffices, the collision being case-sensitive
- A `"` in a description is escaped as `#quot;`
- An intake citation may name `path:symbol`, not only `path:line`
- A `required` relationship scans the source once, not twice
