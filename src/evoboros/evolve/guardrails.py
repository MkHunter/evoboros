from __future__ import annotations

from dataclasses import dataclass
import re

from evoboros.core.config import EvoborosConfig
from evoboros.core.models import MetricsSummary

_DIFF_FILE_RE = re.compile(r"^\+\+\+\s+b/(.+)$", re.MULTILINE)


@dataclass
class GuardrailReport:
    passed: bool
    violations: list[str]
    changed_files: list[str]
    mutation_layer: str


def extract_changed_files(diff_patch: str) -> list[str]:
    files: list[str] = []
    for match in _DIFF_FILE_RE.findall(diff_patch):
        path = match.strip()
        if path and path != "/dev/null" and path not in files:
            files.append(path)
    return files


def infer_mutation_layer(changed_files: list[str]) -> str:
    """Classify mutation against the pstack/correct structural hierarchy."""
    if any(p.startswith(".evoboros/scripts/") or p.endswith((".py", ".sh", ".ts")) for p in changed_files):
        return "architecture"
    if any("rubric" in p or "schema" in p for p in changed_files):
        return "linter_rubric"
    if any("test" in p or "benchmark" in p for p in changed_files):
        return "test"
    return "skill_prose"


def check_mutation_guardrails(
    diff_patch: str,
    cfg: EvoborosConfig,
    *,
    allow_any_path: bool = False,
) -> GuardrailReport:
    violations: list[str] = []
    changed = extract_changed_files(diff_patch)
    if not diff_patch.strip() or not changed:
        violations.append("Candidate produced an empty diff.")
    if len(changed) > cfg.max_diff_files:
        violations.append(f"Candidate touched {len(changed)} files (max={cfg.max_diff_files}).")
    if not allow_any_path:
        disallowed = [
            f
            for f in changed
            if not any(f == prefix or f.startswith(prefix) for prefix in cfg.allowed_mutation_prefixes)
        ]
        if disallowed:
            violations.append(f"Candidate modified files outside allowed harness scope: {', '.join(disallowed)}")

    return GuardrailReport(
        passed=len(violations) == 0,
        violations=violations,
        changed_files=changed,
        mutation_layer=infer_mutation_layer(changed),
    )


def check_probe_integrity(
    baseline: MetricsSummary,
    candidate: MetricsSummary,
) -> list[str]:
    """Verify benchmark-checklist invariants before composing a candidate."""
    issues: list[str] = []
    if baseline.total_tasks == 0 or candidate.total_tasks == 0:
        issues.append("Probe executed 0 tasks.")
    if baseline.total_tasks != candidate.total_tasks:
        issues.append(
            f"Unmatched probe counts: baseline={baseline.total_tasks}, candidate={candidate.total_tasks}."
        )
    if candidate.grounding_pass_rate < 1.0:
        issues.append(f"Candidate had grounding failures (rate={candidate.grounding_pass_rate:.2f}).")
    return issues
