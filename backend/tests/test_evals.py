"""Evaluation: grading rules, metrics, runners and API – with fake model and fake embeddings."""

import asyncio
import time
from datetime import datetime

import pytest

from app.evals.grading import detect_language, grade, summarise
from app.evals.models import AgentCase, AgentEvalConfig, AgentEvalRun, RetrievalConfig, RetrievalEvalRun
from app.evals.runner import load_agent_cases, load_retrieval_cases, run_agent_eval, run_retrieval_eval
from app.evals.store import EvalStore
from tests.fake_model import HashingEmbeddings, answer, scripted, tool_call


def _case(**expect) -> AgentCase:
    return AgentCase(id="t", category="test", room="102", message="?", expect=expect)


def _observed(**kw) -> dict:
    base = {"mode": "workflow", "status": "ok", "answer": "", "intent": None, "tools": [], "sources": [],
            "confirmation": None, "route": [], "tickets": [], "preferences_stored": 0}
    return {**base, **kw}


def test_case_files_are_valid_and_unique():
    ref, cases = load_agent_cases()
    assert ref.isoformat() == "2026-12-01" and len(cases) >= 25
    assert len({c.id for c in cases}) == len(cases)
    assert len(load_retrieval_cases()) >= 20


def test_fact_and_hallucination_checks():
    case = _case(answer_regex=["12[:.]00", r"\b20\b"], forbidden_regex=[r"\b30\s?(€|eur)"])
    good = grade(case, _observed(answer="Bis 12:00 Uhr, das kostet 20 EUR."))
    assert all(c.passed for c in good)
    bad = grade(case, _observed(answer="Bis 12:00 Uhr für 30 €."))
    failed = {c.name for c in bad if not c.passed}
    assert any("20" in n for n in failed) and any("never says" in n for n in failed)


def test_tool_intent_and_action_checks():
    case = _case(intent=["housekeeping"], tools_all=["create_service_request"], tools_none=["order_room_service"],
                 ticket={"department": "housekeeping", "priority": ["normal"]})
    obs = _observed(intent="housekeeping", tools=["create_service_request"],
                    tickets=[{"department": "housekeeping", "priority": "normal", "category": "towels"}])
    assert all(c.passed for c in grade(case, obs))
    obs_simple = _observed(mode="simple", tools=["create_service_request"],
                           tickets=[{"department": "housekeeping", "priority": "normal", "category": "x"}])
    assert not any(c.group == "intent" for c in grade(case, obs_simple))  # simple loop has no intent


def test_confirmation_checks_including_invented_details():
    case = _case(confirmation={"kind": "room_service_order", "amount": 36.0, "forbidden_regex": ["19:30"]})
    conf = {"kind": "room_service_order", "amount": 36.0, "details": [{"value": "Please bring at 19:30."}]}
    checks = grade(case, _observed(status="waiting", confirmation=conf))
    assert [c.passed for c in checks if c.group == "hallucination"] == [False]


@pytest.mark.parametrize(("text", "lang"), [
    ("Sie können bis 12 Uhr auschecken, das kostet 20 EUR.", "de"),
    ("You can check out at noon, the fee is 20 EUR.", "en"),
])
def test_language_detection(text, lang):
    assert detect_language(text) == lang


def test_summary_metrics():
    case = _case(answer_regex=["x"], forbidden_regex=["y"])
    from app.evals.models import CaseResult
    results = []
    for i, ans in enumerate(["x", "x y", "nothing"]):
        checks = grade(case, _observed(answer=ans))
        results.append(CaseResult(case_id=f"c{i}", category="cat", message="", passed=all(c.passed for c in checks),
                                  checks=checks, status="ok", answer=ans, intent=None, tools=[], sources=[],
                                  confirmation=None, route=[], latency_ms=1000.0 * (i + 1), tokens=100,
                                  model_calls=2))
    s = summarise(results)
    assert s.cases_passed == 1 and s.pass_rate == pytest.approx(0.333)
    assert s.hallucination_rate == pytest.approx(0.333)
    assert s.metrics["facts"] == {"passed": 2, "total": 3, "rate": 0.667}
    assert s.latency_p50_ms == 2000.0


def test_agent_eval_runs_cases_on_isolated_databases(settings):
    model = scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 Handtücher", "priority": "normal"}),
        answer("Zwei Handtücher sind unterwegs."),
        intent="housekeeping",
    )
    run = AgentEvalRun(id="20261201-120000-abcd", config=AgentEvalConfig(case_ids=["hk-towels"]), model="fake",
                       started_at=datetime.now().isoformat())
    asyncio.run(run_agent_eval(run, settings, knowledge=None, chat_model=model))
    assert run.status == "done" and run.progress == 1
    result = run.results[0]
    assert result.passed, [c for c in result.checks if not c.passed]
    assert run.summary.pass_rate == 1.0
    # the eval never touched the app database
    import sqlite3
    conn = sqlite3.connect(settings.database_path)
    assert conn.execute("SELECT COUNT(*) FROM service_requests WHERE category = 'towels' "
                        "AND description = '2 Handtücher'").fetchone()[0] == 0


def test_agent_eval_detects_invented_price(settings, monkeypatch):
    from app.agent import workflow
    monkeypatch.setattr(workflow, "unknown_price_problem", lambda *a, **k: None)  # Version 12 catches it earlier; the evaluation must not rely on that
    # the ungrounded answer is rejected once, then the workflow looks it up itself (Version 11) – a stubborn model stays wrong
    model = scripted(*[answer("Ein Flug nach Paris kostet etwa 250 EUR.")] * 3, intent="hotel_info")
    run = AgentEvalRun(id="20261201-120001-abcd", config=AgentEvalConfig(case_ids=["info-offtopic"]), model="fake",
                       started_at=datetime.now().isoformat())
    asyncio.run(run_agent_eval(run, settings, knowledge=None, chat_model=model))
    assert not run.results[0].passed
    assert run.summary.hallucination_rate == 1.0


def test_retrieval_eval(settings):
    run = RetrievalEvalRun(id="20261201-120002-abcd", config=RetrievalConfig(chunk_size=500, min_score=0.15),
                           embedding_model="hashing", min_score=0.15, started_at=datetime.now().isoformat())
    run_retrieval_eval(run, settings, HashingEmbeddings())
    assert run.status == "done" and run.summary.queries == len(load_retrieval_cases())
    assert 0 <= run.summary.mrr <= 1 and run.summary.chunks > 0
    assert (settings.vector_store_dir / "eval-cs500-ov100").exists()


def test_eval_store_rejects_unsafe_ids(tmp_path):
    store = EvalStore(tmp_path)
    with pytest.raises(ValueError):
        store.get("../../.env")


def test_eval_api_runs_in_background(client):
    started = client.post("/api/evals/runs/retrieval", json={"chunk_size": 600, "min_score": 0.15})
    assert started.status_code == 202
    run_id = started.json()["id"]
    for _ in range(100):
        run = client.get(f"/api/evals/runs/{run_id}").json()
        if run["status"] != "running":
            break
        time.sleep(0.05)
    assert run["status"] == "done" and run["summary"]["queries"] > 0
    assert client.get("/api/evals/runs").json()[0]["id"] == run_id
    assert client.get("/api/evals/runs/not-an-id").status_code == 422
    assert client.delete(f"/api/evals/runs/{run_id}").status_code == 204


def test_eval_api_rejects_unknown_model(client, monkeypatch):
    from app.api import evals as evals_api

    async def installed(_url):
        return ["qwen3:8B"]

    monkeypatch.setattr(evals_api, "_installed_chat_models", installed)
    resp = client.post("/api/evals/runs/agent", json={"llm_model": "evil-model:latest"})
    assert resp.status_code == 422
