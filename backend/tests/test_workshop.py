"""Version 11: conversations with a simulated guest, thumbs-down as test cases, prompt workshop."""

import asyncio
import json
import time

import pytest
from langchain_core.messages import AIMessage

from app.agent.prompts import SYSTEM_PROMPT, render_system_prompt
from app.evals import conversation, workshop
from app.evals.models import AgentEvalConfig, AgentEvalRun
from app.evals.runner import load_agent_cases, new_run_id, run_agent_eval
from app.hotel import repository as repo
from tests.fake_model import answer, scripted, tool_call


def _run(settings, model, case_id, suite="conversation", **kw):
    run = AgentEvalRun(id=new_run_id(), config=AgentEvalConfig(suite=suite, case_ids=[case_id]), model="fake", started_at="now")
    return asyncio.run(run_agent_eval(run, settings, None, model, **kw)).results[0]


# --- Conversations ----------------------------------------------------------------------------------------------

TABLE = {"kind": "table", "day": "2026-12-01", "time": "19:30", "people": 2}


def test_a_conversation_is_judged_by_the_hotel_afterwards(settings):
    model = scripted(answer("Für wie viele Personen und um wie viel Uhr?"), AIMessage("Zu zweit, um 19:30 Uhr."),
                     tool_call("book_appointment", TABLE), answer("Ihr Tisch ist für 19:30 Uhr reserviert."), intent="dining")
    r = _run(settings, model, "conv-table-details")
    assert r.passed, [c for c in r.checks if not c.passed]
    assert r.turns == 2 and [t["role"] for t in r.transcript] == ["guest", "agent", "guest", "system", "agent"]


def test_the_wrong_number_of_people_fails(settings):
    model = scripted(tool_call("book_appointment", {**TABLE, "time": "18:00", "people": 1}), answer("Gebucht."), AIMessage("[ENDE]"), intent="dining")
    r = _run(settings, model, "conv-table-other-time")  # the guest said "for three"
    assert not r.passed and any("people=1" in c.detail for c in r.checks if not c.passed)


def test_a_declined_dialog_must_leave_the_hotel_unchanged(settings):
    args = {"kind": "table", "day": "2026-12-01", "time": "20:00", "people": 2}
    model = scripted(tool_call("book_appointment", args), answer("Alles klar, ich habe nichts gebucht."), AIMessage("[ENDE]"), intent="dining")
    assert _run(settings, model, "conv-changes-mind").passed


def test_every_expected_result_is_possible(settings):
    """A test case that cannot be solved measures nothing: free slots, rooms and dishes must exist."""
    from app.db.connection import connect
    from app.hotel import appointments
    from datetime import date

    conn = connect(settings.database_path)
    ref, cases = load_agent_cases("conversation")
    assert len(cases) >= 10 and all(c.conversation for c in cases)
    for o in [o for c in cases for o in c.expect.outcome]:
        f = o.fields
        if o.kind == "appointment":
            slots = appointments.free_times(conn, f["kind"], date.fromisoformat(f["day"]), f["people"])
            assert next(s for s in slots if s["time"] == f["time"])["free"], f
        if o.kind == "order":
            assert any(i.name_en == f["name_en"] for i in repo.search_menu(conn, room_service_only=True))
        assert o.kind in conversation.QUERIES
    conn.close()


# --- Thumbs down ------------------------------------------------------------------------------------------------

def _thumbs_down(client, text="Wann gibt es Frühstück?"):
    client.post("/api/chat", json={"message": text, "session_id": "s1", "room_number": "102"})
    trace = client.get("/api/traces").json()[0]["id"]
    client.put("/api/guest/ratings/answer", json={"room_number": "102", "trace_id": trace, "helpful": False, "comment": "falsch"})
    return trace


def test_a_thumbs_down_becomes_a_test_case_only_with_an_expectation(make_client, settings):
    client = make_client(scripted(answer("Um 12 Uhr?"), intent="hotel_info"))
    trace = _thumbs_down(client)
    draft = client.get("/api/evals/thumbs").json()[0]
    assert draft["question"] == "Wann gibt es Frühstück?" and not draft["case_added"]
    assert load_agent_cases("feedback", settings.eval_dir)[1] == []  # nothing happens by itself
    assert client.put(f"/api/evals/thumbs/{trace}", json={}).status_code == 422
    body = {"intent": "hotel_info", "must_contain": ["06:30"], "must_not_contain": ["(12"]}
    assert client.put(f"/api/evals/thumbs/{trace}", json=body).status_code == 200
    client.put(f"/api/evals/thumbs/{trace}", json=body)  # saving again replaces it
    case, = load_agent_cases("feedback", settings.eval_dir)[1]
    assert case.expect.answer_regex == ["06:30"] and case.expect.forbidden_regex == [r"\(12"]  # words, not regex
    assert client.delete(f"/api/evals/thumbs/{trace}").status_code == 204
    assert client.put("/api/evals/thumbs/aaaaaaaaaaaa", json=body).status_code == 404


# --- Prompt workshop --------------------------------------------------------------------------------------------

def test_versions_are_checked_and_built_in_ones_stay(client):
    post = lambda **b: client.post("/api/evals/prompts", json={"name": "Kurz", "target": "system", **b})  # noqa: E731
    assert post(text="You help guests of a hotel.").status_code == 422  # placeholders are missing
    assert post(text="Today is {day}. {guest_line} {secret_key}").status_code == 422
    assert post(target="nonsense", text="Be brief and friendly, always.").status_code == 422
    new = post(text="Today is {day}. {guest_line} Be brief.").json()
    assert client.put(f"/api/evals/prompts/{new['id']}", json={"name": "Neu", "target": "system", "text": "Today is {day}. {guest_line} Ok."}).json()["name"] == "Neu"
    assert client.delete("/api/evals/prompts/original").status_code == 404
    assert client.delete(f"/api/evals/prompts/{new['id']}").status_code == 204


def test_braces_in_a_prompt_are_only_text():
    out = render_system_prompt("2026-12-01", "Tuesday", "102", None, override='{day} {guest_line} {"json": 1} {day.__class__}')
    assert '{"json": 1}' in out and "{day.__class__}" in out
    assert "{day}" not in render_system_prompt("2026-12-01", "Tuesday", None, None)


def test_two_versions_take_turns_over_the_same_cases(make_client):
    seen = []

    class Spy(type(scripted())):
        def _generate(self, messages, **kw):
            seen.append("B" if "BBB" in str(messages[0].content) else "A")
            return super()._generate(messages, **kw)

    client = make_client()
    client.app.state.eval_chat_model = Spy(messages=iter([answer("Gern?") for _ in range(400)]), intent=None)
    b = client.post("/api/evals/prompts", json={"name": "B", "target": "system", "text": "Today is {day}. {guest_line} BBB"}).json()
    ids = client.post("/api/evals/prompts/compare", json={"a": "original", "b": b["id"]}).json()
    assert client.post("/api/evals/prompts/compare", json={"a": "original", "b": "minimal"}).status_code == 409
    for _ in range(300):
        result = client.get(f"/api/evals/prompts/compare/{ids['a']}/{ids['b']}").json()
        if result["status"] != "running":
            break
        time.sleep(0.05)
    assert result["status"] == "done" and result["names"] == ["Aktuell (im Einsatz)", "B"]
    assert result["a"]["total"] == result["b"]["total"] == client.get("/api/evals/prompts").json()["sizes"]["quick"]
    order = [k for i, k in enumerate(seen) if i == 0 or seen[i - 1] != k]
    assert len(order) > 6  # A B A B … instead of all A, then all B
    assert client.get("/api/evals/prompts").json()["comparisons"][0]["a"]["id"] == ids["a"]


@pytest.mark.parametrize("a,b,p", [(0, 0, 1.0), (3, 0, 0.25), (6, 0, 0.03125), (5, 5, 1.0)])
def test_few_differences_are_no_proof(a, b, p):
    assert workshop.sign_test(a, b) == pytest.approx(p)


def test_the_live_app_never_uses_a_workshop_prompt(settings):
    assert settings.system_prompt_override is None and settings.guide_overrides == {}
    assert workshop.get(settings.eval_dir, "original")["text"] == SYSTEM_PROMPT
    assert json.dumps(workshop.overrides(workshop.get(settings.eval_dir, "original"))) == "{}"
