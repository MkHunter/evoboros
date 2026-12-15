---
name: recall
description: "Reconstruct recent working context from git history, Evoboros traces, Experience Library, and local agent transcripts across harnesses, returning a tight current-state brief. Use when resuming work or catching up."
---

# Recall

Rebuild working context quickly before touching code. Read only what is in scope, then stop.

## Sources to Check

1. **Shared repository record**: `git status`, `git log -n 10 --oneline`, open branches, recent commits/reverts.
2. **Evoboros telemetry**: `.evoboros/state.json`, recent entries in `.evoboros/traces/index.jsonl`, `.evoboros/experience/lessons.jsonl`, and `.evoboros/experience/mistake_classes.json`.
3. **Harness transcripts** *(when relevant to the active harness)*:
   - Claude Code / Cursor / OpenCode / Pi / Antigravity local session logs.

## Output Capsule

Return a concise brief:
- **Where things stand**: Active branch, active generation, latest passing/failing checks.
- **Open issues / mistake classes**: Anything blocking or repeating.
- **Next concrete action**: The single next verifiable step.
