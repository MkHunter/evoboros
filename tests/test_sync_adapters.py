from __future__ import annotations

import json
from pathlib import Path

from evoboros.sync.adapters import check_sync_health, sync_repo
from evoboros.sync.hooks import install_telemetry_hooks


def test_sync_projects_skills_and_preserves_custom_skills(tmp_path: Path) -> None:
    # Seed canonical skill
    s1 = tmp_path / ".agents" / "skills" / "evoboros-metrics"
    s1.mkdir(parents=True)
    (s1 / "SKILL.md").write_text("---\nname: evoboros-metrics\ndescription: metrics\n---\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")

    # Seed pre-existing custom skill with same name in `.cursor/skills`
    existing = tmp_path / ".cursor" / "skills" / "evoboros-metrics"
    existing.mkdir(parents=True)
    (existing / "SKILL.md").write_text("USER CUSTOM VERSION\n", encoding="utf-8")

    report = sync_repo(tmp_path, sync_mcp=True)
    assert report["targets"]["claude"]["evoboros-metrics"] in ("symlinked", "copied")
    assert report["targets"]["opencode"]["evoboros-metrics"] in ("symlinked", "copied")
    assert report["targets"]["pi"]["evoboros-metrics"] in ("symlinked", "copied")
    assert report["targets"]["antigravity"]["evoboros-metrics"] in ("symlinked", "copied")
    assert report["targets"]["cursor"]["evoboros-metrics"] == "preserved_existing"

    # Existing custom file untouched
    assert (existing / "SKILL.md").read_text(encoding="utf-8") == "USER CUSTOM VERSION\n"

    # MCP configs written
    mcp = json.loads((tmp_path / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
    assert mcp["mcpServers"]["artificial-analysis"]["url"] == "https://mcp.artificialanalysis.ai/mcp"

    # Doctor sync health reports healthy
    health = check_sync_health(tmp_path)
    assert health["canonical_count"] == 1
    assert all(t["synced"] for t in health["targets"].values())


def test_install_telemetry_hooks_nondestructive(tmp_path: Path) -> None:
    hooks_dir = tmp_path / ".git" / "hooks"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "post-commit").write_text("#!/bin/sh\necho user-hook\n", encoding="utf-8")
    (tmp_path / ".claude").mkdir()

    res = install_telemetry_hooks(tmp_path)
    assert res["installed"]["git:post-commit"] == "appended"
    assert res["installed"]["claude:Stop"] == "merged"

    hook_txt = (hooks_dir / "post-commit").read_text(encoding="utf-8")
    assert "echo user-hook" in hook_txt
    assert "evoboros triggers --quiet" in hook_txt
