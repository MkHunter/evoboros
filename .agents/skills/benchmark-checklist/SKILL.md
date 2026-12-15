---
name: benchmark-checklist
description: "Vet any performance measurement, eval score, or harness evolution claim (host load, repeatability, interleaving, grounding, and verifying real work happened) before reporting or promoting. Use on every benchmark or A/B probe."
---

# Benchmark Checklist

Verify every performance or evolution number with evidence from an actual run—never from reading code.

## Before Running

1. State the falsifiable claim you intend to prove (e.g., "`gen-0003` raises VTH by +15% with 0 all-pass regression").
2. Inspect the measurement script and atomic rubric: note what it times, counts, and ignores.
3. Check host noise (`uptime` / `nproc`). When comparing baseline vs. candidate, **interleave runs (`A, B, A, B`)** so both see identical machine noise.

## Before Reporting or Promoting

1. **Real work happened**: Confirm non-zero test execution, expected artifacts written, and real exit codes (reject empty/skipped suites).
2. **Repeatability**: Report repeat count and variance; never make a promotion decision from a single noisy run.
3. **Matched conditions**: Baseline and candidate must run on the exact same task set, timeout, and hardware.
4. **Pareto sanity**: Report both throughput (`VTH`) and strict `all_pass_rate`, plus `cost_per_verified_task` / `tokens_per_verified_task`.
