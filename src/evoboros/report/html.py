from __future__ import annotations

import html
from pathlib import Path

from evoboros.core.metric_registry import list_metric_specs
from evoboros.core.metrics import (
    compute_pareto_frontier,
    compute_transferability_score,
    group_by_generation,
    group_by_model,
    summarize_traces,
)
from evoboros.core.store import EvoborosStore
from evoboros.intel.recommender import recommend_models


def _svg_line_chart(points: list[tuple[str, float]], color: str, unit: str) -> str:
    w, h, pad = 480, 170, 32
    if not points:
        return f'<svg viewBox="0 0 {w} {h}" width="100%"><text x="20" y="90" fill="#8fa899" font-size="13">No trace history yet — run evoboros eval or evoboros run.</text></svg>'
    vals = [p[1] for p in points]
    max_v = max(vals) if max(vals) > 0 else 1.0
    step_x = (w - 2 * pad) / max(1, len(points) - 1)
    coords: list[tuple[float, float, str, float]] = []
    for i, (label, val) in enumerate(points):
        x = pad + (i * step_x if len(points) > 1 else (w - 2 * pad) / 2)
        y = h - pad - ((val / max_v) * (h - 2 * pad))
        coords.append((x, y, label, val))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
    circles = "\n".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{color}"><title>{html.escape(lbl)}: {val:.2f} {html.escape(unit)}</title></circle>'
        f'<text x="{x:.1f}" y="{h - 10}" text-anchor="middle" fill="#8fa899" font-size="10">{html.escape(lbl)}</text>'
        for x, y, lbl, val in coords
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%">'
        f'<line x1="{pad}" y1="{h - pad}" x2="{w - pad}" y2="{h - pad}" stroke="#234232" stroke-width="1"/>'
        f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{poly}"/>'
        f"{circles}</svg>"
    )


def _svg_pareto_scatter(items: list[tuple[str, float, float, bool]]) -> str:
    """Plot cost_per_verified_task (X, lower better) vs VTH (Y, higher better)."""
    w, h, pad = 480, 170, 34
    if not items:
        return f'<svg viewBox="0 0 {w} {h}" width="100%"><text x="20" y="90" fill="#8fa899" font-size="13">No evaluated generations yet.</text></svg>'
    max_x = max((c for _, c, _, _ in items), default=1.0) or 1.0
    max_y = max((v for _, _, v, _ in items), default=1.0) or 1.0
    dots: list[str] = []
    for gen_id, cost, vth, is_pareto in items:
        x = pad + (cost / max_x) * (w - 2 * pad)
        y = h - pad - (vth / max_y) * (h - 2 * pad)
        fill = "#22c55e" if is_pareto else "#64748b"
        r = "6" if is_pareto else "4"
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="#0b1711" stroke-width="1.5">'
            f'<title>{html.escape(gen_id)}: VTH={vth:.2f}, cost=${cost:.4f} ({"Pareto" if is_pareto else "Dominated"})</title></circle>'
            f'<text x="{x + 8:.1f}" y="{y + 3:.1f}" fill="#c9e4d4" font-size="10">{html.escape(gen_id)}</text>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%">'
        f'<line x1="{pad}" y1="{h - pad}" x2="{w - pad}" y2="{h - pad}" stroke="#234232"/>'
        f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{h - pad}" stroke="#234232"/>'
        f'<text x="{w / 2:.0f}" y="{h - 8}" text-anchor="middle" fill="#8fa899" font-size="10">Cost / Verified Task ($)</text>'
        f'<text x="12" y="20" fill="#8fa899" font-size="10">VTH ↑</text>'
        f'{"".join(dots)}</svg>'
    )


def render_html_dashboard(repo_root: Path) -> str:
    """Generate a single-file, zero-dependency HTML dashboard for Evoboros."""
    store = EvoborosStore(repo_root)
    traces = store.load_traces()
    generations = store.list_generations()
    experiences = store.load_experience()
    overall = summarize_traces(traces)
    by_gen = group_by_generation(traces)
    by_model = group_by_model(traces)
    frontier = set(compute_pareto_frontier(generations))
    transferability = compute_transferability_score(by_model)
    recs = recommend_models(repo_root, role="implementer", top_k=5)

    vth_svg = _svg_line_chart([(g, m.vth) for g, m in by_gen.items()], "#22c55e", "tasks/hr")
    pareto_items = []
    for g in generations:
        gm = by_gen.get(g.gen_id, g.metrics_summary)
        if gm.total_tasks > 0:
            pareto_items.append((g.gen_id, gm.cost_per_verified_task, gm.vth, g.gen_id in frontier or g.pareto_optimal))
    pareto_svg = _svg_pareto_scatter(pareto_items)

    model_rows = "".join(
        f"<tr><td><code>{html.escape(m)}</code></td><td>{mm.verified_tasks}/{mm.total_tasks}</td>"
        f"<td><strong>{mm.vth:.2f}</strong></td><td>{mm.all_pass_rate * 100:.1f}%</td>"
        f"<td>{mm.median_cycle_time_s:.1f}s</td><td>${mm.cost_per_verified_task:.4f}</td></tr>"
        for m, mm in by_model.items()
    ) or '<tr><td colspan="6" class="muted">No model-swap traces recorded yet. Run <code>evoboros models swap</code>.</td></tr>'

    rec_rows = "".join(
        f"<tr><td>{html.escape(r['name'])}</td><td>{html.escape(r['creator'])}</td>"
        f"<td><strong>{r['role_score']}</strong></td><td>{r['coding_index']}</td>"
        f"<td>{r['output_tps']} tok/s</td><td>${r['blended_price_per_1m']}/1M</td>"
        f"<td>{'Yes' if r['locally_benchmarked'] else 'Candidate'}</td></tr>"
        for r in recs.get("recommendations", [])
    )

    exp_rows = "".join(
        f"<li><span class='badge'>{html.escape(e.kind)}</span> <code>{html.escape(e.structural_layer)}</code> — {html.escape(e.lesson)}</li>"
        for e in reversed(experiences[-10:])
    ) or "<li class='muted'>No experience entries distilled yet.</li>"

    glossary_rows = "".join(
        f"<tr><td><code>{html.escape(s.id)}</code></td><td>{html.escape(s.summary)}</td>"
        f"<td class='ok'>{html.escape(s.bands[0].range_label if s.bands else '')}</td>"
        f"<td class='warn'>{html.escape(s.bands[-1].range_label if s.bands else '')}</td></tr>"
        for s in list_metric_specs()
    )

    repo_title = html.escape(repo_root.resolve().name)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Evoboros Dashboard — {repo_title}</title>
<style>
  :root {{ --bg:#08120d; --card:#102018; --border:#1f3b2c; --text:#e5f5ec; --muted:#8fa899; --accent:#22c55e; --warn:#f59e0b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); padding:24px; line-height:1.5; }}
  h1,h2 {{ margin:0 0 12px; font-weight:700; }}
  .wrap {{ max-width:1120px; margin:0 auto; }}
  .header {{ display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid var(--border); padding-bottom:16px; margin-bottom:20px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; margin-bottom:20px; }}
  .grid-2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; margin-bottom:20px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; }}
  .kpi-label {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }}
  .kpi-val {{ font-size:26px; font-weight:700; color:var(--accent); margin-top:4px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ text-align:left; padding:8px 10px; border-bottom:1px solid var(--border); }}
  th {{ color:var(--muted); font-weight:600; }}
  code {{ background:#0b1812; padding:2px 5px; border-radius:4px; color:#86efac; }}
  .muted {{ color:var(--muted); }}
  .ok {{ color:#4ade80; }}
  .warn {{ color:var(--warn); }}
  .badge {{ display:inline-block; background:#14532d; color:#bbf7d0; padding:1px 7px; border-radius:99px; font-size:11px; margin-right:6px; }}
  ul {{ padding-left:18px; margin:0; }}
  li {{ margin-bottom:6px; font-size:13px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div>
      <h1>Evoboros — {repo_title}</h1>
      <div class="muted">Self-Evolving Harness Telemetry · North Star: Verified Tasks per Hour (VTH)</div>
    </div>
    <div><span class="badge">Transferability {transferability * 100:.0f}%</span></div>
  </div>

  <div class="grid">
    <div class="card"><div class="kpi-label">Verified Tasks / Hr (VTH)</div><div class="kpi-val">{overall.vth:.2f}</div></div>
    <div class="card"><div class="kpi-label">Strict All-Pass Rate</div><div class="kpi-val">{overall.all_pass_rate * 100:.1f}%</div></div>
    <div class="card"><div class="kpi-label">First-Pass Rate</div><div class="kpi-val">{overall.first_pass_rate * 100:.1f}%</div></div>
    <div class="card"><div class="kpi-label">Median Cycle Time</div><div class="kpi-val">{overall.median_cycle_time_s:.1f}s</div></div>
    <div class="card"><div class="kpi-label">Cost / Verified Task</div><div class="kpi-val">${overall.cost_per_verified_task:.4f}</div></div>
  </div>

  <div class="grid-2">
    <div class="card"><h2>VTH Trajectory Across Generations</h2>{vth_svg}</div>
    <div class="card"><h2>Meta-Harness Pareto Frontier</h2>{pareto_svg}</div>
  </div>

  <div class="card" style="margin-bottom:20px;">
    <h2>Model-Swap Empirical Matrix</h2>
    <table>
      <thead><tr><th>Model</th><th>Verified</th><th>VTH</th><th>All-Pass</th><th>p50</th><th>$/Verified</th></tr></thead>
      <tbody>{model_rows}</tbody>
    </table>
  </div>

  <div class="card" style="margin-bottom:20px;">
    <h2>Artificial Analysis Recommendations (Role: Implementer · Source: {html.escape(str(recs.get("source", "")))})</h2>
    <table>
      <thead><tr><th>Model</th><th>Creator</th><th>Role Score</th><th>Coding</th><th>Speed</th><th>Blended Price</th><th>Local Eval</th></tr></thead>
      <tbody>{rec_rows}</tbody>
    </table>
  </div>

  <div class="grid-2">
    <div class="card"><h2>Harness² Experience Library</h2><ul>{exp_rows}</ul></div>
    <div class="card"><h2>Metric Ranges Reference</h2>
      <table><thead><tr><th>Metric</th><th>Meaning</th><th>Healthy</th><th>Action</th></tr></thead><tbody>{glossary_rows}</tbody></table>
    </div>
  </div>
</div>
</body>
</html>
"""
