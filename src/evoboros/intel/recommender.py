from __future__ import annotations

from pathlib import Path
from typing import Any

from evoboros.core.models import ModelBenchmark
from evoboros.core.store import EvoborosStore
from evoboros.intel.artificial_analysis import load_aa_models

# Fixed, auditable role weightings over normalized [0..1] features.
ROLE_PROFILES: dict[str, dict[str, float]] = {
    "architect": {
        "intelligence": 0.45,
        "coding": 0.25,
        "agentic": 0.15,
        "context": 0.10,
        "speed": 0.03,
        "cost_efficiency": 0.02,
    },
    "implementer": {
        "coding": 0.35,
        "agentic": 0.30,
        "intelligence": 0.15,
        "speed": 0.12,
        "cost_efficiency": 0.08,
    },
    "verifier": {
        "intelligence": 0.30,
        "coding": 0.25,
        "speed": 0.20,
        "ttft_efficiency": 0.15,
        "cost_efficiency": 0.10,
    },
    "router": {
        "ttft_efficiency": 0.35,
        "cost_efficiency": 0.35,
        "speed": 0.20,
        "intelligence": 0.10,
    },
    "proposer": {
        "agentic": 0.35,
        "intelligence": 0.30,
        "coding": 0.20,
        "context": 0.10,
        "cost_efficiency": 0.05,
    },
}


def _norm(val: float, max_val: float) -> float:
    return (val / max_val) if max_val > 0 else 0.0


def _inv_norm(val: float, min_val: float, max_val: float) -> float:
    if val <= 0:
        return 0.5
    if max_val <= min_val:
        return 1.0
    return max(0.0, min(1.0, 1.0 - (val - min_val) / (max_val - min_val)))


def recommend_models(
    repo_root: Path,
    *,
    role: str = "implementer",
    top_k: int = 5,
    models_override: list[ModelBenchmark] | None = None,
) -> dict[str, Any]:
    """Recommend SOTA models for a developer workflow role, fused with local Evoboros swap data."""
    role_key = role.strip().lower()
    if role_key not in ROLE_PROFILES:
        raise ValueError(f"Unknown role '{role}'. Choose from: {', '.join(ROLE_PROFILES)}")

    weights = ROLE_PROFILES[role_key]
    if models_override is not None:
        catalog, source = models_override, "override"
    else:
        catalog, source = load_aa_models(repo_root)

    if not catalog:
        return {"role": role_key, "source": source, "recommendations": []}

    store = EvoborosStore(repo_root)
    local_matrix = store.load_model_matrix()
    local_by_model: dict[str, dict[str, Any]] = {}
    for row in local_matrix:
        local_by_model[str(row.get("model", "")).lower()] = row.get("metrics", {})

    max_intel = max((m.intelligence_index for m in catalog), default=1.0)
    max_coding = max((m.coding_index for m in catalog), default=1.0)
    max_agentic = max((m.agentic_index for m in catalog), default=1.0)
    max_speed = max((m.output_tokens_per_second for m in catalog), default=1.0)
    max_ctx = max((m.context_window for m in catalog), default=1)
    prices = [m.blended_price_per_1m for m in catalog if m.blended_price_per_1m > 0]
    min_price, max_price = (min(prices), max(prices)) if prices else (0.0, 1.0)
    ttfts = [m.ttft_seconds for m in catalog if m.ttft_seconds > 0]
    min_ttft, max_ttft = (min(ttfts), max(ttfts)) if ttfts else (0.0, 1.0)

    scored: list[dict[str, Any]] = []
    for m in catalog:
        feats = {
            "intelligence": _norm(m.intelligence_index, max_intel),
            "coding": _norm(m.coding_index, max_coding),
            "agentic": _norm(m.agentic_index, max_agentic),
            "speed": _norm(m.output_tokens_per_second, max_speed),
            "context": _norm(float(m.context_window), float(max_ctx)),
            "cost_efficiency": _inv_norm(m.blended_price_per_1m, min_price, max_price),
            "ttft_efficiency": _inv_norm(m.ttft_seconds, min_ttft, max_ttft),
        }
        aa_score = sum(weights.get(k, 0.0) * v for k, v in feats.items())

        local_metrics = local_by_model.get(m.slug.lower()) or local_by_model.get(m.name.lower())
        locally_benchmarked = local_metrics is not None
        final_score = aa_score
        if local_metrics:
            local_pass = float(local_metrics.get("all_pass_rate", 0.0))
            final_score = 0.7 * aa_score + 0.3 * local_pass

        scored.append(
            {
                "slug": m.slug,
                "name": m.name,
                "creator": m.creator,
                "role_score": round(final_score * 100.0, 1),
                "intelligence_index": m.intelligence_index,
                "coding_index": m.coding_index,
                "agentic_index": m.agentic_index,
                "output_tps": m.output_tokens_per_second,
                "ttft_s": m.ttft_seconds,
                "blended_price_per_1m": m.blended_price_per_1m,
                "context_window": m.context_window,
                "locally_benchmarked": locally_benchmarked,
                "local_vth": local_metrics.get("vth") if local_metrics else None,
                "local_all_pass_rate": local_metrics.get("all_pass_rate") if local_metrics else None,
                "action_hint": (
                    "Benchmarked locally"
                    if locally_benchmarked
                    else f"Run `evoboros models swap --models {m.slug}` to test on this repo"
                ),
            }
        )

    scored.sort(key=lambda r: r["role_score"], reverse=True)
    return {
        "role": role_key,
        "source": source,
        "weights": weights,
        "recommendations": scored[:top_k],
    }
