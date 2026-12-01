bump: minor

- New `forge-plan-check track-order` subcommand ranks open `track:` groups (highest member tier, top-tier category, member count, newest member) with `in-flight` gating for blocked or PR-covered tracks
- Shipped default weights overridable per repo via `[tool.forge.plan_check].track_order` (`category_precedence`, `count`, `newest`)
