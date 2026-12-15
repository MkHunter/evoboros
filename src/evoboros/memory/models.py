from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import re
from typing import Any

from evoboros.core.models import utc_now_iso

VALID_TIERS = ("working", "episodic", "semantic", "procedural")
VALID_KINDS = ("lesson", "decision", "convention", "anti_pattern", "quirk", "reflection")
VALID_SCOPES = ("repo", "global")
VALID_STATUSES = ("active", "superseded", "archived", "promoted_to_structure")

_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z0-9_./-]+")


def normalize_text(text: str) -> str:
    return _WS_RE.sub(" ", text.strip().lower())


def content_fingerprint(title: str, content: str) -> str:
    norm = normalize_text(f"{title} {content}")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def token_set(text: str) -> set[str]:
    return {tok for tok in _WORD_RE.findall(text.lower()) if len(tok) >= 3}


def estimate_tokens(text: str) -> int:
    """Fast conservative token estimate (~4 chars/token) for context-window budgeting."""
    return max(1, (len(text) + 3) // 4)


@dataclass
class MemoryEntry:
    """Durable unit of agent memory stored in repo or global JSONL and indexed via SQLite FTS5."""

    id: str
    title: str
    content: str
    scope: str = "repo"  # repo | global
    tier: str = "semantic"  # working | episodic | semantic | procedural
    kind: str = "lesson"  # lesson | decision | convention | anti_pattern | quirk | reflection
    tags: list[str] = field(default_factory=list)
    file_paths: list[str] = field(default_factory=list)
    source: str = "manual"  # manual | evolve | experience | transcript:<harness>
    source_ref: str = ""
    structural_layer: str = "skill_prose"
    confidence: float = 0.75
    times_recalled: int = 0
    times_applied: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    last_accessed_at: str = field(default_factory=utc_now_iso)
    ttl_days: int | None = None
    status: str = "active"  # active | superseded | archived | promoted_to_structure
    promoted_ref: str | None = None
    content_hash: str = ""

    def __post_init__(self) -> None:
        if not self.content_hash:
            self.content_hash = content_fingerprint(self.title, self.content)
        self.confidence = max(0.0, min(1.0, float(self.confidence)))
        self.tags = sorted({t.strip().lower() for t in self.tags if t.strip()})
        self.file_paths = sorted({p.strip() for p in self.file_paths if p.strip()})

    def token_cost(self) -> int:
        blob = f"{self.title} {self.content} {' '.join(self.tags)} {' '.join(self.file_paths)}"
        return estimate_tokens(blob)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoryEntry:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class WorkingCapsule:
    """Short-lived working memory snapshot for rapid cross-session resumption."""

    session_id: str
    goal: str
    active_files: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    next_step: str = ""
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingCapsule:
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)
