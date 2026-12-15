---
name: engineering-principles
description: "Distilled reference of Evoboros core engineering principles (structural fixes, falsifiable verification, context-window discipline, subtraction before addition, and verifiable units). Load when making architectural or harness-evolution trade-offs."
---

# Core Engineering Principles

Synthesized from high-leverage software engineering discipline (`pstack`) and the *Mismanaged Geniuses Hypothesis* (MGH):

1. **Encode Lessons in Structure**: Fix recurring mistakes in architecture, scripts, types, lints, or rubrics before writing prose rules.
2. **Prove It Works**: Never claim completion without executing the real verifier and inspecting grounded output.
3. **Guard the Context Window**: Keep always-loaded instructions minimal; use progressive disclosure and truncate noisy tool outputs to failing excerpts.
4. **Subtract Before You Add**: Delete stale rules, dead paths, and redundant skills before introducing new ones.
5. **Never Block on the Human**: Observe directly from the codebase, manifests, and logs first; escalate only for true preference or irreversible external actions.
6. **Sequence Verifiable Units**: Break work into small slices where each slice ends in a strict all-pass check.
7. **Fix Root Causes**: Address the underlying state or boundary defect rather than layering workarounds.
8. **Test Behavior, Not Implementation**: Assert observable contracts (CLI exit codes, JSON schemas, persisted outputs) so refactors stay safe.
