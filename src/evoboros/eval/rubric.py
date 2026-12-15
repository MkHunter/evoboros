from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any

from evoboros.core.models import AtomicCheck, RubricResult

_ZERO_TESTS_PATTERNS = (
    re.compile(r"collected\s+0\s+items", re.IGNORECASE),
    re.compile(r"no\s+tests\s+ran", re.IGNORECASE),
    re.compile(r"0\s+passing", re.IGNORECASE),
    re.compile(r"running\s+0\s+tests", re.IGNORECASE),
)

_NUMBER_RE = re.compile(r"(\d+(?:\.\d+)?)")


def load_rubric_checks(rubric_path: Path) -> list[AtomicCheck]:
    data = json.loads(rubric_path.read_text(encoding="utf-8"))
    raw_checks = data.get("checks", data if isinstance(data, list) else [])
    return [AtomicCheck.from_dict(item) for item in raw_checks]


def _run_command_check(check: AtomicCheck, workdir: Path) -> None:
    if not check.command:
        check.passed = False
        check.grounded = False
        check.grounding_note = "Command check missing command string."
        return
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            check.command,
            shell=True,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            timeout=check.timeout_s,
        )
        check.exit_code = proc.returncode
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    except subprocess.TimeoutExpired as exc:
        check.exit_code = 124
        combined = f"TIMEOUT after {check.timeout_s}s: {exc}"
    check.duration_s = round(time.monotonic() - t0, 3)
    check.output_excerpt = combined.strip()[:1200]

    # Grounding check: reject empty / zero-test runs when check looks like a test runner
    is_test_cmd = any(tok in check.command.lower() for tok in ("pytest", "vitest", "jest", "cargo test", "go test"))
    if is_test_cmd and any(pat.search(combined) for pat in _ZERO_TESTS_PATTERNS):
        check.grounded = False
        check.grounding_note = "Test runner executed 0 tests (ungrounded pass rejected)."
        check.passed = False
        return

    exit_ok = check.exit_code == check.expected_exit_code
    pattern_ok = True
    if check.pattern:
        matches = re.findall(check.pattern, combined, flags=re.MULTILINE)
        pattern_ok = len(matches) >= check.required_min_matches
        if matches and check.kpi_name:
            m = _NUMBER_RE.search(str(matches[0]))
            if m:
                check.kpi_value = float(m.group(1))
    check.passed = bool(exit_ok and pattern_ok and check.grounded)


def _run_file_exists_check(check: AtomicCheck, workdir: Path) -> None:
    if not check.path:
        check.passed = False
        check.grounded = False
        check.grounding_note = "file_exists check missing path."
        return
    target = workdir / check.path
    exists = target.exists()
    check.passed = exists
    check.grounded = True
    check.output_excerpt = f"{check.path}: {'exists' if exists else 'missing'}"


def _run_regex_match_check(check: AtomicCheck, workdir: Path) -> None:
    if not check.path or not check.pattern:
        check.passed = False
        check.grounded = False
        check.grounding_note = "regex_match check requires both path and pattern."
        return
    target = workdir / check.path
    if not target.exists():
        check.passed = False
        check.grounded = False
        check.grounding_note = f"Target file missing: {check.path}"
        return
    text = target.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(check.pattern, text, flags=re.MULTILINE)
    check.passed = len(matches) >= check.required_min_matches
    check.grounded = True
    check.output_excerpt = f"Matched {len(matches)} occurrence(s) of /{check.pattern}/ in {check.path}"


def _run_json_schema_check(check: AtomicCheck, workdir: Path) -> None:
    """Validate JSON parseability and required top-level keys (comma-separated in `pattern`)."""
    if not check.path:
        check.passed = False
        check.grounded = False
        check.grounding_note = "json_schema check missing path."
        return
    target = workdir / check.path
    if not target.exists():
        check.passed = False
        check.grounded = False
        check.grounding_note = f"JSON file missing: {check.path}"
        return
    try:
        parsed = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        check.passed = False
        check.output_excerpt = f"Invalid JSON: {exc}"
        return
    required_keys = [k.strip() for k in (check.pattern or "").split(",") if k.strip()]
    if required_keys and isinstance(parsed, dict):
        missing = [k for k in required_keys if k not in parsed]
        check.passed = len(missing) == 0
        check.output_excerpt = "OK" if check.passed else f"Missing JSON keys: {missing}"
    else:
        check.passed = True
        check.output_excerpt = "Valid JSON"


def _run_git_diff_nonempty_check(check: AtomicCheck, workdir: Path) -> None:
    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(workdir),
        capture_output=True,
        text=True,
    )
    output = proc.stdout.strip()
    check.exit_code = proc.returncode
    check.passed = proc.returncode == 0 and bool(output)
    check.grounded = proc.returncode == 0
    check.output_excerpt = output[:800] if output else "No working tree changes detected."


def evaluate_rubric(
    task_id: str,
    checks: list[AtomicCheck],
    workdir: Path,
    *,
    referenced_files: list[str] | None = None,
) -> RubricResult:
    """Evaluate atomic binary checks under Harvey-LAB strict all-pass & grounding rules."""
    evaluated: list[AtomicCheck] = []
    grounding_errors: list[str] = []
    extracted_kpis: dict[str, float] = {}

    if not checks:
        grounding_errors.append("Empty rubric: at least one atomic binary check is required.")

    for ref in referenced_files or []:
        if not (workdir / ref).exists():
            grounding_errors.append(f"Referenced artifact does not exist: {ref}")

    for raw_check in checks:
        chk = AtomicCheck.from_dict(raw_check.to_dict())
        kind = chk.kind.lower()
        if kind == "command":
            _run_command_check(chk, workdir)
        elif kind == "file_exists":
            _run_file_exists_check(chk, workdir)
        elif kind == "regex_match":
            _run_regex_match_check(chk, workdir)
        elif kind == "json_schema":
            _run_json_schema_check(chk, workdir)
        elif kind == "git_diff_nonempty":
            _run_git_diff_nonempty_check(chk, workdir)
        else:
            chk.passed = False
            chk.grounded = False
            chk.grounding_note = f"Unsupported check kind: {chk.kind}"

        if not chk.grounded:
            grounding_errors.append(f"{chk.id}: {chk.grounding_note or 'ungrounded'}")
        if chk.kpi_name and chk.kpi_value is not None:
            extracted_kpis[chk.kpi_name] = chk.kpi_value
        evaluated.append(chk)

    passed_count = sum(1 for c in evaluated if c.passed)
    pass_ratio = (passed_count / len(evaluated)) if evaluated else 0.0
    grounding_pass = len(grounding_errors) == 0
    all_pass = bool(evaluated) and passed_count == len(evaluated) and grounding_pass

    return RubricResult(
        task_id=task_id,
        all_pass=all_pass,
        grounding_pass=grounding_pass,
        checks=evaluated,
        pass_ratio=round(pass_ratio, 4),
        grounding_errors=grounding_errors,
        extracted_kpis=extracted_kpis,
    )
