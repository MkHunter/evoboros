from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any

from evoboros.core.models import DiscoveredKPI, ExistingHarnessInfo, RepoProfile


def _add_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _list_skill_names(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    names: list[str] = []
    for child in sorted(directory.iterdir()):
        if child.is_dir() and (child / "SKILL.md").exists():
            names.append(child.name)
    return names


def _detect_existing_harnesses(repo_root: Path) -> list[ExistingHarnessInfo]:
    specs: list[tuple[str, list[str], Path, list[str], list[str], str]] = [
        (
            "claude",
            ["CLAUDE.md", ".claude/settings.json", ".claude/settings.local.json"],
            repo_root / ".claude" / "skills",
            [".claude/hooks", ".claude/settings.json"],
            [".mcp.json", ".claude/mcp.json"],
            "claude",
        ),
        (
            "opencode",
            ["opencode.json", ".opencode/config.json"],
            repo_root / ".opencode" / "skills",
            [".opencode/hooks"],
            ["opencode.json"],
            "opencode",
        ),
        (
            "pi",
            [".pi/settings.json"],
            repo_root / ".pi" / "skills",
            [".pi/extensions"],
            [".pi/mcp.json"],
            "pi",
        ),
        (
            "antigravity",
            [".agent/rules", ".agent/workflows"],
            repo_root / ".agent" / "skills",
            [".agent/hooks"],
            [".agent/mcp.json"],
            "antigravity",
        ),
        (
            "cursor",
            [".cursor/rules", ".cursorrules"],
            repo_root / ".cursor" / "skills",
            [".cursor/hooks.json", ".cursor/hooks"],
            [".cursor/mcp.json"],
            "cursor",
        ),
        (
            "codex",
            ["AGENTS.md", ".codex/config.toml"],
            repo_root / ".agents" / "skills",
            [],
            [],
            "codex",
        ),
        (
            "copilot",
            [".github/copilot-instructions.md", ".github/instructions"],
            repo_root / ".github" / "skills",
            [],
            [],
            "gh",
        ),
    ]

    found: list[ExistingHarnessInfo] = []
    for name, cfg_rel, skill_dir, hook_rel, mcp_rel, binary in specs:
        configs = [p for p in cfg_rel if (repo_root / p).exists()]
        skills = _list_skill_names(skill_dir)
        hooks = [p for p in hook_rel if (repo_root / p).exists()]
        mcps = [p for p in mcp_rel if (repo_root / p).exists()]
        cli_ok = shutil.which(binary) is not None if name != "copilot" else False
        if configs or skills or hooks or mcps or cli_ok:
            found.append(
                ExistingHarnessInfo(
                    name=name,
                    config_paths=configs,
                    existing_skills=skills,
                    existing_hooks=hooks,
                    mcp_configs=mcps,
                    cli_installed=cli_ok,
                )
            )
    return found


def _detect_python(repo_root: Path, profile: RepoProfile) -> None:
    pyproject = repo_root / "pyproject.toml"
    req_txt = repo_root / "requirements.txt"
    setup_py = repo_root / "setup.py"
    if not (pyproject.exists() or req_txt.exists() or setup_py.exists()):
        return

    _add_unique(profile.languages, "python")
    uses_uv = (repo_root / "uv.lock").exists() or shutil.which("uv") is not None
    uses_poetry = (repo_root / "poetry.lock").exists()
    if uses_uv:
        _add_unique(profile.package_managers, "uv")
        runner = "uv run"
    elif uses_poetry:
        _add_unique(profile.package_managers, "poetry")
        runner = "poetry run"
    else:
        _add_unique(profile.package_managers, "pip")
        runner = "python3 -m"

    raw_text = ""
    data: dict[str, Any] = {}
    if pyproject.exists():
        raw_text = _read_text_safe(pyproject)
        try:
            data = tomllib.loads(raw_text)
        except tomllib.TOMLDecodeError:
            data = {}
        project = data.get("project", {})
        deps_blob = json.dumps(project.get("dependencies", [])) + json.dumps(
            project.get("optional-dependencies", {})
        )
        tool = data.get("tool", {})
        for fw in ("fastapi", "django", "flask", "typer", "click", "streamlit", "pydantic"):
            if fw in deps_blob.lower():
                _add_unique(profile.frameworks, fw)
        if project.get("scripts"):
            profile.primary_surface = "cli"
        elif any(fw in profile.frameworks for fw in ("fastapi", "django", "flask")):
            profile.primary_surface = "api"

        if "pytest" in tool or "pytest" in deps_blob.lower() or (repo_root / "tests").is_dir():
            cmd = f"{runner} pytest" if runner != "python3 -m" else "python3 -m pytest"
            _add_unique(profile.test_commands, cmd)
            profile.existing_kpis.append(
                DiscoveredKPI("pytest_suite", "test", "pyproject.toml", command=cmd)
            )
        if "ruff" in tool or "ruff" in deps_blob.lower() or (repo_root / "ruff.toml").exists():
            cmd = f"{runner} ruff check ." if runner != "python3 -m" else "ruff check ."
            _add_unique(profile.lint_commands, cmd)
            profile.existing_kpis.append(
                DiscoveredKPI("ruff_lint", "lint", "pyproject.toml", command=cmd)
            )
        if "mypy" in tool or "mypy" in deps_blob.lower():
            cmd = f"{runner} mypy ." if runner != "python3 -m" else "mypy ."
            _add_unique(profile.typecheck_commands, cmd)
            profile.existing_kpis.append(
                DiscoveredKPI("mypy_typecheck", "typecheck", "pyproject.toml", command=cmd)
            )
        if "coverage" in tool or "--cov" in raw_text:
            m = re.search(r"fail_under\s*=\s*(\d+(?:\.\d+)?)", raw_text)
            profile.existing_kpis.append(
                DiscoveredKPI(
                    "python_coverage",
                    "coverage",
                    "pyproject.toml",
                    command=f"{runner} pytest --cov" if runner != "python3 -m" else "python3 -m pytest --cov",
                    threshold=f">={m.group(1)}%" if m else None,
                )
            )
    elif (repo_root / "tests").is_dir():
        _add_unique(profile.test_commands, "python3 -m pytest")


def _detect_node(repo_root: Path, profile: RepoProfile) -> None:
    pkg_file = repo_root / "package.json"
    if not pkg_file.exists():
        return
    try:
        pkg = json.loads(_read_text_safe(pkg_file) or "{}")
    except json.JSONDecodeError:
        pkg = {}

    if (repo_root / "tsconfig.json").exists() or "typescript" in json.dumps(pkg).lower():
        _add_unique(profile.languages, "typescript")
    else:
        _add_unique(profile.languages, "javascript")

    if (repo_root / "bun.lockb").exists() or (repo_root / "bun.lock").exists():
        pm, run_prefix = "bun", "bun run"
    elif (repo_root / "pnpm-lock.yaml").exists():
        pm, run_prefix = "pnpm", "pnpm run"
    elif (repo_root / "yarn.lock").exists():
        pm, run_prefix = "yarn", "yarn"
    else:
        pm, run_prefix = "npm", "npm run"
    _add_unique(profile.package_managers, pm)

    all_deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    for fw in ("next", "react", "vue", "svelte", "vite", "express", "fastify", "hono", "nestjs"):
        if any(fw in dep.lower() for dep in all_deps):
            _add_unique(profile.frameworks, fw)

    if any(fw in profile.frameworks for fw in ("next", "react", "vue", "svelte", "vite")):
        profile.primary_surface = "web"
    elif any(fw in profile.frameworks for fw in ("express", "fastify", "hono", "nestjs")):
        profile.primary_surface = "api"
    elif pkg.get("bin"):
        profile.primary_surface = "cli"

    if pkg.get("workspaces") or (repo_root / "pnpm-workspace.yaml").exists() or (repo_root / "turbo.json").exists():
        profile.primary_surface = "monorepo"

    scripts = pkg.get("scripts", {})
    if isinstance(scripts, dict):
        if "test" in scripts and "no test specified" not in str(scripts["test"]).lower():
            cmd = f"{pm} test" if pm in ("npm", "pnpm", "yarn") else "bun test"
            _add_unique(profile.test_commands, cmd)
            profile.existing_kpis.append(DiscoveredKPI("js_tests", "test", "package.json", command=cmd))
        for key in ("lint", "check"):
            if key in scripts:
                cmd = f"{run_prefix} {key}"
                _add_unique(profile.lint_commands, cmd)
                profile.existing_kpis.append(DiscoveredKPI(f"js_{key}", "lint", "package.json", command=cmd))
        for key in ("typecheck", "type-check", "tsc"):
            if key in scripts:
                cmd = f"{run_prefix} {key}"
                _add_unique(profile.typecheck_commands, cmd)
                profile.existing_kpis.append(DiscoveredKPI("js_typecheck", "typecheck", "package.json", command=cmd))
        if "build" in scripts:
            cmd = f"{run_prefix} build"
            _add_unique(profile.build_commands, cmd)
            profile.existing_kpis.append(DiscoveredKPI("js_build", "build", "package.json", command=cmd))
        for key in ("bench", "benchmark", "eval"):
            if key in scripts:
                cmd = f"{run_prefix} {key}"
                profile.existing_kpis.append(DiscoveredKPI(f"js_{key}", "benchmark", "package.json", command=cmd))


def _detect_go_and_rust(repo_root: Path, profile: RepoProfile) -> None:
    if (repo_root / "go.mod").exists():
        _add_unique(profile.languages, "go")
        _add_unique(profile.package_managers, "go")
        _add_unique(profile.test_commands, "go test ./...")
        _add_unique(profile.build_commands, "go build ./...")
        profile.existing_kpis.append(DiscoveredKPI("go_test", "test", "go.mod", command="go test ./..."))
        if (repo_root / ".golangci.yml").exists() or (repo_root / ".golangci.yaml").exists():
            _add_unique(profile.lint_commands, "golangci-lint run")
            profile.existing_kpis.append(
                DiscoveredKPI("golangci_lint", "lint", ".golangci.yml", command="golangci-lint run")
            )
        if (repo_root / "cmd").is_dir():
            profile.primary_surface = "cli"

    if (repo_root / "Cargo.toml").exists():
        _add_unique(profile.languages, "rust")
        _add_unique(profile.package_managers, "cargo")
        _add_unique(profile.test_commands, "cargo test")
        _add_unique(profile.lint_commands, "cargo clippy --all-targets")
        _add_unique(profile.build_commands, "cargo build")
        profile.existing_kpis.append(DiscoveredKPI("cargo_test", "test", "Cargo.toml", command="cargo test"))
        profile.existing_kpis.append(
            DiscoveredKPI("cargo_clippy", "lint", "Cargo.toml", command="cargo clippy --all-targets")
        )
        cargo_txt = _read_text_safe(repo_root / "Cargo.toml")
        if "[[bin]]" in cargo_txt or (repo_root / "src" / "main.rs").exists():
            profile.primary_surface = "cli"


def _detect_ci_sops_kpis_tooling(repo_root: Path, profile: RepoProfile) -> None:
    # CI & release pipelines
    gh_workflows = repo_root / ".github" / "workflows"
    if gh_workflows.is_dir():
        for wf in sorted(gh_workflows.glob("*.y*ml")):
            rel = str(wf.relative_to(repo_root))
            _add_unique(profile.ci_workflows, rel)
            txt = _read_text_safe(wf).lower()
            if any(tok in rel.lower() or tok in txt for tok in ("release", "publish", "deploy")):
                _add_unique(profile.release_pipeline, rel)
            if "codecov" in txt or "coverage" in txt:
                profile.existing_kpis.append(
                    DiscoveredKPI(f"ci_coverage:{wf.stem}", "coverage", rel)
                )
    if (repo_root / ".gitlab-ci.yml").exists():
        _add_unique(profile.ci_workflows, ".gitlab-ci.yml")
    for rel_marker in (".changeset", "release-please-config.json", ".releaserc", ".releaserc.json", "Dockerfile"):
        if (repo_root / rel_marker).exists():
            _add_unique(profile.release_pipeline, rel_marker)

    # SOPs
    for sop in (
        "AGENTS.md",
        "CLAUDE.md",
        "CONTRIBUTING.md",
        ".github/pull_request_template.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".editorconfig",
        ".github/copilot-instructions.md",
    ):
        if (repo_root / sop).exists():
            _add_unique(profile.sops, sop)

    # Existing benchmarks / evals / SLO configs
    for bench_dir in ("benchmarks", "evals", "perf"):
        d = repo_root / bench_dir
        if d.is_dir():
            profile.existing_kpis.append(
                DiscoveredKPI(f"dir_{bench_dir}", "benchmark", bench_dir)
            )
    for kpi_file, kind in (
        ("codecov.yml", "coverage"),
        (".codecov.yml", "coverage"),
        ("lighthouserc.json", "slo"),
        (".lighthouserc.json", "slo"),
        ("bundlesize.config.json", "slo"),
    ):
        if (repo_root / kpi_file).exists():
            profile.existing_kpis.append(DiscoveredKPI(kpi_file, kind, kpi_file))

    # Existing dev tooling & hook managers
    hook_managers: list[str] = []
    for hm in (".pre-commit-config.yaml", ".husky", "lefthook.yml", ".lefthook.yml"):
        if (repo_root / hm).exists():
            hook_managers.append(hm)
    task_runners: list[str] = []
    for tr in ("Makefile", "Justfile", "Taskfile.yml", "nx.json", "turbo.json"):
        if (repo_root / tr).exists():
            task_runners.append(tr)
    containers: list[str] = []
    for ct in ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml"):
        if (repo_root / ct).exists():
            containers.append(ct)

    if hook_managers:
        profile.existing_tooling["hook_managers"] = hook_managers
    if task_runners:
        profile.existing_tooling["task_runners"] = task_runners
    if containers:
        profile.existing_tooling["containers"] = containers

    # Deduplicate KPIs by (name, source_file)
    seen_kpis: set[tuple[str, str]] = set()
    unique_kpis: list[DiscoveredKPI] = []
    for kpi in profile.existing_kpis:
        key = (kpi.name, kpi.source_file)
        if key not in seen_kpis:
            seen_kpis.add(key)
            unique_kpis.append(kpi)
    profile.existing_kpis = unique_kpis


def fingerprint_repo(repo_root: Path) -> RepoProfile:
    root = repo_root.resolve()
    profile = RepoProfile(repo_root=str(root), repo_name=root.name)

    _detect_python(root, profile)
    _detect_node(root, profile)
    _detect_go_and_rust(root, profile)
    _detect_ci_sops_kpis_tooling(root, profile)
    profile.existing_harnesses = _detect_existing_harnesses(root)

    # Stable hash excluding timestamp and absolute path
    hash_payload = {
        "languages": profile.languages,
        "frameworks": profile.frameworks,
        "package_managers": profile.package_managers,
        "test_commands": profile.test_commands,
        "lint_commands": profile.lint_commands,
        "typecheck_commands": profile.typecheck_commands,
        "build_commands": profile.build_commands,
        "ci_workflows": profile.ci_workflows,
        "release_pipeline": profile.release_pipeline,
        "primary_surface": profile.primary_surface,
        "kpis": [k.to_dict() for k in profile.existing_kpis],
    }
    profile.profile_hash = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return profile
