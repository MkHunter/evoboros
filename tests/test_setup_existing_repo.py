from __future__ import annotations

import json
from pathlib import Path

from evoboros.adapt.setup import EVOBOROS_BLOCK_END, EVOBOROS_BLOCK_START, run_setup


def _seed_existing_repo(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "legacy-api"\ndependencies = ["fastapi"]\n'
        "[tool.pytest.ini_options]\ntestpaths = ['tests']\n"
        "[tool.coverage.report]\nfail_under = 85\n",
        encoding="utf-8",
    )
    (repo / "AGENTS.md").write_text("# Team Agent Rules\n\nAlways keep API backward compatible.\n", encoding="utf-8")
    (repo / "CLAUDE.md").write_text("# Team Claude Notes\n\nCustom claude rule.\n", encoding="utf-8")

    custom_skill = repo / ".cursor" / "skills" / "custom-deploy"
    custom_skill.mkdir(parents=True)
    (custom_skill / "SKILL.md").write_text("---\nname: custom-deploy\ndescription: Custom\n---\nKeep me!\n", encoding="utf-8")

    husky_dir = repo / ".husky"
    husky_dir.mkdir(parents=True)
    (husky_dir / "pre-commit").write_text("#!/bin/sh\necho husky\n", encoding="utf-8")

    (repo / "benchmarks").mkdir()
    (repo / "codecov.yml").write_text("coverage:\n  status: true\n", encoding="utf-8")


def test_setup_dry_run_makes_zero_edits(tmp_path: Path) -> None:
    _seed_existing_repo(tmp_path)
    before = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))

    res = run_setup(tmp_path, dry_run=True)
    after = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))

    assert res["dry_run"] is True
    assert res["applied"] is False
    assert before == after
    assert "cursor" in res["plan"]["detected_harnesses"]
    assert "custom-deploy" in res["plan"]["preserved_skills"]["cursor"]
    assert res["plan"]["telemetry_hook_strategy"] == "chain-onto-husky-and-harness-hooks"


def test_setup_applies_nondestructively_and_preserves_custom_files(tmp_path: Path) -> None:
    _seed_existing_repo(tmp_path)
    canonical_src = Path(__file__).resolve().parents[1] / ".agents" / "skills"

    res = run_setup(tmp_path, dry_run=False, source_skills_dir=canonical_src)
    assert res["applied"] is True
    assert (tmp_path / ".evoboros" / "integration.json").exists()
    assert (tmp_path / ".evoboros" / "rubrics" / "default.json").exists()

    # Original AGENTS.md & CLAUDE.md prose preserved + delimited block appended
    agents_txt = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "Always keep API backward compatible." in agents_txt
    assert EVOBOROS_BLOCK_START in agents_txt and EVOBOROS_BLOCK_END in agents_txt

    claude_txt = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Custom claude rule." in claude_txt
    assert EVOBOROS_BLOCK_START in claude_txt

    # Pre-existing custom skill untouched
    assert "Keep me!" in (tmp_path / ".cursor" / "skills" / "custom-deploy" / "SKILL.md").read_text(encoding="utf-8")

    # Discovered KPIs mapped into default rubric
    rubric = json.loads((tmp_path / ".evoboros" / "rubrics" / "default.json").read_text(encoding="utf-8"))
    check_ids = [c["id"] for c in rubric["checks"]]
    assert any("test" in cid for cid in check_ids)

    # Re-running setup is idempotent (does not duplicate AGENTS.md block)
    run_setup(tmp_path, dry_run=False, source_skills_dir=canonical_src)
    agents_again = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_again.count(EVOBOROS_BLOCK_START) == 1
