# Design checks

What the design-document checks and the `forge-design` command owe the
repositories that use them.

- DC-1: The document checks MUST check nothing in a repository that has
  not enabled their steps.
  Source: stated by misnaej, 2026-12-30.

- DC-2: The design command MUST carry both document checks and the three
  queries.
  Source: stated by misnaej, 2026-12-30.

- DC-3: If a requirement states a fault condition without the word then,
  then the requirements check MUST refuse the entry.
  Source: stated by misnaej, 2026-12-30.

- DC-4: When a cited identifier has a prefix that no requirement uses, the
  requirements check MUST report it and let the change pass.
  Source: stated by misnaej, 2026-12-30.

- DC-5: The review-time run MUST NOT refuse publication.
  Source: stated by misnaej, 2026-12-30.

- DC-6: If no component claims a module, then the placement query MUST
  refuse instead of guessing.
  Source: stated by misnaej, 2026-12-30.

- DC-7: The document checks MUST leave the verdicts of the design gate
  unchanged.
  Source: stated by misnaej, 2026-12-30.
