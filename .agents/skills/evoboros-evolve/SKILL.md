---
name: evoboros-evolve
description: "Run or inspect the Harness² / Meta-Harness Propose-Probe-Compose self-evolution loop over raw filesystem traces to improve Verified Tasks per Hour (VTH) and update the Experience Library. Use when evolving the harness or investigating recurring failures."
---

# Evoboros Evolve

Evolve the harness using raw execution traces (Meta-Harness) and matched A/B probes in isolated git worktrees (Harness²).

## Workflow

1. **Check zero-nozzle triggers**:
   ```bash
   evoboros triggers
   ```
2. **Inspect raw evidence before proposing edits**:
   - Read `.evoboros/traces/index.jsonl` and failing logs in `.evoboros/traces/raw/`.
   - Check `.evoboros/experience/mistake_classes.json` and `.evoboros/experience/lessons.jsonl`.
   - Review prior diffs in `.evoboros/generations/gen-*/diff.patch`.
3. **Run the Propose → Probe → Compose loop**:
   ```bash
   evoboros evolve --force
   ```
   - Default promotion mode (`branch-pr`) stages Pareto-improving edits on `evoboros/gen-NNNN` without mutating your active branch.
   - Pass `--promote auto-promote` only when explicitly requested.
4. **Enforce strict guardrails**:
   - Prefer structural fixes (`.evoboros/scripts/`, rubrics, lints) over adding prompt prose (`correct`).
   - Subtract stale rules before adding new ones.
   - Never weaken rubric checks to game `VTH`.
   - Confirm measurement validity with `benchmark-checklist`.
