from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
import tomllib
from typing import Any


@dataclass
class EvoborosConfig:
    """Zero-nozzle defaults with optional overrides from `.evoboros/config.toml`."""

    promotion_mode: str = "branch-pr"  # branch-pr | auto-promote
    cadence_tasks: int = 10
    mistake_class_threshold: int = 2
    throughput_regression_pct: float = 15.0
    max_propose_candidates: int = 3
    min_probe_repeats: int = 2
    max_diff_files: int = 20
    default_proposer_harness: str = "auto"
    default_proposer_model: str | None = None
    sync_targets: list[str] = field(
        default_factory=lambda: ["claude", "opencode", "pi", "antigravity", "cursor"]
    )
    allowed_mutation_prefixes: list[str] = field(
        default_factory=lambda: [
            ".agents/skills/",
            ".evoboros/rubrics/",
            ".evoboros/scripts/",
            "AGENTS.md",
        ]
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, repo_root: Path) -> EvoborosConfig:
        cfg_path = repo_root / ".evoboros" / "config.toml"
        if not cfg_path.exists():
            return cls()
        with cfg_path.open("rb") as fh:
            raw = tomllib.load(fh)
        section = raw.get("evoboros", raw)
        defaults = cls()
        for key in cls.__dataclass_fields__:
            if key in section:
                setattr(defaults, key, section[key])
        return defaults
