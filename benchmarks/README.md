# Evoboros Self-Hosting Benchmark Suite

Atomic, reproducible tasks with Harvey-LAB binary all-pass rubrics used to evaluate and evolve Evoboros itself (Ouroboros self-hosting).

## Running Benchmarks

```bash
# Evaluate active harness with deterministic mock driver
uv run evoboros eval --harness mock

# Compare swapped models on the same harness
uv run evoboros models swap --harness mock --models mock-fast,mock-deep
```
