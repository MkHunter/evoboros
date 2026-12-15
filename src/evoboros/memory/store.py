from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any
import uuid

from evoboros.core.models import utc_now_iso
from evoboros.memory.models import MemoryEntry, WorkingCapsule, token_set


def resolve_global_home() -> Path:
    override = os.environ.get("EVOBOROS_HOME")
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".evoboros").resolve()


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return (inter / union) if union else 0.0


@dataclass
class MemoryStore:
    """Filesystem-first JSONL store for repo-local and global cross-repo agent memory."""

    repo_root: Path
    global_home: Path | None = None

    def __post_init__(self) -> None:
        self.repo_root = self.repo_root.resolve()
        if self.global_home is None:
            self.global_home = resolve_global_home()

    @property
    def repo_memory_dir(self) -> Path:
        return self.repo_root / ".evoboros" / "memory"

    @property
    def repo_entries_file(self) -> Path:
        return self.repo_memory_dir / "entries.jsonl"

    @property
    def repo_archive_file(self) -> Path:
        return self.repo_memory_dir / "archive.jsonl"

    @property
    def working_dir(self) -> Path:
        return self.repo_memory_dir / "working"

    @property
    def index_db_path(self) -> Path:
        return self.repo_memory_dir / "index.sqlite3"

    @property
    def ingest_state_file(self) -> Path:
        return self.repo_memory_dir / "ingest_state.json"

    @property
    def global_memory_dir(self) -> Path:
        assert self.global_home is not None
        return self.global_home / "memory"

    @property
    def global_entries_file(self) -> Path:
        return self.global_memory_dir / "entries.jsonl"

    @property
    def global_archive_file(self) -> Path:
        return self.global_memory_dir / "archive.jsonl"

    def ensure_dirs(self, *, include_global: bool = False) -> None:
        self.repo_memory_dir.mkdir(parents=True, exist_ok=True)
        self.working_dir.mkdir(parents=True, exist_ok=True)
        if include_global:
            self.global_memory_dir.mkdir(parents=True, exist_ok=True)

    def _entries_file(self, scope: str) -> Path:
        return self.global_entries_file if scope == "global" else self.repo_entries_file

    def _archive_file(self, scope: str) -> Path:
        return self.global_archive_file if scope == "global" else self.repo_archive_file

    def load_entries(self, *, scope: str = "repo", status: str | None = None) -> list[MemoryEntry]:
        scopes = ("repo", "global") if scope == "all" else (scope,)
        results: list[MemoryEntry] = []
        for sc in scopes:
            path = self._entries_file(sc)
            if not path.exists():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                entry = MemoryEntry.from_dict(json.loads(line))
                entry.scope = sc
                if status is None or entry.status == status:
                    results.append(entry)
        return results

    def save_entries(self, entries: list[MemoryEntry], *, scope: str = "repo") -> None:
        self.ensure_dirs(include_global=(scope == "global"))
        path = self._entries_file(scope)
        with path.open("w", encoding="utf-8") as fh:
            for item in entries:
                item.scope = scope
                fh.write(json.dumps(item.to_dict()) + "\n")

    def append_archive(self, entries: list[MemoryEntry], *, scope: str = "repo") -> None:
        if not entries:
            return
        self.ensure_dirs(include_global=(scope == "global"))
        path = self._archive_file(scope)
        with path.open("a", encoding="utf-8") as fh:
            for item in entries:
                fh.write(json.dumps(item.to_dict()) + "\n")

    def upsert_entry(
        self,
        *,
        title: str,
        content: str,
        scope: str = "repo",
        tier: str = "semantic",
        kind: str = "lesson",
        tags: list[str] | None = None,
        file_paths: list[str] | None = None,
        source: str = "manual",
        source_ref: str = "",
        structural_layer: str = "skill_prose",
        confidence: float = 0.75,
        ttl_days: int | None = None,
        dedup_threshold: float = 0.82,
    ) -> tuple[MemoryEntry, str]:
        """Insert a memory entry or reinforce an existing near-duplicate (returns `(entry, action)`)."""
        self.ensure_dirs(include_global=(scope == "global"))
        candidate = MemoryEntry(
            id=f"mem-{uuid.uuid4().hex[:10]}",
            title=title.strip(),
            content=content.strip(),
            scope=scope,
            tier=tier,
            kind=kind,
            tags=tags or [],
            file_paths=file_paths or [],
            source=source,
            source_ref=source_ref,
            structural_layer=structural_layer,
            confidence=confidence,
            ttl_days=ttl_days,
        )
        existing = self.load_entries(scope=scope)
        cand_tokens = token_set(f"{candidate.title} {candidate.content}")

        for idx, cur in enumerate(existing):
            if cur.status != "active":
                continue
            exact = cur.content_hash == candidate.content_hash
            near = (
                not exact
                and cur.kind == candidate.kind
                and _jaccard(cand_tokens, token_set(f"{cur.title} {cur.content}")) >= dedup_threshold
            )
            if exact or near:
                cur.confidence = round(min(1.0, max(cur.confidence, candidate.confidence) + 0.05), 4)
                cur.tags = sorted(set(cur.tags) | set(candidate.tags))
                cur.file_paths = sorted(set(cur.file_paths) | set(candidate.file_paths))
                cur.updated_at = utc_now_iso()
                cur.last_accessed_at = cur.updated_at
                if len(candidate.content) > len(cur.content):
                    cur.content = candidate.content
                existing[idx] = cur
                self.save_entries(existing, scope=scope)
                return cur, "deduplicated"

        existing.append(candidate)
        self.save_entries(existing, scope=scope)
        return candidate, "created"

    def find_by_id(self, memory_id: str) -> tuple[MemoryEntry | None, str | None]:
        for scope in ("repo", "global"):
            for entry in self.load_entries(scope=scope):
                if entry.id == memory_id:
                    return entry, scope
        return None, None

    def update_entry(self, updated: MemoryEntry) -> bool:
        scope = updated.scope
        entries = self.load_entries(scope=scope)
        for idx, cur in enumerate(entries):
            if cur.id == updated.id:
                updated.updated_at = utc_now_iso()
                entries[idx] = updated
                self.save_entries(entries, scope=scope)
                return True
        return False

    def save_working_capsule(self, capsule: WorkingCapsule) -> Path:
        self.ensure_dirs()
        capsule.updated_at = utc_now_iso()
        path = self.working_dir / f"{capsule.session_id}.json"
        path.write_text(json.dumps(capsule.to_dict(), indent=2) + "\n", encoding="utf-8")
        return path

    def load_latest_working_capsule(self) -> WorkingCapsule | None:
        if not self.working_dir.is_dir():
            return None
        files = sorted(self.working_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            return None
        return WorkingCapsule.from_dict(json.loads(files[0].read_text(encoding="utf-8")))

    def load_ingest_state(self) -> dict[str, Any]:
        if not self.ingest_state_file.exists():
            return {"files": {}}
        return json.loads(self.ingest_state_file.read_text(encoding="utf-8"))

    def save_ingest_state(self, state: dict[str, Any]) -> None:
        self.ensure_dirs()
        self.ingest_state_file.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
