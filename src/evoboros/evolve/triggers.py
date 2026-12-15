from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from evoboros.adapt.fingerprint import fingerprint_repo
from evoboros.core.config import EvoborosConfig
from evoboros.core.metrics import summarize_traces
from evoboros.core.store import EvoborosStore


@dataclass
class TriggerSignal:
    kind: str  # mistake_class | task_cadence | throughput_regression | stack_drift | model_swap
    severity: str  # info | warn | action
    reason: str
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_triggers(repo_root: Path) -> list[TriggerSignal]:
    """Zero-nozzle autonomous check deciding whether Evoboros should evolve now."""
    root = repo_root.resolve()
    store = EvoborosStore(root)
    if not store.root.exists():
        return []

    cfg = EvoborosConfig.load(root)
    state = store.load_state()
    traces = store.load_traces()
    signals: list[TriggerSignal] = []

    # 1. Recurring mistake class (>= threshold)
    mistakes = store.load_mistake_classes()
    recurring = {
        sig: info
        for sig, info in mistakes.items()
        if int(info.get("count", 0)) >= cfg.mistake_class_threshold and not info.get("resolved_by")
    }
    if recurring:
        top_sig, top_info = max(recurring.items(), key=lambda kv: int(kv[1].get("count", 0)))
        signals.append(
            TriggerSignal(
                kind="mistake_class",
                severity="action",
                reason=f"Recurring mistake class '{top_sig}' seen {top_info['count']}x (threshold={cfg.mistake_class_threshold}).",
                details={"recurring_classes": list(recurring.keys()), "top_signature": top_sig},
            )
        )

    # 2. Task cadence trigger
    last_count = int(state.get("last_evolved_trace_count", 0))
    new_tasks = len(traces) - last_count
    if new_tasks >= cfg.cadence_tasks:
        signals.append(
            TriggerSignal(
                kind="task_cadence",
                severity="info",
                reason=f"{new_tasks} new task traces recorded since last evolution (cadence={cfg.cadence_tasks}).",
                details={"new_tasks": new_tasks, "cadence": cfg.cadence_tasks},
            )
        )

    # 3. Throughput / all-pass regression trigger
    baseline_vth = float(state.get("baseline_vth", 0.0))
    baseline_pass = float(state.get("baseline_all_pass_rate", 0.0))
    recent = traces[-max(3, min(len(traces), cfg.cadence_tasks)) :] if traces else []
    if recent and (baseline_vth > 0 or baseline_pass > 0):
        recent_summary = summarize_traces(recent)
        if baseline_vth > 0:
            drop_pct = ((baseline_vth - recent_summary.vth) / baseline_vth) * 100.0
            if drop_pct >= cfg.throughput_regression_pct:
                signals.append(
                    TriggerSignal(
                        kind="throughput_regression",
                        severity="action",
                        reason=f"Rolling VTH dropped {drop_pct:.1f}% ({recent_summary.vth:.2f} vs baseline {baseline_vth:.2f}).",
                        details={"recent_vth": recent_summary.vth, "baseline_vth": baseline_vth},
                    )
                )
        if baseline_pass > 0 and recent_summary.all_pass_rate < baseline_pass - 0.10:
            signals.append(
                TriggerSignal(
                    kind="throughput_regression",
                    severity="action",
                    reason=(
                        f"Strict all-pass rate dropped to {recent_summary.all_pass_rate * 100:.1f}% "
                        f"(baseline {baseline_pass * 100:.1f}%)."
                    ),
                    details={
                        "recent_all_pass": recent_summary.all_pass_rate,
                        "baseline_all_pass": baseline_pass,
                    },
                )
            )

    # 4. Repo stack / pipeline drift trigger
    saved_profile = store.load_profile()
    if saved_profile is not None:
        current_profile = fingerprint_repo(root)
        if current_profile.profile_hash != saved_profile.profile_hash:
            signals.append(
                TriggerSignal(
                    kind="stack_drift",
                    severity="warn",
                    reason=f"Repository stack/KPI fingerprint changed ({saved_profile.profile_hash} -> {current_profile.profile_hash}).",
                    details={"old_hash": saved_profile.profile_hash, "new_hash": current_profile.profile_hash},
                )
            )

    # 5. Model swap trigger (new model seen in traces without matrix benchmark)
    matrix_models = {str(row.get("model", "")) for row in store.load_model_matrix()}
    recent_models = {t.model for t in recent if t.model and t.model != "default"}
    unbenchmarked = sorted(m for m in recent_models if m not in matrix_models)
    if unbenchmarked and len(recent) >= 2:
        signals.append(
            TriggerSignal(
                kind="model_swap",
                severity="info",
                reason=f"New model(s) used without local swap benchmark: {', '.join(unbenchmarked)}.",
                details={"models": unbenchmarked},
            )
        )

    return signals
