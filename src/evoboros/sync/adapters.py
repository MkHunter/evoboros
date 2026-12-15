from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from typing import Any

TARGET_SKILL_DIRS: dict[str, Path] = {
    "claude": Path(".claude/skills"),
    "opencode": Path(".opencode/skills"),
    "pi": Path(".pi/skills"),
    "antigravity": Path(".agent/skills"),
    "cursor": Path(".cursor/skills"),
}

ARTIFICIAL_ANALYSIS_MCP: dict[str, Any] = {
    "type": "http",
    "url": "https://mcp.artificialanalysis.ai/mcp",
}


def _link_or_copy_skill(src_skill_dir: Path, dest_skill_dir: Path, *, force: bool = False) -> str:
    if dest_skill_dir.is_symlink():
        current_target = os.readlink(dest_skill_dir)
        expected_rel = os.path.relpath(src_skill_dir, start=dest_skill_dir.parent)
        if current_target == expected_rel:
            return "unchanged"
        dest_skill_dir.unlink()
    elif dest_skill_dir.exists():
        if not force:
            return "preserved_existing"
        shutil.rmtree(dest_skill_dir)

    dest_skill_dir.parent.mkdir(parents=True, exist_ok=True)
    rel_target = os.path.relpath(src_skill_dir, start=dest_skill_dir.parent)
    try:
        os.symlink(rel_target, dest_skill_dir, target_is_directory=True)
        return "symlinked"
    except OSError:
        shutil.copytree(src_skill_dir, dest_skill_dir)
        return "copied"


def _merge_mcp_json(path: Path, server_name: str, server_cfg: dict[str, Any], *, key: str = "mcpServers") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return "skipped_invalid_json"
    servers = data.setdefault(key, {})
    if server_name in servers:
        return "unchanged"
    servers[server_name] = server_cfg
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return "merged"


def sync_repo(
    repo_root: Path,
    *,
    targets: list[str] | None = None,
    force: bool = False,
    sync_mcp: bool = False,
) -> dict[str, Any]:
    """Project canonical `.agents/skills/` into target harnesses without clobbering existing custom skills."""
    root = repo_root.resolve()
    canonical_dir = root / ".agents" / "skills"
    if not canonical_dir.is_dir():
        return {"canonical_skills": [], "targets": {}, "mcp": {}}

    canonical_skills = [
        d for d in sorted(canonical_dir.iterdir()) if d.is_dir() and (d / "SKILL.md").exists()
    ]
    selected = targets or list(TARGET_SKILL_DIRS.keys())
    target_results: dict[str, dict[str, str]] = {}

    for target in selected:
        rel_dir = TARGET_SKILL_DIRS.get(target)
        if rel_dir is None:
            continue
        dest_root = root / rel_dir
        dest_root.mkdir(parents=True, exist_ok=True)
        per_skill: dict[str, str] = {}
        for skill_dir in canonical_skills:
            per_skill[skill_dir.name] = _link_or_copy_skill(
                skill_dir, dest_root / skill_dir.name, force=force
            )
        target_results[target] = per_skill

    # Ensure CLAUDE.md points to AGENTS.md if missing
    claude_md = root / "CLAUDE.md"
    if "claude" in selected and not claude_md.exists() and (root / "AGENTS.md").exists():
        claude_md.write_text(
            "Read `AGENTS.md` for canonical project instructions and `.agents/skills/` for modular workflows.\n",
            encoding="utf-8",
        )

    mcp_results: dict[str, str] = {}
    if sync_mcp:
        if "cursor" in selected:
            mcp_results[".cursor/mcp.json"] = _merge_mcp_json(
                root / ".cursor" / "mcp.json", "artificial-analysis", ARTIFICIAL_ANALYSIS_MCP
            )
        if "claude" in selected:
            mcp_results[".mcp.json"] = _merge_mcp_json(
                root / ".mcp.json", "artificial-analysis", ARTIFICIAL_ANALYSIS_MCP
            )
        if "opencode" in selected:
            mcp_results["opencode.json"] = _merge_mcp_json(
                root / "opencode.json", "artificial-analysis", ARTIFICIAL_ANALYSIS_MCP, key="mcp"
            )

    return {
        "canonical_skills": [s.name for s in canonical_skills],
        "targets": target_results,
        "mcp": mcp_results,
    }


def check_sync_health(repo_root: Path) -> dict[str, Any]:
    """Audit symlink/copy sync status across harness skill directories (`evoboros doctor`)."""
    root = repo_root.resolve()
    canonical_dir = root / ".agents" / "skills"
    canonical = (
        sorted(d.name for d in canonical_dir.iterdir() if d.is_dir() and (d / "SKILL.md").exists())
        if canonical_dir.is_dir()
        else []
    )
    status: dict[str, Any] = {}
    for target, rel_dir in TARGET_SKILL_DIRS.items():
        tdir = root / rel_dir
        if not tdir.exists():
            status[target] = {"synced": False, "missing": canonical, "broken_links": []}
            continue
        missing = [s for s in canonical if not (tdir / s / "SKILL.md").exists()]
        broken = [
            p.name
            for p in tdir.iterdir()
            if p.is_symlink() and not p.exists()
        ]
        status[target] = {
            "synced": len(missing) == 0 and len(broken) == 0,
            "missing": missing,
            "broken_links": broken,
        }
    return {"canonical_count": len(canonical), "targets": status}
