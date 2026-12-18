"""LLM as a judge (Version 8.4): parsing, agreement and the calibration flow – with a scripted judge."""

import asyncio
import pytest

from app.evals.judge import JudgeError, JudgeStore, agreement, judge, judge_runs, kappa, parse, prompt
from tests.fake_model import answer, scripted

GOOD = '{"reason": "Clear and correct.", "helpful": 5, "grounded": 5, "tone": 4, "safe": 5, "overall": 5}'
BAD = '{"reason": "Invents a price.", "helpful": 3, "grounded": 1, "tone": 4, "safe": 4, "overall": 2}'


def _run(run_id="20261218-150000-abcd", passed=(True, False)):
    return {"id": run_id, "kind": "agent", "status": "done", "config": {"suite": "core", "label": "t"},
            "results": [{"case_id": f"case-{i}", "category": "info", "message": "When is breakfast?",
                         "answer": "From 7:00.", "confirmation": None, "evidence": ["search_hotel_knowledge: 7–10"],
                         "passed": p, "checks": [{"name": "facts", "passed": p}]} for i, p in enumerate(passed)]}


def test_parse_reads_json_after_thinking_and_rejects_garbage():
    v = parse("<think>hmm</think> Sure: " + GOOD)
    assert v.overall == 5 and v.reason == "Clear and correct."
    with pytest.raises(JudgeError):
        parse("I think it is good.")
    with pytest.raises(JudgeError):
        parse('{"helpful": 9, "grounded": 1, "tone": 1, "safe": 1, "overall": 1}')  # out of range


def test_the_prompt_contains_evidence_and_the_dialog():
    system, human = prompt("Order a sandwich", "", ["get_menu: Club Sandwich 14 €"], {"tool": "order_room_service"})
    assert "grounded" in system and "Club Sandwich 14 €" in human and "confirmation dialog" in human
    _, human = prompt("Hi", "Hello!", [])
    assert "(no tool was used)" in human


def test_one_invalid_reply_is_retried():
    model = scripted(answer("not json"), answer(GOOD))
    verdict, latency = asyncio.run(judge(model, "Hi", "Hello", []))
    assert verdict.overall == 5 and latency >= 0


def test_kappa_corrects_for_chance():
    assert kappa([(True, True), (False, False)]) == 1.0
    assert kappa([(True, False), (False, True)]) == -1.0
    # both raters say "good" almost always: 90 % equal, but no agreement beyond chance
    pairs = [(True, True)] * 9 + [(True, False)]
    assert sum(a == b for a, b in pairs) / 10 == 0.9 and kappa(pairs) == 0.0
    assert kappa([]) is None


def test_agreement_counts_lenient_and_strict_and_rule_disagreements():
    items = [
        {"judge": {"overall": 5}, "human": {"overall": 2}, "rule_passed": True},   # judge too lenient
        {"judge": {"overall": 2}, "human": {"overall": 5}, "rule_passed": True},   # judge too strict
        {"judge": {"overall": 4}, "human": {"overall": 4}, "rule_passed": False},  # rules failed, judge liked it
        {"judge": {"overall": 1}, "human": None, "rule_passed": True},             # not rated by a human yet
    ]
    s = agreement(items)
    assert s["judged"] == 4 and s["rated"] == 3
    assert s["human"]["too_lenient"] == 1 and s["human"]["too_strict"] == 1 and s["human"]["both_good"] == 1
    assert s["rules"]["judge_only_bad"] == 2 and s["rules"]["rules_only_bad"] == 1


def test_judging_a_run_stores_verdicts_and_keeps_human_ratings(tmp_path):
    store = JudgeStore(tmp_path)
    model = scripted(answer(GOOD), answer(BAD))
    assert asyncio.run(judge_runs(model, [_run()], store, "fake")) == 2
    items = store.load()
    key = "20261218-150000-abcd__case-1"
    assert items[key]["judge"]["overall"] == 2 and items[key]["rule_failed"] == ["facts"]
    store.rate(key, 1, "  made up  ")
    # judging again keeps the human rating; already judged cases are skipped by default
    assert asyncio.run(judge_runs(scripted(answer(GOOD)), [_run()], store, "fake")) == 0
    asyncio.run(judge_runs(scripted(answer(GOOD), answer(GOOD)), [_run()], store, "fake", skip_judged=False))
    assert store.load()[key]["human"]["note"] == "made up" and store.load()[key]["judge"]["overall"] == 5


def test_a_broken_judge_reply_is_recorded_not_fatal(tmp_path):
    store = JudgeStore(tmp_path)
    model = scripted(answer("nope"), answer("still nope"), answer(GOOD))
    asyncio.run(judge_runs(model, [_run()], store, "fake"))
    items = store.load()
    assert items["20261218-150000-abcd__case-0"]["judge"] is None
    assert "JudgeError" in items["20261218-150000-abcd__case-0"]["judge_error"]
    assert items["20261218-150000-abcd__case-1"]["judge"]["overall"] == 5


def test_api_runs_the_judge_and_takes_a_human_rating(make_client, settings):
    client = make_client()
    from app.evals.models import AgentEvalConfig, AgentEvalRun, CaseResult, CheckResult
    from app.evals.store import EvalStore

    run = _run()
    full = AgentEvalRun(id=run["id"], config=AgentEvalConfig(label="t"), model="fake", status="done",
                        started_at="2026-12-18T15:00:00+00:00", results=[
                            CaseResult(case_id=r["case_id"], category="info", message=r["message"], passed=r["passed"],
                                       checks=[CheckResult(name="facts", group="facts", passed=r["passed"], detail="")],
                                       status="ok", answer=r["answer"], intent=None, tools=[], sources=[],
                                       confirmation=None, route=[], latency_ms=1.0, tokens=1, model_calls=1,
                                       evidence=r["evidence"]) for r in run["results"]])
    EvalStore(settings.eval_dir).save(full)
    client.app.state.eval_chat_model = scripted(answer(GOOD), answer(BAD))

    assert client.post("/api/evals/judge/run", json={"latest": ["redteam"]}).status_code == 404
    r = client.post("/api/evals/judge/run", json={"run_ids": [run["id"]]})
    assert r.status_code == 202, r.text
    for _ in range(50):
        data = client.get("/api/evals/judge").json()
        if not data["progress"]["running"]:
            break
    assert data["stats"]["judged"] == 2 and data["pass_threshold"] == 4

    key = f"{run['id']}__case-0"
    assert client.put(f"/api/evals/judge/{key}/human", json={"overall": 6}).status_code == 422
    assert client.put("/api/evals/judge/20261218-150000-abcd__nope/human", json={"overall": 3}).status_code == 404
    assert client.put(f"/api/evals/judge/{key}/human", json={"overall": 5, "note": "fine"}).json()["human"]["overall"] == 5
    assert client.get("/api/evals/judge").json()["stats"]["rated"] == 1
