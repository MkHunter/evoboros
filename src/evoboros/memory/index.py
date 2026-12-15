from __future__ import annotations

from datetime import datetime, timezone
import math
import re
import sqlite3
from typing import Any

from evoboros.core.models import utc_now_iso
from evoboros.memory.models import MemoryEntry, token_set
from evoboros.memory.store import MemoryStore

# Exponential confidence half-life (days) by memory tier
HALF_LIFE_DAYS: dict[str, float] = {
    "working": 7.0,
    "episodic": 30.0,
    "semantic": 180.0,
    "procedural": 365.0,
}

_FTS_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def effective_confidence(entry: MemoryEntry, *, now: datetime | None = None) -> float:
    """Compute time-decayed, usage-reinforced confidence in [0.0, 1.0]."""
    ref_now = now or datetime.now(timezone.utc)
    last_dt = _parse_iso(entry.last_accessed_at or entry.updated_at or entry.created_at)
    age_days = max(0.0, (ref_now - last_dt).total_seconds() / 86400.0)

    if entry.ttl_days is not None and age_days > entry.ttl_days:
        return 0.0

    half_life = HALF_LIFE_DAYS.get(entry.tier, 120.0)
    decay = math.pow(0.5, age_days / half_life)
    reinforce = min(0.25, 0.03 * entry.times_recalled + 0.08 * entry.times_applied)
    return round(max(0.0, min(1.0, entry.confidence * decay + reinforce)), 4)


def _fts5_available() -> bool:
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE _t USING fts5(x)")
        conn.close()
        return True
    except sqlite3.OperationalError:
        return False


def _build_fts_query(query: str) -> str:
    tokens = [t.lower() for t in _FTS_TOKEN_RE.findall(query) if len(t) >= 2]
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"*' for t in tokens[:16])


class MemoryIndex:
    """Rebuildable SQLite FTS5 hybrid search index over repo + global JSONL memories."""

    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self.fts5_supported = _fts5_available()

    def rebuild(self, *, include_global: bool = True) -> int:
        self.store.ensure_dirs()
        entries = self.store.load_entries(scope="all" if include_global else "repo", status="active")
        if not self.fts5_supported:
            return len(entries)

        conn = sqlite3.connect(str(self.store.index_db_path))
        try:
            conn.execute("DROP TABLE IF EXISTS memory_fts")
            conn.execute("DROP TABLE IF EXISTS memory_meta")
            conn.execute(
                """
                CREATE VIRTUAL TABLE memory_fts USING fts5(
                    id UNINDEXED,
                    scope UNINDEXED,
                    title,
                    content,
                    tags,
                    file_paths,
                    kind,
                    tokenize='porter unicode61'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE memory_meta (
                    id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            for e in entries:
                conn.execute(
                    "INSERT INTO memory_fts (id, scope, title, content, tags, file_paths, kind) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        e.id,
                        e.scope,
                        e.title,
                        e.content,
                        " ".join(e.tags),
                        " ".join(e.file_paths),
                        e.kind,
                    ),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO memory_meta (id, scope, updated_at) VALUES (?, ?, ?)",
                    (e.id, e.scope, e.updated_at),
                )
            conn.commit()
        finally:
            conn.close()
        return len(entries)

    def search(
        self,
        query: str = "",
        *,
        file_paths: list[str] | None = None,
        tags: list[str] | None = None,
        include_global: bool = True,
        limit: int = 8,
        max_tokens: int = 1500,
        record_access: bool = True,
    ) -> list[dict[str, Any]]:
        """Hybrid search: SQLite FTS5 BM25 + path/tag boost + decayed confidence + token budget."""
        entries = self.store.load_entries(scope="all" if include_global else "repo", status="active")
        if not entries:
            return []

        by_id = {e.id: e for e in entries}
        bm25_scores: dict[str, float] = {}

        if query.strip() and self.fts5_supported:
            self.rebuild(include_global=include_global)
            fts_q = _build_fts_query(query)
            if fts_q:
                conn = sqlite3.connect(str(self.store.index_db_path))
                try:
                    rows = conn.execute(
                        "SELECT id, bm25(memory_fts, 2.5, 1.0, 1.8, 1.5, 0.8) AS score "
                        "FROM memory_fts WHERE memory_fts MATCH ? ORDER BY score LIMIT 100",
                        (fts_q,),
                    ).fetchall()
                    # SQLite bm25() returns negative values where more negative = better match
                    for mid, raw_score in rows:
                        bm25_scores[str(mid)] = 1.0 / (1.0 + math.exp(float(raw_score)))
                except sqlite3.OperationalError:
                    pass
                finally:
                    conn.close()

        q_tokens = token_set(query) if query.strip() else set()
        req_files = [f.strip().lstrip("./") for f in (file_paths or []) if f.strip()]
        req_tags = {t.strip().lower() for t in (tags or []) if t.strip()}

        ranked: list[tuple[float, MemoryEntry, float]] = []
        for entry in entries:
            eff_conf = effective_confidence(entry)
            if eff_conf <= 0.0:
                continue

            # Text relevance (BM25 if available, plus pure-Python overlap fallback)
            text_rel = bm25_scores.get(entry.id, 0.0)
            if q_tokens and text_rel == 0.0:
                e_tokens = token_set(f"{entry.title} {entry.content} {' '.join(entry.tags)} {' '.join(entry.file_paths)}")
                overlap = len(q_tokens & e_tokens)
                text_rel = (overlap / len(q_tokens)) if overlap else 0.0

            # File-path proximity boost
            path_boost = 0.0
            if req_files and entry.file_paths:
                for rf in req_files:
                    for ep in entry.file_paths:
                        ep_clean = ep.lstrip("./")
                        if rf == ep_clean or rf.startswith(ep_clean) or ep_clean.startswith(rf):
                            path_boost = 0.35
                            break

            # Tag match boost
            tag_boost = 0.0
            if req_tags and entry.tags:
                matched_tags = len(req_tags & set(entry.tags))
                if matched_tags:
                    tag_boost = 0.25 * (matched_tags / len(req_tags))

            # If user passed a query/files/tags filter, skip zero-match entries
            if (q_tokens or req_files or req_tags) and (text_rel == 0.0 and path_boost == 0.0 and tag_boost == 0.0):
                continue

            scope_bonus = 0.12 if entry.scope == "repo" else 0.0
            score = (0.50 * text_rel) + (0.25 * eff_conf) + path_boost + tag_boost + scope_bonus
            ranked.append((round(score, 4), entry, eff_conf))

        ranked.sort(key=lambda item: (item[0], item[2]), reverse=True)

        selected: list[dict[str, Any]] = []
        used_tokens = 0
        touched_by_scope: dict[str, set[str]] = {"repo": set(), "global": set()}

        for score, entry, eff_conf in ranked:
            if len(selected) >= limit:
                break
            cost = entry.token_cost()
            if selected and (used_tokens + cost) > max_tokens:
                continue
            used_tokens += cost
            touched_by_scope[entry.scope].add(entry.id)
            selected.append(
                {
                    "score": score,
                    "effective_confidence": eff_conf,
                    "estimated_tokens": cost,
                    "entry": entry.to_dict(),
                }
            )

        # Reinforce recalled entries (updates last_accessed_at and times_recalled)
        if record_access and selected:
            now_iso = utc_now_iso()
            for sc, ids in touched_by_scope.items():
                if not ids:
                    continue
                all_sc = self.store.load_entries(scope=sc)
                changed = False
                for e in all_sc:
                    if e.id in ids:
                        e.times_recalled += 1
                        e.last_accessed_at = now_iso
                        changed = True
                if changed:
                    self.store.save_entries(all_sc, scope=sc)

        return selected
