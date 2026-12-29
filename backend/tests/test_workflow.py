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
    events = sse_events(client.post("/api/chat", json={"message": "Ich habe Hunger", "room_number": "102"}))
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["status"] == "error" and "not available" in tool_end["output"]
    requests = client.get("/api/service-requests", params={"room_number": "102"}).json()
    assert all(r["description"] != "should not exist" for r in requests)


def test_validation_sends_ungrounded_answer_back_once(make_client):
    client = make_client(scripted(
        answer("Klar, Hunde sind erlaubt."),  # ungrounded -> validate removes it and retries
        tool_call("search_hotel_knowledge", {"query": "Hunde erlaubt"}),
        answer("Ja, ein Hund bis 15 kg ist erlaubt."),
        intent="hotel_info",
    ))
    events = sse_events(client.post("/api/chat", json={"message": "Ich bringe meinen Hund mit", "session_id": "v"}))
    final = events[-1]
    assert final["answer"].startswith("Ja, ein Hund bis 15 kg")
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert trace["route"] == ["safety_check", "classify_intent", "lookup", "agent", "validate", "agent", "tools", "agent", "validate"]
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


# --- Room service only on explicit request (live-test finding, Version 5.5) ------------------------------

import pytest  # noqa: E402

from app.agent.workflow import room_service_requested  # noqa: E402
from langchain_core.messages import AIMessage as _AI, HumanMessage as _Human  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    ("Zwei Club Sandwiches aufs Zimmer bitte", True),
    ("Can you bring us two burgers to our room?", True),
    ("Je voudrais commander une soupe", True),
    ("¿Me pueden traer una ensalada a la habitación?", True),
    ("würden um 18:00 direkt essen gehen.", False),
    ("Wann hat das Restaurant geöffnet?", False),
    ("We'll have dinner in the restaurant at 7", False),
])
def test_room_service_requested(text, expected):
    assert room_service_requested([_Human(text)]) is expected


def test_yes_to_an_offered_order_counts():
    history = [_Human("Was gibt es heute?"), _AI("Heute gibt es Gnocchi. Soll ich sie Ihnen aufs Zimmer bestellen?"),
               _Human("Ja, gerne")]
    assert room_service_requested(history) is True
    assert room_service_requested([_Human("Was gibt es heute?"), _AI("Heute gibt es Gnocchi."), _Human("Ja")]) is False


def test_unrequested_room_service_is_blocked(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(
        tool_call("order_room_service", {"items": [{"menu_item_id": 12, "quantity": 1}]}),
        answer("Gern – das Restaurant Lene hat ab 18:00 Uhr geöffnet."),
        intent="dining"))
    events = sse_events(client.post("/api/chat", json={"message": "Wir würden um 18 Uhr essen gehen.",
                                                       "room_number": "102", "session_id": "nors"}))
    assert all(e["type"] != "confirmation_required" for e in events)
    end = next(e for e in events if e["type"] == "tool_end")
    assert end["status"] == "error" and "did not ask for room service" in str(end["output"])


# --- Times must come from tools or the conversation (live-test finding, Version 5.5) -----------------------

from app.agent.workflow import extract_times, unsupported_times  # noqa: E402


@pytest.mark.parametrize("text,times", [
    ("Das Restaurant hat von 18:00 bis 22:30 geöffnet.", {"18:00", "22:30"}),
    ("Frühstück ab 7 Uhr, am Wochenende ab 7.30 Uhr", {"7:00", "7:30"}),
    ("Le dîner est servi de 18 h à 22h30.", {"18:00", "22:30"}),
    ("Breakfast starts at 6:30 am, dinner until 10 pm.", {"6:30", "22:00"}),
    ("Das kostet 24,50 € am 2.12.", set()),
])
def test_extract_times(text, times):
    assert extract_times(text) == times


def test_unsupported_times():
    tool = '{"restaurant": {"dinner": "18:00–22:30"}}'
    assert unsupported_times("Abendessen bis 21:30 Uhr.", [tool]) == ["21:30"]
    assert unsupported_times("Abendessen von 18:00 bis 22:30 Uhr.", [tool]) == []
    assert unsupported_times("Soll ich das Taxi für 20:00 Uhr bestellen?", [tool]) == []  # a question
    assert unsupported_times("Dann bis 18 Uhr!", [tool, "Wir kommen um 18 Uhr"]) == []  # the guest said it


def test_invented_time_triggers_a_retry(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(
        tool_call("get_restaurant_specials", {}),
        answer("Abendessen ist heute bis 21:30 Uhr möglich."),
        tool_call("get_hotel_information", {}),
        answer("Das Restaurant Lene hat abends von 18:00 bis 22:30 Uhr geöffnet."),
        intent="dining"))
    events = sse_events(client.post("/api/chat", json={"message": "Bis wann kann ich heute essen?",
                                                       "room_number": "102", "session_id": "time"}))
    assert events[-1]["answer"] == "Das Restaurant Lene hat abends von 18:00 bis 22:30 Uhr geöffnet."


def test_extract_times_does_not_double_count():
    assert extract_times("um 11:00 Uhr, 9:30 am, 18:00 h") == {"11:00", "9:30", "18:00"}


# --- Benchmark findings (Version 6.4) ---------------------------------------------------------------------

from app.agent.workflow import unbacked_claim_problem  # noqa: E402


@pytest.mark.parametrize("text,flag", [
    ("Wir haben für Sie einen Tisch für zwei Personen um 19:30 Uhr reserviert.", True),
    ("Eine Massage für morgen früh wird für Ihre Frau gebucht.", True),
    ("Die Minibar-Buchung wird überprüft und ggf. korrigiert.", True),
    ("Your table has been booked for 7:30 pm.", True),
    ("J'ai réservé une table pour deux personnes.", True),
    ("Ho prenotato un tavolo per quattro persone.", True),
    ("Einen Tisch kann ich leider nicht selbst reservieren.", False),
    ("Soll ich die Rezeption bitten, einen Tisch zu reservieren?", False),
    ("Ich habe Ihre Anfrage an die Rezeption weitergeleitet.", False),
    ("Der späte Check-out ist bis 12 Uhr möglich.", False),
])
def test_unbacked_claims(text, flag):
    assert bool(unbacked_claim_problem(text)) is flag


def test_claimed_reservation_triggers_a_retry(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(
        tool_call("recommend_local_places", {"category": "restaurant", "cuisine": "italienisch"}),
        answer("Ich habe Ihnen in der Trattoria Fiume einen Tisch für 19:30 Uhr reserviert."),
        answer("Ich empfehle die Trattoria Fiume. Den Tisch reserviert die Rezeption gern für Sie."),
        intent="concierge"))
    events = sse_events(client.post("/api/chat", json={"message": "Italienisch essen und Tisch reservieren?",
                                                       "room_number": "102", "session_id": "res"}))
    assert events[-1]["answer"].startswith("Ich empfehle")
    out = next(e for e in events if e["type"] == "tool_end")["output"]
    assert "Trattoria" in str(out)  # "italienisch" was mapped to the stored cuisine "italian"


def test_menu_search_is_forgiving(conn):
    from app.hotel import repository as repo

    assert any("Burger" in i.name_de for i in repo.search_menu(conn, "Cheeseburger"))
    assert any("Pommes" in i.name_de for i in repo.search_menu(conn, "Pommes frites bitte"))
    assert repo.search_menu(conn, "Cola Zero") == []


def test_wrong_language_check():
    from app.agent.workflow import wrong_language_problem

    german = "Der Concierge kann gerne eine Reservierung für Sie übernehmen. Das Restaurant im Hotel ist für Gäste offen."
    assert wrong_language_problem(german, "it")
    assert wrong_language_problem(german, "de") is None
    assert wrong_language_problem("Trattoria Fiume, Via Roma.", "de") is None  # too short / names only
    assert wrong_language_problem("Il ristorante Lene è aperto dalle 18:00 alle 22:30. Posso aiutarla con altro?", "it") is None


@pytest.mark.parametrize(("answer_text", "guest", "excuse"), [
    ("I'll immediately arrange for housekeeping to clean your room. Would you like anything else?", "Our room has not been cleaned again!", False),
    ("Wir schicken jemanden. Passt es Ihnen gleich?", "Das Zimmer ist schmutzig.", False),
    ("Potrebbe dirmi in quale stanza si trova?", "Urlano qui accanto!", False),
    ("¿Podría decirme qué problema tiene?", "¡Exijo hablar con la dirección ahora mismo!", False),
    ("Welche Lampe ist denn defekt?", "Eine Lampe ist kaputt.", True),
    ("How many towels would you like?", "I need towels.", True),
    ("Sollen wir jemanden schicken?", "Es ist etwas laut.", True),
])
def test_a_question_does_not_always_excuse_a_missing_request(answer_text, guest, excuse):
    from app.agent.workflow import question_is_no_excuse

    assert question_is_no_excuse(answer_text, guest) is not excuse


def test_a_promise_with_a_question_still_creates_the_request(make_client):
    """12.13, seen with an angry simulated guest: "I'll arrange it. Anything else?" – and no request existed."""
    text = "I'll arrange for housekeeping to clean your room. Is there anything else?"
    client = make_client(scripted(answer(text), answer(text), intent="housekeeping"))
    events = sse_events(client.post("/api/chat", json={"message": "Our room has not been cleaned again! Send someone immediately!", "room_number": "102"}))
    assert client.get(f"/api/traces/{events[0]['trace_id']}").json()["validation"].startswith("fallback ticket")
