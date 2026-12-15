from __future__ import annotations

from collections import defaultdict
import math
import statistics
from typing import Iterable

from evoboros.core.models import Generation, MetricsSummary, TaskTrace


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    weight = rank - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def summarize_traces(traces: Iterable[TaskTrace]) -> MetricsSummary:
    items = list(traces)
    if not items:
        return MetricsSummary()

    total = len(items)
    verified_items = [t for t in items if t.verified]
    verified_count = len(verified_items)

    total_wall_s = sum(max(t.duration_s, 0.0) for t in items)
    total_hours = total_wall_s / 3600.0
    vth = (verified_count / total_hours) if total_hours > 0 else 0.0

    all_pass_rate = verified_count / total
    first_pass_count = sum(1 for t in items if t.verified and (t.first_pass or t.attempt == 1))
    first_pass_rate = first_pass_count / total

    grounded_checks = [
        t.rubric_result.grounding_pass for t in items if t.rubric_result is not None
    ]
    grounding_pass_rate = (
        (sum(1 for g in grounded_checks if g) / len(grounded_checks))
        if grounded_checks
        else 1.0
    )

    verified_durations = [t.duration_s for t in verified_items] or [t.duration_s for t in items]
    median_cycle = float(statistics.median(verified_durations)) if verified_durations else 0.0
    p90_cycle = _percentile(verified_durations, 90.0)

    intervention_tasks = sum(1 for t in items if t.human_interventions > 0)
    intervention_rate = intervention_tasks / total

    total_cost = sum(max(t.cost_usd, 0.0) for t in items)
    total_tokens = sum(max(t.input_tokens, 0) + max(t.output_tokens, 0) for t in items)

    cost_per_verified = (total_cost / verified_count) if verified_count > 0 else total_cost
    tokens_per_verified = (total_tokens / verified_count) if verified_count > 0 else float(total_tokens)

    return MetricsSummary(
        total_tasks=total,
        verified_tasks=verified_count,
        total_wall_seconds=round(total_wall_s, 3),
        vth=round(vth, 3),
        all_pass_rate=round(all_pass_rate, 4),
        first_pass_rate=round(first_pass_rate, 4),
        grounding_pass_rate=round(grounding_pass_rate, 4),
        median_cycle_time_s=round(median_cycle, 3),
        p90_cycle_time_s=round(p90_cycle, 3),
        intervention_rate=round(intervention_rate, 4),
        cost_per_verified_task=round(cost_per_verified, 6),
        tokens_per_verified_task=round(tokens_per_verified, 1),
        total_cost_usd=round(total_cost, 6),
        total_tokens=total_tokens,
    )


def dominates(a: MetricsSummary, b: MetricsSummary) -> bool:
    """Return True if `a` Pareto-dominates `b`.

    Maximize: vth, all_pass_rate
    Minimize: cost_per_verified_task, tokens_per_verified_task
    """
    a_ge = (
        a.vth >= b.vth
        and a.all_pass_rate >= b.all_pass_rate
        and a.cost_per_verified_task <= b.cost_per_verified_task
        and a.tokens_per_verified_task <= b.tokens_per_verified_task
    )
    a_gt = (
        a.vth > b.vth
        or a.all_pass_rate > b.all_pass_rate
        or a.cost_per_verified_task < b.cost_per_verified_task
        or a.tokens_per_verified_task < b.tokens_per_verified_task
    )
    return a_ge and a_gt


def is_strict_pareto_improvement(candidate: MetricsSummary, baseline: MetricsSummary) -> bool:
    """Strict promotion rule: no all-pass or grounding regression, and strictly better throughput or efficiency."""
    if candidate.all_pass_rate < baseline.all_pass_rate:
        return False
    if candidate.grounding_pass_rate < baseline.grounding_pass_rate:
        return False
    if candidate.verified_tasks == 0:
        return False
    if candidate.vth > baseline.vth:
        return True
    if candidate.vth == baseline.vth and (
        candidate.all_pass_rate > baseline.all_pass_rate
        or candidate.cost_per_verified_task < baseline.cost_per_verified_task
        or candidate.tokens_per_verified_task < baseline.tokens_per_verified_task
    ):
        return True
    return False


def compute_pareto_frontier(generations: list[Generation]) -> list[str]:
    """Return list of `gen_id`s on the non-dominated Pareto frontier."""
    evaluated = [g for g in generations if g.metrics_summary.total_tasks > 0]
    frontier: list[str] = []
    for candidate in evaluated:
        dominated = any(
            other.gen_id != candidate.gen_id
            and dominates(other.metrics_summary, candidate.metrics_summary)
            for other in evaluated
        )
        if not dominated:
            frontier.append(candidate.gen_id)
    return frontier


def group_by_generation(traces: list[TaskTrace]) -> dict[str, MetricsSummary]:
    buckets: dict[str, list[TaskTrace]] = defaultdict(list)
    for trace in traces:
        buckets[trace.generation_id].append(trace)
    return {gen_id: summarize_traces(items) for gen_id, items in sorted(buckets.items())}


def group_by_model(traces: list[TaskTrace]) -> dict[str, MetricsSummary]:
    buckets: dict[str, list[TaskTrace]] = defaultdict(list)
    for trace in traces:
        buckets[trace.model].append(trace)
    return {model: summarize_traces(items) for model, items in sorted(buckets.items())}


def group_by_harness(traces: list[TaskTrace]) -> dict[str, MetricsSummary]:
    buckets: dict[str, list[TaskTrace]] = defaultdict(list)
    for trace in traces:
        buckets[trace.harness].append(trace)
    return {harness: summarize_traces(items) for harness, items in sorted(buckets.items())}


def compute_transferability_score(model_metrics: dict[str, MetricsSummary]) -> float:
    """Measure how consistently a harness transfers across swapped models (0.0 to 1.0).

    Computed as the ratio of mean-to-peak VTH weighted by mean strict all-pass retention
    across models with >=1 evaluated task. Returns 1.0 when <=1 model is evaluated.
    """
    active = [m for m in model_metrics.values() if m.total_tasks > 0]
    if len(active) <= 1:
        return 1.0
    vths = [m.vth for m in active]
    peak_vth = max(vths)
    if peak_vth <= 0:
        return 0.0
    vth_retention = (sum(vths) / len(vths)) / peak_vth
    pass_retention = sum(m.all_pass_rate for m in active) / len(active)
    return round(max(0.0, min(1.0, 0.5 * vth_retention + 0.5 * pass_retention)), 4)
