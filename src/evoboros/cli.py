from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
import uuid

from evoboros import __version__
from evoboros.adapt.fingerprint import fingerprint_repo
from evoboros.adapt.scaffold import scaffold_repo_tooling
from evoboros.adapt.setup import run_setup
from evoboros.core.metrics import summarize_traces
from evoboros.core.models import TaskTrace, utc_now_iso
from evoboros.core.store import EvoborosStore
from evoboros.drivers.registry import detect_installed_drivers, get_driver
from evoboros.eval.matrix import run_model_swap_matrix
from evoboros.eval.rubric import evaluate_rubric, load_rubric_checks
from evoboros.eval.runner import load_benchmark_tasks, run_task_in_worktree
from evoboros.evolve.loop import run_evolution_cycle
from evoboros.evolve.triggers import evaluate_triggers
from evoboros.intel.artificial_analysis import (
    fetch_aa_models,
    import_aa_snapshot,
    load_aa_models,
    save_aa_cache,
)
from evoboros.intel.recommender import ROLE_PROFILES, recommend_models
from evoboros.memory.index import MemoryIndex
from evoboros.memory.ingest import ingest_transcripts
from evoboros.memory.lifecycle import (
    build_recall_capsule,
    compact_memory,
    memory_stats,
    promote_memory,
    sync_experience_to_memory,
)
from evoboros.memory.models import VALID_KINDS, VALID_TIERS, WorkingCapsule
from evoboros.memory.store import MemoryStore
from evoboros.report.html import render_html_dashboard
from evoboros.report.terminal import render_explain, render_metrics_report
from evoboros.sync.adapters import check_sync_health, sync_repo
from evoboros.sync.hooks import install_telemetry_hooks


def _packaged_skills_dir() -> Path | None:
    """Locate bundled canonical skills directory when running from the Evoboros repo checkout."""
    candidate = Path(__file__).resolve().parents[2] / ".agents" / "skills"
    return candidate if candidate.is_dir() else None


def _resolve_repo(args: argparse.Namespace) -> Path:
    return Path(getattr(args, "repo", ".") or ".").resolve()


def _cmd_setup(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    targets = [t.strip() for t in args.targets.split(",") if t.strip()] if args.targets else None
    result = run_setup(
        repo,
        dry_run=args.dry_run,
        install_hooks=args.hooks,
        sync_mcp=args.mcp,
        targets=targets,
        source_skills_dir=_packaged_skills_dir(),
    )
    if args.format == "json":
        print(json.dumps(result, indent=2))
        return 0

    plan = result["plan"]
    profile = plan["profile"]
    mode_lbl = "DRY RUN (no files modified)" if result["dry_run"] else "APPLIED"
    print(f"Evoboros Setup [{mode_lbl}] — {plan['repo_name']}")
    print(f"  Stack:       {', '.join(profile['languages']) or 'generic'} ({profile['primary_surface']})")
    print(f"  Frameworks:  {', '.join(profile['frameworks']) or 'none'}")
    print(f"  Harnesses:   {', '.join(plan['detected_harnesses']) or 'none detected'}")
    print(f"  Sync targets:{', '.join(plan['sync_targets'])}")
    print(f"  KPIs mapped: {len(plan['mapped_kpis'])}")
    if plan["preserved_files"]:
        print(f"  Preserved:   {', '.join(plan['preserved_files'])}")
    if plan["preserved_skills"]:
        summary = "; ".join(f"{h}: {len(sk)}" for h, sk in plan["preserved_skills"].items())
        print(f"  Custom skills preserved: {summary}")
    print(f"  Hook strategy: {plan['telemetry_hook_strategy']}")
    print("  Actions:")
    for act in plan["actions"]:
        print(f"    - {act}")
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    args.dry_run = False
    args.hooks = False
    args.mcp = False
    args.targets = None
    args.format = "text"
    return _cmd_setup(args)


def _cmd_adapt(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    profile = fingerprint_repo(repo)
    files = scaffold_repo_tooling(repo, profile)
    if args.format == "json":
        print(json.dumps({"profile": profile.to_dict(), "scaffolded": files}, indent=2))
        return 0
    print(f"Adapted Evoboros to {profile.repo_name} (hash={profile.profile_hash})")
    print(f"  Languages:   {', '.join(profile.languages) or 'none'}")
    print(f"  Surface:     {profile.primary_surface}")
    print(f"  KPIs found:  {len(profile.existing_kpis)}")
    for k, v in files.items():
        print(f"  Generated {k}: {v}")
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    targets = [t.strip() for t in args.targets.split(",") if t.strip()] if args.targets else None
    report = sync_repo(repo, targets=targets, force=args.force, sync_mcp=args.mcp)
    if args.hooks:
        report["hooks"] = install_telemetry_hooks(repo)
    if args.format == "json":
        print(json.dumps(report, indent=2))
        return 0
    print(f"Synced {len(report['canonical_skills'])} canonical skill(s) across {len(report['targets'])} target(s).")
    for target, skills in report["targets"].items():
        linked = sum(1 for v in skills.values() if v in ("symlinked", "copied", "unchanged"))
        preserved = sum(1 for v in skills.values() if v == "preserved_existing")
        print(f"  - {target}: {linked} synced, {preserved} preserved")
    if report.get("mcp"):
        print(f"  - MCP configs updated: {', '.join(report['mcp'].keys())}")
    if report.get("hooks"):
        print(f"  - Hooks: {report['hooks']['installed']}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    store = EvoborosStore(repo)
    store.ensure_initialized()
    cmd_parts = list(args.command)
    if cmd_parts and cmd_parts[0] == "--":
        cmd_parts = cmd_parts[1:]
    if not cmd_parts:
        print("Error: provide a command after `--`", file=sys.stderr)
        return 2

    started = utc_now_iso()
    t0 = time.monotonic()
    proc = subprocess.run(cmd_parts, cwd=str(repo), capture_output=True, text=True)
    duration_s = round(time.monotonic() - t0, 3)

    rubric_result = None
    rubric_path = Path(args.rubric) if args.rubric else (store.rubrics_dir / "default.json")
    if not args.skip_rubric and rubric_path.exists():
        checks = load_rubric_checks(rubric_path)
        rubric_result = evaluate_rubric(args.task, checks, repo)

    error_sigs: list[str] = []
    if proc.returncode != 0:
        error_sigs.append(f"exit_code:{proc.returncode}")
    if rubric_result and not rubric_result.all_pass:
        error_sigs.extend(f"rubric_fail:{c.id}" for c in rubric_result.checks if not c.passed)

    trace = TaskTrace(
        trace_id=f"tr-{uuid.uuid4().hex[:10]}",
        task_id=args.task,
        generation_id=store.active_generation_id(),
        harness=args.harness,
        model=args.model,
        started_at=started,
        finished_at=utc_now_iso(),
        duration_s=duration_s,
        attempt=args.attempt,
        first_pass=(args.attempt == 1 and (rubric_result.all_pass if rubric_result else proc.returncode == 0)),
        human_interventions=args.interventions,
        input_tokens=args.input_tokens,
        output_tokens=args.output_tokens,
        cost_usd=args.cost_usd,
        exit_status=proc.returncode,
        commands=[" ".join(cmd_parts)],
        error_signatures=error_sigs,
        rubric_result=rubric_result,
    )
    raw_log = f"$ {' '.join(cmd_parts)}\n[rc={proc.returncode}]\n{proc.stdout}\n{proc.stderr}"
    store.append_trace(trace, raw_log=raw_log)
    signals = evaluate_triggers(repo)

    print(
        f"Recorded {trace.trace_id} | task={trace.task_id} | verified={trace.verified} | "
        f"duration={trace.duration_s:.2f}s | triggers={len(signals)}"
    )
    return 0 if trace.verified else 1


def _cmd_record(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    store = EvoborosStore(repo)
    store.ensure_initialized()
    error_sigs = [s.strip() for s in args.errors.split(",") if s.strip()] if args.errors else []
    trace = TaskTrace(
        trace_id=f"tr-{uuid.uuid4().hex[:10]}",
        task_id=args.task,
        generation_id=args.generation or store.active_generation_id(),
        harness=args.harness,
        model=args.model,
        started_at=utc_now_iso(),
        finished_at=utc_now_iso(),
        duration_s=args.duration,
        attempt=args.attempt,
        first_pass=args.passed and args.attempt == 1,
        human_interventions=args.interventions,
        input_tokens=args.input_tokens,
        output_tokens=args.output_tokens,
        cost_usd=args.cost_usd,
        exit_status=0 if args.passed else 1,
        error_signatures=error_sigs,
    )
    store.append_trace(trace)
    print(f"Recorded trace {trace.trace_id} (verified={trace.verified})")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    store = EvoborosStore(repo)
    store.ensure_initialized()
    tasks_dir = Path(args.tasks) if args.tasks else (repo / "benchmarks" / "tasks")
    tasks = load_benchmark_tasks(tasks_dir)
    if not tasks:
        print(f"No benchmark tasks found in {tasks_dir}", file=sys.stderr)
        return 1

    driver = get_driver(args.harness)
    gen_id = store.active_generation_id()
    traces: list[TaskTrace] = []
    for task in tasks:
        trace, raw_log = run_task_in_worktree(
            repo, task, driver, generation_id=gen_id, model=args.model
        )
        store.append_trace(trace, raw_log=raw_log)
        traces.append(trace)

    summary = summarize_traces(traces)
    state = store.load_state()
    if state.get("baseline_vth", 0.0) == 0.0:
        state["baseline_vth"] = summary.vth
        state["baseline_all_pass_rate"] = summary.all_pass_rate
        store.save_state(state)

    if args.format == "json":
        print(json.dumps({"generation_id": gen_id, "summary": summary.to_dict()}, indent=2))
        return 0
    print(
        f"Eval complete ({len(traces)} tasks, harness={driver.name}, model={args.model or 'default'}): "
        f"VTH={summary.vth:.2f} tasks/hr | All-Pass={summary.all_pass_rate * 100:.1f}% | "
        f"p50={summary.median_cycle_time_s:.2f}s"
    )
    return 0


def _cmd_evolve(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    result = run_evolution_cycle(
        repo,
        proposer_harness=args.proposer_harness,
        proposer_model=args.proposer_model,
        probe_harness=args.probe_harness,
        probe_model=args.probe_model,
        force=args.force,
        promotion_mode=args.promote,
        repeats=args.repeats,
    )
    if args.format == "json":
        print(json.dumps(result, indent=2))
        return 0
    if not result.get("executed"):
        print(result.get("reason", "Evolution skipped."))
        return 0
    gen = result["generation"]
    print(
        f"Evolution {gen['gen_id']} | status={gen['status']} | promoted={result['promoted']} | "
        f"layer={gen['mutation_layer']}"
    )
    if result.get("branch_name"):
        print(f"  Staged branch: {result['branch_name']}")
    if result.get("violations"):
        print(f"  Guardrail violations: {', '.join(result['violations'])}")
    return 0


def _cmd_triggers(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    signals = evaluate_triggers(repo)
    if args.quiet:
        return 0
    if args.format == "json":
        print(json.dumps([s.to_dict() for s in signals], indent=2))
        return 0
    if not signals:
        print("No evolution triggers active.")
        return 0
    for s in signals:
        print(f"[{s.severity.upper()}] {s.kind}: {s.reason}")
    return 0


def _cmd_metrics(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    if getattr(args, "metric_subcmd", None) == "explain":
        return _cmd_explain(args)
    print(render_metrics_report(repo, explain=args.explain, fmt=args.format))
    return 0


def _cmd_explain(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    try:
        output = render_explain(
            repo if (repo / ".evoboros").exists() else None,
            metric_name=getattr(args, "metric", None),
            value_expr=getattr(args, "value", None),
            fmt=args.format,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(output)
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    action = args.models_action

    if action == "list":
        models, source = load_aa_models(repo)
        if args.format == "json":
            print(json.dumps({"source": source, "models": [m.to_dict() for m in models]}, indent=2))
            return 0
        print(f"Artificial Analysis Catalog (source={source}, count={len(models)}):")
        print("| Model | Creator | Intel | Coding | Agentic | TPS | Blended $/1M |")
        print("| --- | --- | --- | --- | --- | --- | --- |")
        for m in models:
            print(
                f"| `{m.slug}` | {m.creator} | {m.intelligence_index} | {m.coding_index} | "
                f"{m.agentic_index} | {m.output_tokens_per_second} | ${m.blended_price_per_1m} |"
            )
        return 0

    if action == "sync-aa":
        try:
            models = fetch_aa_models(api_key=args.api_key)
            path = save_aa_cache(repo, models)
            print(f"Synced {len(models)} models from Artificial Analysis API -> {path}")
            return 0
        except Exception as exc:
            print(f"Error syncing Artificial Analysis API: {exc}", file=sys.stderr)
            return 1

    if action == "import-aa":
        models = import_aa_snapshot(repo, Path(args.file))
        print(f"Imported {len(models)} models from {args.file}")
        return 0

    if action == "recommend":
        res = recommend_models(repo, role=args.role, top_k=args.top)
        if args.format == "json":
            print(json.dumps(res, indent=2))
            return 0
        print(f"Model Recommendations — Role: `{res['role']}` (source={res['source']})")
        print("| Rank | Model | Score | Coding | Agentic | TPS | $/1M | Local Status |")
        print("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for i, r in enumerate(res["recommendations"], start=1):
            local_col = f"VTH {r['local_vth']:.2f}" if r["locally_benchmarked"] else "Not tested yet"
            print(
                f"| {i} | `{r['slug']}` | **{r['role_score']}** | {r['coding_index']} | "
                f"{r['agentic_index']} | {r['output_tps']} | ${r['blended_price_per_1m']} | {local_col} |"
            )
        return 0

    if action == "swap":
        model_list = [m.strip() for m in args.models.split(",") if m.strip()]
        tasks_dir = Path(args.tasks) if args.tasks else (repo / "benchmarks" / "tasks")
        tasks = load_benchmark_tasks(tasks_dir)
        if not tasks:
            print(f"No benchmark tasks found in {tasks_dir}", file=sys.stderr)
            return 1
        res = run_model_swap_matrix(repo, tasks, harness_name=args.harness, models=model_list)
        if args.format == "json":
            print(json.dumps(res, indent=2))
            return 0
        print(
            f"Model-Swap Evaluation (harness={res['harness']}, gen={res['generation_id']}, "
            f"transferability={res['transferability_score'] * 100:.1f}%)"
        )
        print("| Model | Verified | VTH | All-Pass | p50 (s) | $/Verified |")
        print("| --- | --- | --- | --- | --- | --- |")
        for m_name, row in res["models"].items():
            mm = row["metrics"]
            print(
                f"| `{m_name}` | {mm['verified_tasks']}/{mm['total_tasks']} | {mm['vth']:.2f} | "
                f"{mm['all_pass_rate'] * 100:.1f}% | {mm['median_cycle_time_s']:.2f} | ${mm['cost_per_verified_task']:.4f} |"
            )
        return 0

    return 2


def _cmd_report(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    if args.html:
        out_path = Path(args.html)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_html_dashboard(repo), encoding="utf-8")
        print(f"Wrote self-contained HTML dashboard -> {out_path}")
        return 0
    print(render_metrics_report(repo, explain=True, fmt="markdown"))
    return 0


def _cmd_memory(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    action = args.memory_action
    store = MemoryStore(repo)
    index = MemoryIndex(store)

    if action == "add":
        scope = "global" if args.global_scope else "repo"
        tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
        files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
        entry, op = store.upsert_entry(
            title=args.title,
            content=args.content,
            scope=scope,
            tier=args.tier,
            kind=args.kind,
            tags=tags,
            file_paths=files,
            confidence=args.confidence,
            ttl_days=args.ttl_days,
        )
        index.rebuild(include_global=True)
        if args.format == "json":
            print(json.dumps({"action": op, "entry": entry.to_dict()}, indent=2))
            return 0
        print(f"Memory {op}: `{entry.id}` ({entry.scope}/{entry.tier}/{entry.kind}) — {entry.title}")
        return 0

    if action == "working":
        files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
        decisions = [d.strip() for d in (args.decisions or "").split(";") if d.strip()]
        blockers = [b.strip() for b in (args.blockers or "").split(";") if b.strip()]
        capsule = WorkingCapsule(
            session_id=args.session,
            goal=args.goal,
            active_files=files,
            decisions=decisions,
            blockers=blockers,
            next_step=args.next_step or "",
        )
        path = store.save_working_capsule(capsule)
        if args.format == "json":
            print(json.dumps({"path": str(path), "capsule": capsule.to_dict()}, indent=2))
            return 0
        print(f"Saved working capsule `{capsule.session_id}` -> {path}")
        return 0

    if action == "search":
        files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
        tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
        results = index.search(
            query=args.query or "",
            file_paths=files or None,
            tags=tags or None,
            include_global=not args.repo_only,
            limit=args.limit,
            max_tokens=args.max_tokens,
        )
        if args.format in ("json", "agent"):
            print(json.dumps({"query": args.query, "count": len(results), "results": results}, indent=2))
            return 0
        if not results:
            print("No matching memories found.")
            return 0
        for item in results:
            e = item["entry"]
            print(
                f"- `{e['id']}` [{e['scope']}/{e['kind']}] (score={item['score']:.2f}, conf={item['effective_confidence']:.2f}) "
                f"**{e['title']}** — {e['content']}"
            )
        return 0

    if action == "recall":
        files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
        tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
        capsule = build_recall_capsule(
            repo,
            task=args.task or "",
            file_paths=files or None,
            tags=tags or None,
            max_tokens=args.max_tokens,
            limit=args.limit,
            include_global=not args.repo_only,
        )
        if args.format in ("json", "agent"):
            print(json.dumps(capsule, indent=2))
            return 0
        print(
            f"# Memory Recall — {capsule['repo']} "
            f"(~{capsule['estimated_tokens']}/{capsule['max_tokens']} tok)"
        )
        if capsule["working_capsule"]:
            wc = capsule["working_capsule"]
            print(f"\n## Working Capsule (`{wc['session_id']}`)")
            print(f"- **Goal**: {wc['goal']}")
            if wc.get("next_step"):
                print(f"- **Next step**: {wc['next_step']}")
            if wc.get("blockers"):
                print(f"- **Blockers**: {'; '.join(wc['blockers'])}")
        print("\n## Retrieved Memories")
        if capsule["memories"]:
            for m in capsule["memories"]:
                e = m["entry"]
                print(f"- `{e['id']}` [{e['scope']}/{e['kind']}] **{e['title']}**: {e['content']}")
        else:
            print("- None matched.")
        if capsule["open_mistake_classes"]:
            print("\n## Open Recurring Mistake Classes")
            for mc in capsule["open_mistake_classes"]:
                print(f"- `{mc['signature']}` ({mc['count']}x)")
        return 0

    if action == "ingest":
        exp_sync = sync_experience_to_memory(repo)
        res = ingest_transcripts(
            repo,
            transcript_path=Path(args.transcript) if args.transcript else None,
            harness=args.harness,
        )
        payload = {"transcript_ingest": res, "experience_sync": exp_sync}
        if args.quiet:
            return 0
        if args.format == "json":
            print(json.dumps(payload, indent=2))
            return 0
        print(
            f"Memory ingest complete: scanned {res['files_scanned']} transcript(s) "
            f"(+{res['created']} new, {res['deduplicated']} deduped); "
            f"experience synced (+{exp_sync['created']} new)."
        )
        return 0

    if action == "compact":
        res = compact_memory(
            repo,
            min_confidence=args.min_confidence,
            max_raw_logs=args.max_raw_logs,
            dry_run=args.dry_run,
            include_global=args.include_global,
        )
        if args.format == "json":
            print(json.dumps(res, indent=2))
            return 0
        prefix = "[DRY RUN] " if res["dry_run"] else ""
        print(
            f"{prefix}Compacted memory: archived={res['archived_memory_count']}, "
            f"active={res['active_remaining']}, compressed_raw_logs={res['compressed_raw_logs']}"
        )
        return 0

    if action == "promote":
        try:
            res = promote_memory(
                repo,
                args.memory_id,
                to_global=args.to_global,
                to_structure_ref=args.to_structure,
                resolve_mistake_class=args.resolve_mistake,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        if args.format == "json":
            print(json.dumps(res, indent=2))
            return 0
        print(f"Promoted `{res['memory_id']}`: {', '.join(res['actions']) or 'no-op'}")
        return 0

    if action == "list":
        status = None if args.status == "all" else args.status
        entries = store.load_entries(scope=args.scope, status=status)
        if args.format == "json":
            print(json.dumps([e.to_dict() for e in entries], indent=2))
            return 0
        if not entries:
            print("No memory entries stored.")
            return 0
        for e in entries:
            print(f"- `{e.id}` [{e.scope}/{e.tier}/{e.kind}] ({e.status}, conf={e.confidence:.2f}) {e.title}")
        return 0

    if action == "stats":
        st = memory_stats(repo)
        if args.format == "json":
            print(json.dumps(st, indent=2))
            return 0
        print("Evoboros Memory Stats:")
        for k, v in st.items():
            print(f"  {k}: {v}")
        return 0

    return 2


def _cmd_doctor(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args)
    store = EvoborosStore(repo)
    drivers = detect_installed_drivers()
    sync_health = check_sync_health(repo)
    mem_health = memory_stats(repo)
    rubric_ok = (store.rubrics_dir / "default.json").exists()
    profile_ok = store.profile_file.exists()
    report: dict[str, Any] = {
        "repo": str(repo),
        "evoboros_initialized": store.root.exists(),
        "profile_present": profile_ok,
        "default_rubric_present": rubric_ok,
        "installed_drivers": drivers,
        "sync_health": sync_health,
        "memory_health": mem_health,
    }
    if args.format == "json":
        print(json.dumps(report, indent=2))
        return 0
    print(f"Evoboros Doctor — {repo.name}")
    print(f"  Initialized:    {report['evoboros_initialized']}")
    print(f"  Repo profile:   {profile_ok}")
    print(f"  Default rubric: {rubric_ok}")
    print(
        f"  Memory store:   repo={mem_health['repo_active']} active, "
        f"global={mem_health['global_active']} active, FTS5={'OK' if mem_health['fts5_supported'] else 'fallback'}"
    )
    print("  Installed harness drivers:")
    for d in drivers:
        status = f"installed ({d['version']})" if d["installed"] else "not found"
        print(f"    - {d['name']}: {status}")
    print(f"  Skill sync health (canonical={sync_health['canonical_count']}):")
    for t, info in sync_health["targets"].items():
        lbl = "OK" if info["synced"] else f"missing={len(info['missing'])}, broken={len(info['broken_links'])}"
        print(f"    - {t}: {lbl}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evoboros",
        description="Evoboros (Evolving Uroboros) — Harness-agnostic, self-evolving developer agent harness.",
    )
    parser.add_argument("--version", action="version", version=f"evoboros {__version__}")
    parser.add_argument("--repo", default=".", help="Path to target repository (default: current directory)")
    sub = parser.add_subparsers(dest="command", required=True)

    # setup
    p_setup = sub.add_parser("setup", help="Non-destructively integrate Evoboros into an existing repository.")
    p_setup.add_argument("--dry-run", action="store_true", help="Preview discovery & integration plan without editing files.")
    p_setup.add_argument("--hooks", action="store_true", help="Install non-blocking passive telemetry hooks.")
    p_setup.add_argument("--mcp", action="store_true", help="Sync Artificial Analysis MCP config.")
    p_setup.add_argument("--targets", default=None, help="Comma-separated harnesses (claude,opencode,pi,antigravity,cursor).")
    p_setup.add_argument("--format", choices=["text", "json"], default="text")
    p_setup.set_defaults(func=_cmd_setup)

    # init
    p_init = sub.add_parser("init", help="Bootstrap Evoboros in a repository.")
    p_init.set_defaults(func=_cmd_init)

    # adapt
    p_adapt = sub.add_parser("adapt", help="Re-fingerprint stack, KPIs, SOPs, and refresh verification tooling.")
    p_adapt.add_argument("--format", choices=["text", "json"], default="text")
    p_adapt.set_defaults(func=_cmd_adapt)

    # sync
    p_sync = sub.add_parser("sync", help="Project canonical .agents/skills/ into target harnesses.")
    p_sync.add_argument("--targets", default=None, help="Comma-separated harness targets.")
    p_sync.add_argument("--hooks", action="store_true", help="Also install passive telemetry hooks.")
    p_sync.add_argument("--mcp", action="store_true", help="Also merge Artificial Analysis MCP config.")
    p_sync.add_argument("--force", action="store_true", help="Overwrite pre-existing non-symlink skill directories.")
    p_sync.add_argument("--format", choices=["text", "json"], default="text")
    p_sync.set_defaults(func=_cmd_sync)

    # run
    p_run = sub.add_parser("run", help="Run a command, verify against rubric, and record a Meta-Harness trace.")
    p_run.add_argument("--task", required=True)
    p_run.add_argument("--harness", default="manual")
    p_run.add_argument("--model", default="default")
    p_run.add_argument("--attempt", type=int, default=1)
    p_run.add_argument("--interventions", type=int, default=0)
    p_run.add_argument("--input-tokens", type=int, default=0)
    p_run.add_argument("--output-tokens", type=int, default=0)
    p_run.add_argument("--cost-usd", type=float, default=0.0)
    p_run.add_argument("--rubric", default=None)
    p_run.add_argument("--skip-rubric", action="store_true")
    p_run.add_argument("command", nargs=argparse.REMAINDER)
    p_run.set_defaults(func=_cmd_run)

    # record
    p_rec = sub.add_parser("record", help="Record a task trace directly.")
    p_rec.add_argument("--task", required=True)
    p_rec.add_argument("--harness", default="manual")
    p_rec.add_argument("--model", default="default")
    p_rec.add_argument("--generation", default=None)
    p_rec.add_argument("--duration", type=float, required=True)
    p_rec.add_argument("--passed", action="store_true")
    p_rec.add_argument("--attempt", type=int, default=1)
    p_rec.add_argument("--interventions", type=int, default=0)
    p_rec.add_argument("--input-tokens", type=int, default=0)
    p_rec.add_argument("--output-tokens", type=int, default=0)
    p_rec.add_argument("--cost-usd", type=float, default=0.0)
    p_rec.add_argument("--errors", default="")
    p_rec.set_defaults(func=_cmd_record)

    # eval
    p_eval = sub.add_parser("eval", help="Run benchmark suite in isolated git worktrees.")
    p_eval.add_argument("--tasks", default=None)
    p_eval.add_argument("--harness", default="mock")
    p_eval.add_argument("--model", default=None)
    p_eval.add_argument("--format", choices=["text", "json"], default="text")
    p_eval.set_defaults(func=_cmd_eval)

    # evolve
    p_evo = sub.add_parser("evolve", help="Run Harness² Propose -> Probe -> Compose evolution cycle.")
    p_evo.add_argument("--proposer-harness", default=None)
    p_evo.add_argument("--proposer-model", default=None)
    p_evo.add_argument("--probe-harness", default=None)
    p_evo.add_argument("--probe-model", default=None)
    p_evo.add_argument("--force", action="store_true")
    p_evo.add_argument("--promote", choices=["branch-pr", "auto-promote"], default=None)
    p_evo.add_argument("--repeats", type=int, default=None)
    p_evo.add_argument("--format", choices=["text", "json"], default="text")
    p_evo.set_defaults(func=_cmd_evolve)

    # triggers
    p_trig = sub.add_parser("triggers", help="Check zero-nozzle autonomous evolution triggers.")
    p_trig.add_argument("--quiet", action="store_true")
    p_trig.add_argument("--format", choices=["text", "json"], default="text")
    p_trig.set_defaults(func=_cmd_triggers)

    # metrics (with `metrics explain` subcommand support)
    p_met = sub.add_parser("metrics", help="Show longitudinal metrics, Pareto frontier, and model comparisons.")
    p_met.add_argument("--explain", action="store_true", help="Annotate each metric with status band & meaning.")
    p_met.add_argument("--format", choices=["text", "markdown", "json"], default="markdown")
    met_sub = p_met.add_subparsers(dest="metric_subcmd")
    p_met_exp = met_sub.add_parser("explain", help="Alias for `evoboros explain`.")
    p_met_exp.add_argument("metric", nargs="?", default=None)
    p_met_exp.add_argument("--value", default=None, help="Interpret a specific value, e.g. all_pass_rate=0.72")
    p_met_exp.add_argument("--format", choices=["text", "markdown", "agent", "json"], default="markdown")
    p_met.set_defaults(func=_cmd_metrics)

    # explain
    p_exp = sub.add_parser(
        "explain",
        help="Concisely explain what Evoboros metrics, values, and healthy/watch/action ranges mean.",
    )
    p_exp.add_argument("metric", nargs="?", default=None, help="Metric id or alias (omit for full cheat-sheet).")
    p_exp.add_argument("--value", default=None, help="Grade a specific value, e.g. all_pass_rate=0.72")
    p_exp.add_argument("--format", choices=["text", "markdown", "agent", "json"], default="markdown")
    p_exp.set_defaults(func=_cmd_explain)

    # models
    p_mod = sub.add_parser("models", help="Artificial Analysis model intelligence & local model-swap evaluation.")
    mod_sub = p_mod.add_subparsers(dest="models_action", required=True)
    p_mlist = mod_sub.add_parser("list", help="List Artificial Analysis model catalog.")
    p_mlist.add_argument("--format", choices=["text", "json"], default="text")
    p_msync = mod_sub.add_parser("sync-aa", help="Sync live benchmarks from Artificial Analysis REST API v2.")
    p_msync.add_argument("--api-key", default=None)
    p_mimp = mod_sub.add_parser("import-aa", help="Import Artificial Analysis JSON snapshot into local cache.")
    p_mimp.add_argument("file")
    p_mrec = mod_sub.add_parser("recommend", help="Recommend SOTA models for a developer workflow role.")
    p_mrec.add_argument("--role", choices=list(ROLE_PROFILES.keys()), default="implementer")
    p_mrec.add_argument("--top", type=int, default=5)
    p_mrec.add_argument("--format", choices=["text", "json"], default="text")
    p_mswap = mod_sub.add_parser("swap", help="Benchmark the active harness across swapped models.")
    p_mswap.add_argument("--models", required=True, help="Comma-separated model IDs.")
    p_mswap.add_argument("--harness", default="mock")
    p_mswap.add_argument("--tasks", default=None)
    p_mswap.add_argument("--format", choices=["text", "json"], default="text")
    p_mod.set_defaults(func=_cmd_models)

    # memory
    p_mem = sub.add_parser("memory", help="Three-tier agent memory (FTS5 search, recall, compaction, ingest, global promotion).")
    mem_sub = p_mem.add_subparsers(dest="memory_action", required=True)

    p_madd = mem_sub.add_parser("add", help="Add or deduplicate a durable memory entry.")
    p_madd.add_argument("--title", required=True)
    p_madd.add_argument("--content", required=True)
    p_madd.add_argument("--tier", choices=list(VALID_TIERS), default="semantic")
    p_madd.add_argument("--kind", choices=list(VALID_KINDS), default="lesson")
    p_madd.add_argument("--tags", default="")
    p_madd.add_argument("--files", default="")
    p_madd.add_argument("--confidence", type=float, default=0.8)
    p_madd.add_argument("--ttl-days", type=int, default=None)
    p_madd.add_argument("--global", dest="global_scope", action="store_true", help="Store in ~/.evoboros/ cross-repo memory.")
    p_madd.add_argument("--format", choices=["text", "json"], default="text")

    p_mwork = mem_sub.add_parser("working", help="Save a short-lived working context capsule for session handoff.")
    p_mwork.add_argument("--session", default="default")
    p_mwork.add_argument("--goal", required=True)
    p_mwork.add_argument("--files", default="")
    p_mwork.add_argument("--decisions", default="", help="Semicolon-separated decisions.")
    p_mwork.add_argument("--blockers", default="", help="Semicolon-separated blockers.")
    p_mwork.add_argument("--next-step", default="")
    p_mwork.add_argument("--format", choices=["text", "json"], default="text")

    p_msearch = mem_sub.add_parser("search", help="Hybrid SQLite FTS5 + path/tag memory search.")
    p_msearch.add_argument("query", nargs="?", default="")
    p_msearch.add_argument("--files", default="")
    p_msearch.add_argument("--tags", default="")
    p_msearch.add_argument("--limit", type=int, default=8)
    p_msearch.add_argument("--max-tokens", type=int, default=1500)
    p_msearch.add_argument("--repo-only", action="store_true")
    p_msearch.add_argument("--format", choices=["text", "markdown", "agent", "json"], default="text")

    p_mrecall = mem_sub.add_parser("recall", help="Build a token-budgeted recall capsule (working + ranked memories + mistakes).")
    p_mrecall.add_argument("--task", default="")
    p_mrecall.add_argument("--files", default="")
    p_mrecall.add_argument("--tags", default="")
    p_mrecall.add_argument("--limit", type=int, default=8)
    p_mrecall.add_argument("--max-tokens", type=int, default=1500)
    p_mrecall.add_argument("--repo-only", action="store_true")
    p_mrecall.add_argument("--format", choices=["markdown", "agent", "json"], default="markdown")

    p_mingest = mem_sub.add_parser("ingest", help="Incrementally mine durable learnings from harness session transcripts.")
    p_mingest.add_argument("--transcript", default=None, help="Explicit transcript file path.")
    p_mingest.add_argument("--harness", choices=["auto", "claude", "cursor", "opencode", "pi", "antigravity"], default="auto")
    p_mingest.add_argument("--quiet", action="store_true")
    p_mingest.add_argument("--format", choices=["text", "json"], default="text")

    p_mcomp = mem_sub.add_parser("compact", help="Archive decayed/expired memories and compress old raw trace logs.")
    p_mcomp.add_argument("--min-confidence", type=float, default=0.25)
    p_mcomp.add_argument("--max-raw-logs", type=int, default=200)
    p_mcomp.add_argument("--include-global", action="store_true")
    p_mcomp.add_argument("--dry-run", action="store_true")
    p_mcomp.add_argument("--format", choices=["text", "json"], default="text")

    p_mprom = mem_sub.add_parser("promote", help="Promote a memory to global ~/.evoboros/ or mark it structurally enforced.")
    p_mprom.add_argument("memory_id")
    p_mprom.add_argument("--to-global", action="store_true")
    p_mprom.add_argument("--to-structure", default=None, help="File/rule/test reference enforcing this memory.")
    p_mprom.add_argument("--resolve-mistake", default=None, help="Mistake class signature resolved by this promotion.")
    p_mprom.add_argument("--format", choices=["text", "json"], default="text")

    p_mlist_m = mem_sub.add_parser("list", help="List stored memories.")
    p_mlist_m.add_argument("--scope", choices=["repo", "global", "all"], default="repo")
    p_mlist_m.add_argument("--status", choices=["active", "archived", "promoted_to_structure", "all"], default="active")
    p_mlist_m.add_argument("--format", choices=["text", "json"], default="text")

    p_mstats = mem_sub.add_parser("stats", help="Show memory store counts and FTS5 index status.")
    p_mstats.add_argument("--format", choices=["text", "json"], default="text")
    p_mem.set_defaults(func=_cmd_memory)

    # report
    p_rep = sub.add_parser("report", help="Generate Markdown report or self-contained HTML dashboard.")
    p_rep.add_argument("--html", default=None, help="Output path for single-file HTML dashboard.")
    p_rep.set_defaults(func=_cmd_report)

    # doctor
    p_doc = sub.add_parser("doctor", help="Audit harness drivers, skill sync health, and rubric readiness.")
    p_doc.add_argument("--format", choices=["text", "json"], default="text")
    p_doc.set_defaults(func=_cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
