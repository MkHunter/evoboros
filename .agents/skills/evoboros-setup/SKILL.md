---
name: evoboros-setup
description: "Non-destructively integrate Evoboros into an existing repository by discovering its application stack, active harnesses, existing KPIs/quality gates, and dev tooling, then wiring metric capture. Use when setting up Evoboros in an existing repo."
---

# Evoboros Setup

Integrate Evoboros into an existing repository without clobbering existing agent instructions, custom skills, or git hooks.

## Workflow

1. **Preview discovery first** (modifies nothing):
   ```bash
   evoboros setup --dry-run
   ```
2. **Review what was discovered**:
   - Application stack, frameworks, surface (`cli`, `web`, `api`, `library`, `monorepo`).
   - Existing harnesses (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.cursor/`, `.opencode/`, `.pi/`, `.agent/`).
   - Existing KPIs and quality gates (CI workflows, test suites, coverage thresholds, benchmarks, linters).
   - Existing hook managers (`.husky`, `.pre-commit-config.yaml`, `lefthook.yml`).
3. **Apply non-destructive integration**:
   ```bash
   evoboros setup --hooks --mcp
   ```
   - Preserves all pre-existing custom skills and hook files.
   - Appends a delimited `<!-- evoboros:start --> ... <!-- evoboros:end -->` section to `AGENTS.md`.
   - Maps discovered KPIs into `.evoboros/rubrics/default.json` and generates `.evoboros/scripts/verify.sh` + `.agents/skills/verify-<repo>/SKILL.md`.
4. **Verify readiness**:
   ```bash
   evoboros doctor
   ./.evoboros/scripts/verify.sh
   ```
