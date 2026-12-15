---
name: create-verification-skill
description: "Generate a project-local verification skill in `.agents/skills/verify-<app>/` that drives the real application (UI, CLI, API, or library) like a user and captures falsifiable evidence. Use when a repo lacks scripted end-to-end verification."
---

# Create a Verification Skill

Build a scripted way to drive the real app and prove behavior before claiming work is done. Write the skill for a cold agent mid-task.

## 1. Interview the Repo, Not the User

Observe directly from the codebase first:
- **Surface**: Web UI, CLI/TUI, API service, desktop/mobile app, or library.
- **Run**: Exact dev/build command, ports, env vars, seed data.
- **Drive**: Reuse existing harnesses first (Playwright, pytest, curl, CLI flags). Avoid inventing heavy bespoke frameworks.
- **Observe**: Exit codes, response bodies, terminal transcripts, screenshots, DB state, or atomic rubric checks.

## 2. Generate & Sync

1. Write `.agents/skills/verify-<app>/SKILL.md` with:
   - One-shot happy-path verification command.
   - Feature map linking major capabilities to concrete verification commands.
   - Explicit grounding rules (reject 0-test runs and stale output).
2. Add atomic binary checks to `.evoboros/rubrics/default.json`.
3. Sync to all harnesses via `evoboros sync` and execute the skill live once to prove it works.
