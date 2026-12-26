"""Version 12: go back to one step of a run, change it, let it run on – in a copy."""

import json

from tests.fake_model import answer, scripted, tool_call
from tests.test_workflow import sse_events

BRING = {"department": "housekeeping", "category": "towels", "description": "Zwei Handtücher", "priority": "normal"}


def chat(client, message, session="tt", room="208"):
    return sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": room}))[0]["trace_id"]


def tickets(client):
    return len(client.get("/api/service-requests", params={"room_number": "208"}).json())


def pets(client):
    return chat(client, "Ich bringe meinen Hund mit")


def pet_model(*more):
    return scripted(tool_call("search_hotel_knowledge", {"query": "Hunde erlaubt"}), answer("Ja, ein Hund bis 15 kg ist erlaubt."), *more, intent="hotel_info")


def test_the_saved_steps_of_a_run(make_client):
    client = make_client(pet_model())
    data = client.get(f"/api/traces/{pets(client)}/travel").json()
    assert [p["node"] for p in data["points"]] == ["start", "classify_intent", "lookup", "tools"]
    result = data["points"][-1]["results"][0]
    assert result["name"] == "search_hotel_knowledge" and json.loads(result["content"])["results"]
    assert "hotel_info" in data["guides"]


def test_a_changed_tool_result_leads_to_another_answer_and_the_original_stays(make_client):
    client = make_client(pet_model(answer("Nein, Hunde sind nicht erlaubt.")))
    original = pets(client)
    p = client.get(f"/api/traces/{original}/travel").json()["points"][-1]
    r = p["results"][0]
    new = client.post(f"/api/traces/{original}/travel", json={"point": p["id"], "results": {r["id"]: '{"results": [{"text": "Keine Hunde."}]}'}})
    assert new.status_code == 200, new.text
    assert new.json()["final_answer"] == "Nein, Hunde sind nicht erlaubt." and new.json()["route"] == ["agent", "validate"]
    assert client.get(f"/api/traces/{original}").json()["final_answer"].startswith("Ja")
    assert len(client.get("/api/traces").json()) == 1, "a copy does not count as a run of the hotel"
    state = client.get("/api/chat/sessions/tt/state").json()
    assert "nicht erlaubt" not in state["messages"][-1]["content"]
    assert client.post(f"/api/traces/{original}/travel", json={"point": p["id"], "results": {r["id"]: "{oops"}}).status_code == 409
    assert client.post(f"/api/traces/{original}/travel", json={"point": p["id"], "results": {"other": "{}"}}).status_code == 409


def test_a_copy_changes_nothing_in_the_hotel(make_client):
    client = make_client(scripted(answer("Gern."), answer("Gern."), tool_call("create_service_request", BRING), answer("Die Handtücher kommen."), intent="hotel_info"))
    original = chat(client, "Was gibt es bei Ihnen?")
    before = tickets(client)
    point = next(p for p in client.get(f"/api/traces/{original}/travel").json()["points"] if p["node"] == "classify_intent")
    new = client.post(f"/api/traces/{original}/travel", json={"point": point["id"], "intent": "housekeeping"}).json()
    assert new["intent"] == "housekeeping" and any(s["name"] == "create_service_request" and s["status"] == "ok" for s in new["steps"]), new
    assert tickets(client) == before


def test_from_the_start_with_another_question_and_the_conversation_so_far(make_client):
    client = make_client(pet_model(tool_call("search_hotel_knowledge", {"query": "Katze"}), answer("Ja."), tool_call("search_hotel_knowledge", {"query": "Katze"}), answer("Auch Katzen.")))
    pets(client)
    second = chat(client, "Und eine Katze?")
    new = client.post(f"/api/traces/{second}/travel", json={"point": "start", "question": "Und zwei Katzen?"}).json()
    assert new["user_input"] == "Und zwei Katzen?" and new["final_answer"] == "Auch Katzen." and new["route"][0] == "safety_check"


def test_what_is_not_possible(make_client):
    client = make_client(pet_model())
    original = pets(client)
    assert client.get("/api/traces/aaaaaaaaaaaa/travel").status_code == 404
    assert client.post(f"/api/traces/{original}/travel", json={"point": "1f0-abc"}).status_code == 409
    client.delete("/api/chat/sessions/tt")
    gone = client.get(f"/api/traces/{original}/travel")
    assert gone.status_code == 409 and "nicht mehr gespeichert" in gone.json()["detail"]
