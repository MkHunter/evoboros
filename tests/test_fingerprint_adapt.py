from __future__ import annotations

import json
from pathlib import Path

from evoboros.adapt.fingerprint import fingerprint_repo
from evoboros.adapt.scaffold import scaffold_repo_tooling


def test_fingerprint_node_ts_next_repo(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "name": "demo-web",
                "dependencies": {"next": "15.0.0", "react": "19.0.0"},
                "scripts": {
                    "test": "vitest run",
                    "lint": "eslint .",
                    "typecheck": "tsc --noEmit",
                    "build": "next build",
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    wf_dir = tmp_path / ".github" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "release.yml").write_text("name: release\n# codecov coverage\n", encoding="utf-8")

    profile = fingerprint_repo(tmp_path)
    assert "typescript" in profile.languages
    assert "next" in profile.frameworks
    assert "pnpm" in profile.package_managers
    assert profile.primary_surface == "web"
    assert "pnpm test" in profile.test_commands
    assert "pnpm run typecheck" in profile.typecheck_commands
    assert ".github/workflows/release.yml" in profile.release_pipeline

    files = scaffold_repo_tooling(tmp_path, profile)
    assert (tmp_path / files["rubric"]).exists()
    assert (tmp_path / files["verify_script"]).exists()
    assert (tmp_path / files["verify_skill"]).exists()


def test_fingerprint_go_and_rust_repo(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")
    (tmp_path / "Cargo.toml").write_text("[package]\nname='demo'\n[[bin]]\nname='demo'\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text("test:\n\tgo test ./...\n", encoding="utf-8")

    profile = fingerprint_repo(tmp_path)
    assert "go" in profile.languages
    assert "rust" in profile.languages
    assert "go test ./..." in profile.test_commands
    assert "cargo test" in profile.test_commands
    assert "Makefile" in profile.existing_tooling.get("task_runners", [])
