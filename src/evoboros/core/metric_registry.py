from __future__ import annotations

from typing import Any

from evoboros.core.models import MetricBand, MetricSpec, MetricsSummary

METRIC_SPECS: list[MetricSpec] = [
    MetricSpec(
        id="vth",
        name="Verified Tasks per Hour (VTH)",
        unit="tasks/hr",
        direction="higher_is_better",
        formula="verified_all_pass_tasks / total_wall_clock_hours",
        summary="North Star throughput: verified tasks completed per hour of elapsed wall-clock time.",
        bands=[
            MetricBand("HEALTHY", ">= baseline (or >= 10% gain)", "Harness is accelerating verified delivery."),
            MetricBand("WATCH", "0% to -15% vs baseline", "Minor slowdown; inspect cycle time or retry loops."),
            MetricBand("ACTION", "< -15% vs baseline (or 0)", "Throughput regression or zero verified tasks; trigger evolution."),
        ],
        levers=[
            "Add fast local verification scripts so agents catch failures in seconds",
            "Prune bloated skill instructions to cut prompt latency",
            "Eliminate repeated error classes via types/lints (`correct`)",
        ],
        gaming_trap="Never weaken or delete rubric checks to inflate VTH; strict all-pass must not regress.",
        aliases=["throughput", "verified_tasks_per_hour"],
    ),
    MetricSpec(
        id="all_pass_rate",
        name="Strict All-Pass Rate",
        unit="ratio (0-1 / %)",
        direction="higher_is_better",
        formula="tasks_passing_100%_atomic_checks_and_grounding / total_tasks",
        summary="Harvey-LAB binary pass rate: a task counts only if every atomic rubric check and grounding check passes.",
        bands=[
            MetricBand("HEALTHY", ">= 90% (0.90)", "High reliability; harness reliably drives tasks to verified completion."),
            MetricBand("WATCH", "80% - 89% (0.80-0.89)", "Frequent partial failures; inspect failing rubric checks in raw traces."),
            MetricBand("ACTION", "< 80% (< 0.80)", "Unreliable harness; fix recurring mistake classes before optimizing speed."),
        ],
        levers=[
            "Run `evoboros adapt` to keep repo verification skill synced with real commands",
            "Encode recurring failures into lints/types or atomic rubric checks",
            "Add narrow regression tests (`tdd`) for repeated bug classes",
        ],
        gaming_trap="Avoid replacing command checks with fuzzy LLM self-grading.",
        aliases=["all_pass", "strict_all_pass_rate", "pass_rate"],
    ),
    MetricSpec(
        id="first_pass_rate",
        name="First-Pass Verification Rate",
        unit="ratio (0-1 / %)",
        direction="higher_is_better",
        formula="tasks_verified_on_attempt_1 / total_tasks",
        summary="Share of tasks passing strict verification on the first attempt without retry loops.",
        bands=[
            MetricBand("HEALTHY", ">= 75% (0.75)", "Agents get architecture and conventions right on the first shot."),
            MetricBand("WATCH", "55% - 74% (0.55-0.74)", "Moderate rework; agents are discovering repo quirks by trial and error."),
            MetricBand("ACTION", "< 55% (< 0.55)", "Heavy retry churn; surface failing constraints earlier via scripts/types."),
        ],
        levers=[
            "Give agents a single-command verifier (`.evoboros/scripts/verify.sh`)",
            "Use `architect` before non-trivial changes to prevent wrong-shape rewrites",
            "Document non-obvious repo invariants concisely in `AGENTS.md`",
        ],
        gaming_trap="Do not hide retries inside a single shell loop without logging attempts.",
        aliases=["first_pass"],
    ),
    MetricSpec(
        id="grounding_pass_rate",
        name="Grounding / Anti-Hallucination Rate",
        unit="ratio (0-1 / %)",
        direction="higher_is_better",
        formula="tasks_with_verified_evidence / tasks_with_rubric",
        summary="Fraction of tasks where verification evidence is genuine (files exist, tests executed >0 cases, no fabricated passes).",
        bands=[
            MetricBand("HEALTHY", ">= 98% (0.98)", "Verification outputs are trustworthy and grounded in real artifacts."),
            MetricBand("WATCH", "90% - 97% (0.90-0.97)", "Occasional empty test runs or stale checks; tighten rubric assertions."),
            MetricBand("ACTION", "< 90% (< 0.90)", "Severe verification integrity issue; audit rubric scripts immediately."),
        ],
        levers=[
            "Assert minimum executed test count in rubric regex checks",
            "Require fresh verification runs after final file edits",
        ],
        gaming_trap="Never mark grounding=true without inspecting exit codes and artifact existence.",
        aliases=["grounding", "grounding_rate"],
    ),
    MetricSpec(
        id="median_cycle_time_s",
        name="Median Cycle Time (p50)",
        unit="seconds",
        direction="lower_is_better",
        formula="median(duration_s for verified_tasks)",
        summary="Typical wall-clock duration to complete and verify a single task.",
        bands=[
            MetricBand("HEALTHY", "<= 180s (or <= baseline)", "Fast feedback loop for day-to-day tasks."),
            MetricBand("WATCH", "181s - 600s", "Noticeable latency; check slow test suites or slow model TTFT/TPS."),
            MetricBand("ACTION", "> 600s", "Slow loop; split verification into fast targeted checks vs full suite."),
        ],
        levers=[
            "Run targeted unit tests before full CI suites",
            "Swap to higher-TPS models for routine coding/verification via `evoboros models recommend`",
        ],
        gaming_trap="Do not skip compilation or tests to lower cycle time.",
        aliases=["p50", "cycle_time", "median_cycle_time"],
    ),
    MetricSpec(
        id="p90_cycle_time_s",
        name="Tail Cycle Time (p90)",
        unit="seconds",
        direction="lower_is_better",
        formula="percentile_90(duration_s for verified_tasks)",
        summary="90th-percentile duration; captures stuck loops, flaky tools, and runaway retries.",
        bands=[
            MetricBand("HEALTHY", "<= 2x median_cycle_time", "Consistent task timing with few stuck runs."),
            MetricBand("WATCH", "2x - 4x median_cycle_time", "Some tail stalls; inspect slow trace logs in `.evoboros/traces/raw/`."),
            MetricBand("ACTION", "> 4x median_cycle_time (or > 1200s)", "Severe tail stalls; add timeouts, deterministic scripts, or task decomposition."),
        ],
        levers=[
            "Add hard command timeouts in rubrics",
            "Use `sharpen` and `sequence-verifiable-units` to split sprawling tasks",
        ],
        gaming_trap="Do not drop timed-out runs from telemetry.",
        aliases=["p90", "tail_latency"],
    ),
    MetricSpec(
        id="intervention_rate",
        name="Human Intervention Rate",
        unit="ratio (0-1 / %)",
        direction="lower_is_better",
        formula="tasks_requiring_human_correction / total_tasks",
        summary="Share of tasks where the developer had to step in to unblock or correct the agent.",
        bands=[
            MetricBand("HEALTHY", "<= 10% (0.10)", "Autonomous operation; developer rarely needs to steer."),
            MetricBand("WATCH", "11% - 25% (0.11-0.25)", "Recurring friction; mine transcripts with `reflect`."),
            MetricBand("ACTION", "> 25% (> 0.25)", "High babysitting overhead; run `correct` on repeated correction classes."),
        ],
        levers=[
            "Convert repeated developer corrections into scripts, types, or lint errors naming the fix",
            "Ensure `verify-<repo>` skill handles local env startup autonomously",
        ],
        gaming_trap="Do not discourage necessary escalations on destructive external actions.",
        aliases=["interventions", "babysitting_rate"],
    ),
    MetricSpec(
        id="cost_per_verified_task",
        name="Cost per Verified Task",
        unit="USD / verified task",
        direction="lower_is_better",
        formula="total_cost_usd / verified_tasks",
        summary="Effective inference spend per strictly verified task (includes failed retries).",
        bands=[
            MetricBand("HEALTHY", "<= $0.50 (or <= baseline)", "Cost-efficient verified delivery on the Pareto frontier."),
            MetricBand("WATCH", "$0.51 - $2.00", "Moderate spend; check retry loops or route simpler stages to cheaper models."),
            MetricBand("ACTION", "> $2.00", "High spend per verified task; audit token bloat and model routing."),
        ],
        levers=[
            "Route `router`/`verifier` steps to fast, low-cost models via `evoboros models recommend`",
            "Shrink always-loaded context via progressive disclosure",
        ],
        gaming_trap="A cheaper model with low all-pass rate often costs *more* per verified task due to retries.",
        aliases=["cost", "usd_per_task"],
    ),
    MetricSpec(
        id="tokens_per_verified_task",
        name="Tokens per Verified Task",
        unit="tokens / verified task",
        direction="lower_is_better",
        formula="(total_input_tokens + total_output_tokens) / verified_tasks",
        summary="Context and generation footprint required to reach one verified completion.",
        bands=[
            MetricBand("HEALTHY", "<= 50,000", "Tight context discipline; progressive disclosure working well."),
            MetricBand("WATCH", "50,001 - 150,000", "Growing context overhead; inspect tool output truncation and skill length."),
            MetricBand("ACTION", "> 150,000", "Context bloat degrading reasoning (MGH); summarize outputs and subtract stale rules."),
        ],
        levers=[
            "Truncate noisy test/build output to failing excerpts",
            "Apply `subtract-before-you-add` to prune redundant prompt/skill text",
        ],
        gaming_trap="Do not strip essential file context needed to avoid blind edits.",
        aliases=["tokens", "context_footprint"],
    ),
    MetricSpec(
        id="transferability_score",
        name="Cross-Model Transferability Score",
        unit="ratio (0-1 / %)",
        direction="higher_is_better",
        formula="0.5 * (mean_vth / peak_vth) + 0.5 * mean_all_pass_rate",
        summary="Measures how well a harness generalizes when foundation models are swapped (Joel Niklaus / Harness²).",
        bands=[
            MetricBand("HEALTHY", ">= 80% (0.80)", "Harness improvements are structural and transfer cleanly across models."),
            MetricBand("WATCH", "60% - 79% (0.60-0.79)", "Moderate model sensitivity; some prompt tricks may be model-specific."),
            MetricBand("ACTION", "< 60% (< 0.60)", "Overfitted to one model; replace model-specific prose with deterministic scripts/checks."),
        ],
        levers=[
            "Replace brittle prompt hacks with deterministic scripts and typed schemas",
            "Run `evoboros models swap` across at least 2 model families after major evolutions",
        ],
        gaming_trap="Do not only test trivially easy tasks to inflate transferability.",
        aliases=["transferability", "model_transfer"],
    ),
    MetricSpec(
        id="pareto_optimal",
        name="Pareto Frontier Status",
        unit="boolean",
        direction="boolean_true",
        formula="no other generation has >= VTH, >= all_pass, <= cost, <= tokens with >=1 strict improvement",
        summary="Indicates whether a harness generation sits on the Meta-Harness non-dominated Pareto frontier.",
        bands=[
            MetricBand("HEALTHY", "true (on frontier)", "Optimal trade-off between verified throughput, reliability, and cost/tokens."),
            MetricBand("ACTION", "false (dominated)", "Another generation beats this one on throughput, reliability, and cost simultaneously."),
        ],
        levers=[
            "Prefer promoting generations that push the Pareto frontier outward",
            "Prune dominated mutations unless testing a targeted hypothesis",
        ],
        gaming_trap="Always verify frontier entries with interleaved A/B probes (`benchmark-checklist`).",
        aliases=["pareto", "frontier"],
    ),
]

_SPEC_INDEX: dict[str, MetricSpec] = {}
for _spec in METRIC_SPECS:
    _SPEC_INDEX[_spec.id.lower()] = _spec
    for _alias in _spec.aliases:
        _SPEC_INDEX[_alias.lower()] = _spec


def list_metric_specs() -> list[MetricSpec]:
    return list(METRIC_SPECS)


def get_metric_spec(name: str) -> MetricSpec | None:
    return _SPEC_INDEX.get(name.strip().lower().replace("-", "_"))


def classify_metric(
    metric_id: str,
    value: float | bool,
    *,
    baseline: float | None = None,
    median_cycle_time_s: float | None = None,
) -> dict[str, Any]:
    """Classify a numeric or boolean value into HEALTHY / WATCH / ACTION with concise explanation."""
    spec = get_metric_spec(metric_id)
    if spec is None:
        raise ValueError(f"Unknown metric: {metric_id}")

    status = "WATCH"
    reason = ""
    mid = spec.id

    if mid == "pareto_optimal":
        is_opt = bool(value)
        status = "HEALTHY" if is_opt else "ACTION"
        reason = "On the non-dominated Pareto frontier." if is_opt else "Dominated by another generation."
    else:
        val = float(value)
        if mid == "vth":
            if val <= 0:
                status = "ACTION"
                reason = "Zero verified tasks per hour; check rubric failures or grounding."
            elif baseline is not None and baseline > 0:
                delta_pct = ((val - baseline) / baseline) * 100.0
                if delta_pct >= 0:
                    status = "HEALTHY"
                    reason = f"{val:.2f} tasks/hr ({delta_pct:+.1f}% vs baseline {baseline:.2f})."
                elif delta_pct >= -15.0:
                    status = "WATCH"
                    reason = f"{val:.2f} tasks/hr ({delta_pct:+.1f}% vs baseline {baseline:.2f})."
                else:
                    status = "ACTION"
                    reason = f"{val:.2f} tasks/hr ({delta_pct:+.1f}% regression vs baseline {baseline:.2f})."
            else:
                status = "HEALTHY"
                reason = f"{val:.2f} verified tasks/hr (establishes baseline)."
        elif mid == "all_pass_rate":
            r = val / 100.0 if val > 1.0 else val
            if r >= 0.90:
                status, reason = "HEALTHY", f"{r * 100:.1f}% strict all-pass (>= 90% target)."
            elif r >= 0.80:
                status, reason = "WATCH", f"{r * 100:.1f}% strict all-pass (80%-89% watch band)."
            else:
                status, reason = "ACTION", f"{r * 100:.1f}% strict all-pass (< 80% action threshold)."
        elif mid == "first_pass_rate":
            r = val / 100.0 if val > 1.0 else val
            if r >= 0.75:
                status, reason = "HEALTHY", f"{r * 100:.1f}% first-pass (>= 75% target)."
            elif r >= 0.55:
                status, reason = "WATCH", f"{r * 100:.1f}% first-pass (55%-74% rework band)."
            else:
                status, reason = "ACTION", f"{r * 100:.1f}% first-pass (< 55% high retry churn)."
        elif mid == "grounding_pass_rate":
            r = val / 100.0 if val > 1.0 else val
            if r >= 0.98:
                status, reason = "HEALTHY", f"{r * 100:.1f}% grounded verification (>= 98%)."
            elif r >= 0.90:
                status, reason = "WATCH", f"{r * 100:.1f}% grounded (90%-97% watch band)."
            else:
                status, reason = "ACTION", f"{r * 100:.1f}% grounded (< 90% integrity issue)."
        elif mid == "median_cycle_time_s":
            if val <= 180.0 or (baseline is not None and baseline > 0 and val <= baseline):
                status, reason = "HEALTHY", f"{val:.1f}s median cycle time (fast feedback loop)."
            elif val <= 600.0:
                status, reason = "WATCH", f"{val:.1f}s median cycle time (181s-600s watch band)."
            else:
                status, reason = "ACTION", f"{val:.1f}s median cycle time (> 600s slow loop)."
        elif mid == "p90_cycle_time_s":
            ratio = (val / median_cycle_time_s) if (median_cycle_time_s and median_cycle_time_s > 0) else None
            if (ratio is not None and ratio <= 2.0 and val <= 1200.0) or (ratio is None and val <= 360.0):
                status, reason = "HEALTHY", f"{val:.1f}s p90 cycle time (tight tail)."
            elif (ratio is not None and ratio <= 4.0 and val <= 1200.0) or (ratio is None and val <= 1200.0):
                status, reason = "WATCH", f"{val:.1f}s p90 cycle time (moderate tail spread)."
            else:
                status, reason = "ACTION", f"{val:.1f}s p90 cycle time (tail stalls detected)."
        elif mid == "intervention_rate":
            r = val / 100.0 if val > 1.0 else val
            if r <= 0.10:
                status, reason = "HEALTHY", f"{r * 100:.1f}% intervention rate (<= 10% autonomous target)."
            elif r <= 0.25:
                status, reason = "WATCH", f"{r * 100:.1f}% intervention rate (11%-25% friction band)."
            else:
                status, reason = "ACTION", f"{r * 100:.1f}% intervention rate (> 25% high babysitting)."
        elif mid == "cost_per_verified_task":
            if val <= 0.50 or (baseline is not None and baseline > 0 and val <= baseline):
                status, reason = "HEALTHY", f"${val:.3f}/verified task (cost-efficient)."
            elif val <= 2.00:
                status, reason = "WATCH", f"${val:.3f}/verified task ($0.51-$2.00 watch band)."
            else:
                status, reason = "ACTION", f"${val:.3f}/verified task (> $2.00 high spend)."
        elif mid == "tokens_per_verified_task":
            if val <= 50_000:
                status, reason = "HEALTHY", f"{val:,.0f} tokens/verified task (tight context)."
            elif val <= 150_000:
                status, reason = "WATCH", f"{val:,.0f} tokens/verified task (growing footprint)."
            else:
                status, reason = "ACTION", f"{val:,.0f} tokens/verified task (> 150k context bloat)."
        elif mid == "transferability_score":
            r = val / 100.0 if val > 1.0 else val
            if r >= 0.80:
                status, reason = "HEALTHY", f"{r * 100:.1f}% transferability (>= 80% model-agnostic)."
            elif r >= 0.60:
                status, reason = "WATCH", f"{r * 100:.1f}% transferability (60%-79% moderate sensitivity)."
            else:
                status, reason = "ACTION", f"{r * 100:.1f}% transferability (< 60% overfit to one model)."

    return {
        "metric": spec.id,
        "name": spec.name,
        "value": value,
        "unit": spec.unit,
        "direction": spec.direction,
        "status": status,
        "reason": reason,
        "recommended_lever": spec.levers[0] if spec.levers else "",
    }


def summary_metric_value(summary: MetricsSummary, metric_id: str) -> float | None:
    if summary.total_tasks == 0:
        return None
    mapping: dict[str, float] = {
        "vth": summary.vth,
        "all_pass_rate": summary.all_pass_rate,
        "first_pass_rate": summary.first_pass_rate,
        "grounding_pass_rate": summary.grounding_pass_rate,
        "median_cycle_time_s": summary.median_cycle_time_s,
        "p90_cycle_time_s": summary.p90_cycle_time_s,
        "intervention_rate": summary.intervention_rate,
        "cost_per_verified_task": summary.cost_per_verified_task,
        "tokens_per_verified_task": summary.tokens_per_verified_task,
    }
    return mapping.get(metric_id)
