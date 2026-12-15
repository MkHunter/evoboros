from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tarfile
from typing import Any

from evoboros.core.models import utc_now_iso
from evoboros.core.store import EvoborosStore
from evoboros.memory.index import MemoryIndex, effective_confidence
from evoboros.memory.models import MemoryEntry
from evoboros.memory.store import MemoryStore


def sync_experience_to_memory(repo_root: Path) -> dict[str, int]:
    """Mirror `.evoboros/experience/lessons.jsonl` into repo memory without duplicating entries."""
    core_store = EvoborosStore(repo_root)
    mem_store = MemoryStore(repo_root)
    experiences = core_store.load_experience()
    created = 0
    deduped = 0
    for exp in experiences:
        kind = "anti_pattern" if exp.kind == "rejection" else "lesson"
        _, action = mem_store.upsert_entry(
            title=f"[{exp.kind}] {exp.mistake_class} ({exp.structural_layer})",
            content=exp.lesson,
            scope="repo",
            tier="procedural" if exp.kind == "promotion" else "semantic",
            kind=kind,
            tags=[exp.kind, exp.mistake_class, exp.structural_layer, "experience"],
            source="experience",
            source_ref=exp.id,
            structural_layer=exp.structural_layer,
            confidence=exp.confidence,
        )
        if action == "created":
            created += 1
        else:
            deduped += 1
    if created or deduped:
        MemoryIndex(mem_store).rebuild(include_global=True)
    return {"created": created, "deduplicated": deduped}


def compact_memory(
    repo_root: Path,
    *,
    min_confidence: float = 0.25,
    max_raw_logs: int = 200,
    dry_run: bool = False,
    include_global: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Decay, prune/archive low-confidence or expired memories, and compress excess raw trace logs."""
    mem_store = MemoryStore(repo_root)
    core_store = EvoborosStore(repo_root)
    ref_now = now or datetime.now(timezone.utc)
    scopes = ("repo", "global") if include_global else ("repo",)

    archived_ids: list[str] = []
    kept_counts: dict[str, int] = {}

    for sc in scopes:
        entries = mem_store.load_entries(scope=sc)
        kept: list[MemoryEntry] = []
        to_archive: list[MemoryEntry] = []

        for e in entries:
            if e.status != "active":
                to_archive.append(e)
                archived_ids.append(e.id)
                continue
            eff = effective_confidence(e, now=ref_now)
            if eff < min_confidence:
                e.status = "archived"
                e.updated_at = utc_now_iso()
                to_archive.append(e)
                archived_ids.append(e.id)
            else:
                kept.append(e)

        kept_counts[sc] = len(kept)
        if not dry_run and to_archive:
            mem_store.append_archive(to_archive, scope=sc)
            mem_store.save_entries(kept, scope=sc)

    # Compact excess old raw trace logs into tar.gz while keeping recent ones uncompressed
    compressed_logs = 0
    archive_tar_path: str | None = None
    if core_store.raw_traces_dir.is_dir():
        raw_logs = sorted(
            core_store.raw_traces_dir.glob("*.log"),
            key=lambda p: p.stat().st_mtime,
        )
        if len(raw_logs) > max_raw_logs:
            overflow = raw_logs[: len(raw_logs) - max_raw_logs]
            compressed_logs = len(overflow)
            if not dry_run:
                stamp = ref_now.strftime("%Y%m%dT%H%M%SZ")
                tar_file = core_store.traces_dir / f"raw-archive-{stamp}.tar.gz"
                with tarfile.open(tar_file, "w:gz") as tf:
                    for log_path in overflow:
                        tf.add(log_path, arcname=log_path.name)
                for log_path in overflow:
                    log_path.unlink(missing_ok=True)
                archive_tar_path = str(tar_file.relative_to(repo_root.resolve()))

    if not dry_run:
        MemoryIndex(mem_store).rebuild(include_global=True)

    return {
        "dry_run": dry_run,
        "archived_memory_count": len(archived_ids),
        "archived_memory_ids": archived_ids,
        "active_remaining": kept_counts,
        "compressed_raw_logs": compressed_logs,
        "raw_archive_path": archive_tar_path,
    }


def promote_memory(
    repo_root: Path,
    memory_id: str,
    *,
    to_global: bool = False,
    to_structure_ref: str | None = None,
    resolve_mistake_class: str | None = None,
) -> dict[str, Any]:
    """Promote a memory to cross-repo global memory and/or mark it structurally enforced."""
    mem_store = MemoryStore(repo_root)
    entry, scope = mem_store.find_by_id(memory_id)
    if entry is None or scope is None:
        raise ValueError(f"Memory entry not found: {memory_id}")

    result: dict[str, Any] = {"memory_id": memory_id, "actions": []}

    if to_global:
        global_entry, action = mem_store.upsert_entry(
            title=entry.title,
            content=entry.content,
            scope="global",
            tier=entry.tier,
            kind=entry.kind,
            tags=list(set(entry.tags) | {"cross_repo"}),
            file_paths=[],  # Strip repo-specific paths on global transfer
            source=f"promoted:{repo_root.resolve().name}",
            source_ref=entry.id,
            structural_layer=entry.structural_layer,
            confidence=max(entry.confidence, 0.85),
        )
        entry.times_applied += 1
        mem_store.update_entry(entry)
        result["global_entry_id"] = global_entry.id
        result["actions"].append(f"promoted_to_global:{action}")

    if to_structure_ref:
        entry.status = "promoted_to_structure"
        entry.promoted_ref = to_structure_ref
        entry.times_applied += 1
        mem_store.update_entry(entry)
        result["promoted_ref"] = to_structure_ref
        result["actions"].append("promoted_to_structure")

    if resolve_mistake_class:
        core_store = EvoborosStore(repo_root)
        classes = core_store.load_mistake_classes()
        if resolve_mistake_class in classes:
            classes[resolve_mistake_class]["resolved_by"] = to_structure_ref or memory_id
            classes[resolve_mistake_class]["resolved_at"] = utc_now_iso()
            core_store.mistake_classes_file.write_text(
                json.dumps(classes, indent=2) + "\n", encoding="utf-8"
            )
            result["actions"].append(f"resolved_mistake_class:{resolve_mistake_class}")

    MemoryIndex(mem_store).rebuild(include_global=True)
    return result


def build_recall_capsule(
    repo_root: Path,
    *,
    task: str = "",
    file_paths: list[str] | None = None,
    tags: list[str] | None = None,
    max_tokens: int = 1500,
    limit: int = 8,
    include_global: bool = True,
) -> dict[str, Any]:
    """Assemble a tight, token-budgeted working context capsule for any agent or developer."""
    mem_store = MemoryStore(repo_root)
    core_store = EvoborosStore(repo_root)
    index = MemoryIndex(mem_store)

    working = mem_store.load_latest_working_capsule()
    matches = index.search(
        query=task,
        file_paths=file_paths,
        tags=tags,
        include_global=include_global,
        limit=limit,
        max_tokens=max_tokens,
        record_access=True,
    )

    mistakes = core_store.load_mistake_classes()
    open_mistakes = [
        {"signature": sig, "count": int(info.get("count", 0))}
        for sig, info in sorted(
            mistakes.items(),
            key=lambda kv: int(kv[1].get("count", 0)),
            reverse=True,
        )
        if not info.get("resolved_by")
    ][:5]

    total_tokens = sum(int(m["estimated_tokens"]) for m in matches)
    return {
        "repo": repo_root.resolve().name,
        "query": task,
        "max_tokens": max_tokens,
        "estimated_tokens": total_tokens,
        "working_capsule": working.to_dict() if working else None,
        "memories": matches,
        "open_mistake_classes": open_mistakes,
    }


def memory_stats(repo_root: Path) -> dict[str, Any]:
    mem_store = MemoryStore(repo_root)
    index = MemoryIndex(mem_store)
    repo_entries = mem_store.load_entries(scope="repo")
    global_entries = mem_store.load_entries(scope="global")
    active_repo = [e for e in repo_entries if e.status == "active"]
    active_global = [e for e in global_entries if e.status == "active"]
    return {
        "fts5_supported": index.fts5_supported,
        "index_exists": mem_store.index_db_path.exists(),
        "repo_active": len(active_repo),
        "repo_total": len(repo_entries),
        "global_active": len(active_global),
        "global_total": len(global_entries),
        "has_working_capsule": mem_store.load_latest_working_capsule() is not None,
        "ingested_files": len(mem_store.load_ingest_state().get("files", {})),
    }
