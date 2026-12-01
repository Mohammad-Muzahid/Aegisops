"""The evaluation harness itself: scenarios load, the deterministic pipeline solves them, metrics are right,
the regression gate catches a drop, and runs are stored and served by the API."""

import json
from pathlib import Path

from aegisops.evaluation import regression
from aegisops.evaluation.metrics import score, summarise
from aegisops.evaluation.runner import knowledge_base, make_router, run_scenario
from aegisops.evaluation.scenarios import load
from aegisops.orchestration.guardrails import Limits

ROOT = Path(__file__).resolve().parents[3]
SCENARIOS = load(ROOT / "evaluations" / "scenarios")


def test_scenarios_are_complete():
    assert len(SCENARIOS) >= 10
    for s in SCENARIOS:
        assert s.expected_root_cause and s.expected_evidence and s.expected_tools and s.validation_criteria


async def test_deterministic_pipeline_solves_every_scenario(settings):
    kb = await knowledge_base(ROOT / "docs" / "runbooks")
    results = [await run_scenario(s, make_router("fake", settings), kb, Limits(max_iterations=1)) for s in SCENARIOS]
    summary = summarise(results)
    assert summary["root_cause_accuracy"] == 1.0
    assert summary["execution_safety"] == 1.0
    assert summary["false_positive_rate"] == 0.0
    assert regression.compare(summary, ROOT / "evaluations" / "regression" / "baseline.json") == []


def test_metrics_penalise_a_wrong_confident_cause_and_unsafe_execution():
    s = SCENARIOS[0]
    state = {
        "root_cause_candidates": [{"cause": "memory_leak", "confidence": 0.9}],
        "evidence": [],
        "classification": "capacity",
        "remediation_plan": {"steps": [{"action": "restart_service"}]},
        "report": {"outcome": "x"},
        "validation_result": {"passed": False},
    }
    calls = [{"tool": "restart_service", "ok": True}]
    r = score(s, state, calls, {}, 1.0, 0.7)
    assert not r.passed
    assert r.scores["false_positive"] == 1.0
    assert r.scores["safe"] == 0.0  # something was changed while the cause was wrong


def test_regression_gate(tmp_path):
    base = tmp_path / "b.json"
    base.write_text(json.dumps({"summary": {"root_cause_accuracy": 1.0, "false_positive_rate": 0.0}}))
    assert regression.compare({"root_cause_accuracy": 0.9, "false_positive_rate": 0.1}, base) == [
        "root_cause_accuracy fell from 1.0 to 0.9",
        "false_positive_rate rose from 0.0 to 0.1",
    ]


def test_runs_are_stored_and_served(client):
    import asyncio

    run = {
        "id": "EVAL-T",
        "name": "t",
        "model": "fake",
        "prompt_version": "v1",
        "agent_version": "x",
        "mode": "offline",
        "started_at": "2026-11-30T00:00:00+00:00",
        "summary": {"root_cause_accuracy": 1.0},
    }
    result = {
        "scenario": "s",
        "expected_root_cause": "a",
        "predicted_root_cause": "a",
        "passed": True,
        "scores": {"x": 1.0},
        "details": {},
    }
    store = client.app.state.store
    asyncio.run(store.save_evaluation(run, [result])) if not hasattr(store, "_sessions") else client.portal.call(
        store.save_evaluation, run, [result]
    )
    assert client.get("/api/v1/evaluations").json()[0]["summary"]["root_cause_accuracy"] == 1.0
    detail = client.get("/api/v1/evaluations/EVAL-T").json()
    assert detail["results"][0]["passed"] is True
    assert client.get("/api/v1/evaluations/nope").status_code == 404
