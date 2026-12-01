bump: minor

- The managed README C4 block now carries one diagram per level — System Context, Containers, then one per container — instead of a single flat graph
- **Action:** run `forge-gen-c4` after upgrading; the `c4` pre-commit step fails on the old block until you do
- The committed block stays unfiltered: tag filters and `route_views` still slim only the HTML and PDF
- Tag colours now reach every levelled view, including the HTML tabs, which never had them
