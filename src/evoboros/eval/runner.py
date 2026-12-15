from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any
import uuid

from evoboros.core.models import AtomicCheck, TaskTrace, utc_now_iso
from evoboros.drivers.base import HarnessDriver
from evoboros.eval.rubric import evaluate_rubric


@dataclass
class BenchmarkTask:
    """Single reproducible benchmark task with Harvey-LAB atomic checks."""

    task_id: str
    title: str
    prompt: str
    checks: list[AtomicCheck]
    timeout_s: int = 300
    setup_command: str | None = None
    referenced_files: list[str] = field(default_factory=list)

    @classmethod
    def from_file(cls, path: Path) -> BenchmarkTask:
        data = json.loads(path.read_text(encoding="utf-8"))
        checks = [AtomicCheck.from_dict(c) for c in data.get("checks", [])]
        return cls(
            task_id=data["task_id"],
            title=data.get("title", data["task_id"]),
            prompt=data["prompt"],
            checks=checks,
            timeout_s=int(data.get("timeout_s", 300)),
            setup_command=data.get("setup_command"),
            referenced_files=list(data.get("referenced_files", [])),
        )


def load_benchmark_tasks(tasks_dir: Path) -> list[BenchmarkTask]:
    if not tasks_dir.is_dir():
        return []
    tasks: list[BenchmarkTask] = []
    for path in sorted(tasks_dir.glob("*.json")):
        tasks.append(BenchmarkTask.from_file(path))
    return tasks


def host_telemetry() -> dict[str, Any]:
    """Capture host load average & core count (`benchmark-checklist` guard)."""
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        load1 = load5 = load15 = 0.0
    cpus = os.cpu_count() or 1
    return {
        "load_1m": round(load1, 2),
        "load_5m": round(load5, 2),
        "load_15m": round(load15, 2),
        "cpu_count": cpus,
        "high_load_warning": load1 > cpus * 0.85,
    }


def _create_isolated_worktree(repo_root: Path, worktree_path: Path, ref: str = "HEAD") -> bool:
    """Create a detached git worktree; fall back to copytree if repo has no commits yet."""
    worktree_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "worktree", "add", "--detach", str(worktree_path), ref],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return True
    shutil.copytree(
        repo_root,
        worktree_path,
        ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".evoboros"),
    )
    return False


def _cleanup_worktree(repo_root: Path, worktree_path: Path, used_git_worktree: bool) -> None:
    if used_git_worktree:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(worktree_path)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
    if worktree_path.exists():
        shutil.rmtree(worktree_path, ignore_errors=True)


def run_task_in_worktree(
    repo_root: Path,
    task: BenchmarkTask,
    driver: HarnessDriver,
    *,
    generation_id: str,
    model: str | None = None,
    ref: str = "HEAD",
    overlay_patch: str | None = None,
) -> tuple[TaskTrace, str]:
    """Execute one benchmark task inside a fresh isolated git worktree."""
    run_id = uuid.uuid4().hex[:10]
    worktree = repo_root / ".evoboros" / "worktrees" / f"{task.task_id}-{run_id}"
    used_git = _create_isolated_worktree(repo_root, worktree, ref=ref)
    started_at = utc_now_iso()
    t0 = time.monotonic()
    raw_log_parts: list[str] = []

    try:
        if overlay_patch:
            apply_proc = subprocess.run(
                ["git", "apply", "--allow-empty", "-"],
                input=overlay_patch,
                cwd=str(worktree),
                capture_output=True,
                text=True,
            )
            raw_log_parts.append(f"[overlay_patch rc={apply_proc.returncode}]\n{apply_proc.stderr}")

        if task.setup_command:
            setup_proc = subprocess.run(
                task.setup_command,
                shell=True,
                cwd=str(worktree),
                capture_output=True,
                text=True,
                timeout=task.timeout_s,
            )
            raw_log_parts.append(f"[setup rc={setup_proc.returncode}]\n{setup_proc.stdout}\n{setup_proc.stderr}")

        driver_result = driver.run_prompt(
            task.prompt,
            workdir=worktree,
            model=model,
            timeout_s=task.timeout_s,
        )
        raw_log_parts.append(driver_result.raw_output)

        rubric_result = evaluate_rubric(
            task.task_id,
            task.checks,
            worktree,
            referenced_files=task.referenced_files,
        )

        # Capture changed files inside sandbox
        diff_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(worktree),
            capture_output=True,
            text=True,
        )
        files_changed = [
            line[3:].strip()
            for line in diff_proc.stdout.splitlines()
            if len(line) > 3
        ]

        duration_s = round(max(time.monotonic() - t0, driver_result.duration_s), 3)
        error_sigs = [
            f"rubric_fail:{c.id}"
            for c in rubric_result.checks
            if not c.passed
        ]
        if not rubric_result.grounding_pass:
            error_sigs.append("grounding_violation")

        trace = TaskTrace(
            trace_id=f"tr-{run_id}",
            task_id=task.task_id,
            generation_id=generation_id,
            harness=driver.name,
            model=model or driver_result.model or "default",
            started_at=started_at,
            finished_at=utc_now_iso(),
            duration_s=duration_s,
            attempt=1,
            first_pass=rubric_result.all_pass,
            human_interventions=0,
            input_tokens=driver_result.input_tokens,
            output_tokens=driver_result.output_tokens,
            cost_usd=driver_result.cost_usd,
            exit_status=driver_result.exit_code,
            commands=driver_result.commands,
            files_changed=files_changed,
            error_signatures=error_sigs,
            rubric_result=rubric_result,
            metadata={"host": host_telemetry(), "ref": ref},
        )
        return trace, "\n".join(raw_log_parts)
    finally:
        _cleanup_worktree(repo_root, worktree, used_git)


def run_interleaved_ab_probe(
    repo_root: Path,
    tasks: list[BenchmarkTask],
    driver: HarnessDriver,
    *,
    baseline_gen_id: str,
    candidate_gen_id: str,
    candidate_patch: str,
    model: str | None = None,
    repeats: int = 2,
) -> tuple[list[TaskTrace], list[TaskTrace]]:
    """Interleave baseline (A) and candidate (B) probe runs per `benchmark-checklist`."""
    baseline_traces: list[TaskTrace] = []
    candidate_traces: list[TaskTrace] = []
    for _ in range(max(1, repeats)):
        for task in tasks:
            b_trace, _ = run_task_in_worktree(
                repo_root,
                task,
                driver,
                generation_id=baseline_gen_id,
                model=model,
            )
            baseline_traces.append(b_trace)

            c_trace, _ = run_task_in_worktree(
                repo_root,
                task,
                driver,
                generation_id=candidate_gen_id,
                model=model,
                overlay_patch=candidate_patch,
            )
            candidate_traces.append(c_trace)
    return baseline_traces, candidate_traces
