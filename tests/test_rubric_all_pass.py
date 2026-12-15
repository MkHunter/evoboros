from __future__ import annotations

from pathlib import Path

from evoboros.core.models import AtomicCheck
from evoboros.eval.rubric import evaluate_rubric


def test_strict_all_pass_fails_if_single_criterion_fails(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("evoboros ok\n", encoding="utf-8")
    checks = [
        AtomicCheck(id="exists", kind="file_exists", path="hello.txt"),
        AtomicCheck(id="regex", kind="regex_match", path="hello.txt", pattern="evoboros ok"),
        AtomicCheck(id="cmd_fail", kind="command", command="exit 1", expected_exit_code=0),
    ]
    res = evaluate_rubric("t-1", checks, tmp_path)
    assert res.all_pass is False
    assert res.grounding_pass is True
    assert round(res.pass_ratio, 4) == round(2 / 3, 4)


def test_grounding_rejects_zero_test_run(tmp_path: Path) -> None:
    checks = [
        AtomicCheck(
            id="fake_pytest",
            kind="command",
            command="python3 -c \"print('pytest collected 0 items')\"",
            expected_exit_code=0,
        )
    ]
    res = evaluate_rubric("t-2", checks, tmp_path)
    assert res.grounding_pass is False
    assert res.all_pass is False
    assert any("0 tests" in e for e in res.grounding_errors)


def test_grounding_rejects_missing_referenced_file(tmp_path: Path) -> None:
    checks = [AtomicCheck(id="cmd_ok", kind="command", command="echo ok")]
    res = evaluate_rubric("t-3", checks, tmp_path, referenced_files=["does_not_exist.py"])
    assert res.grounding_pass is False
    assert res.all_pass is False


def test_kpi_extraction_and_json_schema(tmp_path: Path) -> None:
    (tmp_path / "report.json").write_text('{"vth": 12.5, "status": "ok"}', encoding="utf-8")
    checks = [
        AtomicCheck(id="schema", kind="json_schema", path="report.json", pattern="vth,status"),
        AtomicCheck(
            id="cov",
            kind="command",
            command="echo 'TOTAL 94.5%'",
            pattern=r"TOTAL\s+(\d+(?:\.\d+)?)%",
            kpi_name="coverage_pct",
        ),
    ]
    res = evaluate_rubric("t-4", checks, tmp_path)
    assert res.all_pass is True
    assert res.grounding_pass is True
    assert res.extracted_kpis["coverage_pct"] == 94.5
