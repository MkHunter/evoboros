---
name: evoboros-models
description: "Explore SOTA models via Artificial Analysis (MCP or API), recommend models per developer workflow role (architect, implementer, verifier, router, proposer), and benchmark how the harness behaves when models are swapped. Use when asking for model recommendations or model-swap comparisons."
---

# Evoboros Models

Combine external Artificial Analysis benchmarks with empirical local Evoboros swap runs.

## Workflow

1. **Refresh external benchmark data** (choose whichever path is available):
   - If the Artificial Analysis hosted MCP (`https://mcp.artificialanalysis.ai/mcp`) is connected, query `aa_language_models_free` or `aa_language_models`.
   - Or sync via REST API (`AA_API_KEY`):
     ```bash
     evoboros models sync-aa
     ```
   - Or import a local JSON snapshot: `evoboros models import-aa <path.json>`.
2. **Recommend SOTA models for a specific workflow role**:
   ```bash
   evoboros models recommend --role implementer
   ```
   Supported roles: `architect`, `implementer`, `verifier`, `router`, `proposer`.
3. **Benchmark swapped models on this repository's real harness**:
   ```bash
   evoboros models swap --harness <claude|opencode|pi|mock> --models <model-a>,<model-b>
   ```
4. **Report side-by-side trade-offs**:
   - Compare `VTH`, `all_pass_rate`, `p50 cycle time`, `$/verified task`, and `transferability_score`.
   - Flag high-scoring Artificial Analysis models that have not been locally tested yet.
