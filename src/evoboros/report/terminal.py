from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evoboros.core.metric_registry import (
    classify_metric,
    get_metric_spec,
    list_metric_specs,
    summary_metric_value,
)
from evoboros.core.metrics import (
    compute_pareto_frontier,
    compute_transferability_score,
    group_by_generation,
    group_by_model,
    summarize_traces,
)
from evoboros.core.models import MetricsSummary
from evoboros.core.store import EvoborosStore

_SPARK_BLOCKS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float]) -> str:
    if not values:
        return "—"
    lo, hi = min(values), max(values)
    if hi <= lo:
        return _SPARK_BLOCKS[3] * len(values)
    out: list[str] = []
    for v in values:
        idx = int(round(((v - lo) / (hi - lo)) * (len(_SPARK_BLOCKS) - 1)))
        idx = max(0, min(len(_SPARK_BLOCKS) - 1, idx))
        out.append(_SPARK_BLOCKS[idx])
    return "".join(out)


def _fmt_metric_value(metric_id: str, value: float | bool) -> str:
    if metric_id == "pareto_optimal":
        return "true" if value else "false"
    val = float(value)
    if metric_id.endswith("_rate") or metric_id == "transferability_score":
        return f"{val * 100:.1f}%"
    if metric_id == "vth":
        return f"{val:.2f} tasks/hr"
    if metric_id.endswith("_s"):
        return f"{val:.1f}s"
    if "cost" in metric_id:
        return f"${val:.3f}"
    if "tokens" in metric_id:
        return f"{val:,.0f}"
    return f"{val:.2f}"


def render_explain(
    repo_root: Path | None = None,
    *,
    metric_name: str | None = None,
    value_expr: str | None = None,
    fmt: str = "text",
) -> str:
    """Render concise metric/range explanations for developers or agents."""
    live_summary: MetricsSummary | None = None
    baseline_vth: float | None = None
    transferability: float | None = None

    if repo_root is not None:
        store = EvoborosStore(repo_root)
        traces = store.load_traces()
        if traces:
            live_summary = summarize_traces(traces)
            state = store.load_state()
            b = float(state.get("baseline_vth", 0.0))
            baseline_vth = b if b > 0 else None
            by_model = group_by_model(traces)
            if len(by_model) > 1:
                transferability = compute_transferability_score(by_model)

    # Ad-hoc `--value metric=num` evaluation
    if value_expr:
        if "=" not in value_expr:
            raise ValueError("Expected --value in format METRIC=VALUE (e.g., all_pass_rate=0.72)")
        raw_m, raw_v = value_expr.split("=", 1)
        spec = get_metric_spec(raw_m)
        if spec is None:
            raise ValueError(f"Unknown metric '{raw_m}'. Run `evoboros explain` to list metrics.")
        val: float | bool
        if spec.id == "pareto_optimal":
            val = raw_v.strip().lower() in ("1", "true", "yes")
        else:
            val = float(raw_v.strip().rstrip("%"))
        result = classify_metric(spec.id, val, baseline=baseline_vth)
        if fmt in ("json", "agent"):
            return json.dumps(result, indent=2)
        return (
            f"{result['name']} ({result['metric']}): {_fmt_metric_value(spec.id, val)} -> [{result['status']}]\n"
            f"  Meaning: {result['reason']}\n"
            f"  Lever:   {result['recommended_lever']}"
        )

    # Single metric detail
    if metric_name:
        spec = get_metric_spec(metric_name)
        if spec is None:
            valid = ", ".join(s.id for s in list_metric_specs())
            raise ValueError(f"Unknown metric '{metric_name}'. Available: {valid}")

        current_val: float | None = None
        current_eval: dict[str, Any] | None = None
        if live_summary is not None:
            if spec.id == "transferability_score" and transferability is not None:
                current_val = transferability
            else:
                current_val = summary_metric_value(live_summary, spec.id)
            if current_val is not None:
                current_eval = classify_metric(
                    spec.id,
                    current_val,
                    baseline=baseline_vth if spec.id == "vth" else None,
                    median_cycle_time_s=live_summary.median_cycle_time_s,
                )

        if fmt in ("json", "agent"):
            payload: dict[str, Any] = {
                "id": spec.id,
                "name": spec.name,
                "unit": spec.unit,
                "direction": spec.direction,
                "formula": spec.formula,
                "summary": spec.summary,
                "bands": [b.to_dict() for b in spec.bands],
                "levers": spec.levers,
                "gaming_trap": spec.gaming_trap,
            }
            if current_eval is not None:
                payload["current"] = current_eval
            return json.dumps(payload, indent=2)

        lines = [
            f"### {spec.name} (`{spec.id}`)",
            f"- **What it measures**: {spec.summary}",
            f"- **Formula**: `{spec.formula}` ({spec.unit}; `{spec.direction}`)",
        ]
        if current_eval is not None and current_val is not None:
            lines.append(
                f"- **Current repo**: `{_fmt_metric_value(spec.id, current_val)}` -> **[{current_eval['status']}]** {current_eval['reason']}"
            )
        lines.append("- **Ranges**:")
        for b in spec.bands:
            lines.append(f"  - `[{b.status}]` `{b.range_label}` — {b.meaning}")
        lines.append("- **How to improve**:")
        for lever in spec.levers:
            lines.append(f"  - {lever}")
        lines.append(f"- **Avoid gaming**: {spec.gaming_trap}")
        return "\n".join(lines)

    # Cheat-sheet of ALL metrics
    specs = list_metric_specs()
    if fmt in ("json", "agent"):
        compact = []
        for s in specs:
            entry: dict[str, Any] = {
                "id": s.id,
                "direction": s.direction,
                "unit": s.unit,
                "summary": s.summary,
                "healthy": s.bands[0].range_label if s.bands else "",
                "action": s.bands[-1].range_label if s.bands else "",
                "top_lever": s.levers[0] if s.levers else "",
            }
            if live_summary is not None:
                cur = (
                    transferability
                    if s.id == "transferability_score"
                    else summary_metric_value(live_summary, s.id)
                )
                if cur is not None:
                    ev = classify_metric(
                        s.id,
                        cur,
                        baseline=baseline_vth if s.id == "vth" else None,
                        median_cycle_time_s=live_summary.median_cycle_time_s,
                    )
                    entry["current_value"] = cur
                    entry["current_status"] = ev["status"]
            compact.append(entry)
        return json.dumps({"metrics": compact}, indent=2)

    lines = [
        "# Evoboros Metrics Guide (Concise Reference)",
        "",
        "| Metric (`id`) | Direction | Healthy | Action Needed | What It Means |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in specs:
        healthy = s.bands[0].range_label if s.bands else "—"
        action = s.bands[-1].range_label if s.bands else "—"
        cur_badge = ""
        if live_summary is not None:
            cur = (
                transferability
                if s.id == "transferability_score"
                else summary_metric_value(live_summary, s.id)
            )
            if cur is not None:
                ev = classify_metric(
                    s.id,
                    cur,
                    baseline=baseline_vth if s.id == "vth" else None,
                    median_cycle_time_s=live_summary.median_cycle_time_s,
                )
                cur_badge = f" *(now: {_fmt_metric_value(s.id, cur)} [{ev['status']}])*"
        arrow = "↑ higher" if s.direction == "higher_is_better" else ("↓ lower" if s.direction == "lower_is_better" else "✓ true")
        lines.append(f"| `{s.id}` | {arrow} | {healthy} | {action} | {s.summary}{cur_badge} |")
    lines.append("")
    lines.append("Tip: Run `evoboros explain <metric>` for levers, or `evoboros explain --value all_pass_rate=0.72` to grade any number.")
    return "\n".join(lines)


def render_metrics_report(
    repo_root: Path,
    *,
    explain: bool = False,
    fmt: str = "markdown",
) -> str:
    """Render longitudinal metrics, generation deltas, Pareto frontier, and model-swap matrix."""
    store = EvoborosStore(repo_root)
    traces = store.load_traces()
    generations = store.list_generations()
    state = store.load_state()
    mistakes = store.load_mistake_classes()
    experiences = store.load_experience()

    overall = summarize_traces(traces)
    by_gen = group_by_generation(traces)
    by_model = group_by_model(traces)
    transferability = compute_transferability_score(by_model)
    frontier_ids = set(compute_pareto_frontier(generations))
    baseline_vth = float(state.get("baseline_vth", 0.0)) or None

    if fmt == "json":
        payload = {
            "active_generation": state.get("active_generation", "gen-0000"),
            "overall": overall.to_dict(),
            "by_generation": {k: v.to_dict() for k, v in by_gen.items()},
            "by_model": {k: v.to_dict() for k, v in by_model.items()},
            "transferability_score": transferability,
            "pareto_frontier": sorted(frontier_ids),
            "experience_count": len(experiences),
            "open_mistake_classes": {k: v for k, v in mistakes.items() if not v.get("resolved_by")},
        }
        return json.dumps(payload, indent=2)

    vth_series = [m.vth for m in by_gen.values()]
    pass_series = [m.all_pass_rate * 100.0 for m in by_gen.values()]

    def badge(mid: str, val: float) -> str:
        if not explain or overall.total_tasks == 0:
            return ""
        ev = classify_metric(
            mid,
            val,
            baseline=baseline_vth if mid == "vth" else None,
            median_cycle_time_s=overall.median_cycle_time_s,
        )
        return f" **[{ev['status']}]** — {ev['reason']}"

    lines = [
        f"# Evoboros Metrics — {repo_root.resolve().name}",
        "",
        f"- **Active Generation**: `{state.get('active_generation', 'gen-0000')}`",
        f"- **North Star (`VTH`)**: `{overall.vth:.2f} tasks/hr` {sparkline(vth_series)}{badge('vth', overall.vth)}",
        f"- **Strict All-Pass Rate**: `{overall.all_pass_rate * 100:.1f}%` ({overall.verified_tasks}/{overall.total_tasks}) {sparkline(pass_series)}{badge('all_pass_rate', overall.all_pass_rate)}",
        f"- **First-Pass Rate**: `{overall.first_pass_rate * 100:.1f}%`{badge('first_pass_rate', overall.first_pass_rate)}",
        f"- **Grounding Rate**: `{overall.grounding_pass_rate * 100:.1f}%`{badge('grounding_pass_rate', overall.grounding_pass_rate)}",
        f"- **Cycle Time (p50 / p90)**: `{overall.median_cycle_time_s:.1f}s` / `{overall.p90_cycle_time_s:.1f}s`{badge('median_cycle_time_s', overall.median_cycle_time_s)}",
        f"- **Intervention Rate**: `{overall.intervention_rate * 100:.1f}%`{badge('intervention_rate', overall.intervention_rate)}",
        f"- **Cost / Tokens per Verified Task**: `${overall.cost_per_verified_task:.4f}` / `{overall.tokens_per_verified_task:,.0f} tok`{badge('cost_per_verified_task', overall.cost_per_verified_task)}",
    ]

    if len(by_model) > 1:
        lines.append(
            f"- **Cross-Model Transferability**: `{transferability * 100:.1f}%`{badge('transferability_score', transferability)}"
        )

    lines.extend(
        [
            "",
            "## Generation Lineage & Pareto Frontier",
            "",
            "| Generation | Status | Layer | Tasks | VTH | All-Pass | p50 (s) | $/Verified | Pareto |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    if generations:
        for g in generations:
            gm = by_gen.get(g.gen_id, g.metrics_summary)
            p_flag = "★" if (g.gen_id in frontier_ids or g.pareto_optimal) else "—"
            lines.append(
                f"| `{g.gen_id}` | {g.status} | {g.mutation_layer} | {gm.verified_tasks}/{gm.total_tasks} | "
                f"{gm.vth:.2f} | {gm.all_pass_rate * 100:.1f}% | {gm.median_cycle_time_s:.1f} | "
                f"${gm.cost_per_verified_task:.4f} | {p_flag} |"
            )
    else:
        lines.append("| `gen-0000` | baseline | architecture | 0/0 | 0.00 | 0.0% | 0.0 | $0.0000 | ★ |")

    if by_model:
        lines.extend(
            [
                "",
                "## Model-Swap Comparison",
                "",
                "| Model | Verified / Total | VTH (tasks/hr) | All-Pass | p50 (s) | $/Verified | Tokens/Verified |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for model_name, mm in by_model.items():
            lines.append(
                f"| `{model_name}` | {mm.verified_tasks}/{mm.total_tasks} | {mm.vth:.2f} | "
                f"{mm.all_pass_rate * 100:.1f}% | {mm.median_cycle_time_s:.1f} | "
                f"${mm.cost_per_verified_task:.4f} | {mm.tokens_per_verified_task:,.0f} |"
            )

    if mistakes:
        lines.extend(["", "## Recurring Mistake Classes", ""])
        for sig, info in sorted(mistakes.items(), key=lambda kv: int(kv[1].get("count", 0)), reverse=True)[:5]:
            lines.append(f"- `{sig}`: seen **{info['count']}x** (status: {'resolved' if info.get('resolved_by') else 'open'})")

    if experiences:
        lines.extend(["", "## Recent Experience Library Entries", ""])
        for exp in experiences[-5:]:
            lines.append(f"- `[{exp.kind}]` ({exp.structural_layer}) {exp.lesson}")

    if not explain:
        lines.extend(["", "_Tip: Pass `--explain` or run `evoboros explain` to see healthy/watch/action ranges._"])

    return "\n".join(lines)
