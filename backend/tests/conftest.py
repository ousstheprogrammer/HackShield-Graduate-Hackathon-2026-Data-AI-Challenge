"""Shared fixtures + a recorder that writes reports/test_results.json after the run."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(REPO))

CASES: list[dict] = []
OUTCOMES: list[dict] = []


@pytest.fixture
def record_case():
    """record_case(case_id, scenario, expected, actual, passed, explanation)"""
    def _rec(case_id, scenario, expected, actual, passed, explanation=""):
        CASES.append({"test_case_id": case_id, "input_scenario": scenario, "expected_result": expected,
                      "actual_result": actual, "pass": bool(passed), "explanation": explanation})
    return _rec


@pytest.fixture(scope="session")
def ctx():
    from app.orchestrator import PipelineContext
    return PipelineContext.default()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    if rep.when == "call" or (rep.when == "setup" and rep.skipped):
        OUTCOMES.append({"test": item.nodeid.split("tests/")[-1], "outcome": rep.outcome})


def pytest_sessionfinish(session, exitstatus):
    if not OUTCOMES:
        return
    summary = {k: sum(1 for o in OUTCOMES if o["outcome"] == k) for k in ("passed", "failed", "skipped")}
    reports = REPO / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "test_results.json").write_text(json.dumps(
        {"summary": summary, "scenario_cases": CASES, "all_tests": OUTCOMES}, indent=2, ensure_ascii=False), encoding="utf-8")
