"""Version 13: rules for messages that are not written like in a phrase book."""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.agent import tools
from app.agent.context import GuestContext
from app.hotel import take_back
from app.agent.wishes import forgotten_team, lost_time, names_device, on_but_useless, reading_hint, settled


@pytest.mark.parametrize("text", [
    "Der Fernseher geht nicht … ach, jetzt läuft er doch wieder. Hat sich erledigt, danke!", "Sorry, my mistake, it was unplugged. Nobody needs to come.",
    "La tele no funciona… ah, ya va otra vez. No hace falta que venga nadie, gracias.", "The lamp was dead but it works again, never mind!"])
def test_settled(text):
    assert settled(text)


@pytest.mark.parametrize("text", [
    "Der Fernseher geht nicht.", "The TV thing is settled, never mind. Two towels please", "Never mind the TV, the shower is blocked.",
    "Die Dusche ist verstopft. Das mit dem Fernseher hat sich erledigt.", "Hat sich erledigt. Wann gibt es Frühstück?", "The shower is leaking. Never mind the noise."])
def test_not_settled(text):
    assert not settled(text)


def test_small_rules():
    assert names_device("tv la télé ne marche pas") and not names_device("Batterien für die Fernbedienung vom Fernseher") and not names_device("zwei Handtücher")
    assert lost_time("baby cot", "Please bring a baby cot, but only after 8 pm") and not lost_time("baby cot after 8 pm", "… only after 8 pm") and not lost_time("2 towels", "2 towels please")
    assert on_but_useless("Wie in der Sauna, obwohl die Klimaanlage läuft") and not on_but_useless("Bitte die Klimaanlage auf 20 Grad")
    assert "LAST" in reading_hint("Zwei Handtücher – ach nein, doch lieber ein Kissen") and "price limit" in reading_hint("nur, wenn er unter 25 Euro kostet")
    assert reading_hint("Könnten Sie mir bitte zwei Handtücher bringen?") == ""


def _call(db_path, room, message, **args):
    runtime = SimpleNamespace(context=GuestContext(db_path=str(db_path), today=date.today(), room_number=room, guest_message=message))
    return json.loads(tools.create_service_request.func(**{"priority": "normal", **args}, runtime=runtime))


def test_tool_corrects_team_and_keeps_the_time(client, db_path):
    db = db_path
    room = client.get("/api/demo/guests").json()[0]["room_number"]
    tv = _call(db, room, "Alright mate, telly's packed in, could someone have a look?", department="housekeeping", category="cleaning", description="packed in")
    assert tv["created"]["department"] == "maintenance" and "telly" in tv["created"]["description"] and tv["passed_to"] == "maintenance"
    cot = _call(db, room, "Please bring a baby cot, but only after 8 pm.", department="housekeeping", category="baby_cot", description="baby cot")
    assert cot["created"]["department"] == "housekeeping" and "8 pm" in cot["created"]["description"]
    with pytest.raises(tools.ToolInputError, match="two issues"):
        _call(db, room, "TV kaputt und zwei Handtücher", department="housekeeping", category="tv", description="TV funktioniert nicht und zwei Handtücher benötigt")
    with pytest.raises(tools.ToolInputError, match="settled"):
        _call(db, room, "Der Fernseher geht wieder. Hat sich erledigt!", department="maintenance", category="tv", description="Fernseher")


@pytest.mark.parametrize("text", ["Ach, lassen Sie, ich habe im Schrank noch welche gefunden.", "Forget it, I found some.", "Laissez tomber, j'en ai trouvé.", "Lasci stare, ne ho trovati.", "Déjelo, ya tengo."])
def test_forget_it(text):
    assert take_back.mind_changed(text)


def test_not_forget_it():
    assert not take_back.mind_changed("Lassen Sie bitte das Zimmer reinigen.") and not take_back.mind_changed("Don't forget the towels please.")


def test_only_the_right_request_is_cancelled(client, db_path):
    from app.db.connection import connect
    room = client.get("/api/demo/guests").json()[0]["room_number"]
    _call(db_path, room, "Zwei Handtücher bitte", department="housekeeping", category="towels", description="zwei Handtücher")
    conn = connect(db_path)
    try:
        again = "Der Fernseher geht wieder. Es muss niemand kommen."
        assert take_back.cancel_target(conn, room, again) is None
        tv = _call(db_path, room, "Der Fernseher ist aus", department="maintenance", category="tv", description="Fernseher geht nicht an")["created"]["id"]
        assert take_back.cancel_target(conn, room, again) == ("request", tv)
    finally:
        conn.close()


@pytest.mark.parametrize(("text", "asked", "team"), [
    ("Im Bad tropft der Wasserhahn, und Shampoo ist auch keins mehr da.", {"housekeeping"}, "maintenance"), ("Heating's stone cold and could we get an extra blanket?", {"housekeeping"}, "maintenance"),
    ("La TV non funziona e ci servirebbero anche due asciugamani.", {"maintenance"}, "housekeeping"), ("La TV non funziona e ci servirebbero due asciugamani.", {"maintenance", "housekeeping"}, None),
    ("Zwei Handtücher bitte.", {"housekeeping"}, None), ("Der Fernseher ist kaputt.", {"maintenance"}, None), ("Mir ist ein Glas kaputt gegangen, bitte ein Handtuch.", {"housekeeping"}, None),
    ("Die Glühbirne der Lampe ist kaputt, und bitte ein Handtuch.", {"housekeeping"}, None), ("Der Fernseher ist kaputt und zwei Handtücher bitte.", set(), None)])
def test_no_team_is_forgotten(text, asked, team):
    assert forgotten_team(text, asked) == team
