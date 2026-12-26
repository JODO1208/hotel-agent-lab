"""Version 12: questions without a good answer – and how the front desk learns the answer."""

import asyncio
import json

import numpy as np
import pytest

from app.evals import gaps
from app.evals.runner import load_agent_cases


class Reply:
    def __init__(self, content):
        self.content = content


class FakeModel:
    def __init__(self, text):
        self.text = text

    async def ainvoke(self, messages):
        self.messages = messages
        return Reply(self.text)


def run(rid="r1", question="Gibt es Regenschirme zum Ausleihen?", answer="Dazu finde ich leider keine Informationen.", score=.3, **over):
    results = [{"source": "faq.md", "section": "Haustiere", "score": score, "text": "…"}] if score is not None else []
    return {"id": rid, "status": "ok", "user_input": question, "final_answer": answer, "started_at": "2026-12-01T10:00:00+00:00", "language": "de",
            "intent": "hotel_info", "served_from": "model",
            "steps": [{"type": "tool_call", "name": "search_hotel_knowledge", "input": {"query": question}, "output": {"results": results}}], **over}


def test_what_counts_as_a_gap():
    assert gaps.gap_of(run())["why"] == "nothing_found"
    assert gaps.gap_of(run(score=.55))["why"] == "unsure"
    assert gaps.gap_of(run(score=.55, answer="Ja, an der Rezeption.")) is None  # a passage fits, and the answer is sure of itself
    assert gaps.gap_of(run(score=.8)) is None
    assert gaps.gap_of(run(served_from="checked")) is None
    assert gaps.gap_of(run(question="Bringen Sie bitte Handtücher.")) is None  # a wish
    assert gaps.gap_of(run(question="Meine Karte 4111 1111 1111 1111 geht nicht, warum?")) is None
    assert gaps.gap_of(run(intent="my_stay")) is None


@pytest.mark.parametrize("answer", ["We currently don't have any umbrellas available.", "Nous n'avons pas d'adaptateur en stock.", "Lo siento, no puedo encontrar cajeros.",
                                    "Purtroppo non ho informazioni.", "Leider bieten wir keine Brettspiele an."])
def test_unsure_answers_are_recognised_in_five_languages(answer):
    assert gaps.NOT_KNOWN.search(answer)


def test_similar_questions_form_one_group():
    items = [gaps.gap_of(run(f"r{i}", q)) for i, q in enumerate(("Gibt es Schirme?", "Habt ihr einen Schirm?", "Wo ist ein Geldautomat?"))]
    out = gaps.group(items, np.array([[1, .1, 0], [1, .2, 0], [0, 0, 1.]]))
    assert [g["count"] for g in out] == [2, 1]


@pytest.fixture
def store(client):
    from app.agent.trace import Trace

    state = client.app.state

    class Rows:
        def rows(self, since):
            return [{"data": json.dumps(run())}, {"data": json.dumps(run("r2", "Kann ich einen Regenschirm leihen?"))}]

        get, list, add, save = (lambda self, *a, **k: None), (lambda self, *a, **k: []), (lambda self, t: setattr(self, "last", t)), (lambda self, t: None)

    assert Trace
    return state, Rows()


def test_the_model_may_not_add_facts(client):
    g = gaps.Gaps(client.app.state.settings.eval_dir, client.app.state.knowledge)
    good = asyncio.run(g.draft(FakeModel('{"title": "Regenschirme", "text": "An der Rezeption leihen wir Ihnen gerne einen unserer 5 Regenschirme."}'),
                               ["Gibt es Schirme?"], "Rezeption, 5 Stück"))
    assert good["source"] == "llm" and good["title"] == "Regenschirme"
    for bad, why in (('{"title": "X", "text": "An der Rezeption leihen wir Ihnen einen Regenschirm für 3 EUR am Tag."}', "Zahl"),
                     ('{"title": "X", "text": "An der Rezeption leihen wir Ihnen gerne kostenlos einen Regenschirm."}', "Kostenloses"),
                     ('{"title": "X", "text": "You can borrow an umbrella at the front desk whenever you like."}', "Deutsch"), ("no json", "keinen brauchbaren")):
        out = asyncio.run(g.draft(FakeModel(bad), ["Gibt es Schirme?"], "Schirme gibt es an der Rezeption"))
        assert out["source"] == "note" and why in out["note"] and out["text"] == "Schirme gibt es an der Rezeption."


def test_an_approved_entry_is_searchable_tested_and_can_be_taken_back(client):
    state = client.app.state
    body = {"trace_ids": ["r1"], "questions": [{"question": "Gibt es Regenschirme zum Ausleihen?", "query": "Regenschirme ausleihen", "answer": "Weiß ich nicht."}],
            "title": "Regenschirme", "text": "An der Rezeption leihen wir Ihnen gerne einen unserer 5 Regenschirme."}
    chunks = len(state.knowledge.store)
    entry = client.post("/api/evals/gaps", json=body).json()
    assert len(state.knowledge.store) == chunks + 1
    assert any(d["source"] == gaps.DOCUMENT for d in state.knowledge.documents())
    case = load_agent_cases("feedback", state.settings.eval_dir)[1][0]
    assert case.message == "Gibt es Regenschirme zum Ausleihen?" and case.expect.sources_any == [gaps.DOCUMENT] and case.expect.answer_regex == ["5"]
    assert client.post("/api/evals/gaps", json=body).status_code == 422  # the same title twice
    assert client.post("/api/evals/gaps", json={**body, "title": "Kurz", "text": "Ja."}).status_code == 422
    assert (state.settings.knowledge_extra_dir / gaps.DOCUMENT).exists() and state.settings.knowledge_extra_dir != state.settings.knowledge_base_dir
    tried = client.post(f"/api/evals/gaps/{entry['id']}/try")
    assert tried.status_code == 200 and tried.json()["after"]
    assert client.delete(f"/api/evals/gaps/{entry['id']}").status_code == 204
    assert len(state.knowledge.store) == chunks and load_agent_cases("feedback", state.settings.eval_dir)[1] == []


def test_closed_and_dismissed_questions_disappear(client, store):
    state, rows = store
    g = gaps.Gaps(state.settings.eval_dir, state.knowledge)
    assert sum(x["count"] for x in g.overview(rows, set())["groups"]) == 2
    g.dismiss(["r1"])
    assert [i["trace_id"] for x in g.overview(rows, set())["groups"] for i in x["items"]] == ["r2"]
    g.dismiss(["r2"])
    assert g.overview(rows, set())["groups"] == []
