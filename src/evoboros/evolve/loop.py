from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any
import uuid

from evoboros.core.config import EvoborosConfig
from evoboros.core.metrics import (
    compute_pareto_frontier,
    is_strict_pareto_improvement,
    summarize_traces,
)
from evoboros.core.models import ExperienceEntry, Generation, utc_now_iso
from evoboros.core.store import EvoborosStore
from evoboros.drivers.registry import get_driver
from evoboros.eval.runner import BenchmarkTask, load_benchmark_tasks, run_interleaved_ab_probe
from evoboros.evolve.guardrails import check_mutation_guardrails, check_probe_integrity
from evoboros.evolve.proposer import Proposal, run_proposer
from evoboros.evolve.triggers import evaluate_triggers
from evoboros.memory.index import MemoryIndex
from evoboros.memory.store import MemoryStore


def _promote_branch_pr(repo_root: Path, gen_id: str, diff_patch: str, hypothesis: str) -> str:
    """Apply proven mutation onto an isolated `evoboros/gen-NNNN` branch without mutating active branch."""
    branch_name = f"evoboros/{gen_id}"
    worktree = repo_root / ".evoboros" / "worktrees" / f"promote-{gen_id}-{uuid.uuid4().hex[:6]}"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "worktree", "add", "-B", branch_name, str(worktree), "HEAD"],
        cwd=str(repo_root),
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        subprocess.run(
            ["git", "apply", "--allow-empty", "-"],
            input=diff_patch,
            cwd=str(worktree),
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(["git", "add", "-A"], cwd=str(worktree), check=True, capture_output=True, text=True)
        commit_msg = f"evoboros({gen_id}): {hypothesis[:72]}"
        subprocess.run(
            ["git", "commit", "-m", commit_msg],
            cwd=str(worktree),
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(worktree)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
    return branch_name


def _promote_direct(repo_root: Path, diff_patch: str) -> None:
    subprocess.run(
        ["git", "apply", "--allow-empty", "-"],
        input=diff_patch,
        cwd=str(repo_root),
        check=True,
        capture_output=True,
        text=True,
    )


def run_evolution_cycle(
    repo_root: Path,
    *,
    tasks: list[BenchmarkTask] | None = None,
    proposer_harness: str | None = None,
    proposer_model: str | None = None,
    probe_harness: str | None = None,
    probe_model: str | None = None,
    force: bool = False,
    promotion_mode: str | None = None,
    candidate_proposal: Proposal | None = None,
    allow_any_path: bool = False,
    repeats: int | None = None,
) -> dict[str, Any]:
    """Execute one full Harness² Propose -> Probe -> Compose cycle with Experience Library distillation."""
    root = repo_root.resolve()
    store = EvoborosStore(root)
    store.ensure_initialized()
    cfg = EvoborosConfig.load(root)

    signals = evaluate_triggers(root)
    if not signals and not force and candidate_proposal is None:
        return {
            "executed": False,
            "reason": "No autonomous evolution triggers fired. Pass --force to run manually.",
            "triggers": [],
        }

    trigger_reason = "; ".join(s.reason for s in signals) if signals else "manual --force trigger"

    eval_tasks = tasks if tasks is not None else load_benchmark_tasks(root / "benchmarks" / "tasks")
    if not eval_tasks:
        return {
            "executed": False,
            "reason": "No benchmark tasks found in benchmarks/tasks/.",
            "triggers": [s.to_dict() for s in signals],
        }

    # 1. PROPOSE
    if candidate_proposal is not None:
        proposal = candidate_proposal
    else:
        p_driver = get_driver(proposer_harness or cfg.default_proposer_harness)
        proposal = run_proposer(
            root,
            p_driver,
            trigger_reason=trigger_reason,
            model=proposer_model or cfg.default_proposer_model,
        )

    guard = check_mutation_guardrails(proposal.diff_patch, cfg, allow_any_path=allow_any_path)
    gen_id = store.next_generation_id()
    parent_id = store.active_generation_id()

    if not guard.passed:
        rejected = Generation(
            gen_id=gen_id,
            parent_id=parent_id,
            created_at=utc_now_iso(),
            hypothesis=proposal.hypothesis,
            mutation_layer=guard.mutation_layer,
            changed_files=guard.changed_files,
            trigger_reason=trigger_reason,
            status="rejected",
            promoted=False,
        )
        store.save_generation(rejected, diff_patch=proposal.diff_patch)
        store.append_experience(
            ExperienceEntry(
                id=f"exp-{uuid.uuid4().hex[:8]}",
                created_at=utc_now_iso(),
                kind="rejection",
                mistake_class="guardrail_violation",
                lesson=f"{gen_id} rejected by guardrails: {'; '.join(guard.violations)}",
                structural_layer=guard.mutation_layer,
                confidence=0.9,
            )
        )
        return {
            "executed": True,
            "promoted": False,
            "generation": rejected.to_dict(),
            "violations": guard.violations,
        }

    # 2. PROBE (interleaved A/B in isolated git worktrees)
    probe_drv = get_driver(probe_harness or proposer_harness or cfg.default_proposer_harness)
    baseline_traces, candidate_traces = run_interleaved_ab_probe(
        root,
        eval_tasks,
        probe_drv,
        baseline_gen_id=parent_id,
        candidate_gen_id=gen_id,
        candidate_patch=proposal.diff_patch,
        model=probe_model or proposer_model,
        repeats=repeats if repeats is not None else cfg.min_probe_repeats,
    )
    baseline_summary = summarize_traces(baseline_traces)
    candidate_summary = summarize_traces(candidate_traces)
    probe_issues = check_probe_integrity(baseline_summary, candidate_summary)

    # 3. COMPOSE (strict Pareto improvement check)
    improved = (not probe_issues) and is_strict_pareto_improvement(candidate_summary, baseline_summary)
    mode = promotion_mode or cfg.promotion_mode
    branch_name: str | None = None
    status = "rejected"

    if improved:
        if mode == "auto-promote":
            _promote_direct(root, proposal.diff_patch)
            status = "promoted"
        else:
            branch_name = _promote_branch_pr(root, gen_id, proposal.diff_patch, proposal.hypothesis)
            status = "staged"

    gen = Generation(
        gen_id=gen_id,
        parent_id=parent_id,
        created_at=utc_now_iso(),
        hypothesis=proposal.hypothesis,
        mutation_layer=guard.mutation_layer,
        changed_files=guard.changed_files,
        trigger_reason=trigger_reason,
        metrics_summary=candidate_summary,
        promoted=improved,
        status=status,
        branch_name=branch_name,
    )
    store.save_generation(
        gen,
        diff_patch=proposal.diff_patch,
        probe_traces=baseline_traces + candidate_traces,
    )

    # Recompute Pareto frontier across all generations
    all_gens = store.list_generations()
    frontier_ids = set(compute_pareto_frontier(all_gens))
    for g in all_gens:
        new_opt = g.gen_id in frontier_ids
        if g.pareto_optimal != new_opt:
            g.pareto_optimal = new_opt
            store.save_generation(g)
        if g.gen_id == gen_id:
            gen.pareto_optimal = new_opt

    # 4. HARNESSING-LEVEL RECURSION: Distill Experience Library entry
    exp_kind = "promotion" if improved else "rejection"
    vth_delta = candidate_summary.vth - baseline_summary.vth
    lesson = (
        f"{gen_id} ({guard.mutation_layer}) {'improved' if improved else 'did not improve'} "
        f"VTH by {vth_delta:+.2f} ({baseline_summary.vth:.2f} -> {candidate_summary.vth:.2f}), "
        f"all-pass {baseline_summary.all_pass_rate * 100:.1f}% -> {candidate_summary.all_pass_rate * 100:.1f}%. "
        f"Changed: {', '.join(guard.changed_files)}."
    )
    exp_entry = ExperienceEntry(
        id=f"exp-{uuid.uuid4().hex[:8]}",
        created_at=utc_now_iso(),
        kind=exp_kind,
        mistake_class=signals[0].kind if signals else "manual",
        evidence_trace_ids=[t.trace_id for t in candidate_traces],
        lesson=lesson,
        structural_layer=guard.mutation_layer,
        confidence=0.85 if improved else 0.7,
    )
    store.append_experience(exp_entry)

    # Mirror into searchable MemoryStore and mark triggering mistake class resolved on promotion
    mem_store = MemoryStore(root)
    mem_store.upsert_entry(
        title=f"{gen_id} ({guard.mutation_layer}): {proposal.hypothesis[:64]}",
        content=lesson,
        scope="repo",
        tier="procedural" if improved else "semantic",
        kind="lesson" if improved else "anti_pattern",
        tags=[exp_kind, guard.mutation_layer, gen_id, "evolve"],
        file_paths=guard.changed_files,
        source="evolve",
        source_ref=gen_id,
        structural_layer=guard.mutation_layer,
        confidence=0.88 if improved else 0.7,
    )
    MemoryIndex(mem_store).rebuild(include_global=True)

    if improved and signals:
        classes = store.load_mistake_classes()
        changed_classes = False
        for sig in signals:
            top_sig = sig.details.get("top_signature")
            if top_sig and top_sig in classes and not classes[top_sig].get("resolved_by"):
                classes[top_sig]["resolved_by"] = gen_id
                classes[top_sig]["resolved_at"] = utc_now_iso()
                changed_classes = True
        if changed_classes:
            store.mistake_classes_file.write_text(
                json.dumps(classes, indent=2) + "\n", encoding="utf-8"
            )

    # Update state
    state = store.load_state()
    state["last_evolved_trace_count"] = len(store.load_traces())
    if improved:
        state["active_generation"] = gen_id
        state["baseline_vth"] = candidate_summary.vth
        state["baseline_all_pass_rate"] = candidate_summary.all_pass_rate
    store.save_state(state)

    return {
        "executed": True,
        "promoted": improved,
        "promotion_mode": mode,
        "branch_name": branch_name,
        "generation": gen.to_dict(),
        "baseline_metrics": baseline_summary.to_dict(),
        "candidate_metrics": candidate_summary.to_dict(),
        "probe_issues": probe_issues,
        "pareto_frontier": sorted(frontier_ids),
    }
