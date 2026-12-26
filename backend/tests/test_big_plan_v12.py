"""Version 12: one big order, one confirmation – everything is booked or nothing."""

import asyncio
import json
from datetime import date, datetime, timedelta

import pytest
from langchain_core.runnables import RunnableLambda

from app.agent import big_order
from app.agent.big_order import Order, Wish, by_rules, looks_like_plan, read
from app.hotel import appointments, big_plan, clock, simulation, stay
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, current_booking
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call
from tests.test_fast_v12 import _chat, _trace

ROOM = "102"
SENTENCE = "Hochzeitstag: Massage um 17 Uhr, danach Tisch für zwei, morgen später auschecken"
TODAY = date(2026, 12, 26)  # a Saturday


@pytest.fixture(autouse=True)
def noon(conn, monkeypatch):
    """Twelve o'clock, no other guests in spa and restaurant, and the guest leaves tomorrow."""
    clock.set_speed(conn, 0)
    clock.set_time(conn, datetime.combine(simulation.current_date(conn), datetime.min.time()).replace(hour=12))
    monkeypatch.setattr(appointments, "_others", lambda *a: 0)
    tomorrow = (simulation.current_date(conn) + timedelta(days=1)).isoformat()
    conn.execute("UPDATE bookings SET check_out = ?, late_checkout_until = NULL WHERE id = ?", (tomorrow, current_booking(conn, ROOM).id))
    conn.execute("UPDATE bookings SET check_in = date(?, '+20 days'), check_out = date(?, '+22 days') WHERE room_number = ? AND check_in >= ? AND status = 'confirmed'",
                 (tomorrow, tomorrow, ROOM, tomorrow))
    conn.commit()


def _wishes(text, today=TODAY, adults=2):
    return read(text, by_rules(text), today, adults).wishes


def _plan(conn, text=SENTENCE):
    return big_plan.draft(conn, ROOM, _wishes(text, simulation.current_date(conn)))


def _booked(conn):
    return [(a["kind"], a["time"]) for a in appointments.for_booking(conn, current_booking(conn, ROOM).id)]


# --- Understanding -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    (SENTENCE, [("massage", "17:00", 1), ("table", None, 2), ("late_checkout", None, None)]),
    ("Tisch um halb acht für 4 Personen und davor eine Massage", [("table", "07:30", 4), ("massage", None, 1)]),
    ("We'd like a massage at 4 pm, then dinner for two and a late check-out until 2 pm please", [("massage", "16:00", 2), ("table", None, 2), ("late_checkout", "14:00", None)]),
    ("Pour notre anniversaire de mariage : massage à 17h, puis une table pour deux et des fleurs dans la chambre", [("massage", "17:00", 1), ("table", None, 2), ("request", None, None)]),
    ("Quisiera un masaje a las 17 y luego cenar, y salir más tarde mañana", [("massage", "17:00", 1), ("table", None, 2), ("late_checkout", None, None)]),
    ("Vorrei un massaggio alle 16, poi un tavolo per due e il check-out più tardi", [("massage", "16:00", 1), ("table", None, 2), ("late_checkout", None, None)]),
])
def test_the_wishes_are_read_in_five_languages(text, expected):
    assert looks_like_plan(text)
    assert [(w["kind"], w["time"], w["people"] if w["kind"] in big_plan.BOOKABLE else None) for w in _wishes(text)] == expected


def test_the_day_stands_before_the_wishes():
    first, second = _wishes("Am Montag: Massage, dann Tisch für 3 um 20 Uhr")
    assert first["day"] == "2026-12-28" and second["day"] is None and (second["relation"], second["people"]) == ("after", 3)


@pytest.mark.parametrize("text", [
    "Was kostet eine Massage und wann macht das Restaurant auf?", "Bitte stornieren Sie die Massage und den Tisch", "Ich hätte gern einen Tisch um 19 Uhr für zwei",
    "Die Massage und das Abendessen gestern waren wunderbar", "Wann ist Check-out?", "Heute ist unser Hochzeitstag!"])
def test_questions_and_single_wishes_go_the_normal_way(text):
    assert not looks_like_plan(text)


def test_what_the_model_cannot_quote_does_not_count():
    order = Order(wishes=[Wish(kind="massage", quote="Massage um 17 Uhr", relation="none"), Wish(kind="table", quote="Tisch um 21 Uhr für acht", relation="none")])
    assert [w["kind"] for w in read(SENTENCE, order, TODAY, 2).wishes] == ["massage"]


def test_the_model_is_asked_only_when_a_word_turns_the_sentence_around():
    asked = []

    def cut(messages):
        asked.append(messages)
        return Order(wishes=[Wish(kind="table", quote="einen Tisch um 19 Uhr", relation="none"), Wish(kind="late_checkout", quote="morgen später auschecken", relation="none")])

    model = RunnableLambda(cut)
    reading, source = asyncio.run(big_order.understand(SENTENCE, model, TODAY, 2))
    assert (len(reading.wishes), source, asked) == (3, "rules", [])
    reading, source = asyncio.run(
        big_order.understand("Keine Massage, aber einen Tisch um 19 Uhr und morgen später auschecken", model, TODAY, 2))
    assert ([w["kind"] for w in reading.wishes], source, len(asked)) == (["table", "late_checkout"], "llm", 1)


def test_a_declined_plan_can_be_changed():
    wishes = _wishes(SENTENCE)
    later = big_order.changed(wishes, "Massage lieber um 16 Uhr", TODAY)
    assert [w["time"] for w in later] == ["16:00", None, None]
    assert [w["kind"] for w in big_order.changed(wishes, "Bitte ohne Massage", TODAY)] == ["table", "late_checkout"]
    assert big_order.changed(wishes, "Tisch für vier", TODAY)[1]["people"] == 4
    assert big_order.changed(wishes, "Wann gibt es Frühstück?", TODAY) is None


# --- Calculating ---------------------------------------------------------------------------------------------

def test_the_draft_fits_together_and_writes_nothing(conn):
    before = conn.total_changes
    plan = _plan(conn)
    assert [(i["kind"], i["time"]) for i in plan["items"]] == [("massage", "17:00"), ("table", "18:30"), ("late_checkout", "13:00")]
    assert plan["items"][1]["hints"] == ["suggested"] and plan["impossible"] == []
    assert plan["total"] == plan["items"][0]["price"] + plan["items"][2]["price"] > 0
    assert conn.total_changes == before


def test_a_massage_before_dinner(conn):
    plan = _plan(conn, "Tisch um 19 Uhr für 2 und davor eine Massage")
    assert [(i["kind"], i["time"]) for i in plan["items"]] == [("massage", "17:00"), ("table", "19:00")]


def test_the_order_holds_when_only_the_second_part_has_a_time(conn):
    massage, table = _plan(conn, "Bitte eine Massage, danach einen Tisch um 18 Uhr für zwei")["items"]
    assert (table["time"], massage["kind"]) == ("18:00", "massage") and "14:00" <= massage["time"] <= "16:30"
    table, massage = _plan(conn, "Tisch für zwei, davor eine Massage um 17 Uhr")["items"][::-1]
    assert massage["time"] == "17:00" and table["time"] >= "18:30"


def test_a_taken_slot_moves_to_the_nearest_free_one(conn, monkeypatch):
    monkeypatch.setattr(appointments, "_others", lambda kind, day, at: 2 if kind == "massage" and at == "17:00" else 0)
    massage = _plan(conn)["items"][0]
    assert massage["time"] in ("16:00", "18:00") and massage["wanted"] == "17:00" and "moved" in massage["hints"]


def test_what_is_already_booked_is_not_planned_twice(conn):
    appointments.book(conn, ROOM, "table", simulation.current_date(conn), "18:30", 2)
    plan = _plan(conn)
    assert plan["items"][0]["time"] == "17:00" and plan["items"][1]["time"] in ("20:00", "20:30", "21:00")


def test_impossible_wishes_are_named(conn, monkeypatch):
    monkeypatch.setattr(appointments, "_others", lambda kind, day, at: 2 if kind == "massage" else 0)
    plan = _plan(conn)
    assert [i["kind"] for i in plan["items"]] == ["table", "late_checkout"]
    assert [(i["kind"], i["problem"]) for i in plan["impossible"]] == [("massage", "taken")]
    assert "nichts mehr frei" in big_order.problem_text(plan["impossible"][0], "de")


# --- The saga ------------------------------------------------------------------------------------------------

def test_everything_is_booked(conn):
    plan = _plan(conn)
    result = big_plan.carry_out(conn, ROOM, plan["items"])
    assert result["status"] == "booked" and _booked(conn) == [("massage", "17:00"), ("table", "18:30")]
    assert current_booking(conn, ROOM).late_checkout_until == "13:00"
    kinds = [line["kind"] for line in stay.bill(conn, current_booking(conn, ROOM))["lines"]]
    assert "late_checkout" in kinds and conn.execute("SELECT status FROM guest_plans").fetchone()[0] == "done"


@pytest.mark.parametrize("fails", [0, 1, 2, 3])
def test_one_part_fails_and_nothing_is_left(conn, monkeypatch, fails):
    plan = _plan(conn, SENTENCE + " und bitte Blumen aufs Zimmer")
    assert len(plan["items"]) == 4
    bill, requests = stay.bill(conn, current_booking(conn, ROOM)), conn.execute("SELECT COUNT(*) FROM service_requests WHERE status != 'cancelled'").fetchone()[0]
    real, count = big_plan._do, iter(range(9))

    def do(c, room, item):
        if next(count) == fails:
            raise ServiceError("taken", "gone")
        return real(c, room, item)

    monkeypatch.setattr(big_plan, "_do", do)
    result = big_plan.carry_out(conn, ROOM, plan["items"])
    assert (result["status"], result["undone"]) == ("rolled_back", fails)
    assert _booked(conn) == [] and current_booking(conn, ROOM).late_checkout_until is None
    assert stay.bill(conn, current_booking(conn, ROOM)) == bill
    assert conn.execute("SELECT COUNT(*) FROM service_requests WHERE status != 'cancelled'").fetchone()[0] == requests
    assert conn.execute("SELECT status FROM guest_plans").fetchone()[0] == "rolled_back"


def test_a_slot_given_away_after_the_draft_is_not_replaced_silently(conn, monkeypatch):
    plan = _plan(conn)
    monkeypatch.setattr(appointments, "_others", lambda kind, day, at: 24 if kind == "table" and at == "18:30" else 0)
    result = big_plan.carry_out(conn, ROOM, plan["items"])
    assert result["failed"]["kind"] == "table" and _booked(conn) == []
    assert "nichts gebucht" in big_order.describe(result, "de", TODAY)


@pytest.mark.parametrize("noted", [True, False])
def test_a_power_failure_in_the_middle_is_cleaned_up(conn, monkeypatch, noted):
    plan, real, count = _plan(conn), big_plan._do, iter(range(9))

    def do(c, room, item):
        n = next(count)
        if n == 1 and not noted:
            real(c, room, item)  # done, but the light goes out before it is noted
        if n == 1:
            raise KeyboardInterrupt
        return real(c, room, item)

    monkeypatch.setattr(big_plan, "_do", do)
    with pytest.raises(KeyboardInterrupt):
        big_plan.carry_out(conn, ROOM, plan["items"])
    assert len(_booked(conn)) == (1 if noted else 2)
    assert big_plan.recover(conn) == 1 and _booked(conn) == [] and big_plan.recover(conn) == 0


# --- In the chat ---------------------------------------------------------------------------------------------

def _decide(client, approved, session="s"):
    return sse_events(client.post("/api/chat/confirm", json={"session_id": session, "approved": approved, "room_number": ROOM}))


def test_one_sentence_one_confirmation(make_client, conn):
    client = make_client(scripted())  # the model has nothing to say here
    events = _chat(client, SENTENCE)
    card = events[-1]["confirmation"]
    assert events[-1]["type"] == "confirmation_required" and card["kind"] == "big_plan" and len(card["items"]) == 3 and _booked(conn) == []
    final = _decide(client, True)[-1]
    assert final["answer"].startswith("Alles ist gebucht:") and "17:00 Uhr" in final["answer"] and final["served_from"] == "plan"
    assert _booked(conn) == [("massage", "17:00"), ("table", "18:30")]


def test_declined_changed_confirmed(make_client, conn):
    client = make_client(scripted())
    _chat(client, SENTENCE)
    assert "nichts gebucht" in _decide(client, False)[-1]["answer"] and _booked(conn) == []
    card = _chat(client, "Massage lieber um 16 Uhr")[-1]["confirmation"]
    assert [(i["kind"], i["time"]) for i in card["items"][:2]] == [("massage", "16:00"), ("table", "18:00")]
    _decide(client, True)
    assert _booked(conn) == [("massage", "16:00"), ("table", "18:00")]


def test_the_model_cannot_call_the_plan_tool(make_client, conn):
    item = {"kind": "table", "day": simulation.current_date(conn).isoformat(), "time": "19:00", "people": 2, "price": 0, "hints": []}
    client = make_client(scripted(tool_call("arrange_plan", {"items": [item], "impossible": [], "total": 0}, "plan-1"), answer("Gern, wie viele Personen?"), intent="concierge"))
    events = _chat(client, "Was kann man hier abends machen?")
    assert events[-1]["type"] == "final" and _booked(conn) == []
    assert "not available" in json.dumps(_trace(client, events), ensure_ascii=False)


def test_visitors_without_a_room_get_no_plan(make_client):
    client = make_client(scripted(*[answer("Gern an der Rezeption.")] * 4, intent="concierge"))
    assert _chat(client, SENTENCE, room=None)[-1]["type"] == "final"


def test_the_repository_still_refuses_what_the_rules_forbid(conn):
    assert not repo.quote_late_checkout(conn, current_booking(conn, ROOM), "18:00").possible
    late = big_plan.draft(conn, ROOM, [{"kind": "late_checkout", "time": "18:00"}])["items"][0]
    assert late["time"] == "14:00" and late["wanted"] == "18:00"  # moved to the latest possible time, and the card says so
