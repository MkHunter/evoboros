from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import uuid

from evoboros.core.store import EvoborosStore
from evoboros.drivers.base import HarnessDriver
from evoboros.eval.runner import _cleanup_worktree, _create_isolated_worktree
from evoboros.memory.lifecycle import build_recall_capsule


@dataclass
class Proposal:
    hypothesis: str
    diff_patch: str
    raw_output: str


def build_proposer_prompt(repo_root: Path, trigger_reason: str) -> str:
    """Build a Meta-Harness filesystem-grounded prompt for an agentic proposer."""
    store = EvoborosStore(repo_root)
    capsule = build_recall_capsule(repo_root, task=trigger_reason, max_tokens=800, limit=5)
    mem_lines = [
        f"- [{m['entry']['scope']}/{m['entry']['kind']}] {m['entry']['title']}: {m['entry']['content']}"
        for m in capsule.get("memories", [])
    ]
    mem_section = "\n".join(mem_lines) if mem_lines else "- (No relevant memories indexed yet.)"

    return f"""You are the Evoboros Meta-Harness Proposer (Harness² + Meta-Harness).

## Goal
Improve Verified Tasks per Hour (`VTH`) without regressing strict binary all-pass rate or grounding.

## Trigger
{trigger_reason}

## Retrieved Relevant Memories (Repo + Global, Token-Budgeted)
{mem_section}

## Uncompressed Filesystem Evidence (inspect directly with grep/cat/read)
- Trace stream: `{store.traces_index}`
- Raw execution logs: `{store.raw_traces_dir}/`
- Prior generations & diffs: `{store.generations_dir}/`
- Experience library: `{store.lessons_file}`
- Memory store: `{repo_root / '.evoboros' / 'memory' / 'entries.jsonl'}`
- Recurring mistake classes: `{store.mistake_classes_file}`
- Repo profile: `{store.profile_file}`
- Active rubric: `{store.rubrics_dir}/default.json`

## Structural Fix Hierarchy (strict preference order)
1. Deterministic script / tool in `.evoboros/scripts/`
2. Atomic rubric or lint check in `.evoboros/rubrics/`
3. Targeted skill edit or pruning in `.agents/skills/` (subtract stale rules before adding)
4. Concise `AGENTS.md` update (last resort)

## Rules
- Inspect at least one raw failure trace before editing.
- Make one focused, falsifiable change. Never weaken rubric checks to game VTH.
- Keep edits strictly within `.agents/skills/`, `.evoboros/rubrics/`, `.evoboros/scripts/`, or `AGENTS.md`.
"""


def run_proposer(
    repo_root: Path,
    driver: HarnessDriver,
    *,
    trigger_reason: str,
    model: str | None = None,
    timeout_s: int = 600,
) -> Proposal:
    """Run an agentic proposer inside an isolated worktree and capture its git diff."""
    run_id = uuid.uuid4().hex[:10]
    worktree = repo_root / ".evoboros" / "worktrees" / f"proposer-{run_id}"
    used_git = _create_isolated_worktree(repo_root, worktree, ref="HEAD")
    prompt = build_proposer_prompt(repo_root, trigger_reason)
    try:
        res = driver.run_prompt(prompt, workdir=worktree, model=model, timeout_s=timeout_s)
        # Include untracked files via `git add -N` before extracting patch
        subprocess.run(["git", "add", "-N", "."], cwd=str(worktree), capture_output=True, text=True)
        diff_proc = subprocess.run(
            ["git", "diff", "--binary"],
            cwd=str(worktree),
            capture_output=True,
            text=True,
        )
        hypothesis = f"Agentic proposal via {driver.name} ({model or res.model}) triggered by: {trigger_reason}"
        return Proposal(
            hypothesis=hypothesis,
            diff_patch=diff_proc.stdout,
            raw_output=res.raw_output,
        )
    finally:
        _cleanup_worktree(repo_root, worktree, used_git)
