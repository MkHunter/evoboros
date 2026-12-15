---
name: evoboros-adapt
description: "Re-fingerprint a repository's tech stack, SOPs, release pipeline, KPIs, and primary surface, then regenerate tailored verification rubrics, scripts, and project-local verification skills. Use after stack, CI, or tooling changes."
---

# Evoboros Adapt

Keep Evoboros aligned with the repository's real tech stack, SOPs, release pipeline, and use case.

## Workflow

1. Run static fingerprinting and scaffolding:
   ```bash
   evoboros adapt
   ```
2. Inspect `.evoboros/profile.json` and `.evoboros/rubrics/default.json` to confirm every real test, lint, typecheck, build, and benchmark command is represented.
3. Run the generated one-shot verifier to prove it passes cleanly:
   ```bash
   ./.evoboros/scripts/verify.sh
   ```
4. Re-sync canonical skills across detected harnesses:
   ```bash
   evoboros sync
   ```
5. If a surface needs live end-to-end driving beyond CLI commands (e.g., web UI, API server), load `create-verification-skill` to deepen `.agents/skills/verify-<repo>/SKILL.md`.
