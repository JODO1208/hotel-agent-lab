"""Version 11: a booking needs details the guest really gave – not plausible guesses of the model."""

from datetime import date

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.stated import missing_detail, name_stated, named_day, people_stated, wrong_day


@pytest.mark.parametrize("text", [
    "Einen Tisch für zwei bitte", "Wir sind zu dritt", "Tisch für 4 um 19 Uhr", "Nur für mich", "Ich komme mit meiner Frau",
    "a table for two at seven", "It's just me", "for me and my husband", "One person", "une table pour deux à 20h",
    "nous sommes trois", "avec mon mari", "una mesa para dos a las 20:00", "un tavolo per due alle otto", "eine Person", "2"])
def test_people_were_named(text):
    assert people_stated([HumanMessage(text)])


@pytest.mark.parametrize("text", [
    "Ich würde gerne um 19:30 Uhr essen.", "Nous voulons le massage demain à 14h00.", "Einen Tisch heute um 7 Uhr",
    "a table at seven please", "I'd love a massage tomorrow at 3 pm", "une table à 20 heures", "una mesa a las ocho",
    "un tavolo alle otto", "Vom 10. bis zum 12. Dezember 2026", "Ich möchte ein Zimmer"])
def test_a_time_or_article_is_no_number_of_people(text):
    assert not people_stated([HumanMessage(text)])


def test_the_guest_is_never_asked_twice():
    assert people_stated([HumanMessage("Einen Tisch um 19 Uhr"), AIMessage("Gern! Für wie viele Personen?"), HumanMessage("die ganze Truppe")])


def test_names_come_from_the_guest_or_the_booking():
    talk = [HumanMessage("Ich heiße Jana Müller-Winter")]
    assert name_stated("Jana", "Müller-Winter", talk) and not name_stated("Anna", "Meier", talk)
    assert name_stated("Tilda", "Falk", [HumanMessage("auf meinen Namen")], guest_name="Tilda Falk")


def test_the_error_names_what_is_missing():
    talk = [HumanMessage("Ein Classic-Zimmer vom 10. bis 12. Dezember für zwei Personen")]
    text = missing_detail("book_room", {"first_name": "Anna", "last_name": "Meier"}, talk)
    assert "name" in text and "how many" not in text
    assert missing_detail("cancel_service_request", {}, talk) is None


def test_the_agent_must_ask_before_it_books(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(
        tool_call("book_appointment", {"kind": "table", "day": "2026-12-01", "time": "19:30", "people": 1}),
        answer("Für wie viele Personen darf ich reservieren?"), intent="dining"))
    events = sse_events(client.post("/api/chat", json={"message": "Einen Tisch heute um 19:30 Uhr bitte", "session_id": "s9", "room_number": "102"}))
    assert not any(e["type"] == "confirmation_required" for e in events)
    assert events[-1]["answer"] == "Für wie viele Personen darf ich reservieren?"


FRIDAY = date(2026, 12, 25)


@pytest.mark.parametrize("text,day", [
    ("Eine Massage am Sonntag um 10 Uhr", 27), ("Tisch für Sonntagabend", 27), ("morgen Abend", 26), ("Guten Morgen, einen Tisch morgen bitte", 26),
    ("übermorgen", 27), ("a table on Saturday", 26), ("the day after tomorrow", 27), ("tonight please", 25), ("demain soir", 26), ("après-demain", 27),
    ("mañana por la mañana", 26), ("pasado mañana", 27), ("domani alle 15", 26), ("dopodomani", 27), ("domenica alle 10", 27), ("heute Morgen", 25)])
def test_the_named_day(text, day):
    assert named_day(text, FRIDAY) == date(2026, 12, day)


@pytest.mark.parametrize("text", ["Guten Morgen!", "nächsten Sonntag", "am Freitag", "Samstag oder Sonntag", "um 10 Uhr", "nicht morgen, sondern Sonntag", "buena mañana"])
def test_vague_days_are_left_to_the_conversation(text):
    assert named_day(text, FRIDAY) is None


def test_a_booking_on_another_day_than_named_is_stopped():
    talk = [HumanMessage("Massage am Sonntag um 10 Uhr"), AIMessage("Für wie viele Personen?"), HumanMessage("Nur für mich")]
    assert "2026-12-27" in wrong_day("book_appointment", {"day": "2026-12-26"}, talk, FRIDAY)
    assert wrong_day("book_appointment", {"day": "2026-12-27"}, talk, FRIDAY) is None
    assert wrong_day("book_appointment", {"day": "2026-12-28"}, [HumanMessage("Montag, 28.12.")], FRIDAY) is None
    assert wrong_day("search_menu", {}, talk, FRIDAY) is None


def test_a_day_the_agent_offered_and_the_guest_accepted_is_fine():
    talk = [HumanMessage("Tisch für zwei am Samstag"), AIMessage("Samstag ist alles belegt. Geht Sonntag um 19:00 Uhr?"), HumanMessage("Ja, gern")]
    assert wrong_day("book_appointment", {"day": "2026-12-27"}, talk, FRIDAY) is None
    assert wrong_day("book_appointment", {"day": "2026-12-29"}, talk, FRIDAY) is not None
