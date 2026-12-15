---
name: blast-radius
description: "Find what a change could break outside the diff before shipping and prove safety by executing real code instead of writing speculative prose. Use before merging risky refactors or shared-interface edits."
---

# Blast Radius

Listing direct callers via grep is the starting point, not the job. Find subtle downstream breakage (schemas, serialization, hooks, CLI flags, cross-harness symlinks, state files) and prove safety by running code.

## Workflow

1. Trace every consumer, schema contract, CLI flag, and persisted state format touched by the diff.
2. Identify the 1–2 load-bearing invariants whose violation would break downstream users or existing repos.
3. Prove each invariant by running a targeted executable test or reproduction command—never hand back an unverified prose writeup.
4. Report verified safe paths, proven risks, and the exact commands run.
