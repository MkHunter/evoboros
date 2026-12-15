from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from evoboros.core.models import (
    ExperienceEntry,
    Generation,
    RepoProfile,
    TaskTrace,
    utc_now_iso,
)


@dataclass
class EvoborosStore:
    """Filesystem-first Meta-Harness archive rooted at `<repo>/.evoboros`."""

    repo_root: Path

    @property
    def root(self) -> Path:
        return self.repo_root / ".evoboros"

    @property
    def traces_dir(self) -> Path:
        return self.root / "traces"

    @property
    def raw_traces_dir(self) -> Path:
        return self.traces_dir / "raw"

    @property
    def traces_index(self) -> Path:
        return self.traces_dir / "index.jsonl"

    @property
    def generations_dir(self) -> Path:
        return self.root / "generations"

    @property
    def experience_dir(self) -> Path:
        return self.root / "experience"

    @property
    def lessons_file(self) -> Path:
        return self.experience_dir / "lessons.jsonl"

    @property
    def mistake_classes_file(self) -> Path:
        return self.experience_dir / "mistake_classes.json"

    @property
    def rubrics_dir(self) -> Path:
        return self.root / "rubrics"

    @property
    def scripts_dir(self) -> Path:
        return self.root / "scripts"

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def matrix_file(self) -> Path:
        return self.models_dir / "matrix.jsonl"

    @property
    def aa_cache_file(self) -> Path:
        return self.models_dir / "aa_cache.json"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    @property
    def profile_file(self) -> Path:
        return self.root / "profile.json"

    @property
    def integration_file(self) -> Path:
        return self.root / "integration.json"

    @property
    def state_file(self) -> Path:
        return self.root / "state.json"

    def ensure_initialized(self) -> None:
        for directory in (
            self.root,
            self.traces_dir,
            self.raw_traces_dir,
            self.generations_dir,
            self.experience_dir,
            self.rubrics_dir,
            self.scripts_dir,
            self.models_dir,
            self.reports_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        if not self.state_file.exists():
            self.save_state(
                {
                    "active_generation": "gen-0000",
                    "initialized_at": utc_now_iso(),
                    "last_evolved_trace_count": 0,
                    "baseline_vth": 0.0,
                    "baseline_all_pass_rate": 0.0,
                }
            )
            gen0_dir = self.generations_dir / "gen-0000"
            if not gen0_dir.exists():
                self.save_generation(
                    Generation(
                        gen_id="gen-0000",
                        parent_id=None,
                        created_at=utc_now_iso(),
                        hypothesis="Initial baseline harness generation.",
                        mutation_layer="architecture",
                        status="baseline",
                        pareto_optimal=True,
                        promoted=True,
                    )
                )

    def load_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return {"active_generation": "gen-0000", "last_evolved_trace_count": 0}
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def save_state(self, state: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def active_generation_id(self) -> str:
        return str(self.load_state().get("active_generation", "gen-0000"))

    def save_profile(self, profile: RepoProfile) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.profile_file.write_text(json.dumps(profile.to_dict(), indent=2) + "\n", encoding="utf-8")

    def load_profile(self) -> RepoProfile | None:
        if not self.profile_file.exists():
            return None
        return RepoProfile.from_dict(json.loads(self.profile_file.read_text(encoding="utf-8")))

    def save_integration(self, manifest: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.integration_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def load_integration(self) -> dict[str, Any] | None:
        if not self.integration_file.exists():
            return None
        return json.loads(self.integration_file.read_text(encoding="utf-8"))

    def append_trace(self, trace: TaskTrace, raw_log: str | None = None) -> TaskTrace:
        self.ensure_initialized()
        if raw_log is not None:
            raw_path = self.raw_traces_dir / f"{trace.trace_id}.log"
            raw_path.write_text(raw_log, encoding="utf-8")
            trace.raw_log_path = str(raw_path.relative_to(self.repo_root))
        with self.traces_index.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(trace.to_dict()) + "\n")
        if trace.error_signatures:
            self._record_mistake_signatures(trace.error_signatures, trace.trace_id)
        return trace

    def load_traces(self) -> list[TaskTrace]:
        if not self.traces_index.exists():
            return []
        traces: list[TaskTrace] = []
        for line in self.traces_index.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            traces.append(TaskTrace.from_dict(json.loads(line)))
        return traces

    def _record_mistake_signatures(self, signatures: list[str], trace_id: str) -> None:
        classes = self.load_mistake_classes()
        for sig in signatures:
            norm = sig.strip()
            if not norm:
                continue
            entry = classes.setdefault(norm, {"count": 0, "trace_ids": [], "resolved_by": None})
            entry["count"] = int(entry["count"]) + 1
            if trace_id not in entry["trace_ids"]:
                entry["trace_ids"].append(trace_id)
            entry["last_seen"] = utc_now_iso()
        self.mistake_classes_file.write_text(json.dumps(classes, indent=2) + "\n", encoding="utf-8")

    def load_mistake_classes(self) -> dict[str, dict[str, Any]]:
        if not self.mistake_classes_file.exists():
            return {}
        return json.loads(self.mistake_classes_file.read_text(encoding="utf-8"))

    def next_generation_id(self) -> str:
        existing = self.list_generations()
        max_num = -1
        for gen in existing:
            if gen.gen_id.startswith("gen-"):
                try:
                    max_num = max(max_num, int(gen.gen_id.split("-", 1)[1]))
                except ValueError:
                    pass
        return f"gen-{max_num + 1:04d}"

    def save_generation(
        self,
        generation: Generation,
        diff_patch: str | None = None,
        probe_traces: list[TaskTrace] | None = None,
    ) -> Path:
        gen_dir = self.generations_dir / generation.gen_id
        gen_dir.mkdir(parents=True, exist_ok=True)
        (gen_dir / "manifest.json").write_text(
            json.dumps(generation.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        if diff_patch is not None:
            (gen_dir / "diff.patch").write_text(diff_patch, encoding="utf-8")
        if probe_traces is not None:
            probe_dir = gen_dir / "probe_traces"
            probe_dir.mkdir(parents=True, exist_ok=True)
            with (probe_dir / "traces.jsonl").open("w", encoding="utf-8") as fh:
                for trace in probe_traces:
                    fh.write(json.dumps(trace.to_dict()) + "\n")
        return gen_dir

    def list_generations(self) -> list[Generation]:
        if not self.generations_dir.exists():
            return []
        gens: list[Generation] = []
        for manifest in sorted(self.generations_dir.glob("gen-*/manifest.json")):
            gens.append(Generation.from_dict(json.loads(manifest.read_text(encoding="utf-8"))))
        return gens

    def append_experience(self, entry: ExperienceEntry) -> None:
        self.ensure_initialized()
        with self.lessons_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.to_dict()) + "\n")

    def load_experience(self) -> list[ExperienceEntry]:
        if not self.lessons_file.exists():
            return []
        items: list[ExperienceEntry] = []
        for line in self.lessons_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            items.append(ExperienceEntry.from_dict(json.loads(line)))
        return items

    def append_model_matrix_entry(self, entry: dict[str, Any]) -> None:
        self.ensure_initialized()
        with self.matrix_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def load_model_matrix(self) -> list[dict[str, Any]]:
        if not self.matrix_file.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.matrix_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
        return rows
