from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
import urllib.error
import urllib.request

from evoboros.core.models import ModelBenchmark, utc_now_iso
from evoboros.core.store import EvoborosStore

AA_API_URL = "https://artificialanalysis.ai/api/v2/data/llms/models"

# Built-in fallback reference catalog used only when offline and no API key / cache exists.
# Clearly labeled `source="offline_seed"` so developers know to run `evoboros models sync-aa` or connect MCP.
OFFLINE_SEED_MODELS: list[dict[str, Any]] = [
    {
        "slug": "claude-opus-4-6",
        "name": "Claude Opus 4.6",
        "creator": "Anthropic",
        "intelligence_index": 82.0,
        "coding_index": 86.0,
        "agentic_index": 88.0,
        "output_tokens_per_second": 72.0,
        "ttft_seconds": 0.95,
        "price_input_per_1m": 5.0,
        "price_output_per_1m": 25.0,
        "blended_price_per_1m": 10.0,
        "context_window": 1000000,
        "release_date": "2026-02",
        "source": "offline_seed",
    },
    {
        "slug": "claude-sonnet-4-6",
        "name": "Claude Sonnet 4.6",
        "creator": "Anthropic",
        "intelligence_index": 78.0,
        "coding_index": 84.0,
        "agentic_index": 85.0,
        "output_tokens_per_second": 98.0,
        "ttft_seconds": 0.65,
        "price_input_per_1m": 3.0,
        "price_output_per_1m": 15.0,
        "blended_price_per_1m": 6.0,
        "context_window": 1000000,
        "release_date": "2026-02",
        "source": "offline_seed",
    },
    {
        "slug": "gemini-3-5-pro",
        "name": "Gemini 3.5 Pro",
        "creator": "Google",
        "intelligence_index": 81.0,
        "coding_index": 83.0,
        "agentic_index": 84.0,
        "output_tokens_per_second": 115.0,
        "ttft_seconds": 0.72,
        "price_input_per_1m": 2.0,
        "price_output_per_1m": 12.0,
        "blended_price_per_1m": 4.5,
        "context_window": 2000000,
        "release_date": "2026-05",
        "source": "offline_seed",
    },
    {
        "slug": "gemini-3-5-flash",
        "name": "Gemini 3.5 Flash",
        "creator": "Google",
        "intelligence_index": 71.0,
        "coding_index": 74.0,
        "agentic_index": 76.0,
        "output_tokens_per_second": 210.0,
        "ttft_seconds": 0.32,
        "price_input_per_1m": 0.25,
        "price_output_per_1m": 1.0,
        "blended_price_per_1m": 0.44,
        "context_window": 1000000,
        "release_date": "2026-05",
        "source": "offline_seed",
    },
    {
        "slug": "gpt-5-2-codex",
        "name": "GPT-5.2 Codex",
        "creator": "OpenAI",
        "intelligence_index": 81.5,
        "coding_index": 87.5,
        "agentic_index": 86.0,
        "output_tokens_per_second": 105.0,
        "ttft_seconds": 0.68,
        "price_input_per_1m": 2.5,
        "price_output_per_1m": 12.5,
        "blended_price_per_1m": 5.0,
        "context_window": 400000,
        "release_date": "2026-04",
        "source": "offline_seed",
    },
    {
        "slug": "glm-5",
        "name": "GLM-5 (Open Weights)",
        "creator": "Z.ai",
        "intelligence_index": 74.0,
        "coding_index": 78.0,
        "agentic_index": 79.0,
        "output_tokens_per_second": 135.0,
        "ttft_seconds": 0.48,
        "price_input_per_1m": 0.6,
        "price_output_per_1m": 2.2,
        "blended_price_per_1m": 1.0,
        "context_window": 256000,
        "release_date": "2026-03",
        "source": "offline_seed",
    },
]


def parse_aa_payload(payload: dict[str, Any] | list[dict[str, Any]]) -> list[ModelBenchmark]:
    """Normalize Artificial Analysis API v2 JSON response into `ModelBenchmark` records."""
    rows = payload.get("data", []) if isinstance(payload, dict) else payload
    models: list[ModelBenchmark] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        evals = item.get("evaluations") or {}
        pricing = item.get("pricing") or {}
        creator = item.get("model_creator") or {}
        creator_name = creator.get("name", "") if isinstance(creator, dict) else str(creator)

        intel = float(
            evals.get("artificial_analysis_intelligence_index")
            or item.get("intelligence_index")
            or 0.0
        )
        coding = float(
            evals.get("artificial_analysis_coding_index")
            or item.get("coding_index")
            or intel
        )
        agentic = float(
            evals.get("artificial_analysis_agentic_index")
            or evals.get("terminalbench_hard")
            or item.get("agentic_index")
            or coding
        )
        price_in = float(pricing.get("price_1m_input_tokens") or item.get("price_input_per_1m") or 0.0)
        price_out = float(pricing.get("price_1m_output_tokens") or item.get("price_output_per_1m") or 0.0)
        blended = float(
            pricing.get("price_1m_blended_3_to_1")
            or item.get("blended_price_per_1m")
            or ((3.0 * price_in + price_out) / 4.0 if (price_in or price_out) else 0.0)
        )
        tps = float(
            item.get("median_output_tokens_per_second")
            or item.get("output_tokens_per_second")
            or 0.0
        )
        ttft = float(
            item.get("median_time_to_first_token_seconds")
            or item.get("ttft_seconds")
            or 0.0
        )

        models.append(
            ModelBenchmark(
                slug=str(item.get("slug") or item.get("id") or item.get("name", "")).lower(),
                name=str(item.get("name") or item.get("slug") or "unknown"),
                creator=creator_name or "Unknown",
                intelligence_index=round(intel, 2),
                coding_index=round(coding, 2),
                agentic_index=round(agentic, 2),
                output_tokens_per_second=round(tps, 2),
                ttft_seconds=round(ttft, 3),
                price_input_per_1m=round(price_in, 4),
                price_output_per_1m=round(price_out, 4),
                blended_price_per_1m=round(blended, 4),
                context_window=int(item.get("context_window") or 0),
                release_date=str(item.get("release_date") or ""),
                source="artificial_analysis_api",
            )
        )
    return models


def fetch_aa_models(api_key: str | None = None, *, timeout_s: int = 20) -> list[ModelBenchmark]:
    """Fetch live language model benchmarks from Artificial Analysis REST API v2."""
    key = api_key or os.environ.get("AA_API_KEY")
    if not key:
        raise RuntimeError(
            "AA_API_KEY is not set. Set AA_API_KEY, connect the hosted MCP server "
            "(https://mcp.artificialanalysis.ai/mcp), or import a snapshot via `evoboros models import-aa`."
        )
    req = urllib.request.Request(
        AA_API_URL,
        headers={"x-api-key": key, "Accept": "application/json", "User-Agent": "evoboros/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return parse_aa_payload(payload)


def save_aa_cache(repo_root: Path, models: list[ModelBenchmark], *, source: str = "artificial_analysis_api") -> Path:
    store = EvoborosStore(repo_root)
    store.ensure_initialized()
    payload = {
        "updated_at": utc_now_iso(),
        "source": source,
        "models": [m.to_dict() for m in models],
    }
    store.aa_cache_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return store.aa_cache_file


def load_aa_models(repo_root: Path) -> tuple[list[ModelBenchmark], str]:
    """Load cached Artificial Analysis models, falling back to offline seed catalog."""
    store = EvoborosStore(repo_root)
    if store.aa_cache_file.exists():
        data = json.loads(store.aa_cache_file.read_text(encoding="utf-8"))
        models = [ModelBenchmark.from_dict(m) for m in data.get("models", [])]
        return models, str(data.get("source", "aa_cache"))
    return [ModelBenchmark.from_dict(m) for m in OFFLINE_SEED_MODELS], "offline_seed"


def import_aa_snapshot(repo_root: Path, json_path: Path) -> list[ModelBenchmark]:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    models = parse_aa_payload(raw)
    save_aa_cache(repo_root, models, source=f"imported:{json_path.name}")
    return models
