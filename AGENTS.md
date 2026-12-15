# Evoboros Agent Instructions

Canonical, harness-agnostic instructions for any coding agent (`pi`, `opencode`, `claude`, `antigravity`, `cursor`, `codex`).

## North Star

**Verified Tasks per Hour (`VTH`)** under strict Harvey-LAB binary all-pass verification. Speed without verification is rejected; verification without speed is penalized on the Pareto frontier.

## Progressive Disclosure

- Canonical skills live in `.agents/skills/<name>/SKILL.md`. Load a skill only when relevant to the task.
- Core engineering principles live in `.agents/skills/engineering-principles/SKILL.md`.
- Run `evoboros explain` (or `evoboros explain --format agent`) for concise metric definitions, healthy ranges, and structural levers.
- Run `evoboros doctor` to verify harness sync health, installed drivers, and rubric grounding.

## Structural Fix Hierarchy

When a mistake occurs twice, eliminate it at the highest durable layer:
1. Architecture / Script / Tooling
2. Types / Schemas
3. Linter / Atomic Verification Rubric (whose error names the fix)
4. Regression Test
5. Skill / Prompt prose (last resort)

## Commands

- Verify suite: `uv run pytest`
- Inspect metrics: `uv run evoboros metrics --explain`
- Recall relevant memory: `uv run evoboros memory recall --task "<task>"`
- Model recommendations & swaps: `uv run evoboros models recommend --role implementer`
- Self-evolution loop: `uv run evoboros evolve`
