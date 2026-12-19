bump: patch

- dogfood the design_gate pre-commit step in forge itself: the two retired layering contracts (forge.audit composes forge.audit.common; forge.smart_test composes forge.import_graph with 5 visible exemptions) now live as [design_gate] composes rules in c4.toml
- continuation protocol: the note holds only what resumes ongoing work — finished projects and task data never persist, landed references are removed rather than stubbed
