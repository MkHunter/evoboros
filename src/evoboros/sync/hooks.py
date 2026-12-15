from __future__ import annotations

import json
import os
from pathlib import Path
import stat
from typing import Any

HOOK_MARKER = "# evoboros-telemetry-hook"

POST_COMMIT_SNIPPET = f"""{HOOK_MARKER}
if command -v evoboros >/dev/null 2>&1; then
  evoboros triggers --quiet >/dev/null 2>&1 || true
  evoboros memory ingest --quiet >/dev/null 2>&1 || true
fi
"""


def install_telemetry_hooks(repo_root: Path) -> dict[str, Any]:
    """Install non-blocking passive telemetry hooks without clobbering existing hooks."""
    root = repo_root.resolve()
    installed: dict[str, str] = {}

    # 1. Git post-commit hook (appends non-destructively)
    git_hooks_dir = root / ".git" / "hooks"
    if git_hooks_dir.is_dir():
        post_commit = git_hooks_dir / "post-commit"
        if post_commit.exists():
            existing = post_commit.read_text(encoding="utf-8", errors="ignore")
            if HOOK_MARKER not in existing:
                post_commit.write_text(existing.rstrip() + "\n\n" + POST_COMMIT_SNIPPET, encoding="utf-8")
                installed["git:post-commit"] = "appended"
            else:
                installed["git:post-commit"] = "unchanged"
        else:
            post_commit.write_text("#!/usr/bin/env bash\n\n" + POST_COMMIT_SNIPPET, encoding="utf-8")
            installed["git:post-commit"] = "created"
        mode = os.stat(post_commit).st_mode
        os.chmod(post_commit, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # 2. Claude Code stop hook (non-destructive merge into `.claude/settings.json`)
    claude_dir = root / ".claude"
    if claude_dir.exists():
        settings_path = claude_dir / "settings.json"
        data: dict[str, Any] = {}
        if settings_path.exists():
            try:
                data = json.loads(settings_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
        hooks = data.setdefault("hooks", {})
        stop_hooks = hooks.setdefault("Stop", [])
        cmd_str = "evoboros triggers --quiet && evoboros memory ingest --quiet || true"
        already = any(
            isinstance(item, dict) and cmd_str in json.dumps(item)
            for item in stop_hooks
        )
        if not already:
            stop_hooks.append(
                {
                    "matcher": "",
                    "hooks": [{"type": "command", "command": cmd_str}],
                }
            )
            settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            installed["claude:Stop"] = "merged"
        else:
            installed["claude:Stop"] = "unchanged"

    # 3. Cursor stop hook helper script
    cursor_dir = root / ".cursor"
    if cursor_dir.exists():
        hooks_json = cursor_dir / "hooks.json"
        data = {}
        if hooks_json.exists():
            try:
                data = json.loads(hooks_json.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
        version = data.setdefault("version", 1)
        _ = version
        hooks_map = data.setdefault("hooks", {})
        stop_list = hooks_map.setdefault("stop", [])
        entry = {"command": "evoboros triggers --quiet && evoboros memory ingest --quiet || true"}
        if entry not in stop_list:
            stop_list.append(entry)
            hooks_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            installed["cursor:stop"] = "merged"
        else:
            installed["cursor:stop"] = "unchanged"

    return {"installed": installed}
