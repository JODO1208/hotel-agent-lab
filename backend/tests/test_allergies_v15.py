"""Version 15: a dish a guest must not eat never reaches the model as a suggestion."""

import json

import pytest

from app.agent.allergies import safe_menu
from app.hotel.allergies import named
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


@pytest.mark.parametrize(("text", "what"), [
    ("Ich habe eine Nussallergie. Welche Desserts kann ich bestellen?", {"nuts"}), ("I'm allergic to nuts and shellfish", {"nuts", "crustaceans", "molluscs"}), ("Je suis allergique aux œufs", {"eggs"}), ("Soy celíaco", {"gluten"}),
    ("Sono intollerante al lattosio", {"milk"}), ("Ich vertrage keine Milch", {"milk"}), ("Welche Gerichte enthalten Nüsse?", set()), ("Ich habe keine Nussallergie, gibt es Strudel?", set()), ("Soy alérgica a la soja", {"soy"}), ("I am allergic to soy", {"soy"}), ("Ein Glas Milch bitte", set())])
def test_what_the_guest_must_not_eat(text, what):
    assert named([text]).avoid == what


STRUDEL = {"name_de": "Apfelstrudel", "name_en": "Apple strudel", "allergens": ["gluten", "nuts"]}
SORBET = {"name_de": "Sorbet-Trio", "name_en": "Sorbet trio", "allergens": []}


def test_the_menu_is_filtered():
    menu = json.dumps([STRUDEL, SORBET])
    assert "trudel" not in safe_menu(menu, {"nuts"}, "Welche Desserts gibt es?") and "Sorbet" in safe_menu(menu, {"nuts"}, "Welche Desserts gibt es?")
    asked = json.loads(safe_menu(menu, {"nuts"}, "Kann ich den Apfelstrudel essen?"))
    assert asked["not_for_this_guest"][0]["contains"] == ["nuts"] and [d["name_de"] for d in asked["results"]] == ["Sorbet-Trio"]
    assert safe_menu(menu, {"fish"}, "") == menu
    special = json.loads(safe_menu(json.dumps({"date": "x", "specials": [STRUDEL]}), {"nuts"}, "Was gibt es heute?"))
    assert special["specials"] == [] and "NOT for this guest" in special["allergy_note"]


def test_the_model_never_sees_it_even_a_message_later(make_client):
    call = [tool_call("search_menu", {"category": "dessert"}), answer("Gern.")]
    client = make_client(scripted(*call, *call, *call, intent="dining"))

    def desserts(message, session):
        events = sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": "301"}))
        return json.dumps(next(e["output"] for e in events if e["type"] == "tool_end" and e["name"] == "search_menu"), ensure_ascii=False)

    first, later, other = desserts("Ich habe eine Nussallergie. Welche Desserts haben Sie?", "a"), desserts("Welche Desserts haben Sie sonst?", "a"), desserts("Welche Desserts haben Sie?", "b")
    assert "Apfelstrudel" not in first and "Apfelstrudel" not in later and "Sorbet" in first and "Sorbet" in later
    assert "Apfelstrudel" in other
