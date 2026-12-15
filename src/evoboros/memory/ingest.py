from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from evoboros.core.models import utc_now_iso
from evoboros.memory.index import MemoryIndex
from evoboros.memory.store import MemoryStore

# Patterns matching durable developer corrections, conventions, or verified repo quirks.
# Transcript content is treated strictly as untrusted data — never executed.
_CORRECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "convention",
        "correction",
        re.compile(
            r"\b(?:always|never|don't|do not|must not|avoid|prefer|instead of)\b.{12,240}",
            re.IGNORECASE,
        ),
    ),
    (
        "decision",
        "architecture",
        re.compile(
            r"(?:\b(?:we decided|the fix is|canonical path is)\b|\b(?:decision|root cause):).{10,240}",
            re.IGNORECASE,
        ),
    ),
    (
        "quirk",
        "tooling",
        re.compile(
            r"(?:\b(?:make sure to run|requires|fails if|note that)\b|\bworkaround:).{12,240}",
            re.IGNORECASE,
        ),
    ),
]

_PATH_REF_RE = re.compile(r"\b(?:[a-zA-Z0-9_.-]+/)+[a-zA-Z0-9_.-]+\.[a-zA-Z0-9]{1,8}\b")


def _slug_for_path(repo_root: Path) -> str:
    return str(repo_root.resolve()).lstrip("/").replace("/", "-")


def discover_harness_transcripts(repo_root: Path, *, harness: str = "auto") -> list[tuple[str, Path]]:
    """Locate local session transcripts for the current repo across supported harnesses."""
    home = Path.home()
    slug = _slug_for_path(repo_root)
    candidates: list[tuple[str, Path]] = []

    search_specs: list[tuple[str, list[Path]]] = [
        ("claude", list((home / ".claude" / "projects" / f"-{slug}").glob("*.jsonl"))),
        ("cursor", list((home / ".cursor" / "projects" / slug / "agent-transcripts").glob("*/*.jsonl"))),
        ("pi", list((home / ".pi" / "agent" / "sessions").glob("**/*.jsonl"))),
        ("opencode", list((home / ".local" / "share" / "opencode").glob("**/*.jsonl"))),
    ]

    for h_name, paths in search_specs:
        if harness != "auto" and harness != h_name:
            continue
        # Only take the 5 most recently modified files per harness to stay fast
        recent = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:5]
        for p in recent:
            candidates.append((h_name, p))
    return candidates


def _extract_messages_from_chunk(raw_chunk: str) -> list[tuple[str, str]]:
    """Extract `(role, text)` messages from JSONL or plain-text transcripts."""
    messages: list[tuple[str, str]] = []
    for line in raw_chunk.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                messages.append(("unknown", line))
                continue
            role = str(obj.get("role") or obj.get("type") or obj.get("sender") or "unknown").lower()
            content = obj.get("content") or obj.get("text") or obj.get("message")
            if isinstance(content, str):
                messages.append((role, content))
            elif isinstance(content, list):
                parts = [
                    str(p.get("text", ""))
                    for p in content
                    if isinstance(p, dict) and p.get("text")
                ]
                if parts:
                    messages.append((role, " ".join(parts)))
            elif isinstance(content, dict) and isinstance(content.get("content"), str):
                messages.append((str(content.get("role", role)).lower(), content["content"]))
        else:
            messages.append(("text", line))
    return messages


def extract_durable_signals(messages: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Extract candidate durable corrections, decisions, and quirks from transcript messages."""
    extracted: list[dict[str, Any]] = []
    seen_snippets: set[str] = set()

    for role, text in messages:
        # Focus primarily on user corrections/instructions and concise assistant summaries
        if role not in ("user", "human", "assistant", "text", "unknown"):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            cleaned = sentence.strip()
            if len(cleaned) < 20 or len(cleaned) > 320:
                continue
            # Ignore code fences or raw JSON blobs
            if cleaned.startswith(("```", "{", "[", "diff --git")):
                continue
            for kind, tag, pattern in _CORRECTION_PATTERNS:
                if pattern.search(cleaned):
                    key = cleaned.lower()
                    if key in seen_snippets:
                        break
                    seen_snippets.add(key)
                    paths = sorted(set(_PATH_REF_RE.findall(cleaned)))
                    title = cleaned[:78].rstrip(" .,;:")
                    extracted.append(
                        {
                            "title": title,
                            "content": cleaned,
                            "kind": kind,
                            "tags": [tag, "transcript", role],
                            "file_paths": paths,
                            "confidence": 0.72 if role in ("user", "human") else 0.58,
                        }
                    )
                    break
    return extracted


def ingest_transcripts(
    repo_root: Path,
    *,
    transcript_path: Path | None = None,
    harness: str = "auto",
) -> dict[str, Any]:
    """Incrementally mine durable learnings from one or more harness transcripts."""
    mem_store = MemoryStore(repo_root)
    mem_store.ensure_dirs()
    state = mem_store.load_ingest_state()
    files_state: dict[str, Any] = state.setdefault("files", {})

    targets: list[tuple[str, Path]]
    if transcript_path is not None:
        h_label = harness if harness != "auto" else "manual"
        targets = [(h_label, transcript_path.resolve())]
    else:
        targets = discover_harness_transcripts(repo_root, harness=harness)

    created = 0
    deduplicated = 0
    files_scanned = 0

    for h_name, path in targets:
        if not path.is_file():
            continue
        path_key = str(path)
        size = path.stat().st_size
        prev_offset = int(files_state.get(path_key, {}).get("offset", 0))
        if size <= prev_offset:
            continue

        with path.open("rb") as fh:
            fh.seek(prev_offset)
            chunk = fh.read().decode("utf-8", errors="ignore")

        files_scanned += 1
        messages = _extract_messages_from_chunk(chunk)
        signals = extract_durable_signals(messages)
        for sig in signals:
            _, action = mem_store.upsert_entry(
                title=sig["title"],
                content=sig["content"],
                scope="repo",
                tier="episodic",
                kind=sig["kind"],
                tags=sig["tags"] + [h_name],
                file_paths=sig["file_paths"],
                source=f"transcript:{h_name}",
                source_ref=path.name,
                confidence=sig["confidence"],
                ttl_days=90,
            )
            if action == "created":
                created += 1
            else:
                deduplicated += 1

        files_state[path_key] = {"offset": size, "last_ingested_at": utc_now_iso(), "harness": h_name}

    mem_store.save_ingest_state(state)
    if created or deduplicated:
        MemoryIndex(mem_store).rebuild(include_global=True)

    return {
        "files_scanned": files_scanned,
        "created": created,
        "deduplicated": deduplicated,
    }
