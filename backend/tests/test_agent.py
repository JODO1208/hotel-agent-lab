"""Agent loop, streaming and tracing – with a scripted model instead of Ollama."""

from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


def test_chat_streams_tool_call_and_final_answer(make_client):
    client = make_client(scripted(
        tool_call("get_my_booking", {}),
        answer("Ihr Check-out ist am 3. Dezember um 11:00 Uhr."),
    ))
    resp = client.post("/api/chat", json={"message": "Wann checke ich aus?", "room_number": "101", "session_id": "s1"})
    assert resp.status_code == 200
    events = sse_events(resp)
    types = [e["type"] for e in events]

    assert types[0] == "run_started" and types[-1] == "final"
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["name"] == "get_my_booking" and tool_end["status"] == "ok"
    assert tool_end["output"]["confirmation_code"] == "LUM-4K7Q2"
    assert events[-1]["answer"] == "Ihr Check-out ist am 3. Dezember um 11:00 Uhr."
    assert events[-1]["iterations"] == 2


def test_trace_is_recorded(make_client):
    client = make_client(scripted(tool_call("get_restaurant_specials", {}), answer("Heute: Saibling.")))
    events = sse_events(client.post("/api/chat", json={"message": "Was gibt es heute?", "session_id": "s2"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()

    assert trace["status"] == "ok"
    assert trace["user_input"] == "Was gibt es heute?"
    assert [(s["type"], s["name"]) for s in trace["steps"]] == [
        ("model_call", "qwen3:8B"), ("tool_call", "get_restaurant_specials"), ("model_call", "qwen3:8B")]
    assert trace["tokens"]["total_tokens"] == 280
    assert trace["final_answer"] == "Heute: Saibling."
    assert client.get("/api/traces", params={"session_id": "s2"}).json()[0]["id"] == trace["id"]


def test_tool_error_is_returned_to_model_not_crashing(make_client):
    # Model asks for the guest's booking without a room -> tool error -> model answers anyway.
    client = make_client(scripted(tool_call("get_my_booking", {}), answer("Bitte nennen Sie Ihre Zimmernummer.")))
    events = sse_events(client.post("/api/chat", json={"message": "Meine Buchung?"}))
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["status"] == "error"
    assert events[-1]["type"] == "final"


def test_service_request_via_agent_is_persisted(make_client):
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 extra towels", "priority": "normal"}),
        answer("Done."),
    ))
    sse_events(client.post("/api/chat", json={"message": "2 towels please", "room_number": "208"}))
    requests = client.get("/api/service-requests", params={"room_number": "208", "open_only": True}).json()
    assert any(r["category"] == "towels" and r["description"] == "2 extra towels" for r in requests)


def test_conversation_memory_and_reset(make_client):
    client = make_client(scripted(answer("Hallo Lena!"), answer("Wieder da."), answer("Neu.")))
    sse_events(client.post("/api/chat", json={"message": "Hi", "session_id": "mem"}))
    sse_events(client.post("/api/chat", json={"message": "Noch was", "session_id": "mem"}))
    traces = client.get("/api/traces", params={"session_id": "mem"}).json()  # newest first
    # The second run sees the first exchange (short-term memory) -> more messages in context.
    assert traces[0]["steps"][0]["input"]["messages_in_context"] > traces[1]["steps"][0]["input"]["messages_in_context"]

    assert client.delete("/api/chat/sessions/mem").status_code == 204
    sse_events(client.post("/api/chat", json={"message": "Neustart", "session_id": "mem"}))
    latest = client.get("/api/traces", params={"session_id": "mem"}).json()[0]
    assert latest["steps"][0]["input"]["messages_in_context"] == traces[1]["steps"][0]["input"]["messages_in_context"]


def test_model_failure_yields_error_event(make_client):
    client = make_client(scripted())  # empty script -> model raises
    events = sse_events(client.post("/api/chat", json={"message": "Hallo"}))
    assert events[-1]["type"] == "error"
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["status"] == "error" and trace["error"]


def test_chat_rejects_empty_message(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
