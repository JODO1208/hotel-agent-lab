"""Version 12.15: polite wishes without a model, the guest's language, cleaning complaints, "not meant that way"."""

import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.messages import HumanMessage

from app.agent import fallback
from app.agent.answers import CheckedAnswers
from app.agent.context import GuestContext
from app.agent.wishes import needs_cleaning, team_for
from app.hotel import guest_sim, proactive, satisfaction
from tests.test_proactive import _guest, _request, at, frozen  # noqa: F401
from tests.test_satisfaction_v12 import _complain, _one, desk  # noqa: F401


@pytest.mark.parametrize("text,team", [
    ("Könnten Sie mir bitte frische Handtücher aufs Zimmer bringen?", "housekeeping"), ("Any chance of getting an extra blanket?", "housekeeping"),
    ("Est-ce que je pourrais avoir un oreiller en plus ?", "housekeeping"), ("¿Podría tener una almohada extra?", "housekeeping"), ("Potrei avere un ferro da stiro?", "housekeeping"),
    ("Können Sie jemanden schicken? Die Heizung wird nicht warm.", "maintenance"), ("La télévision ne s'allume pas.", "maintenance"),
    # a question about a fact is no wish
    ("Wann wird das Zimmer gereinigt?", None), ("Is there an iron in the room?", None), ("Kann ich die Handtücher mit an den See nehmen?", None), ("Combien coûte le lit bébé ?", None),
    # nothing for these two teams
    ("Meine Schlüsselkarte funktioniert nicht.", None), ("Mir geht es nicht gut.", None), ("Please do not clean the room today.", None), ("Danke für die Handtücher!", None),
    ("Die Nachbarn sind so laut, können Sie jemanden schicken?", None)])
def test_a_wish_is_recognised_without_a_model(text, team):
    assert team_for(text) == team


def test_every_simulated_guest_reaches_the_right_team_without_a_model(monkeypatch):
    sent = []
    monkeypatch.setattr(fallback, "create_ticket", lambda ctx, dept, text, complaint=False: sent.append(dept) or SimpleNamespace(id=1))
    ctx, answers = SimpleNamespace(room_number="101", knowledge=None, db_path=""), CheckedAnswers(None)
    for s in guest_sim.SCENARIOS:
        for text in (t for texts in s.texts.values() for t in texts):
            sent.clear()
            asyncio.run(fallback.answer_without_model(ctx, [HumanMessage(text)], answers))
            assert s.expected == "open" or sent == ([] if s.expected == "none" else [s.expected]), text


def test_cleaning_goes_to_housekeeping_unless_there_is_more():
    assert needs_cleaning("Unser Zimmer wurde wieder nicht geputzt!") and needs_cleaning("The bathroom is filthy")
    assert not needs_cleaning("Our room is dirty, I want to speak to the manager") and not needs_cleaning("Das Zimmer muss heute nicht geputzt werden")


def test_the_tool_passes_a_cleaning_complaint_on(conn, settings):
    from app.agent.tools import create_service_request

    message = "Unser Zimmer wurde wieder nicht geputzt!"
    ctx = GuestContext(db_path=str(settings.database_path), today=None, room_number="305", guest_message=message)
    args = dict(department="front_desk", category="complaint", description="Zimmer wurde wieder nicht geputzt", priority="high", runtime=SimpleNamespace(context=ctx))
    create_service_request.func(**args)
    create_service_request.func(**args)  # the second one from the same message is the complaint itself
    rows = [r[0] for r in conn.execute("SELECT department FROM service_requests WHERE source_message = ? ORDER BY id", (message,))]
    assert rows == ["housekeeping", "front_desk"]


def test_the_hotel_writes_in_the_language_the_guest_uses(client, conn, frozen):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    before = proactive._language(conn, booking, "en")
    assert client.put("/api/demo/rooms/305/language", json={"language": "it"}).status_code == 204
    assert proactive._language(conn, booking, "en") == "it"
    client.post("/api/chat", json={"message": "Können Sie mir bitte ein Taxi rufen?", "room_number": "305"})
    assert proactive._language(conn, booking, "en") == "de"
    client.post("/api/chat", json={"message": "OK", "room_number": "305"})  # says nothing about the language
    assert proactive._language(conn, booking, "en") == "de"
    assert client.put("/api/demo/rooms/305/language", json={"language": "xx"}).status_code == 422
    assert before in proactive.LANGS


def test_not_meant_that_way_and_back(client, conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _complain(conn)
    signal = _one(conn, booking)["reasons"][0]["signal"]
    mara = conn.execute("SELECT id FROM staff WHERE first_name = 'Mara'").fetchone()[0]
    url = f"/api/team/guests/signals/{signal}/dismiss"
    assert client.post(url, json={"staff_id": mara}).status_code == 409
    assert client.post(url, json={"staff_id": desk}).status_code == 200 and _one(conn, booking) is None
    assert client.post(url, json={"staff_id": desk, "dismissed": False}).status_code == 200 and _one(conn, booking)["points"] == 40
    assert client.post("/api/team/guests/signals/99999/dismiss", json={"staff_id": desk}).status_code == 409
    assert satisfaction.reasons(conn)
