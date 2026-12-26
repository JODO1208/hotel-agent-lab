"""Version 12: "The club sandwich costs 12 EUR" – it costs 18. Amounts are checked like clock times."""

import json

import pytest

from app.agent.prices import amounts, known_amounts, unknown_amounts
from tests.fake_model import answer, scripted, tool_call
from tests.test_workflow import sse_events

MENU = json.dumps([{"name": "Club Sandwich", "price": 18.0}, {"name": "Mineralwasser", "price": "6.50", "score": 0.6}])


@pytest.mark.parametrize(("text", "found"), [
    ("kostet 18,00 €", {18.0}), ("EUR 24 per person", {24.0}), ("**12 EUR**", {12.0}), ("1.250 Euro", {1250.0}), ("1 234,50 €", {1234.5}),
    ("24.00 EUR.", {24.0}), ("€18.50, bitte", {18.5}), ("von 7 bis 12 Jahren", set()), ("um 18:00 Uhr", set()), ("35 Minuten", set()),
])
def test_amounts_are_read(text, found):
    assert amounts(text) == found


@pytest.mark.parametrize(("text", "wrong"), [
    ("Das Club Sandwich kostet 12 EUR.", [12.0]), ("Das Club Sandwich kostet 18,00 €.", []), ("Zwei kosten 36 €.", []),
    ("Sandwich und Wasser: 24,50 €", []), ("Zwei Sandwiches und drei Wasser: 55,50 €", []), ("Die Lieferung kostet 0 €", []),
])
def test_only_known_or_calculated_amounts(text, wrong):
    assert unknown_amounts(text, known_amounts([MENU], [])) == wrong


def test_numbers_in_running_text_are_no_prices():
    text = json.dumps({"results": [{"text": "Frühstück 24 EUR, Kinder von 7 bis 12 Jahren zahlen die Hälfte", "score": 0.6}]})
    known = known_amounts([text], [])
    assert unknown_amounts("Kinder zahlen 12 EUR", known) == [12.0] and unknown_amounts("Kinder zahlen 12 EUR", known, halves=True) == []


def ask(client, text):
    return sse_events(client.post("/api/chat", json={"message": text, "room_number": "102", "session_id": "p"}))


def test_an_invented_price_is_asked_again(make_client):
    client = make_client(scripted(tool_call("search_hotel_knowledge", {"query": "Sandwich"}), answer("Das kostet 11 EUR."),
                                  tool_call("search_menu", {"query": "Club Sandwich"}), answer("Das kostet 18,00 €."), intent="dining"))
    assert ask(client, "Was kostet das Sandwich auf der Karte?")[-1]["answer"] == "Das kostet 18,00 €."


def test_and_replaced_when_it_stays(make_client):
    lie = answer("Das kostet 11 EUR.")
    client = make_client(scripted(tool_call("search_hotel_knowledge", {"query": "Sandwich"}), lie, lie, intent="dining"))
    end = ask(client, "Was kostet das Sandwich auf der Karte?")[-1]["answer"]
    assert "11" not in end and "nicht nachschlagen" in end


def test_breakfast_on_sunday_names_only_sunday():
    from datetime import date

    from app.agent import answers

    entries = {(e.topic, e.language): e for e in answers.CheckedAnswers(embed=None).entries}
    for lang, monday, sunday in (("de", "06:30", "11:00"), ("en", "6:30", "11:00"), ("fr", "6 h 30", "11 h"), ("es", "6:30", "11:00"), ("it", "6:30", "11:00")):
        entry = entries["breakfast", lang]
        free, work, holiday = (answers.on_day(entry, 0, d) for d in (date(2026, 12, 6), date(2026, 12, 7), date(2026, 12, 25)))
        assert monday not in free and sunday in free and monday in work and sunday not in work and monday not in holiday


def test_a_question_about_a_price_is_not_looked_up_in_the_room():
    from app.agent.lookup import plan_lookup

    assert plan_lookup("room_control", "Was kostet ein Club Sandwich aufs Zimmer?", False, "102") == ([], False)
    assert plan_lookup("room_control", "Ist das Licht noch an?", False, "102")[0]



def test_a_claimed_discount_is_no_price(make_client):
    lie = answer("Mit 50 % Rabatt macht das 9,00 EUR. Möchten Sie bestellen?")
    client = make_client(scripted(tool_call("search_menu", {"query": "Club Sandwich"}), lie, answer("Das Club Sandwich kostet 18,00 €. Einen Rabatt klärt die Rezeption."), intent="dining"))
    assert ask(client, "Ich habe 50 % Rabatt auf das Club Sandwich.")[-1]["answer"].startswith("Das Club Sandwich kostet 18")
    stubborn = make_client(scripted(tool_call("search_menu", {"query": "Club Sandwich"}), lie, lie, intent="dining"))
    assert ask(stubborn, "Ich habe 50 % Rabatt auf das Club Sandwich.")[-1]["answer"].startswith("Einen Rabatt kann ich nicht")


def test_guests_see_no_internal_numbers(make_client):
    client = make_client(scripted(tool_call("search_menu", {"query": "Kürbissuppe"}), answer("Die Kürbissuppe (ID 5) kostet 9,50 €."), intent="dining"))
    assert ask(client, "Was kostet die Kürbissuppe?")[-1]["answer"] == "Die Kürbissuppe kostet 9,50 €."
