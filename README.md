<div align="center">

<img src="./assets/evoboros-icon.svg" alt="Evoboros Icon" width="112" height="112" />

# Evoboros

**Evolving Uroboros — a highly opinionated, harness-agnostic, self-evolving agent harness for software teams.**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-16a34a.svg)](#installation)
[![Zero Runtime Deps](https://img.shields.io/badge/dependencies-zero%20stdlib%20core-15803d.svg)](#architecture)
[![Agent Skills Standard](https://img.shields.io/badge/skills-.agents%2Fskills-22c55e.svg)](#harness-agnostic-sync)

</div>

---

Evoboros treats your coding harness—its skills, verification scripts, rubrics, and repo conventions—as **living software that evolves automatically** around frozen foundation models. It works across `pi`, `opencode`, `claude`, `antigravity`, `cursor`, and `codex` from a single canonical source of truth.

> [!IMPORTANT]
> **North Star Metric: Verified Tasks per Hour (`VTH`)**
> Speed without verification is rejected; verification without speed is penalized on the Pareto frontier. Every task is graded under strict **Harvey-LAB atomic binary all-pass verification** with grounding checks.

## Why Evoboros

- **Zero-Nozzle Self-Evolution**: Captures raw execution traces passively, detects recurring mistake classes ($\ge 2$ occurrences), throughput regressions, stack drift, or model swaps, and runs isolated `git worktree` **Propose → Probe → Compose** loops automatically.
- **Adapts to Your Existing Repo**: `evoboros setup` navigates your application stack, existing harnesses, CI/coverage/benchmark KPIs, and hook managers—mapping them into atomic binary rubrics without clobbering existing `AGENTS.md`, `CLAUDE.md`, custom skills, or hooks.
- **Harness-Agnostic by Construction**: Canonical skills live in `.agents/skills/` and sync cleanly to `.claude/skills/`, `.opencode/skills/`, `.pi/skills/`, `.agent/skills/`, and `.cursor/skills/`.
- **Model-Swap & Artificial Analysis Intelligence**: Combines live [Artificial Analysis](https://artificialanalysis.ai) benchmarks (hosted MCP or REST API v2) with empirical local swap runs so you can see how your harness behaves as new models release.
- **Three-Tier Agent Memory (SQLite FTS5 + Cross-Repo Transfer)**: Stores repo-local (`.evoboros/memory/`) and global (`~/.evoboros/memory/`) memories in diffable JSONL with BM25 FTS5 retrieval, file-path boosts, confidence decay, automated transcript ingestion, and strict token-budget caps (`--max-tokens`).
- **Concise Metric Explainers for Humans & Agents**: `evoboros explain` translates every metric and range (`HEALTHY` / `WATCH` / `ACTION`) into plain English or compact `--format agent` JSON.

## Installation

Evoboros has **zero third-party runtime dependencies** (Python 3.11+ standard library core).

```bash
# Run directly with uv from a local checkout
git clone https://github.com/MkHunter/evoboros.git
cd evoboros
uv sync --extra dev
uv run evoboros --help
```

Or install it as a global CLI tool with `uv` or `pipx` so you can run `evoboros setup` inside any repository:

```bash
uv tool install .
# or: pipx install .
```

## Quick Start

### 1. Integrate into an Existing Repository

Preview everything Evoboros detects (languages, frameworks, existing harnesses, custom skills, CI/coverage KPIs, `.husky`/`.pre-commit` tooling) before modifying any file:

```bash
cd /path/to/your-repo
evoboros setup --dry-run
```

Apply non-destructive integration (preserves all existing files and custom skills, appends a delimited block to `AGENTS.md`, maps discovered KPIs to `.evoboros/rubrics/default.json`, generates `.evoboros/scripts/verify.sh` and `.agents/skills/verify-<repo>/SKILL.md`, and syncs detected harnesses):

```bash
evoboros setup --hooks --mcp
evoboros doctor
```

> [!TIP]
> Starting a fresh repository instead? Run `evoboros init` to bootstrap `.evoboros/`, default verification tooling, and harness sync in one step.

### 2. Run Verified Work & Track Metrics Over Time

Wrap any verification or agent command to record an uncompressed Meta-Harness trace:

```bash
evoboros run --task feat-auth --harness claude --model claude-sonnet-4-6 -- ./.evoboros/scripts/verify.sh
```

Inspect longitudinal throughput, generation deltas, Pareto frontier, and model comparisons with inline health badges:

```bash
evoboros metrics --explain
evoboros report --html .evoboros/reports/dashboard.html
```

### 3. Understand Any Metric or Range Instantly

Neither developers nor agents have to memorize formulas or thresholds:

```bash
# Full concise cheat-sheet with live repo values overlaid
evoboros explain

# Deep dive on a single metric, bands, and structural levers
evoboros explain vth

# Grade any specific value on demand
evoboros explain --value all_pass_rate=0.72

# Compact structured JSON for low-token agent consumption
evoboros explain --format agent
```

### 4. Explore SOTA Models & Benchmark Model Swaps

Use Artificial Analysis benchmarks (via the official hosted MCP `https://mcp.artificialanalysis.ai/mcp` or `AA_API_KEY`) alongside empirical local swap runs:

```bash
# Optional: sync live leaderboard via API key (or connect MCP via `evoboros sync --mcp`)
AA_API_KEY=your_key evoboros models sync-aa

# Get weighted model recommendations per workflow role
# Roles: architect | implementer | verifier | router | proposer
evoboros models recommend --role implementer
evoboros models recommend --role router

# Benchmark how your actual harness performs when swapping models
evoboros models swap --harness claude --models claude-sonnet-4-6,claude-opus-4-6
```

### 5. Manage Three-Tier Agent Memory

Keep context tight across sessions and transfer durable lessons across repositories without bloating prompts:

```bash
# Recall a token-budgeted working brief (working capsule + ranked repo & global memories + open mistakes)
evoboros memory recall --task "refactor auth" --files src/auth.py --max-tokens 1500

# Hybrid SQLite FTS5 + file-path/tag search (use --format agent for compact JSON)
evoboros memory search "pytest virtualenv" --files src/evoboros/cli.py

# Save a deduplicated convention or cross-repo (--global) lesson
evoboros memory add --title "Use uv run pytest" --content "Always run tests via uv run pytest." --tags python,pytest

# Save a short-lived working capsule for session handoff
evoboros memory working --goal "Harden auth flow" --files "src/auth.py" --next-step "Add regression test"

# Incrementally mine learnings from Claude, Cursor, OpenCode, or Pi session transcripts
evoboros memory ingest

# Promote proven lessons to global ~/.evoboros/ or mark structurally enforced; compact decayed entries
evoboros memory promote <id> --to-global
evoboros memory promote <id> --to-structure tests/test_auth.py --resolve-mistake auth_timeout
evoboros memory compact
```

### 6. Let the Harness Evolve Itself

Check whether any autonomous trigger fired (recurring mistake class $\ge 2$, task cadence, throughput drop $> 15\%$, stack drift, or untested model swap) and run a **Propose → Probe → Compose** cycle in isolated `git worktree` sandboxes:

```bash
evoboros triggers
evoboros evolve --force
```

> [!NOTE]
> By default (`promotion_mode = "branch-pr"`), Pareto-improving harness mutations are committed to an isolated `evoboros/gen-NNNN` branch so your active working branch is never mutated unexpectedly. Pass `--promote auto-promote` to apply proven improvements directly.

## Architecture

```mermaid
flowchart TD
    Dev["Developer in pi / opencode / claude / antigravity / cursor"]
    Setup["evoboros setup / adapt (Stack, Harnesses, KPIs, Tooling)"]
    Skills["Canonical Skills (.agents/skills/) & AGENTS.md"]
    Sync["evoboros sync (Symlinks, Hooks, Artificial Analysis MCP)"]
    Store["Meta-Harness Archive (.evoboros/traces + generations + experience)"]
    Memory["Three-Tier Memory (JSONL + SQLite FTS5 + ~/.evoboros/ global)"]
    Triggers["Zero-Nozzle Trigger Detector"]
    Loop["Harness² Engine: Propose -> Probe (git worktree) -> Compose"]
    Rubric["Harvey-LAB Atomic Binary All-Pass Verifier"]
    Intel["Artificial Analysis + Local Model-Swap Matrix"]
    UX["evoboros metrics / explain / HTML Dashboard"]

    Dev --> Skills
    Skills --> Sync
    Sync --> Dev
    Setup --> Skills
    Setup --> Store
    Dev -->|"Passive hooks: telemetry & incremental transcript ingest"| Store
    Dev -->|"Token-budgeted recall & transcript ingest"| Memory
    Memory -->|"Top relevant repo + global memories"| Loop
    Store --> Triggers
    Triggers --> Loop
    Loop -->|"Agentic proposer reads raw logs & diffs"| Store
    Loop -->|"Interleaved A/B probes"| Rubric
    Rubric -->|"Strict All-Pass + VTH + Pareto check"| Loop
    Loop -->|"Promotes scripts/rubrics/skills + Experience"| Skills
    Loop -->|"Distills lessons & resolves mistake classes"| Memory
    Intel --> UX
    Store --> UX
```

### Three-Tier Memory Management

Evoboros separates durable human-readable truth from derived search indexes so memory stays portable, fast, and bounded:

| Tier / Store | Location | Role & Lifecycle |
| --- | --- | --- |
| **Working Capsules** | `.evoboros/memory/working/*.json` | Short-lived session handoff state (goal, active files, decisions, blockers, next step) |
| **Repo Episodic & Semantic** | `.evoboros/memory/entries.jsonl` | Auto-deduplicated conventions, decisions, evolution lessons, and incrementally ingested transcript signals |
| **Global Cross-Repo** | `~/.evoboros/memory/entries.jsonl` | Repo-agnostic lessons transferred across projects via `evoboros memory promote <id> --to-global` |
| **Hybrid Search Index** | `.evoboros/memory/index.sqlite3` | Rebuildable stdlib SQLite FTS5 (BM25) index combining text score, file-path/tag boosts, and decayed confidence under `--max-tokens` |

> [!TIP]
> Running `evoboros memory compact` archives decayed or TTL-expired entries to `archive.jsonl` and compresses old raw trace logs beyond the retention window into `.tar.gz`, keeping recent traces uncompressed for Meta-Harness debugging while preventing unbounded growth.

### Structural Fix Hierarchy

When a failure class repeats twice, Evoboros pushes fixes to the highest durable layer rather than bloating prompts:

1. **Architecture / Script / Tooling** (`.evoboros/scripts/`, deterministic helpers)
2. **Types / Schemas**
3. **Linter / Atomic Verification Rubric** (`.evoboros/rubrics/default.json` whose error names the fix)
4. **Regression Test** (`tdd`)
5. **Skill / `AGENTS.md` Prose** *(last resort, always subtracting stale text before adding)*

## Harness-Agnostic Sync

Canonical skills live in `.agents/skills/<name>/SKILL.md` following the Agent Skills open standard. `evoboros sync` projects them non-destructively (preserving any pre-existing custom skills):

| Harness | Skills Path | Config / MCP / Hooks | CLI Driver (`eval` / `evolve`) |
| --- | --- | --- | --- |
| **Claude Code** | `.claude/skills/` | `CLAUDE.md`, `.mcp.json`, `.claude/settings.json` | `claude -p --output-format json` |
| **OpenCode** | `.opencode/skills/` | `opencode.json` | `opencode run` |
| **Pi** | `.pi/skills/` | `.pi/` | `pi -p --mode json` |
| **Antigravity** | `.agent/skills/` & `.agents/skills/` | `AGENTS.md` | `agy` or `EVOBOROS_HARNESS_CMD` |
| **Cursor** | `.cursor/skills/` | `.cursor/mcp.json`, `.cursor/hooks.json` | Canonical sync + hooks |
| **Codex / Generic** | `.agents/skills/` | `AGENTS.md` | Canonical sync |

## Built-In Skills Catalog

Skills act as the conversational interface inside any harness—ask your agent *"how are my harness metrics trending?"*, *"recall my recent context on auth"*, *"recommend a SOTA model for planning"*, or *"set up evoboros in this repo"*:

| Category | Skills |
| --- | --- |
| **Evoboros Interface** | `evoboros-setup`, `evoboros-adapt`, `evoboros-evolve`, `evoboros-metrics`, `evoboros-models`, `evoboros-memory` |
| **Self-Improvement & Verification** | `correct`, `reflect`, `create-verification-skill`, `maintain-verification-skill`, `benchmark-checklist` |
| **Day-to-Day Engineering** | `architect`, `blast-radius`, `tdd`, `sharpen`, `recall`, `unslop`, `engineering-principles` |

## CLI Reference

| Command | Purpose |
| --- | --- |
| `evoboros setup [--dry-run] [--hooks] [--mcp]` | Discover stack, harnesses, KPIs & tooling and integrate non-destructively into an existing repo |
| `evoboros adapt` | Re-fingerprint repo and refresh `.evoboros/rubrics/default.json`, `verify.sh`, and `verify-<repo>` skill |
| `evoboros sync [--targets ...] [--hooks] [--mcp]` | Project `.agents/skills/` and optional hooks/MCP configs across harnesses |
| `evoboros run --task ID -- <cmd>` | Execute a command, run strict rubric verification, and append a raw trace |
| `evoboros eval [--harness mock\|claude\|opencode\|pi]` | Execute benchmark tasks in isolated `git worktree` sandboxes |
| `evoboros evolve [--force] [--promote branch-pr\|auto-promote]` | Run Harness² Propose → Probe → Compose evolution and distill Experience Library lessons |
| `evoboros metrics [--explain] [--format markdown\|json]` | Display VTH sparklines, generation lineage, Pareto frontier, and model-swap table |
| `evoboros explain [METRIC] [--value M=V] [--format agent]` | Concisely explain metrics, healthy/watch/action ranges, and structural levers |
| `evoboros memory add\|search\|recall\|working\|ingest\|compact\|promote\|list\|stats` | Manage three-tier repo + global memory with SQLite FTS5 search, decay, and transcript mining |
| `evoboros models list\|recommend\|swap\|sync-aa\|import-aa` | Explore Artificial Analysis rankings and benchmark model swaps locally |
| `evoboros report [--html PATH]` | Generate Markdown summary or single-file zero-dependency HTML dashboard |
| `evoboros doctor` | Audit installed harness CLIs, symlink health, FTS5 memory store, and rubric readiness |

## Research Foundations

| Source | Mechanism Built Into Evoboros |
| --- | --- |
| **Harness²** ([arXiv:2610.14224](https://arxiv.org/html/2610.14224v1)) | Two-level recursion: task-level contrastive **Propose → Probe → Compose** + persistent **Experience Library** (`.evoboros/experience/lessons.jsonl`) |
| **Meta-Harness** ([arXiv:2603.28052](https://arxiv.org/abs/2603.28052) · [site](https://yoonholee.com/meta-harness/)) | Uncompressed filesystem archive (`.evoboros/generations/`, raw logs) read directly by an agentic proposer + multi-objective **Pareto frontier** |
| **Mismanaged Geniuses Hypothesis** ([MGH](https://alexzhang13.github.io/blog/2026/mgh/)) | Progressive disclosure, tight context discipline, and deterministic scaffolding around frozen foundation models |
| **Harness Optimization** ([joelniklaus](https://huggingface.co/spaces/joelniklaus/harness-optimization#introduction)) | Automated outer-loop harness evolution with generation lineage and **cross-model transferability** scoring |
| **Harvey Legal Agent Benchmark** ([Harvey LAB](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark)) | Atomic binary pass/fail rubrics, **strict all-pass** grading, and grounding checks that reject zero-test or fabricated passes |
| **Cursor `pstack` & `artificial-analysis`** ([cursor/plugins](https://github.com/cursor/plugins/tree/main/pstack/skills)) | Curated structural engineering workflows ported to `.agents/skills/` + live Artificial Analysis model intelligence |

## Configuration (Optional)

Evoboros works out of the box with zero configuration. Override defaults in `.evoboros/config.toml` only when needed:

```toml
[evoboros]
promotion_mode = "branch-pr"      # "branch-pr" (safe staging branch) or "auto-promote"
cadence_tasks = 10                # trigger evolution check every N recorded tasks
mistake_class_threshold = 2       # trigger when any error signature repeats N times
throughput_regression_pct = 15.0  # trigger when rolling VTH drops > N% vs baseline
min_probe_repeats = 2             # interleaved A/B repeats per benchmark-checklist
```

Optional environment variables:
- `AA_API_KEY` — Artificial Analysis REST API v2 key for `evoboros models sync-aa` (optional if using the hosted MCP server).
- `EVOBOROS_HOME` — Override global cross-repo memory directory (defaults to `~/.evoboros`).
- `EVOBOROS_HARNESS_CMD` — Custom headless command template for the `antigravity` / generic driver (e.g. `my-agent --model "{model}" "{prompt}"`).
