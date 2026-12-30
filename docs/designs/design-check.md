```toml
governs = [
    "forge.design_gate",
    "forge.design_anchors",
    "forge.design_documents",
    "forge.design_requirements",
    "forge.design_records",
    "forge.design_diff",
    "forge.design_query",
]
symbols = [
    "forge.design_gate.run",
    "forge.design_anchors.parse_digest",
    "forge.design_anchors.build_source_index",
    "forge.design_documents.parse_record",
    "forge.design_documents.parse_requirements",
    "forge.design_requirements.check_requirements",
    "forge.design_records.check_records",
    "forge.design_diff.classify",
    "forge.design_query.main",
]
invariants = [
    "DC-1: a check run where its step is not enabled says so and exits 0 — tests/test_design_query.py::test_requirements_not_enabled_checks_nothing",
    "DC-2: one parser offers where, diff, all, requirements and records — tests/test_design_query.py::test_parser_offers_five_subcommands",
    "DC-3: a fault condition without then is refused — tests/test_design_requirements.py::test_if_without_then_is_refused",
    "DC-4: an unknown-prefix citation is reported and does not block — tests/test_design_requirements.py::test_unknown_prefix_is_reported_not_blocking",
    "DC-5: a blocking review-time verdict is rendered and the pack still builds — tests/test_pr_evidence.py::test_design_section_reports_blocking_without_failing",
    "DC-6: where refuses a module no component claims — tests/test_design_query.py::test_where_refuses_unclaimed_module",
    "DC-7: document findings never change the design gate verdict — tests/test_design_query.py::test_document_findings_leave_gate_verdict_unchanged",
]
```

# Design checks

How forge checks a repository's design documents, and where each part
lives. What the checks guarantee is in
[`docs/design-check.md`](../design-check.md); the obligations they answer to
are in [`docs/requirements/design-check.md`](../requirements/design-check.md).

## Shape

Six modules, one direction of dependency:

- `design_documents` reads the two formats and owns the verdict line. It
  knows nothing about code.
- `design_anchors` answers what the code says: which dotted names exist
  (an AST walk), and which signatures the committed API digest holds.
- `design_requirements` and `design_records` are the two checks. Each has a
  pure function over parsed inputs and a thin reader in front of it.
- `design_diff` classifies a committed change. Gathering from git and
  classifying are separate, so the rules can be exercised from hand-built
  facts.
- `design_query` is the one command: argument parsing, the `where` query,
  and the wiring that runs the checks and prints their verdicts.

`design_gate` is the older sibling and is unchanged by the others; the
query reads its container and relationship helpers.

## Decisions

- **Existence from source, signatures from the digest.** The digest lists
  neither constants nor private methods, so it cannot say whether a name
  exists. It is the only committed record of signatures at an earlier
  revision, so it is what signature comparison reads.
- **Parsing never raises on a bad document.** A defect is carried on the
  parsed value and reported, so one bad record cannot hide the findings of
  the others.
- **Unknown is never clean.** A check that is not enabled says so. A
  comparison that could not run is stated. A question the model cannot
  answer is refused.
- **Context decides only what depends on time.** Form is judged the same
  way at every moment. A moved anchor and an open plan are reported while
  work is in progress and refused once the branch is offered for review.
- **The review-time run informs.** It appears in the evidence pack for the
  reviewer and refuses nothing itself.
