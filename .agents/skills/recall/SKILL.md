---
name: recall
description: "Reconstruct recent working context from Evoboros memory capsules, SQLite FTS5 memory store, git history, traces, and local harness transcripts, returning a tight current-state brief. Use when resuming work or catching up."
---

# Recall

Rebuild working context quickly within a strict token budget before touching code. Read only what is in scope, then stop.

## Workflow

1. **Pull a token-budgeted Evoboros recall capsule first**:
   ```bash
   evoboros memory recall --task "<topic>" --max-tokens 1500
   ```
2. **Check shared repository state**: `git status`, `git log -n 10 --oneline`, active branches, and recent reverts.
3. **Inspect raw telemetry only if needed**: `.evoboros/state.json`, recent `.evoboros/traces/index.jsonl`, and `.evoboros/experience/mistake_classes.json`.
4. **Optionally ingest fresh harness transcripts** if resuming from another harness (`claude`, `cursor`, `opencode`, `pi`, `antigravity`):
   ```bash
   evoboros memory ingest
   ```

## Output Capsule

Return a concise brief:
- **Where things stand**: Active branch, active generation, latest working capsule, and passing/failing checks.
- **Relevant memories & open mistake classes**: Top retrieved constraints.
- **Next concrete action**: The single next verifiable step.
