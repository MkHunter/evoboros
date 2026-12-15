from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class AtomicCheck:
    """Single Harvey-LAB style binary verification criterion."""

    id: str
    kind: str  # command | file_exists | regex_match | json_schema | git_diff_nonempty
    description: str = ""
    command: str | None = None
    path: str | None = None
    pattern: str | None = None
    expected_exit_code: int = 0
    required_min_matches: int = 1
    timeout_s: int = 120
    passed: bool = False
    exit_code: int | None = None
    duration_s: float = 0.0
    output_excerpt: str = ""
    grounded: bool = True
    grounding_note: str = ""
    kpi_name: str | None = None
    kpi_value: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AtomicCheck:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class RubricResult:
    """Strict all-pass binary verification outcome."""

    task_id: str
    all_pass: bool
    grounding_pass: bool
    checks: list[AtomicCheck] = field(default_factory=list)
    pass_ratio: float = 0.0
    evaluated_at: str = field(default_factory=utc_now_iso)
    grounding_errors: list[str] = field(default_factory=list)
    extracted_kpis: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "all_pass": self.all_pass,
            "grounding_pass": self.grounding_pass,
            "checks": [c.to_dict() for c in self.checks],
            "pass_ratio": self.pass_ratio,
            "evaluated_at": self.evaluated_at,
            "grounding_errors": self.grounding_errors,
            "extracted_kpis": self.extracted_kpis,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RubricResult:
        checks = [AtomicCheck.from_dict(c) for c in data.get("checks", [])]
        return cls(
            task_id=data["task_id"],
            all_pass=bool(data["all_pass"]),
            grounding_pass=bool(data.get("grounding_pass", True)),
            checks=checks,
            pass_ratio=float(data.get("pass_ratio", 0.0)),
            evaluated_at=data.get("evaluated_at", utc_now_iso()),
            grounding_errors=list(data.get("grounding_errors", [])),
            extracted_kpis=dict(data.get("extracted_kpis", {})),
        )


@dataclass
class TaskTrace:
    """Uncompressed execution record stored in the Meta-Harness archive."""

    trace_id: str
    task_id: str
    generation_id: str
    harness: str
    model: str
    started_at: str
    finished_at: str
    duration_s: float
    attempt: int = 1
    first_pass: bool = False
    human_interventions: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    exit_status: int = 0
    commands: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)
    error_signatures: list[str] = field(default_factory=list)
    rubric_result: RubricResult | None = None
    raw_log_path: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def verified(self) -> bool:
        if self.rubric_result is not None:
            return self.rubric_result.all_pass and self.rubric_result.grounding_pass
        return self.exit_status == 0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.rubric_result is not None:
            d["rubric_result"] = self.rubric_result.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskTrace:
        raw_rubric = data.get("rubric_result")
        rubric = RubricResult.from_dict(raw_rubric) if isinstance(raw_rubric, dict) else None
        payload = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "rubric_result"}
        return cls(rubric_result=rubric, **payload)


@dataclass
class MetricsSummary:
    """Aggregated evaluation metrics centered on Verified Tasks per Hour (VTH)."""

    total_tasks: int = 0
    verified_tasks: int = 0
    total_wall_seconds: float = 0.0
    vth: float = 0.0
    all_pass_rate: float = 0.0
    first_pass_rate: float = 0.0
    grounding_pass_rate: float = 1.0
    median_cycle_time_s: float = 0.0
    p90_cycle_time_s: float = 0.0
    intervention_rate: float = 0.0
    cost_per_verified_task: float = 0.0
    tokens_per_verified_task: float = 0.0
    total_cost_usd: float = 0.0
    total_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MetricsSummary:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class Generation:
    """A single harness generation in the Meta-Harness lineage."""

    gen_id: str
    parent_id: str | None
    created_at: str
    hypothesis: str
    mutation_layer: str  # architecture | types | linter_rubric | test | skill_prose
    changed_files: list[str] = field(default_factory=list)
    trigger_reason: str = ""
    metrics_summary: MetricsSummary = field(default_factory=MetricsSummary)
    pareto_optimal: bool = False
    promoted: bool = False
    status: str = "evaluated"  # baseline | evaluated | promoted | rejected | staged
    branch_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["metrics_summary"] = self.metrics_summary.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Generation:
        ms = data.get("metrics_summary")
        metrics = MetricsSummary.from_dict(ms) if isinstance(ms, dict) else MetricsSummary()
        payload = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "metrics_summary"}
        return cls(metrics_summary=metrics, **payload)


@dataclass
class ExperienceEntry:
    """Harnessing-level recursion memory entry (Harness² Experience Library)."""

    id: str
    created_at: str
    kind: str  # promotion | rejection | anti_pattern | reflection | adaptation
    mistake_class: str
    evidence_trace_ids: list[str] = field(default_factory=list)
    lesson: str = ""
    structural_layer: str = "skill_prose"
    confidence: float = 0.5
    times_applied: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExperienceEntry:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class ExistingHarnessInfo:
    """Detected harness configuration in an existing repository."""

    name: str
    config_paths: list[str] = field(default_factory=list)
    existing_skills: list[str] = field(default_factory=list)
    existing_hooks: list[str] = field(default_factory=list)
    mcp_configs: list[str] = field(default_factory=list)
    cli_installed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExistingHarnessInfo:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class DiscoveredKPI:
    """Existing quality gate, benchmark, or KPI discovered in a repository."""

    name: str
    kind: str  # test | coverage | lint | typecheck | build | benchmark | slo | release_gate
    source_file: str
    command: str | None = None
    threshold: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DiscoveredKPI:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class RepoProfile:
    """Auto-discovered fingerprint of a target repository."""

    repo_root: str
    repo_name: str
    profile_hash: str = ""
    languages: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    package_managers: list[str] = field(default_factory=list)
    test_commands: list[str] = field(default_factory=list)
    lint_commands: list[str] = field(default_factory=list)
    typecheck_commands: list[str] = field(default_factory=list)
    build_commands: list[str] = field(default_factory=list)
    ci_workflows: list[str] = field(default_factory=list)
    release_pipeline: list[str] = field(default_factory=list)
    sops: list[str] = field(default_factory=list)
    primary_surface: str = "library"  # cli | web | api | library | monorepo
    existing_harnesses: list[ExistingHarnessInfo] = field(default_factory=list)
    existing_kpis: list[DiscoveredKPI] = field(default_factory=list)
    existing_tooling: dict[str, list[str]] = field(default_factory=dict)
    detected_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_root": self.repo_root,
            "repo_name": self.repo_name,
            "profile_hash": self.profile_hash,
            "languages": self.languages,
            "frameworks": self.frameworks,
            "package_managers": self.package_managers,
            "test_commands": self.test_commands,
            "lint_commands": self.lint_commands,
            "typecheck_commands": self.typecheck_commands,
            "build_commands": self.build_commands,
            "ci_workflows": self.ci_workflows,
            "release_pipeline": self.release_pipeline,
            "sops": self.sops,
            "primary_surface": self.primary_surface,
            "existing_harnesses": [h.to_dict() for h in self.existing_harnesses],
            "existing_kpis": [k.to_dict() for k in self.existing_kpis],
            "existing_tooling": self.existing_tooling,
            "detected_at": self.detected_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RepoProfile:
        harnesses = [ExistingHarnessInfo.from_dict(h) for h in data.get("existing_harnesses", [])]
        kpis = [DiscoveredKPI.from_dict(k) for k in data.get("existing_kpis", [])]
        payload = {
            k: v
            for k, v in data.items()
            if k in cls.__dataclass_fields__ and k not in {"existing_harnesses", "existing_kpis"}
        }
        return cls(existing_harnesses=harnesses, existing_kpis=kpis, **payload)


@dataclass
class MetricBand:
    """Interpretation band for a metric value."""

    status: str  # HEALTHY | WATCH | ACTION
    range_label: str
    meaning: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MetricSpec:
    """Canonical specification of an Evoboros metric for human and agent explainers."""

    id: str
    name: str
    unit: str
    direction: str  # higher_is_better | lower_is_better | boolean_true
    formula: str
    summary: str
    bands: list[MetricBand]
    levers: list[str]
    gaming_trap: str
    aliases: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "unit": self.unit,
            "direction": self.direction,
            "formula": self.formula,
            "summary": self.summary,
            "bands": [b.to_dict() for b in self.bands],
            "levers": self.levers,
            "gaming_trap": self.gaming_trap,
            "aliases": self.aliases,
        }


@dataclass
class ModelBenchmark:
    """External (Artificial Analysis) model performance & pricing snapshot."""

    slug: str
    name: str
    creator: str
    intelligence_index: float = 0.0
    coding_index: float = 0.0
    agentic_index: float = 0.0
    output_tokens_per_second: float = 0.0
    ttft_seconds: float = 0.0
    price_input_per_1m: float = 0.0
    price_output_per_1m: float = 0.0
    blended_price_per_1m: float = 0.0
    context_window: int = 0
    release_date: str = ""
    source: str = "artificial_analysis"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelBenchmark:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)
