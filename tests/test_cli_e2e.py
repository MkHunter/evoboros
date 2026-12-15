from __future__ import annotations

import json
from pathlib import Path
import subprocess

from evoboros.cli import main


def test_cli_end_to_end_workflow(tmp_path: Path, capsys) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(tmp_path), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ci@evoboros.dev"], cwd=str(tmp_path), check=True)
    subprocess.run(["git", "config", "user.name", "CI"], cwd=str(tmp_path), check=True)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "sample"\n', encoding="utf-8")
    (tmp_path / "benchmarks" / "tasks").mkdir(parents=True)
    (tmp_path / "benchmarks" / "tasks" / "t1.json").write_text(
        json.dumps(
            {
                "task_id": "t1",
                "title": "Echo check",
                "prompt": "Verify echo works",
                "checks": [{"id": "c1", "kind": "command", "command": "echo ok"}],
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=str(tmp_path), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(tmp_path), check=True, capture_output=True)

    r = str(tmp_path)
    assert main(["--repo", r, "setup", "--dry-run"]) == 0
    assert main(["--repo", r, "setup", "--hooks", "--mcp"]) == 0
    assert main(["--repo", r, "adapt"]) == 0
    assert main(["--repo", r, "sync"]) == 0
    assert main(["--repo", r, "record", "--task", "manual-1", "--duration", "45", "--passed", "--model", "m1"]) == 0
    assert main(["--repo", r, "eval", "--harness", "mock", "--model", "mock-fast"]) == 0
    assert main(["--repo", r, "models", "swap", "--harness", "mock", "--models", "mock-fast,mock-deep"]) == 0
    assert main(["--repo", r, "metrics", "--explain"]) == 0
    assert main(["--repo", r, "explain", "vth", "--format", "agent"]) == 0
    assert main(["--repo", r, "models", "recommend", "--role", "implementer"]) == 0

    dash = tmp_path / ".evoboros" / "reports" / "dashboard.html"
    assert main(["--repo", r, "report", "--html", str(dash)]) == 0
    assert dash.exists()

    assert main(["--repo", r, "doctor"]) == 0
    out = capsys.readouterr().out
    assert "Evoboros Doctor" in out
