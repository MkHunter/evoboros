from __future__ import annotations

from pathlib import Path

from evoboros.core.models import TaskTrace
from evoboros.core.store import EvoborosStore
from evoboros.report.html import render_html_dashboard
from evoboros.report.terminal import render_metrics_report, sparkline


def test_sparkline_and_reports(tmp_path: Path) -> None:
    assert len(sparkline([1.0, 2.0, 5.0, 10.0])) == 4
    store = EvoborosStore(tmp_path)
    store.ensure_initialized()
    store.append_trace(
        TaskTrace(
            trace_id="tr-a",
            task_id="t-1",
            generation_id="gen-0000",
            harness="claude",
            model="claude-sonnet-4-6",
            started_at="2026-12-14T00:00:00Z",
            finished_at="2026-12-14T00:01:00Z",
            duration_s=60.0,
            exit_status=0,
            first_pass=True,
            cost_usd=0.05,
            input_tokens=4000,
            output_tokens=1000,
        )
    )

    md = render_metrics_report(tmp_path, explain=True, fmt="markdown")
    assert "Verified Tasks per Hour" not in md or "VTH" in md
    assert "claude-sonnet-4-6" in md
    assert "[HEALTHY]" in md

    html_doc = render_html_dashboard(tmp_path)
    assert "<!DOCTYPE html>" in html_doc
    assert "<svg" in html_doc
    assert "https://cdn" not in html_doc
    assert "claude-sonnet-4-6" in html_doc
