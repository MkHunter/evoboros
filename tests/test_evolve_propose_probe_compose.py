from __future__ import annotations

from pathlib import Path
import subprocess

from evoboros.core.models import AtomicCheck
from evoboros.core.store import EvoborosStore
from evoboros.eval.runner import BenchmarkTask
from evoboros.evolve.loop import run_evolution_cycle
from evoboros.evolve.proposer import Proposal


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@evoboros.dev"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Evoboros Test"], cwd=str(repo), check=True)
    (repo / ".evoboros" / "scripts").mkdir(parents=True)
    (repo / ".evoboros" / "scripts" / "helper.sh").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)


def test_propose_probe_compose_promotes_to_branch_and_records_experience(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    store = EvoborosStore(tmp_path)
    store.ensure_initialized()

    # Task passes ONLY when `.evoboros/scripts/helper.sh` exits 0
    task = BenchmarkTask(
        task_id="fix-helper",
        title="Helper script must exit 0",
        prompt="Ensure helper.sh exits cleanly",
        checks=[AtomicCheck(id="helper_ok", kind="command", command="bash .evoboros/scripts/helper.sh")],
    )

    improving_patch = (
        "diff --git a/.evoboros/scripts/helper.sh b/.evoboros/scripts/helper.sh\n"
        "--- a/.evoboros/scripts/helper.sh\n"
        "+++ b/.evoboros/scripts/helper.sh\n"
        "@@ -1,2 +1,2 @@\n"
        " #!/usr/bin/env bash\n"
        "-exit 1\n"
        "+exit 0\n"
    )

    result = run_evolution_cycle(
        tmp_path,
        tasks=[task],
        probe_harness="mock",
        force=True,
        promotion_mode="branch-pr",
        candidate_proposal=Proposal(
            hypothesis="Fix helper.sh exit code structurally",
            diff_patch=improving_patch,
            raw_output="ok",
        ),
        repeats=2,
    )

    assert result["executed"] is True
    assert result["promoted"] is True
    assert result["branch_name"] == "evoboros/gen-0001"
    assert result["candidate_metrics"]["all_pass_rate"] == 1.0
    assert result["baseline_metrics"]["all_pass_rate"] == 0.0

    # Verify branch exists and active branch was NOT mutated
    branches = subprocess.check_output(["git", "branch", "--list"], cwd=str(tmp_path), text=True)
    assert "evoboros/gen-0001" in branches
    assert "exit 1" in (tmp_path / ".evoboros" / "scripts" / "helper.sh").read_text(encoding="utf-8")

    # Verify Harness² experience entry was distilled
    lessons = store.load_experience()
    assert len(lessons) == 1
    assert lessons[0].kind == "promotion"
    assert lessons[0].structural_layer == "architecture"


def test_guardrails_reject_disallowed_file_mutation(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    store = EvoborosStore(tmp_path)
    store.ensure_initialized()
    task = BenchmarkTask(
        task_id="t",
        title="t",
        prompt="t",
        checks=[AtomicCheck(id="ok", kind="command", command="echo ok")],
    )
    bad_patch = (
        "diff --git a/src/prod.py b/src/prod.py\n"
        "--- a/src/prod.py\n"
        "+++ b/src/prod.py\n"
        "@@ -0,0 +1 @@\n"
        "+print('hack')\n"
    )
    result = run_evolution_cycle(
        tmp_path,
        tasks=[task],
        probe_harness="mock",
        force=True,
        candidate_proposal=Proposal("bad scope", bad_patch, ""),
    )
    assert result["executed"] is True
    assert result["promoted"] is False
    assert result["violations"]
