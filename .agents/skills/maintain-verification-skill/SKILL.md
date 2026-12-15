---
name: maintain-verification-skill
description: "Audit a project's verification skill (`verify-<app>`) and `.evoboros/rubrics/default.json` against live source code and real execution so verification maps never rot. Use periodically or after major refactors."
---

# Maintain a Verification Skill

Verification skills rot as soon as commands, endpoints, or features change. Keep the skill and rubric honest.

## Workflow

1. Read `.agents/skills/verify-<app>/SKILL.md` and `.evoboros/rubrics/default.json`.
2. Diff listed commands, endpoints, and features against current source files and CI workflows.
3. Run every listed verification command live (fresh execution, no cached assumptions).
4. Remove dead checks, update drifted commands, and add missing atomic checks for newly shipped features.
5. Re-sync harnesses via `evoboros sync`.

## Outcomes

Report exactly one outcome:
- **clean** — every feature verified from source and live run; no changes needed.
- **changed** — verified corrections applied and re-run cleanly.
- **blocked** — state the exact missing dependency, credential, or failure blocking live verification.
