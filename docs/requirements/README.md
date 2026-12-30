# Requirements — format

Files in this directory hold requirements that a person stated. This page
describes the format and is not itself checked. The full rules, and what
the check does and does not guarantee, are in
[`docs/design-check.md`](../design-check.md).

An entry is one sentence, followed by who stated it and when:

```markdown
- AB-1: When <trigger>, the <subject> MUST <response>.
  Source: stated by <person>, <YYYY-MM-DD>.
```

- The ID is two to eight capitals or digits, a dash, and a number, and is
  unique across the directory.
- Use exactly one of `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, `MAY`.
- Open with `The`, `When`, `If` (followed by `, then the`) or `Where`.
- Write nothing else in capitals, and end with a single full stop.
- The Source line names a person. A requirement nobody stated does not
  belong here.

A requirement using `MUST` or `MUST NOT` is expected to be held by a test:
a design record under `docs/designs/` carries its ID and the test on one
line.

When the check refuses a sentence, change its form, never what it obliges.
