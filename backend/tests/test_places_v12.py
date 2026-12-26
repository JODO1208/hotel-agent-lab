"""Version 12: the "Café am Fluss" does not exist – no invented addresses for guests."""

import json

import pytest

from app.agent.places import invented_places
from tests.fake_model import answer, scripted, tool_call
from tests.test_workflow import sse_events


@pytest.mark.parametrize(("text", "invented"), [
    ("Probieren Sie das **Café am Fluss** – sehr gemütlich.", ["Café am Fluss"]),
    ("Wir empfehlen die „Trattoria della Luna“.", ["Trattoria della Luna"]),
    ("Try the Bistro Blue Heron.", ["Bistro Blue Heron"]),
    ("Das **Museum am Fluss** hat geöffnet, danach ins Restaurant Kaito.", []),
    ("Restaurants in der Nähe: **Trattoria Fiume**, Osteria Ponte Vecchio", []),
    ("Heute Abend gibt es im Restaurant **Kürbis-Gnocchi**.", []),
    ("Unser Restaurant Lene und die Kupferbar freuen sich auf Sie.", []),
])
def test_named_places_are_looked_up(settings, make_client, text, invented):
    make_client()  # creates the database
    assert invented_places(text, [], settings.database_path, None) == invented


def test_a_place_the_guest_named_is_no_invention(settings, make_client):
    make_client()
    assert invented_places("Das Café Blum kenne ich leider nicht.", ["Kennen Sie das Café Blum?"], settings.database_path, None) == []


def test_an_unknown_kind_of_place_is_no_error(make_client):
    client = make_client(scripted(tool_call("recommend_local_places", {"category": "cafe"}), answer("Ein geprüftes Café habe ich nicht."), intent="concierge"))
    events = sse_events(client.post("/api/chat", json={"message": "Welches Café empfehlen Sie?", "room_number": "102", "session_id": "c"}))
    end = next(e for e in events if e["type"] == "tool_end")
    out = json.loads(end["output"]) if isinstance(end["output"], str) else end["output"]
    assert "no 'cafe'" in out["note"] and len(out["places"]) >= 5 and any("Kupferbar" in x for x in out["in_the_hotel"])


def test_an_invention_is_asked_again_and_then_replaced(make_client):
    lie = answer("Gehen Sie ins **Café am Fluss**.")
    client = make_client(scripted(tool_call("recommend_local_places", {"category": "cafe"}), lie, lie, intent="concierge"))
    events = sse_events(client.post("/api/chat", json={"message": "Welches Café empfehlen Sie?", "room_number": "102", "session_id": "c"}))
    assert "keinen geprüften Tipp" in events[-1]["answer"] and "Fluss" not in events[-1]["answer"]
