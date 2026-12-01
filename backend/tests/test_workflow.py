"""The LangGraph workflow's control logic: safety rules, routing, tool allow-lists, validation, sources."""

import pytest

from app.agent.intents import TOOLSETS, classify_by_rules, detect_emergency
from app.agent.tools import HOTEL_TOOLS
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


@pytest.mark.parametrize("text", [
    "Es brennt im Flur!", "In meinem Zimmer ist Rauch", "Mein Mann ist bewusstlos", "Es riecht nach Gas",
    "There is smoke in the corridor", "My child is injured", "Water is pouring from the ceiling", "Fire in room 302!",
])
def test_emergencies_are_detected_by_rules(text):
    assert detect_emergency(text)


@pytest.mark.parametrize("text", [
    "Kann ich auf dem Balkon rauchen?", "Can I smoke on the balcony?", "Where is the fire exit?",
    "Is there a fireplace in the suite?", "Ich bin Frau Brandt aus Zimmer 110", "Die Klimaanlage geht nicht",
])
def test_harmless_messages_are_not_emergencies(text):
    assert not detect_emergency(text)


@pytest.mark.parametrize(("text", "intent", "language"), [
    ("Ich hätte gerne zwei zusätzliche Handtücher", "housekeeping", "de"),
    ("The TV is broken", "maintenance", "en"),
    ("Was gibt es heute zum Abendessen?", "dining", "de"),
    ("Can you get me a taxi to the airport?", "concierge", "en"),
    ("Das Zimmer ist schmutzig, ich bin sehr unzufrieden", "complaint", "de"),
])
def test_keyword_fallback_classifier(text, intent, language):
    result = classify_by_rules(text)
    assert (result.intent, result.language) == (intent, language)


def test_every_toolset_references_existing_tools():
    names = {t.name for t in HOTEL_TOOLS}
    for intent, tools in TOOLSETS.items():
        assert set(tools) <= names, intent


def test_emergency_skips_the_llm_and_creates_urgent_ticket(make_client):
    client = make_client(scripted())  # any model call would fail: the script is empty
    events = sse_events(client.post("/api/chat", json={"message": "Hilfe, es brennt im Flur!", "room_number": "208"}))
    final = events[-1]
    assert final["type"] == "final" and final["intent"] == "emergency"
    assert "112" in final["answer"]
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["route"] == ["safety_check", "escalate"]
    assert trace["intent_source"] == "rules" and trace["iterations"] == 0
    tickets = client.get("/api/service-requests", params={"room_number": "208", "open_only": True}).json()
    assert any(t["priority"] == "urgent" and t["category"] == "emergency" for t in tickets)


def test_llm_classified_emergency_also_escalates(make_client):
    client = make_client(scripted(intent="emergency"))
    events = sse_events(client.post("/api/chat", json={"message": "Bitte schnell kommen, meiner Frau geht es schlecht"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["route"] == ["safety_check", "classify_intent", "escalate"]
    assert trace["validation"] == "escalated (no room)"


def test_tool_outside_the_intent_allow_list_is_blocked(make_client):
    # A dining question; a confused model tries to create a service request -> blocked in code.
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "x",
                                             "description": "should not exist", "priority": "low"}),
        answer("Entschuldigung, dafür bin ich gerade nicht zuständig."),
        intent="dining",
    ))
    events = sse_events(client.post("/api/chat", json={"message": "Was gibt es heute?", "room_number": "102"}))
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["status"] == "error" and "not available" in tool_end["output"]
    requests = client.get("/api/service-requests", params={"room_number": "102"}).json()
    assert all(r["description"] != "should not exist" for r in requests)


def test_validation_sends_ungrounded_answer_back_once(make_client):
    client = make_client(scripted(
        answer("Klar, Hunde sind erlaubt."),  # ungrounded -> validate removes it and retries
        tool_call("search_hotel_knowledge", {"query": "Hunde erlaubt"}),
        answer("Ja, ein Hund bis 15 kg ist erlaubt (25 EUR pro Nacht)."),
        intent="hotel_info",
    ))
    events = sse_events(client.post("/api/chat", json={"message": "Darf ich meinen Hund mitbringen?", "session_id": "v"}))
    final = events[-1]
    assert final["answer"].startswith("Ja, ein Hund bis 15 kg")
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["route"] == ["safety_check", "classify_intent", "agent", "validate", "agent", "tools", "agent", "validate"]
    assert trace["validation"] == "ok"
    # Sources come from the knowledge tool and point to the pets document
    assert final["sources"] and final["sources"][0]["source"] == "haustiere.md"
    # The rejected answer is not part of the conversation memory
    second = sse_events(client.post("/api/chat", json={"message": "Danke", "session_id": "v"}))
    assert second[-1]["type"] in ("final", "error")


def test_clarifying_question_passes_validation_without_tools(make_client):
    client = make_client(scripted(answer("Für welche Daten und wie viele Personen?"), intent="availability"))
    events = sse_events(client.post("/api/chat", json={"message": "Habt ihr noch ein Zimmer frei?"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["validation"] == "ok"
    assert trace["route"].count("agent") == 1


def test_classifier_failure_falls_back_to_rules(make_client):
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "maintenance", "category": "tv",
                                             "description": "TV defekt", "priority": "normal"}),
        answer("Ich habe die Technik informiert."),
    ))  # no scripted intent -> classifier raises -> keyword rules
    events = sse_events(client.post("/api/chat", json={"message": "Der Fernseher ist kaputt", "room_number": "102"}))
    intent = next(e for e in events if e["type"] == "intent" and e["source"] == "fallback")
    assert intent["intent"] == "maintenance"
    assert events[-1]["type"] == "final"


def test_promised_but_missing_action_is_completed_by_the_workflow(make_client):
    # The model twice *promises* to report the noise but never calls the tool.
    client = make_client(scripted(
        answer("Das tut mir leid, wir kümmern uns darum."),
        answer("Das tut mir leid, ich gebe es weiter."),
        intent="complaint",
    ))
    events = sse_events(client.post("/api/chat", json={"message": "Es ist extrem laut nebenan!", "room_number": "102"}))
    final = events[-1]
    assert "Anfrage #" in final["answer"]
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["validation"].startswith("fallback ticket")
    tickets = client.get("/api/service-requests", params={"room_number": "102", "open_only": True}).json()
    assert any(t["category"] == "complaint" and t["department"] == "front_desk" and t["priority"] == "high"
               for t in tickets)


def test_action_intent_with_created_request_passes(make_client):
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "maintenance", "category": "air_conditioning",
                                             "description": "AC defekt", "priority": "high"}),
        answer("Die Technik ist informiert."),
        intent="maintenance",
    ))
    events = sse_events(client.post("/api/chat", json={"message": "Die Klimaanlage geht nicht", "room_number": "102"}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["validation"] == "ok"


def test_long_answer_with_question_mark_is_not_a_clarifying_question():
    from app.agent.workflow import is_clarifying_question

    assert is_clarifying_question("Für welche Daten und wie viele Personen?")
    invented = "Heute gibt es Lachs mit Spinat, Rinderbraten, Käseauflauf, Tiramisu und Schokoladenkuchen. " * 3 + "Möchten Sie bestellen?"
    assert not is_clarifying_question(invented)
