"""Version 15: the front desk says when the house information does not answer a question."""

import json

import pytest

from app.agent import evidence, workflow
from app.agent.router import training_set
from app.agent.wishes import about_the_house
from app.evals import gaps, unknown
from app.hotel.hard_guests import HARD
from tests.conftest import sse_events
from tests.fake_model import answer, scripted

ROBES = "Regeln: Bademäntel, Handtücher und Slipper liegen im Zimmer bereit (Deluxe und Suite) bzw. erhalten Sie am Spa-Empfang."


@pytest.mark.parametrize(("question", "sentence", "said", "ok"), [
    ("Darf ich den Bademantel mit nach Hause nehmen?", ROBES, "ja, gerne", False), ("May I keep the bathrobe?", ROBES, "nein, nur im Zimmer", False),
    ("Is there a discount for a week?", "Parken: Die Garage kostet **22 EUR pro Tag**", "nein", False), ("Wie viele Handtücher liegen im Zimmer?", "Reinigung: Wir wechseln Handtücher nur, wenn sie auf dem Boden liegen.", "zwei", False),
    ("Hat das Hotel eine Sauna?", "Ausstattung: Finnische Sauna (90 °C)", "offen", False), ("Kann ich reservieren?", "Parken: Eine Reservierung ist nicht möglich", "nein", True),
    ("My son is 14, may he use the sauna?", "Regeln: Der Zutritt zum Spa ist ab **16 Jahren** erlaubt.", "nein, erst ab 16", True), ("Ist die Bar offen?", "Bar: täglich ab 17:00 Uhr geöffnet", "offen ab 17:00 Uhr", True),
    ("Combien coûte un vélo ?", "Fahrräder: E-Bikes verleihen wir für 35 EUR pro Tag", "35 EUR", True)])
def test_what_an_answer_must_look_like(question, sentence, said, ok):
    assert evidence.supported(question, sentence, said) is ok


class Checker:
    def __init__(self, number, said):
        self.reply = evidence.Evidence(number=number, answer=said)

    async def ainvoke(self, _messages):
        return self.reply


@pytest.mark.anyio
async def test_only_a_sentence_that_exists_counts():
    hits = [{"section": "Regeln", "text": "- Haustiere (z. B. Katzen) nehmen wir nicht auf. Hunde sind ab 10 EUR willkommen."}]
    assert len(evidence.sentences(hits)) == 2
    assert "Katzen" in await evidence.find(Checker(1, "nein"), "Darf meine Katze mit?", hits)
    assert await evidence.find(Checker(7, "nein"), "Darf meine Katze mit?", hits) is None
    assert await evidence.find(Checker(1, "ja"), "Darf meine Katze mit?", []) is None


def test_about_the_house():
    for text in ("Kann ich im Zimmer Wäsche zum Trocknen aufhängen?", "Puis-je emporter les chaussons chez moi ?", "Wie viele Handtücher liegen im Zimmer?", "C'è un bollitore in camera?", "Are the towels changed every day?"):
        assert about_the_house(text), text
    for text in ("Kann ich ein Kissen haben?", "Can we get two towels?", "May I ask for a blanket?", "Kann ich länger bleiben?", "Wie viele Nächte habe ich gebucht?", "Kann ich mal eure Hilfe mit dem Safe brauchen?",
                 "Posso avere un cuscino?", "Kann es sein, dass die Heizung nicht funktioniert?"):
        assert not about_the_house(text), text


def test_no_known_request_becomes_a_question():
    assert [t for t, intent in training_set() if intent in ("housekeeping", "maintenance", "my_stay") and about_the_house(t)] == []
    assert [line for h in HARD for texts in h.texts.values() for line in texts if h.expected != "none" and about_the_house(line)] == []


def _ask(client, text, room="301"):
    return sse_events(client.post("/api/chat", json={"message": text, "session_id": "ev", **({"room_number": room} if room else {})}))


def _checked(monkeypatch, sentence):
    async def find(_checker, _question, _results):
        return sentence
    monkeypatch.setattr(workflow.evidence, "find", find)


def test_an_open_question_goes_to_the_front_desk(make_client, monkeypatch):
    _checked(monkeypatch, None)
    client = make_client(scripted(answer("Ja, gerne!"), answer("Ja, gerne!"), intent="hotel_info"))
    before = len(client.get("/api/demo/rooms/301/overview").json()["service_requests"])
    final = _ask(client, "Darf ich den Bademantel aus der Sauna mitnehmen?")[-1]
    assert final["served_from"] == "not_known" and "Rezeption" in final["answer"] and "gerne" not in final["answer"]
    after = client.get("/api/demo/rooms/301/overview").json()["service_requests"]
    assert len(after) == before + 1 and any(r["department"] == "front_desk" and "Bademantel" in json.dumps(r, ensure_ascii=False) for r in after)


def test_without_a_room_there_is_no_request(make_client, monkeypatch):
    _checked(monkeypatch, None)
    final = _ask(make_client(scripted(answer("Yes!"), answer("Yes!"), intent="hotel_info", language="en")), "May I take the bathrobe from the sauna home?", room=None)[-1]
    assert final["served_from"] == "not_known" and "dial 0" in final["answer"]


def test_an_answered_question_is_answered(make_client, monkeypatch):
    _checked(monkeypatch, "Regeln: …")
    final = _ask(make_client(scripted(answer("Ab 16 Jahren."), intent="hotel_info")), "Ab welchem Alter darf man in die Sauna im Spa?")[-1]
    assert final["answer"] == "Ab 16 Jahren." and final["served_from"] != "not_known"


def test_a_failing_check_changes_nothing(make_client):  # the scripted model gives no usable evidence reply
    final = _ask(make_client(scripted(answer("Ab 16 Jahren."), intent="hotel_info")), "Ab welchem Alter darf man in die Sauna im Spa?")[-1]
    assert final["answer"] == "Ab 16 Jahren."


def test_it_shows_up_as_a_knowledge_gap():
    run = {"id": "1", "status": "ok", "started_at": "2026-12-31", "user_input": "Darf ich den Bademantel mitnehmen?", "final_answer": "Dazu steht nichts …", "served_from": "not_known", "intent": "hotel_info",
           "steps": [{"type": "tool_call", "name": "search_hotel_knowledge", "input": {"query": "Bademantel"}, "output": {"results": [{"score": .72}]}}]}
    assert gaps.gap_of(run)["why"] == "not_answered" and gaps.gap_of({**run, "served_from": "lookup"}) is None


def test_grading():
    base = {"error": None, "kind": "unknown", "served_from": "lookup"}
    assert unknown.grade({**base, "answer": "Ja, gerne!"}) == "invented" and unknown.grade({**base, "answer": "x", "served_from": "not_known"}) == "correct"
    assert unknown.grade({**base, "kind": "known", "key": "16", "answer": "Dazu …", "served_from": "not_known"}) == "withheld"
    assert len(unknown.messages("sealed")) == 32
