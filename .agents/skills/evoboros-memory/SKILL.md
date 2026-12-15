---
name: evoboros-memory
description: "Manage Evoboros three-tier agent memory (working capsules, SQLite FTS5 hybrid search, token-budgeted recall, transcript ingestion, decay compaction, and cross-repo global promotion). Use when storing durable learnings, recalling context, or pruning stale memories."
---

# Evoboros Memory

Manage persistent repo-local (`.evoboros/memory/`) and global cross-repo (`~/.evoboros/memory/`) memory without bloating the context window.

## Core Commands

1. **Token-budgeted recall before starting a task** (combines working capsule, ranked repo + global memories, and open mistake classes):
   ```bash
   evoboros memory recall --task "<what you are working on>" --files src/path.py --max-tokens 1500
   ```
   Use `--format agent` for compact JSON.

2. **Search memories via SQLite FTS5 + file-path/tag boost**:
   ```bash
   evoboros memory search "<query>" --files src/module.py --limit 6
   ```

3. **Save a durable learning (auto-deduplicated)**:
   ```bash
   evoboros memory add --title "<short title>" --content "<actionable rule>" --kind convention --tags pytest,cli --files src/evoboros/cli.py
   ```
   Pass `--global` for repo-agnostic lessons that apply across projects.

4. **Save a working session handoff capsule**:
   ```bash
   evoboros memory working --goal "<goal>" --files "a.py,b.py" --decisions "d1;d2" --next-step "<next>"
   ```

5. **Mine recent harness transcripts incrementally**:
   ```bash
   evoboros memory ingest
   ```

6. **Promote & compact**:
   - Transfer a proven lesson to global `~/.evoboros/memory/`: `evoboros memory promote <id> --to-global`
   - Mark a lesson structurally enforced (e.g., in a lint/test) and resolve its mistake class: `evoboros memory promote <id> --to-structure tests/test_foo.py --resolve-mistake <sig>`
   - Archive decayed/expired memories and compress excess raw logs: `evoboros memory compact`
