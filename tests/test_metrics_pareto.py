from __future__ import annotations

from evoboros.core.metrics import (
    compute_pareto_frontier,
    compute_transferability_score,
    is_strict_pareto_improvement,
    summarize_traces,
)
from evoboros.core.models import Generation, MetricsSummary, RubricResult, TaskTrace


def _trace(
    tid: str,
    *,
    duration_s: float,
    all_pass: bool = True,
    grounding: bool = True,
    attempt: int = 1,
    interventions: int = 0,
    cost: float = 0.1,
    tokens: int = 1000,
    model: str = "m1",
    gen: str = "gen-0000",
) -> TaskTrace:
    return TaskTrace(
        trace_id=tid,
        task_id=f"task-{tid}",
        generation_id=gen,
        harness="mock",
        model=model,
        started_at="2026-12-14T00:00:00Z",
        finished_at="2026-12-14T00:01:00Z",
        duration_s=duration_s,
        attempt=attempt,
        first_pass=all_pass and attempt == 1,
        human_interventions=interventions,
        input_tokens=tokens,
        output_tokens=0,
        cost_usd=cost,
        exit_status=0 if all_pass else 1,
        rubric_result=RubricResult(
            task_id=f"task-{tid}",
            all_pass=all_pass and grounding,
            grounding_pass=grounding,
            pass_ratio=1.0 if all_pass else 0.5,
        ),
    )


def test_vth_and_summary_metrics() -> None:
    traces = [
        _trace("1", duration_s=180.0, all_pass=True, attempt=1, cost=0.2, tokens=2000),
        _trace("2", duration_s=360.0, all_pass=True, attempt=2, interventions=1, cost=0.4, tokens=4000),
        _trace("3", duration_s=180.0, all_pass=False, attempt=1, cost=0.2, tokens=2000),
    ]
    summary = summarize_traces(traces)
    # 2 verified tasks in 720s (0.2h) -> 10.0 VTH
    assert summary.verified_tasks == 2
    assert summary.total_tasks == 3
    assert summary.vth == 10.0
    assert round(summary.all_pass_rate, 4) == round(2 / 3, 4)
    assert round(summary.first_pass_rate, 4) == round(1 / 3, 4)
    assert round(summary.intervention_rate, 4) == round(1 / 3, 4)
    assert summary.cost_per_verified_task == 0.4
    assert summary.tokens_per_verified_task == 4000.0


def test_grounding_failure_disqualifies_verified_task() -> None:
    traces = [_trace("1", duration_s=60.0, all_pass=True, grounding=False)]
    summary = summarize_traces(traces)
    assert summary.verified_tasks == 0
    assert summary.vth == 0.0
    assert summary.grounding_pass_rate == 0.0


def test_pareto_frontier_and_strict_improvement() -> None:
    g0 = Generation(
        "gen-0000",
        None,
        "2026-12-14T00:00:00Z",
        "base",
        "architecture",
        metrics_summary=MetricsSummary(
            total_tasks=4, verified_tasks=3, vth=10.0, all_pass_rate=0.75, cost_per_verified_task=0.5, tokens_per_verified_task=5000
        ),
    )
    g1_dom = Generation(
        "gen-0001",
        "gen-0000",
        "2026-12-14T01:00:00Z",
        "worse",
        "skill_prose",
        metrics_summary=MetricsSummary(
            total_tasks=4, verified_tasks=2, vth=8.0, all_pass_rate=0.50, cost_per_verified_task=0.8, tokens_per_verified_task=8000
        ),
    )
    g2_better = Generation(
        "gen-0002",
        "gen-0000",
        "2026-12-14T02:00:00Z",
        "faster+cheaper",
        "architecture",
        metrics_summary=MetricsSummary(
            total_tasks=4, verified_tasks=4, vth=15.0, all_pass_rate=1.0, cost_per_verified_task=0.3, tokens_per_verified_task=3000
        ),
    )
    frontier = compute_pareto_frontier([g0, g1_dom, g2_better])
    assert frontier == ["gen-0002"]
    assert is_strict_pareto_improvement(g2_better.metrics_summary, g0.metrics_summary) is True
    assert is_strict_pareto_improvement(g1_dom.metrics_summary, g0.metrics_summary) is False


def test_transferability_score() -> None:
    consistent = {
        "m1": MetricsSummary(total_tasks=3, verified_tasks=3, vth=12.0, all_pass_rate=1.0),
        "m2": MetricsSummary(total_tasks=3, verified_tasks=3, vth=12.0, all_pass_rate=1.0),
    }
    assert compute_transferability_score(consistent) == 1.0

    fragile = {
        "m1": MetricsSummary(total_tasks=3, verified_tasks=3, vth=20.0, all_pass_rate=1.0),
        "m2": MetricsSummary(total_tasks=3, verified_tasks=0, vth=0.0, all_pass_rate=0.0),
    }
    assert compute_transferability_score(fragile) == 0.5
