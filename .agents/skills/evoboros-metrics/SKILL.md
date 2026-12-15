---
name: evoboros-metrics
description: "Display and interpret Evoboros evaluation metrics (VTH, strict all-pass rate, first-pass rate, cycle time, intervention rate, cost/tokens, Pareto frontier, and generation trends) for developers or agents. Use when asked how harness metrics are behaving or what a metric range means."
---

# Evoboros Metrics

Surface longitudinal harness performance and translate raw numbers into actionable engineering decisions.

## Workflow

1. **Show metrics with inline range badges**:
   ```bash
   evoboros metrics --explain
   ```
2. **Explain any metric or specific number concisely**:
   - Full cheat-sheet: `evoboros explain`
   - Compact agent JSON: `evoboros explain --format agent`
   - Specific metric & levers: `evoboros explain vth`
   - Grade an observed value: `evoboros explain --value all_pass_rate=0.78`
3. **Generate visual HTML dashboard** (single file, zero dependencies):
   ```bash
   evoboros report --html .evoboros/reports/dashboard.html
   ```
4. **Summarize for the developer**:
   - Lead with North Star `VTH` and `all_pass_rate` direction vs. baseline.
   - Call out any metric in `[ACTION]` or `[WATCH]` and name the top structural lever from `evoboros explain`.
