from __future__ import annotations

import json
from pathlib import Path

from evoboros.core.metric_registry import classify_metric, list_metric_specs
from evoboros.core.models import TaskTrace
from evoboros.core.store import EvoborosStore
from evoboros.report.terminal import render_explain


def test_explain_all_metrics_and_agent_json() -> None:
    md = render_explain(None, fmt="markdown")
    assert "`vth`" in md
    assert "`all_pass_rate`" in md

    raw = render_explain(None, fmt="agent")
    payload = json.loads(raw)
    ids = {m["id"] for m in payload["metrics"]}
    expected = {s.id for s in list_metric_specs()}
    assert ids == expected


def test_explain_single_metric_and_value_classification() -> None:
    detail = render_explain(None, metric_name="vth", fmt="markdown")
    assert "Verified Tasks per Hour" in detail
    assert "How to improve" in detail

    graded = json.loads(render_explain(None, value_expr="all_pass_rate=0.72", fmt="json"))
    assert graded["status"] == "ACTION"
    assert graded["metric"] == "all_pass_rate"

    healthy = classify_metric("all_pass_rate", 0.95)
    assert healthy["status"] == "HEALTHY"


def test_explain_overlays_live_repo_values(tmp_path: Path) -> None:
    store = EvoborosStore(tmp_path)
    store.ensure_initialized()
    store.append_trace(
        TaskTrace(
            trace_id="tr-1",
            task_id="t-1",
            generation_id="gen-0000",
            harness="mock",
            model="mock-fast",
            started_at="2026-12-14T00:00:00Z",
            finished_at="2026-12-14T00:01:00Z",
            duration_s=60.0,
            exit_status=0,
            first_pass=True,
        )
    )
    payload = json.loads(render_explain(tmp_path, metric_name="vth", fmt="agent"))
    assert payload["current"]["value"] == 60.0
    assert payload["current"]["status"] == "HEALTHY"
