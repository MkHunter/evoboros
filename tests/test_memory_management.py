from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from evoboros.cli import main
from evoboros.core.models import TaskTrace
from evoboros.core.store import EvoborosStore
from evoboros.evolve.proposer import build_proposer_prompt
from evoboros.memory.index import MemoryIndex, effective_confidence
from evoboros.memory.ingest import ingest_transcripts
from evoboros.memory.lifecycle import build_recall_capsule, compact_memory, promote_memory
from evoboros.memory.models import WorkingCapsule
from evoboros.memory.store import MemoryStore


def test_upsert_deduplication_and_fts5_hybrid_search(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("EVOBOROS_HOME", str(tmp_path / "global_home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    store = MemoryStore(repo)

    e1, op1 = store.upsert_entry(
        title="Run pytest via uv",
        content="Always run tests via uv run pytest so the project virtualenv is active.",
        tags=["python", "pytest"],
        file_paths=["src/evoboros/cli.py"],
        confidence=0.75,
    )
    assert op1 == "created"

    # Exact/near duplicate should merge and boost confidence
    e2, op2 = store.upsert_entry(
        title="Run pytest via uv",
        content="Always run tests via uv run pytest so the project virtualenv is active.",
        tags=["testing"],
        file_paths=["tests/"],
        confidence=0.75,
    )
    assert op2 == "deduplicated"
    assert e2.id == e1.id
    assert e2.confidence > 0.75
    assert "testing" in e2.tags
    assert "tests/" in e2.file_paths

    # Add a second unrelated entry + a global entry
    store.upsert_entry(
        title="Frontend CSS grid layout",
        content="Use CSS grid for responsive dashboard cards.",
        tags=["css"],
        file_paths=["web/styles.css"],
    )
    store.upsert_entry(
        title="Global pytest timeout tip",
        content="Use strict timeouts on subprocess pytest checks to prevent CI hangs.",
        scope="global",
        tags=["pytest"],
    )

    index = MemoryIndex(store)
    assert index.fts5_supported is True
    hits = index.search("pytest virtualenv", file_paths=["src/evoboros/cli.py"], limit=5, max_tokens=1500)
    assert len(hits) >= 1
    assert hits[0]["entry"]["id"] == e1.id

    # Verify access reinforcement incremented times_recalled
    reloaded, _ = store.find_by_id(e1.id)
    assert reloaded is not None and reloaded.times_recalled == 1

    # Verify strict token budget caps returned entries
    tight = index.search("pytest", limit=5, max_tokens=20)
    assert len(tight) == 1


def test_decay_compaction_and_raw_log_compression(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("EVOBOROS_HOME", str(tmp_path / "global_home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    mem_store = MemoryStore(repo)
    core_store = EvoborosStore(repo)
    core_store.ensure_initialized()

    # Create one expired working memory and one durable semantic memory
    old_ts = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat().replace("+00:00", "Z")
    stale, _ = mem_store.upsert_entry(
        title="Temp debugging note",
        content="Investigating flaky port 8080 bind.",
        tier="working",
        ttl_days=14,
        confidence=0.5,
    )
    stale.last_accessed_at = old_ts
    mem_store.update_entry(stale)
    assert effective_confidence(stale) == 0.0

    fresh, _ = mem_store.upsert_entry(
        title="Keep rubric checks strict",
        content="Never weaken Harvey-LAB binary rubric checks.",
        tier="procedural",
        confidence=0.95,
    )

    # Seed 5 raw trace logs and compact with max_raw_logs=2
    for i in range(5):
        (core_store.raw_traces_dir / f"tr-{i}.log").write_text(f"log {i}\n", encoding="utf-8")

    dry = compact_memory(repo, max_raw_logs=2, dry_run=True)
    assert dry["archived_memory_count"] == 1
    assert dry["compressed_raw_logs"] == 3
    assert len(list(core_store.raw_traces_dir.glob("*.log"))) == 5  # untouched

    real = compact_memory(repo, max_raw_logs=2, dry_run=False)
    assert real["archived_memory_count"] == 1
    assert real["active_remaining"]["repo"] == 1
    assert real["compressed_raw_logs"] == 3
    assert len(list(core_store.raw_traces_dir.glob("*.log"))) == 2
    assert real["raw_archive_path"] is not None
    assert (repo / real["raw_archive_path"]).exists()
    assert mem_store.repo_archive_file.exists()
    assert mem_store.load_entries(scope="repo", status="active")[0].id == fresh.id


def test_promote_to_global_and_structure_resolves_mistake(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("EVOBOROS_HOME", str(tmp_path / "global_home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    core_store = EvoborosStore(repo)
    core_store.ensure_initialized()
    core_store.append_trace(
        TaskTrace(
            trace_id="tr-m1",
            task_id="t1",
            generation_id="gen-0000",
            harness="mock",
            model="m1",
            started_at="2026-12-14T00:00:00Z",
            finished_at="2026-12-14T00:01:00Z",
            duration_s=10.0,
            exit_status=1,
            error_signatures=["missing_uv_run"],
        )
    )

    mem_store = MemoryStore(repo)
    entry, _ = mem_store.upsert_entry(
        title="Always prefix pytest with uv run",
        content="Use uv run pytest instead of bare pytest.",
        tags=["python"],
        file_paths=["pyproject.toml"],
    )

    res = promote_memory(
        repo,
        entry.id,
        to_global=True,
        to_structure_ref=".evoboros/scripts/verify.sh",
        resolve_mistake_class="missing_uv_run",
    )
    assert any(a.startswith("promoted_to_global") for a in res["actions"])
    assert "promoted_to_structure" in res["actions"]
    assert "resolved_mistake_class:missing_uv_run" in res["actions"]

    global_entries = mem_store.load_entries(scope="global")
    assert len(global_entries) == 1
    assert global_entries[0].file_paths == []  # repo-specific paths stripped

    classes = core_store.load_mistake_classes()
    assert classes["missing_uv_run"]["resolved_by"] == ".evoboros/scripts/verify.sh"


def test_incremental_transcript_ingest_and_proposer_injection(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("EVOBOROS_HOME", str(tmp_path / "global_home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    EvoborosStore(repo).ensure_initialized()

    transcript = tmp_path / "session.jsonl"
    transcript.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "role": "user",
                        "content": "Never edit generated files directly; always update src/evoboros/adapt/scaffold.py instead.",
                    }
                ),
                json.dumps(
                    {
                        "role": "assistant",
                        "content": "Decision: canonical skills live in .agents/skills/ and sync via symlinks.",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    r1 = ingest_transcripts(repo, transcript_path=transcript, harness="claude")
    assert r1["files_scanned"] == 1
    assert r1["created"] >= 2

    # Second run with no new bytes must be a strict no-op (incremental offset tracking)
    r2 = ingest_transcripts(repo, transcript_path=transcript, harness="claude")
    assert r2["files_scanned"] == 0
    assert r2["created"] == 0

    # Working capsule + recall capsule + proposer prompt injection
    mem_store = MemoryStore(repo)
    mem_store.save_working_capsule(
        WorkingCapsule(session_id="s1", goal="Harden scaffold generator", next_step="Run pytest")
    )
    capsule = build_recall_capsule(repo, task="scaffold.py generated files", max_tokens=1000)
    assert capsule["working_capsule"]["goal"] == "Harden scaffold generator"
    assert len(capsule["memories"]) >= 1

    prompt = build_proposer_prompt(repo, "scaffold.py mistake class")
    assert "Retrieved Relevant Memories" in prompt
    assert "scaffold.py" in prompt


def test_memory_cli_e2e(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("EVOBOROS_HOME", str(tmp_path / "global_home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    r = str(repo)

    assert (
        main(
            [
                "--repo",
                r,
                "memory",
                "add",
                "--title",
                "Use strict rubrics",
                "--content",
                "Always enforce Harvey-LAB strict all-pass rubrics.",
                "--tags",
                "rubric,eval",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--repo",
                r,
                "memory",
                "working",
                "--goal",
                "Ship memory subsystem",
                "--next-step",
                "Verify CLI",
            ]
        )
        == 0
    )
    capsys.readouterr()  # flush prior stdout
    assert main(["--repo", r, "memory", "search", "Harvey-LAB", "--format", "agent"]) == 0
    out_search = json.loads(capsys.readouterr().out)
    assert out_search["count"] == 1

    assert main(["--repo", r, "memory", "recall", "--task", "rubric", "--format", "agent"]) == 0
    recall_json = json.loads(capsys.readouterr().out)
    assert recall_json["working_capsule"]["goal"] == "Ship memory subsystem"
    assert len(recall_json["memories"]) == 1

    assert main(["--repo", r, "memory", "list"]) == 0
    assert main(["--repo", r, "memory", "stats", "--format", "json"]) == 0
    assert main(["--repo", r, "memory", "compact", "--dry-run"]) == 0
    assert main(["--repo", r, "doctor"]) == 0
