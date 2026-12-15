---
name: architect
description: "Sketch types, module boundaries, and two candidate shapes before writing code for non-trivial changes, selecting the shape with a single state owner and minimal caller surface. Use before complex features or refactors."
---

# Architect

Before editing code on a non-trivial task, stop and design the shape.

## Workflow

1. **Trace touched systems**: Map every module, persisted file, CLI command, and external boundary affected.
2. **Sketch two distinct shapes**: Compare data types, function signatures, and ownership boundaries.
3. **Pick the simplest durable shape**:
   - Each piece of state has **one owner**.
   - Each task has **one supported path** (delete parallel legacy ways).
   - Callers need to know the least possible internal detail.
4. **Stay in the loop**: As implementation reveals friction, fix the boundary rather than piling on workarounds.
