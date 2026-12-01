bump: major

- Diagram labels wrap, so a box is never as wide as its sentence
- Every relationship label wraps on the same width
- A backtick in a description no longer ends its own label; it becomes `#96;`
- A view that cannot render now fails the run and is named
- Previously it warned and exited 0, leaving a diagram quietly missing
- **Action:** run `forge-gen-c4`; the drift check fails on the old diagrams
- Rendering rules documented, each naming the test that enforces it
