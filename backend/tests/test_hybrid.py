"""Hybrid mode: workflow for single requests, supervisor + specialists only for multi-part messages."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from tests.conftest import sse_events
from tests.fake_model import HashingEmbeddings, answer, planned, scripted, tool_call
from tests.test_hitl_memory import CLUB_SANDWICH


@pytest.fixture
def make_hybrid_client(settings):
    hybrid = settings.model_copy(update={"agent_mode": "hybrid"})
    clients = []

    def _make(model):
        app = create_app(hybrid, chat_model=model, embeddings=HashingEmbeddings())
        app.dependency_overrides[get_settings] = lambda: hybrid
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def _chat(client, message, session="h", room="102"):
    return sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": room}))


def _trace(client, events):
    return client.get(f"/api/traces/{events[0]['trace_id']}").json()


def test_single_request_takes_the_workflow_path(make_hybrid_client):
    client = make_hybrid_client(scripted(
        tool_call("search_hotel_knowledge", {"query": "Hund"}),
        answer("Ja, Hunde bis 15 kg sind willkommen."),
        intent="hotel_info", multi=False,
    ))
    events = _chat(client, "Darf ich meinen Hund mitbringen?")
    assert events[-1]["answer"] == "Ja, Hunde bis 15 kg sind willkommen."
    route = _trace(client, events)["route"]
    assert "classify_intent" in route and "agent" in route and "validate" in route
    assert "supervisor" not in route and "specialist" not in route


def test_multi_part_message_takes_the_supervisor_path(make_hybrid_client):
    client = make_hybrid_client(planned(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 towels", "priority": "normal"}),
        answer("Die Handtücher sind bestellt."),
        tool_call("get_restaurant_specials", {}),
        answer("Heute gibt es Kürbis-Gnocchi."),
        tasks=[("housekeeping", "Zwei Handtücher"), ("dining", "Was gibt es heute Abend?")],
        intent="housekeeping", multi=True,
    ))
    events = _chat(client, "Zwei Handtücher bitte – und was gibt es heute Abend?")
    assert events[-1]["answer"] == "Die Handtücher sind bestellt.\n\nHeute gibt es Kürbis-Gnocchi."
    trace = _trace(client, events)
    assert trace["route"][:3] == ["safety_check", "classify_intent", "supervisor"]
    assert "agent" not in trace["route"] and "synthesize" in trace["route"]
    assert [t["agent"] for t in trace["plan"]] == ["housekeeping", "dining"]


def test_emergency_skips_both_paths(make_hybrid_client):
    client = make_hybrid_client(scripted(answer("never used")))
    events = _chat(client, "Es brennt im Flur!")
    assert _trace(client, events)["route"] == ["safety_check", "escalate"]
    assert "112" in events[-1]["answer"]


def test_history_is_shared_between_paths(make_hybrid_client):
    client = make_hybrid_client(planned(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 towels", "priority": "normal"}),
        answer("Handtücher kommen."),
        tool_call("get_restaurant_specials", {}),
        answer("Gnocchi."),
        tasks=[("housekeeping", "Handtücher"), ("dining", "Abendessen?")],
        intent="housekeeping", multi=True,
    ))
    _chat(client, "Handtücher und was gibt es zum Abendessen?", session="shared")
    state = client.get("/api/chat/sessions/shared/state").json()
    # Specialists work in their scratchpad – only the combined answer enters the conversation
    assert [m["type"] for m in state["messages"]] == ["human", "ai"]
    assert state["fields"]["intent"] == "housekeeping+dining"


def test_confirmation_on_the_multi_path_can_be_resumed(make_hybrid_client):
    client = make_hybrid_client(planned(
        tool_call("order_room_service", {"items": [{"menu_item_id": CLUB_SANDWICH, "quantity": 1}]}),
        answer("Ihr Sandwich kommt."),
        tool_call("search_hotel_knowledge", {"query": "Parken"}),
        answer("Parken kostet 22 EUR pro Tag."),
        tasks=[("dining", "Ein Club Sandwich aufs Zimmer"), ("front_desk", "Was kostet Parken?")],
        intent="dining", multi=True,
    ))
    events = _chat(client, "Ein Club Sandwich aufs Zimmer – und was kostet Parken?", session="c")
    assert events[-1]["type"] == "confirmation_required"
    resumed = sse_events(client.post("/api/chat/confirm", json={"session_id": "c", "room_number": "102",
                                                               "approved": True}))
    assert resumed[-1]["type"] == "final"
    assert "Sandwich" in resumed[-1]["answer"] and "22 EUR" in resumed[-1]["answer"]
    assert len(client.get("/api/demo/rooms/102/overview").json()["orders"]) == 1


def test_mode_can_be_switched_to_hybrid(client):
    assert client.put("/api/agent/mode", json={"mode": "hybrid"}).json()["mode"] == "hybrid"
    assert client.get("/api/agent/mode").json()["mode"] == "hybrid"


def test_broken_tv_and_cleanup_become_two_tickets(make_hybrid_client):
    client = make_hybrid_client(planned(
        tool_call("create_service_request", {"department": "maintenance", "category": "tv",
                                             "description": "Probleme mit dem Fernseher", "priority": "normal"}),
        answer("Die Technik kümmert sich um den Fernseher."),
        tool_call("create_service_request", {"department": "housekeeping", "category": "cleaning",
                                             "description": "Vase runtergefallen, bitte aufwischen", "priority": "normal"}),
        answer("Das Housekeeping kommt zum Aufwischen – bitte die Scherben nicht anfassen."),
        tasks=[("maintenance", "Probleme mit dem Fernseher"), ("housekeeping", "Vase runtergefallen – aufwischen")],
        intent="maintenance", multi=True,
    ))
    events = _chat(client, "Probleme mit dem Fernseher und eine Vase ist runtergefallen", session="vase", room="301")
    assert [t["agent"] for t in _trace(client, events)["plan"]] == ["maintenance", "housekeeping"]
    departments = sorted(r["department"] for r in client.get("/api/demo/rooms/301/overview").json()["service_requests"]
                         if r["status"] == "open")
    assert "maintenance" in departments and "housekeeping" in departments
