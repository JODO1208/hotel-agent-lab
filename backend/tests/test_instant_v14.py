"""Version 14: plain wishes without the model – the shortcut may refuse, but it may never be wrong."""

import json

import pytest

from app.agent import instant
from app.agent.languages import detect_language
from app.agent.patience import is_transient
from app.agent.router import training_set
from app.agent.wishes import heating_fault, only_asks, reading_hint, settled
from app.evals import frozen
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


@pytest.fixture(autouse=True)
def _on(settings):
    settings.instant_wishes = True  # off in the other tests: they check the way through the model with plain wishes


def _parse(text):
    fixed = instant.correct(text)
    return instant.parse(fixed, detect_language(fixed))


@pytest.mark.parametrize(("text", "what"), [
    ("Zwei Handtücher und eine Decke bitte", ["2 Handtücher", "1 × Decke"]), ("Could we have 3 pillows, please?", ["3 pillows"]), ("Est-ce que je pourrais avoir un oreiller en plus ?", ["1 × oreiller"]),
    ("¿Me podrían traer dos toallas más, por favor?", ["2 toallas"]), ("Mi serve una coperta in più.", ["1 × coperta"]), ("We ran out of toilet paper.", ["toilet paper"]), ("2 hantücher bitte", ["2 Handtücher"])])
def test_plain_wishes(text, what):
    assert [w.description for w in _parse(text)] == what


@pytest.mark.parametrize(("text", "category", "priority"), [
    ("Der Fernseher geht nicht an.", "tv", "normal"), ("L'aria condizionata in camera non funziona.", "air_conditioning", "high"), ("There's no hot water in the shower.", "hot_water", "high"),
    ("L'évacuation de la douche est bouchée.", "drain", "normal"), ("Die Heizung bleibt kalt.", "heating", "high")])
def test_plain_faults(text, category, priority):
    [w] = _parse(text)
    assert (w.department, w.category, w.priority, w.description) == ("maintenance", category, priority, text)


@pytest.mark.parametrize("text", [
    "Bitte keine Handtücher mehr.", "Zwei Handtücher für Zimmer 301 bitte", "Two towels please, but not the scratchy ones", "Haben Sie Bademäntel?", "Bitte morgen früh zwei Handtücher", "My towel is wet",
    "Two pillows and a taxi please", "Die Heizung im Flur geht nicht.", "20 Handtücher bitte", "Das WLAN funktioniert nicht, wie lautet das Passwort?", "Bitte eine Decke um 18 Uhr", "Funktioniert das WLAN nicht?",
    "Der Fernseher geht nicht, bitte zwei Handtücher", "Wo sind die Handtücher bitte?", "Could you take the towels please", "Die Klimaanlage ist schon wieder kaputt! Für das Geld ist das der reinste Hohn!",
    "Ein Handtuch – ach nein, doch lieber ein Kissen bitte", "Der Fernseher geht nicht. Hat sich erledigt!"])
def test_everything_else_is_for_the_model(text):
    assert _parse(text) is None


def test_never_against_the_router_examples():
    wrong = [(intent, text) for text, intent in training_set() if (w := _parse(text)) and w[0].department != intent]
    assert wrong == []


def test_typos():
    assert instant.typos("je voudrais une serviete") == {"serviete": "serviette"} and instant.typos("two towles") == {"towles": "towels"}
    for fine in ("I saw the tower and want a shower, please book dinner", "Eine Wanderung durch die Altstadt, bitte", "We are eating at the meeting", "Ich möchte in Ruhe rauchen"):
        assert instant.typos(fine) == {}


def test_heating_fault():
    assert heating_fault("Ah, e il riscaldamento resta freddo.") and heating_fault("The heating is on full and it is still freezing") and heating_fault("Wie in der Sauna, obwohl die Klimaanlage läuft")
    assert not heating_fault("Mir ist kalt, bitte stellen Sie die Heizung auf 23 Grad") and not heating_fault("Mir ist kalt") and not heating_fault("Wie warm ist der Pool?")


def _requests(client, room):
    return client.get(f"/api/demo/rooms/{room}/overview").json()["service_requests"]


def test_wish_needs_no_model(make_client):
    model = scripted(answer("MODEL"))
    client = make_client(model)
    before = len(_requests(client, "301"))
    final = sse_events(client.post("/api/chat", json={"message": "Zwei Handtücher und ein Kissen bitte", "room_number": "301", "session_id": "w"}))[-1]
    assert final["served_from"] == "wish" and "2 Handtücher, 1 × Kissen" in final["answer"]
    assert len(_requests(client, "301")) == before + 2


def test_unknown_word_goes_to_the_model(make_client):
    client = make_client(scripted(tool_call("create_service_request", {"department": "housekeeping", "category": "towels", "description": "zwei weiche Handtücher", "priority": "normal"}),
                                  answer("Kommt."), intent="housekeeping"))
    final = sse_events(client.post("/api/chat", json={"message": "Zwei besonders weiche Handtücher bitte", "room_number": "301", "session_id": "w2"}))[-1]
    assert final["served_from"] == "model" and final["answer"] == "Kommt."


def test_price_limit(make_client, db_path):
    from app.db.connection import connect

    client = make_client(scripted(answer("MODEL")))
    conn = connect(db_path)
    try:
        good, bad = instant.limited_order(conn, "Einen Lumen Burger aufs Zimmer, aber nur unter 25 Euro"), instant.limited_order(conn, "One Lumen Burger to my room, only if it is under 12 euros")
        assert good.fits and not bad.fits and good.price == 21
        assert instant.limited_order(conn, "Un hamburger in camera, per favore, ma solo se costa meno di 25 euro.").fits
        for text in ("Ein Burger ohne Zwiebeln aufs Zimmer, nur unter 25 Euro", "Zwei Burger aufs Zimmer, nur unter 25 Euro", "Kostet der Burger aufs Zimmer unter 25 Euro?", "Ein Taxi, nur wenn es unter 25 Euro kostet"):
            assert instant.limited_order(conn, text) is None
        orders = conn.execute("SELECT COUNT(*) FROM room_service_orders").fetchone()[0]
        final = sse_events(client.post("/api/chat", json={"message": "One Lumen Burger to my room, only if it is under 12 euros", "room_number": "301", "session_id": "p"}))[-1]
        assert "€21" in final["answer"] and "€12" in final["answer"] and conn.execute("SELECT COUNT(*) FROM room_service_orders").fetchone()[0] == orders
    finally:
        conn.close()


def test_price_limit_that_fits_asks_for_confirmation(make_client, monkeypatch):
    monkeypatch.setattr("app.agent.tools.room_service_hours", lambda conn: ("06:30-23:00", True))
    client = make_client(scripted(answer("Bestellt.")))
    last = sse_events(client.post("/api/chat", json={"message": "Einen Lumen Burger aufs Zimmer, aber nur unter 25 Euro", "room_number": "301", "session_id": "q"}))[-1]
    assert last["type"] == "confirmation_required" and last["confirmation"]["kind"] == "room_service_order" and last["confirmation"]["amount"] == 21


def test_sealed_set_is_sealed(capsys):
    from app.agent.router_learning import LearningStore, _norm

    rows = frozen.messages()
    assert len(rows) == 40 and {r["kind"] for r in rows} == set(frozen.KIND)
    protected = LearningStore._protected()[1]
    assert all(_norm(r["text"]) in protected for r in rows)
    s = frozen.summary([{**rows[0], "outcome": "correct", "seconds": 1.0}, {**rows[1], "outcome": "error", "seconds": 3.0}])
    assert s["correct"] == 1 and s["kinds"]["plain"]["errors"] == 1 and rows[1]["text"] not in json.dumps(s)


@pytest.mark.parametrize("text", ["Kosten Bademäntel extra?", "Wann werden die Handtücher gewechselt?", "Are the slippers included?", "Dois-je rendre le peignoir ?", "¿Hay que pagar por una almohada más?"])
def test_a_question_is_no_order(text):
    assert only_asks(text) and _parse(text) is None


@pytest.mark.parametrize("text", ["Könnte ich noch ein Kissen haben?", "Kennts ma no a Handtuach bringa?", "Warum geht der Fernseher nicht?", "Gibt es noch Seife? Hier fehlt sie.", "Any chance of a couple more towels, love?",
    "Wo bleiben die Handtücher?", "Wann kommt endlich jemand?", "When will my towels arrive?", "Où sont mes serviettes ?", "¿Cuándo llegan las toallas?", "Quando arrivano gli asciugamani?"])
def test_a_wish_is_no_question(text):
    assert not only_asks(text)


def test_praise():
    assert settled("Das Bett ist herrlich, danke!") and settled("The bathrobe is lovely, thank you") and settled("Thanks for the quick repair, the shower works perfectly now.")
    assert not settled("Das Zimmer ist toll, aber die Heizung bleibt kalt.") and not settled("Super, dann bitte noch ein Kissen") and not settled("The room is great, the tap is dripping")


def test_a_question_misread_as_a_wish_creates_nothing(make_client):
    client = make_client(scripted(answer("Bademäntel kosten nichts extra."), intent="housekeeping"))
    before = len(_requests(client, "301"))
    final = sse_events(client.post("/api/chat", json={"message": "Kosten Bademäntel extra?", "room_number": "301", "session_id": "f"}))[-1]
    assert final["intent"] == "hotel_info" and len(_requests(client, "301")) == before


def test_an_empty_answer_of_the_model_is_tried_again():
    assert is_transient(ValueError("No generations found in stream.")) and not is_transient(ValueError("bad json"))


@pytest.mark.parametrize("text", ["Great. Oh, and the heating stays cold.", "Super! Und die Heizung bleibt kalt.", "Perfect, now the shower", "Wunderbar. Zwei Handtücher", "Parfait. Le chauffage reste froid."])
def test_praise_with_something_else_is_not_settled(text):
    assert not settled(text)


def test_halb_acht_is_half_past_seven():
    assert "7:30 in the morning or 19:30" in reading_hint("Morgen um halb acht.") and "12:30" in reading_hint("um halb eins")
    assert "BEFORE" not in reading_hint("Ein halbes Hähnchen") and "BEFORE" not in reading_hint("Tomorrow at half past seven")
