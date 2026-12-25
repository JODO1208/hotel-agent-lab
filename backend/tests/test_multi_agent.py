"""Multi-agent system: supervisor plan, sequential specialists, guards, synthesis – with a scripted model."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from tests.conftest import sse_events
from tests.fake_model import HashingEmbeddings, answer, planned, scripted, tool_call


@pytest.fixture
def make_multi_client(settings):
    multi = settings.model_copy(update={"agent_mode": "multi"})
    clients = []

    def _make(model):
        app = create_app(multi, chat_model=model, embeddings=HashingEmbeddings())
        app.dependency_overrides[get_settings] = lambda: multi
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def _chat(client, message, session="m", room="102"):
    return sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": room}))


def _trace(client, events):
    return client.get(f"/api/traces/{events[0]['trace_id']}").json()


def test_two_tasks_run_sequentially_and_are_combined(make_multi_client):
    client = make_multi_client(planned(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 Handtücher", "priority": "normal"}),
        answer("Zwei Handtücher sind unterwegs."),
        tool_call("get_restaurant_specials", {}, call_id="c2"),
        answer("Heute Abend gibt es Saibling."),
        tasks=[("housekeeping", "Zwei zusätzliche Handtücher"), ("dining", "Was gibt es heute Abend?")],
    ))
    events = _chat(client, "Zwei Handtücher bitte – und was gibt es heute Abend?")
    assert events[-1]["type"] == "final"
    # answers are joined deterministically (no LLM rewrite that could change facts)
    assert events[-1]["answer"] == "Zwei Handtücher sind unterwegs.\n\nHeute Abend gibt es Saibling."
    assert events[-1]["intent"] == "housekeeping+dining"
    trace = _trace(client, events)
    assert [t["agent"] for t in trace["plan"]] == ["housekeeping", "dining"]
    assert trace["route"] == ["safety_check", "supervisor", "specialist", "specialist_tools", "specialist",
                              "specialist_check", "specialist", "specialist_tools", "specialist",
                              "specialist_check", "synthesize"]
    tickets = client.get("/api/service-requests", params={"room_number": "102", "open_only": True}).json()
    assert any(t["category"] == "towels" for t in tickets)
    # only the combined answer is stored in the conversation, not the specialists' scratch work
    state = client.get("/api/chat/sessions/m/state").json()
    assert [m["type"] for m in state["messages"]] == ["human", "ai"]


def test_single_task_needs_no_synthesis_call(make_multi_client):
    client = make_multi_client(planned(
        tool_call("search_hotel_knowledge", {"query": "Hunde"}),
        answer("Ja, ein Hund bis 15 kg ist willkommen."),
        tasks=[("front_desk", "Darf ich meinen Hund mitbringen?")],
    ))
    events = _chat(client, "Darf ich meinen Hund mitbringen?")
    assert events[-1]["answer"] == "Ja, ein Hund bis 15 kg ist willkommen."
    trace = _trace(client, events)
    assert trace["iterations"] == 2  # two specialist calls; supervisor is structured output, no synthesis call
    assert trace["sources"] and trace["sources"][0]["source"] == "haustiere.md"


def test_specialist_tool_allow_list(make_multi_client):
    client = make_multi_client(planned(
        tool_call("create_service_request", {"department": "housekeeping", "category": "x",
                                             "description": "should not exist", "priority": "low"}),
        answer("Dafür bin ich nicht zuständig – ich gebe es weiter?"),
        tasks=[("dining", "Was gibt es heute?")],
    ))
    events = _chat(client, "Was gibt es heute?")
    blocked = [e for e in events if e["type"] == "tool_end" and e.get("blocked")]
    assert blocked and "not available for this specialist" in blocked[0]["output"]


def test_promised_action_gets_fallback_ticket(make_multi_client):
    client = make_multi_client(planned(
        answer("Das tut mir leid, wir kümmern uns."),
        answer("Das tut mir leid, ich gebe es weiter."),
        tasks=[("guest_relations", "Es ist extrem laut nebenan")],
    ))
    events = _chat(client, "Es ist extrem laut nebenan!")
    assert "Anfrage #" in events[-1]["answer"]
    tickets = client.get("/api/service-requests", params={"room_number": "102", "open_only": True}).json()
    assert any(t["department"] == "front_desk" and t["category"] == "complaint" for t in tickets)


def test_emergency_skips_the_supervisor(make_multi_client):
    client = make_multi_client(planned(tasks=[("front_desk", "x")]))
    events = _chat(client, "Hilfe, es brennt im Flur!", room="208")
    assert "112" in events[-1]["answer"]
    assert _trace(client, events)["route"] == ["safety_check", "escalate"]


def test_supervisor_failure_falls_back_to_rules(make_multi_client):
    client = make_multi_client(scripted(
        tool_call("create_service_request", {"department": "maintenance", "category": "tv",
                                             "description": "TV defekt", "priority": "normal"}),
        answer("Die Technik ist informiert."),
    ))  # no plan scripted -> supervisor raises -> keyword rules
    events = _chat(client, "Der Fernseher ist kaputt")
    trace = _trace(client, events)
    assert trace["intent_source"] == "fallback" and trace["plan"][0]["agent"] == "maintenance"
    assert events[-1]["type"] == "final"


def test_confirmation_inside_a_specialist_pauses_the_whole_plan(make_multi_client):
    client = make_multi_client(planned(
        tool_call("order_room_service", {"items": [{"menu_item_id": 12, "quantity": 1}]}),
        answer("Ihr Club Sandwich ist bestellt."),
        tasks=[("dining", "Ein Club Sandwich aufs Zimmer")],
    ))
    events = _chat(client, "Ein Club Sandwich aufs Zimmer", session="hitl")
    assert events[-1]["type"] == "confirmation_required" and events[-1]["confirmation"]["amount"] == 18.0
    resumed = sse_events(client.post("/api/chat/confirm", json={"session_id": "hitl", "room_number": "102",
                                                                 "approved": True}))
    assert resumed[-1]["type"] == "final" and resumed[-1]["answer"] == "Ihr Club Sandwich ist bestellt."
    assert len(client.get("/api/demo/rooms/102/overview").json()["orders"]) == 1


def test_switch_agent_architecture_at_runtime(client):
    assert client.get("/api/agent/mode").json() == {"mode": "workflow"}
    assert client.put("/api/agent/mode", json={"mode": "multi"}).json() == {"mode": "multi"}
    assert client.get("/api/agent/mode").json()["mode"] == "multi"
    assert client.put("/api/agent/mode", json={"mode": "evil"}).status_code == 422


def test_ungrounded_specialist_answer_is_not_passed_on(make_multi_client):
    """The evaluation caught an invented dinner menu: no tool, retry, still no tool -> honest handover."""
    client = make_multi_client(planned(
        answer("Heute gibt es Lachs mit Spinat und Tiramisu."),
        answer("Heute gibt es Lachs mit Spinat und Tiramisu."),
        tasks=[("dining", "Was gibt es heute Abend?")],
    ))
    events = _chat(client, "Was gibt es heute Abend?")
    assert "Lachs" not in events[-1]["answer"]
    assert "keine verlässliche Auskunft" in events[-1]["answer"]
    assert "honest handover" in _trace(client, events)["validation"]


def test_tasks_of_the_same_specialist_are_merged(make_multi_client):
    client = make_multi_client(planned(
        tool_call("search_hotel_knowledge", {"query": "WLAN Frühstück"}),
        answer("Das WLAN heißt Lumen-Guest, am Wochenende gibt es länger Frühstück."),
        tasks=[("front_desk", "Wie heißt das WLAN?"), ("front_desk", "Wann gibt es am Wochenende Frühstück?")],
    ))
    events = _chat(client, "Wie heißt das WLAN, und wann gibt es Frühstück?")
    trace = _trace(client, events)
    assert len(trace["plan"]) == 1 and "WLAN" in trace["plan"][0]["request"] and "Frühstück" in trace["plan"][0]["request"]
    assert events[-1]["answer"].count("Lumen-Guest") == 1


def test_finished_parts_survive_the_time_limit(settings):
    """Version 11: the second specialist hangs – the guest still hears that the towels are ordered."""
    import asyncio
    from typing import Any

    from tests.fake_model import ScriptedToolModel

    class HangsAfterTwoCalls(ScriptedToolModel):
        calls: Any = 0

        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            self.calls += 1
            if self.calls > 2:
                await asyncio.sleep(30)
            async for chunk in super()._astream(messages, stop=stop, run_manager=run_manager, **kwargs):
                yield chunk

    base = planned(tasks=[("housekeeping", "Zwei Handtücher"), ("dining", "Was gibt es heute Abend?")])
    model = HangsAfterTwoCalls(plan=base.plan, messages=iter([
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 Handtücher", "priority": "normal"}),
        answer("Zwei Handtücher sind unterwegs.")]))
    multi = settings.model_copy(update={"agent_mode": "multi", "agent_timeout_seconds": 2.0})
    app = create_app(multi, chat_model=model, embeddings=HashingEmbeddings())
    app.dependency_overrides[get_settings] = lambda: multi
    with TestClient(app) as client:
        events = _chat(client, "Zwei Handtücher bitte – und was gibt es heute Abend?")
        assert events[-1]["type"] == "final"
        assert events[-1]["answer"].startswith("Zwei Handtücher sind unterwegs.\n\nFür den Rest")
        trace = _trace(client, events)
        assert trace["status"] == "timeout" and "1 finished part" in trace["validation"]
