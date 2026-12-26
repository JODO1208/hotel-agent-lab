"""Workflow end-to-end via /api/chat – streaming and tracing, with a scripted model instead of Ollama."""

from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


def _steps(trace, type_):
    return [s["name"] for s in trace["steps"] if s["type"] == type_]


def test_chat_streams_tool_call_and_final_answer(make_client):
    client = make_client(scripted(
        tool_call("get_my_booking", {}),
        answer("Ihr Check-out ist am 3. Dezember um 11:00 Uhr."),
        intent="my_stay",
    ))
    resp = client.post("/api/chat", json={"message": "Wann checke ich aus?", "room_number": "101", "session_id": "s1"})
    assert resp.status_code == 200
    events = sse_events(resp)
    types = [e["type"] for e in events]

    assert types[0] == "run_started" and types[-1] == "final"
    intent = next(e for e in events if e["type"] == "intent")
    assert intent["intent"] == "my_stay" and intent["source"] == "llm"
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["name"] == "get_my_booking" and tool_end["status"] == "ok"
    assert tool_end["output"]["confirmation_code"] == "LUM-4K7Q2"
    assert events[-1]["answer"] == "Ihr Check-out ist am 3. Dezember um 11:00 Uhr."
    assert events[-1]["intent"] == "my_stay"


def test_trace_records_route_and_steps(make_client):
    client = make_client(scripted(tool_call("get_restaurant_specials", {}), answer("Heute: Saibling."), intent="dining"))
    events = sse_events(client.post("/api/chat", json={"message": "Ich habe Hunger", "session_id": "s2"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()

    assert trace["status"] == "ok"
    assert trace["route"] == ["safety_check", "classify_intent", "lookup", "agent", "tools", "agent", "validate"]
    assert trace["intent"] == "dining" and trace["validation"] == "ok"
    assert _steps(trace, "tool_call") == ["get_restaurant_specials"]
    assert trace["tokens"]["total_tokens"] == 280
    assert trace["final_answer"] == "Heute: Saibling."
    assert client.get("/api/traces", params={"session_id": "s2"}).json()[0]["id"] == trace["id"]


def test_tool_error_is_returned_to_model_not_crashing(make_client):
    # Booking lookup without a room -> tool error -> model asks for the room.
    client = make_client(scripted(tool_call("get_my_booking", {}), answer("Bitte nennen Sie Ihre Zimmernummer."),
                                  intent="my_stay"))
    events = sse_events(client.post("/api/chat", json={"message": "Meine Buchung?"}))
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["status"] == "error"
    assert events[-1]["type"] == "final"


def test_service_request_via_agent_is_persisted(make_client):
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 extra towels", "priority": "normal"}),
        answer("Done."),
        intent="housekeeping", language="en",
    ))
    sse_events(client.post("/api/chat", json={"message": "2 towels please", "room_number": "208"}))
    requests = client.get("/api/service-requests", params={"room_number": "208", "open_only": True}).json()
    assert any(r["category"] == "towels" and r["description"] == "2 extra towels" for r in requests)


def test_conversation_memory_and_reset(make_client):
    client = make_client(scripted(answer("Hallo Lena!"), answer("Wieder da."), answer("Neu."), intent="smalltalk"))
    sse_events(client.post("/api/chat", json={"message": "Hi", "session_id": "mem"}))
    sse_events(client.post("/api/chat", json={"message": "Noch was", "session_id": "mem"}))
    traces = client.get("/api/traces", params={"session_id": "mem"}).json()  # newest first

    def agent_context(trace):
        return next(s for s in trace["steps"] if s["type"] == "model_call" and s["node"] == "agent")["input"]

    # The second run sees the first exchange (short-term memory) -> more messages in context.
    assert agent_context(traces[0])["messages_in_context"] > agent_context(traces[1])["messages_in_context"]

    assert client.delete("/api/chat/sessions/mem").status_code == 204
    sse_events(client.post("/api/chat", json={"message": "Neustart", "session_id": "mem"}))
    latest = client.get("/api/traces", params={"session_id": "mem"}).json()[0]
    assert agent_context(latest)["messages_in_context"] == agent_context(traces[1])["messages_in_context"]


def test_model_failure_still_gives_the_guest_an_answer(make_client):
    client = make_client(scripted())  # empty script -> model raises
    events = sse_events(client.post("/api/chat", json={"message": "Hallo"}))
    assert events[-1]["type"] == "final" and events[-1]["served_from"] == "fallback" and events[-1]["answer"]
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["status"] == "error" and trace["error"]


def test_chat_rejects_empty_message(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
