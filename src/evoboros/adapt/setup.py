from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from evoboros.adapt.fingerprint import fingerprint_repo
from evoboros.adapt.scaffold import build_default_rubric, scaffold_repo_tooling
from evoboros.core.models import RepoProfile, utc_now_iso
from evoboros.core.store import EvoborosStore

EVOBOROS_BLOCK_START = "<!-- evoboros:start -->"
EVOBOROS_BLOCK_END = "<!-- evoboros:end -->"


@dataclass
class IntegrationPlan:
    """Non-destructive plan for integrating Evoboros into an existing repository."""

    repo_root: str
    repo_name: str
    created_at: str
    profile: RepoProfile
    detected_harnesses: list[str] = field(default_factory=list)
    sync_targets: list[str] = field(default_factory=list)
    preserved_files: list[str] = field(default_factory=list)
    preserved_skills: dict[str, list[str]] = field(default_factory=dict)
    mapped_kpis: list[dict[str, Any]] = field(default_factory=list)
    telemetry_hook_strategy: str = "git-post-commit"
    actions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["profile"] = self.profile.to_dict()
        return data


def _build_agents_block(profile: RepoProfile) -> str:
    return "\n".join(
        [
            EVOBOROS_BLOCK_START,
            "## Evoboros Harness Integration",
            "",
            f"- **Detected Stack**: {', '.join(profile.languages) or 'generic'} (`{profile.primary_surface}`)",
            "- **North Star Metric**: Verified Tasks per Hour (`VTH`) under strict binary all-pass verification.",
            "- **Verify changes**: `./.evoboros/scripts/verify.sh`",
            "- **Inspect metrics & ranges**: `evoboros metrics --explain` or `evoboros explain --format agent`",
            "- **Canonical Skills**: `.agents/skills/`",
            EVOBOROS_BLOCK_END,
        ]
    )


def merge_delimited_block(path: Path, block: str) -> str:
    """Insert or update a delimited Evoboros section without clobbering existing user prose."""
    if not path.exists():
        content = f"# Agent Instructions\n\n{block}\n"
        path.write_text(content, encoding="utf-8")
        return "created"

    existing = path.read_text(encoding="utf-8")
    if EVOBOROS_BLOCK_START in existing and EVOBOROS_BLOCK_END in existing:
        start_idx = existing.index(EVOBOROS_BLOCK_START)
        end_idx = existing.index(EVOBOROS_BLOCK_END) + len(EVOBOROS_BLOCK_END)
        updated = existing[:start_idx] + block + existing[end_idx:]
        path.write_text(updated, encoding="utf-8")
        return "updated_block"

    sep = "\n\n" if existing.strip() else ""
    path.write_text(existing.rstrip() + sep + block + "\n", encoding="utf-8")
    return "appended_block"


def build_integration_plan(repo_root: Path, *, targets: list[str] | None = None) -> IntegrationPlan:
    root = repo_root.resolve()
    profile = fingerprint_repo(root)
    rubric = build_default_rubric(profile)

    detected = [h.name for h in profile.existing_harnesses]
    supported_sync = {"claude", "opencode", "pi", "antigravity", "cursor"}
    if targets:
        sync_targets = [t for t in targets if t in supported_sync]
    else:
        sync_targets = [h for h in detected if h in supported_sync]
        if not sync_targets:
            sync_targets = ["claude", "opencode", "pi", "antigravity", "cursor"]

    preserved_files: list[str] = []
    for candidate in ("AGENTS.md", "CLAUDE.md", ".pre-commit-config.yaml", ".husky", "lefthook.yml"):
        if (root / candidate).exists():
            preserved_files.append(candidate)

    preserved_skills: dict[str, list[str]] = {}
    for h in profile.existing_harnesses:
        if h.existing_skills:
            preserved_skills[h.name] = list(h.existing_skills)

    hook_managers = profile.existing_tooling.get("hook_managers", [])
    if ".husky" in hook_managers:
        hook_strategy = "chain-onto-husky-and-harness-hooks"
    elif ".pre-commit-config.yaml" in hook_managers:
        hook_strategy = "chain-onto-pre-commit-and-harness-hooks"
    else:
        hook_strategy = "evoboros-git-and-harness-hooks"

    mapped_kpis = [
        {
            "check_id": c["id"],
            "kpi_name": c.get("kpi_name") or c["id"],
            "command": c.get("command"),
            "description": c.get("description", ""),
        }
        for c in rubric.get("checks", [])
    ]

    actions = [
        f"Initialize `.evoboros/` archive and save `.evoboros/profile.json` + `.evoboros/integration.json`",
        f"Generate strict all-pass rubric `.evoboros/rubrics/default.json` with {len(mapped_kpis)} mapped check(s)",
        f"Generate executable verifier `.evoboros/scripts/verify.sh` and `.agents/skills/verify-{profile.repo_name.lower()}/SKILL.md`",
        f"Preserve existing instructions and append delimited Evoboros block to `AGENTS.md`",
        f"Sync canonical skills non-destructively into targets: {', '.join(sync_targets)}",
    ]

    return IntegrationPlan(
        repo_root=str(root),
        repo_name=profile.repo_name,
        created_at=utc_now_iso(),
        profile=profile,
        detected_harnesses=detected,
        sync_targets=sync_targets,
        preserved_files=preserved_files,
        preserved_skills=preserved_skills,
        mapped_kpis=mapped_kpis,
        telemetry_hook_strategy=hook_strategy,
        actions=actions,
    )


def run_setup(
    repo_root: Path,
    *,
    dry_run: bool = False,
    install_hooks: bool = False,
    sync_mcp: bool = False,
    targets: list[str] | None = None,
    source_skills_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute existing-repository discovery and non-destructive integration."""
    from evoboros.sync.adapters import sync_repo
    from evoboros.sync.hooks import install_telemetry_hooks

    root = repo_root.resolve()
    plan = build_integration_plan(root, targets=targets)
    if dry_run:
        return {"dry_run": True, "applied": False, "plan": plan.to_dict()}

    # 1. Copy canonical Evoboros skills into `.agents/skills/` if bootstrapping an external repo
    installed_canonical_skills: list[str] = []
    if source_skills_dir is not None and source_skills_dir.resolve() != (root / ".agents" / "skills").resolve():
        dest_root = root / ".agents" / "skills"
        dest_root.mkdir(parents=True, exist_ok=True)
        for skill_dir in sorted(source_skills_dir.iterdir()):
            if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").exists():
                continue
            target_dir = dest_root / skill_dir.name
            if not target_dir.exists():
                target_dir.mkdir(parents=True, exist_ok=True)
                (target_dir / "SKILL.md").write_text(
                    (skill_dir / "SKILL.md").read_text(encoding="utf-8"), encoding="utf-8"
                )
                installed_canonical_skills.append(skill_dir.name)

    # 2. Scaffold profile, rubric, verify.sh, verify-<repo> skill
    scaffolded = scaffold_repo_tooling(root, plan.profile)

    # 3. Non-destructively merge delimited Evoboros section into AGENTS.md (and CLAUDE.md if present)
    agents_action = merge_delimited_block(root / "AGENTS.md", _build_agents_block(plan.profile))
    claude_action = None
    if (root / "CLAUDE.md").exists():
        claude_action = merge_delimited_block(
            root / "CLAUDE.md",
            "\n".join(
                [
                    EVOBOROS_BLOCK_START,
                    "See `AGENTS.md` and `.agents/skills/` for Evoboros verification and metrics workflows.",
                    EVOBOROS_BLOCK_END,
                ]
            ),
        )

    # 4. Sync to detected harnesses (preserving pre-existing skills)
    sync_report = sync_repo(root, targets=plan.sync_targets, sync_mcp=sync_mcp)

    # 5. Optional passive telemetry hooks
    hook_report: dict[str, Any] | None = None
    if install_hooks:
        hook_report = install_telemetry_hooks(root)

    # 6. Persist integration manifest
    store = EvoborosStore(root)
    manifest = {
        "plan": plan.to_dict(),
        "scaffolded": scaffolded,
        "installed_canonical_skills": installed_canonical_skills,
        "agents_md_action": agents_action,
        "claude_md_action": claude_action,
        "sync_report": sync_report,
        "hook_report": hook_report,
    }
    store.save_integration(manifest)
    return {"dry_run": False, "applied": True, **manifest}
