from __future__ import annotations

import json
from pathlib import Path

from evoboros.core.store import EvoborosStore
from evoboros.intel.artificial_analysis import import_aa_snapshot, parse_aa_payload
from evoboros.intel.recommender import recommend_models


def test_parse_aa_payload_and_import(tmp_path: Path) -> None:
    sample = {
        "data": [
            {
                "slug": "fast-router-1",
                "name": "Fast Router 1",
                "model_creator": {"name": "FastLabs"},
                "evaluations": {
                    "artificial_analysis_intelligence_index": 70.0,
                    "artificial_analysis_coding_index": 72.0,
                    "artificial_analysis_agentic_index": 71.0,
                },
                "pricing": {
                    "price_1m_input_tokens": 0.1,
                    "price_1m_output_tokens": 0.4,
                    "price_1m_blended_3_to_1": 0.175,
                },
                "median_output_tokens_per_second": 240.0,
                "median_time_to_first_token_seconds": 0.2,
                "context_window": 256000,
            },
            {
                "slug": "deep-architect-1",
                "name": "Deep Architect 1",
                "model_creator": {"name": "DeepLabs"},
                "evaluations": {
                    "artificial_analysis_intelligence_index": 90.0,
                    "artificial_analysis_coding_index": 89.0,
                    "artificial_analysis_agentic_index": 91.0,
                },
                "pricing": {
                    "price_1m_input_tokens": 5.0,
                    "price_1m_output_tokens": 20.0,
                    "price_1m_blended_3_to_1": 8.75,
                },
                "median_output_tokens_per_second": 60.0,
                "median_time_to_first_token_seconds": 1.2,
                "context_window": 2000000,
            },
        ]
    }
    parsed = parse_aa_payload(sample)
    assert len(parsed) == 2

    snap = tmp_path / "aa.json"
    snap.write_text(json.dumps(sample), encoding="utf-8")
    import_aa_snapshot(tmp_path, snap)

    # Seed local matrix data for deep-architect-1
    store = EvoborosStore(tmp_path)
    store.append_model_matrix_entry(
        {"model": "deep-architect-1", "metrics": {"vth": 18.0, "all_pass_rate": 1.0}}
    )

    arch = recommend_models(tmp_path, role="architect")
    assert arch["recommendations"][0]["slug"] == "deep-architect-1"
    assert arch["recommendations"][0]["locally_benchmarked"] is True

    router = recommend_models(tmp_path, role="router")
    assert router["recommendations"][0]["slug"] == "fast-router-1"
    assert router["recommendations"][0]["locally_benchmarked"] is False
