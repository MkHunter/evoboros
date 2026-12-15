from __future__ import annotations

from pathlib import Path
from typing import Any

from evoboros.core.metrics import compute_transferability_score, summarize_traces
from evoboros.core.models import TaskTrace, utc_now_iso
from evoboros.core.store import EvoborosStore
from evoboros.drivers.registry import get_driver
from evoboros.eval.runner import BenchmarkTask, run_task_in_worktree


def run_model_swap_matrix(
    repo_root: Path,
    tasks: list[BenchmarkTask],
    *,
    harness_name: str,
    models: list[str],
    generation_id: str | None = None,
) -> dict[str, Any]:
    """Evaluate the active harness across multiple swapped models and persist to `.evoboros/models/matrix.jsonl`."""
    store = EvoborosStore(repo_root)
    store.ensure_initialized()
    gen_id = generation_id or store.active_generation_id()
    driver = get_driver(harness_name)

    results_by_model: dict[str, Any] = {}
    summaries_by_model = {}

    for model_id in models:
        traces: list[TaskTrace] = []
        for task in tasks:
            trace, raw_log = run_task_in_worktree(
                repo_root,
                task,
                driver,
                generation_id=gen_id,
                model=model_id,
            )
            store.append_trace(trace, raw_log=raw_log)
            traces.append(trace)

        summary = summarize_traces(traces)
        summaries_by_model[model_id] = summary
        row = {
            "recorded_at": utc_now_iso(),
            "generation_id": gen_id,
            "harness": harness_name,
            "model": model_id,
            "metrics": summary.to_dict(),
            "trace_ids": [t.trace_id for t in traces],
        }
        store.append_model_matrix_entry(row)
        results_by_model[model_id] = row

    transferability = compute_transferability_score(summaries_by_model)
    return {
        "generation_id": gen_id,
        "harness": harness_name,
        "models": results_by_model,
        "transferability_score": transferability,
    }
