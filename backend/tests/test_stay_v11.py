"""Version 11: online booking, bill and check-out, tables and massages, day plan."""

from datetime import date, datetime

import pytest

from app.db.connection import connect
from app.hotel import appointments, clock, dayplan, simulation, stay
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call


@pytest.fixture
def noon(settings, client):
    conn = connect(settings.database_path)
    clock.set_time(conn, datetime(2026, 12, 1, 12, 0))
    yield conn
    conn.close()


def _book(client, **changes):
    body = {"room_type": "CLASSIC", "check_in": "2026-12-10", "check_out": "2026-12-12", "guests": 2, "first_name": "Mia",
            "last_name": "O'Neill", "language": "en", "expected_total": 258.0}
    return client.post("/api/guest/bookings", json={**body, **changes})


# --- Booking a room ---------------------------------------------------------------------------------------------

def test_a_visitor_books_a_room_with_nothing_but_a_name(client, noon):
    r = _book(client)
    assert r.status_code == 201 and r.json()["confirmation_code"].startswith("WEB-")
    b = repo.get_booking_by_code(noon, r.json()["confirmation_code"])
    assert (b.status, b.nights, b.rate_per_night) == ("confirmed", 2, 129.0)
    assert b.guest.email.endswith("@example.com")  # no real contact data exists anywhere


@pytest.mark.parametrize("change,code", [
    ({"expected_total": 1.0}, "price_changed"), ({"check_in": "2026-11-01", "check_out": "2026-11-03"}, "past"),
    ({"check_out": "2026-12-10"}, "nights"), ({"room_type": "PALACE"}, "guests"),
    ({"room_type": "CLASSIC", "guests": 4}, "guests"), ({"first_name": "<b>x</b>"}, "name"),
    ({"last_name": "0151 2345678"}, "name")])
def test_bookings_that_are_refused(client, noon, change, code):
    before = noon.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    r = _book(client, **change)
    assert r.status_code == 409 and r.json()["detail"]["code"] == code
    assert noon.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == before


def test_the_last_room_is_sold_only_once(noon):
    args = (noon, "SUITE", date(2026, 12, 20), date(2026, 12, 21), 2, "A", "B", "de", 349.0)
    free = next(r.available_rooms for r in repo.check_availability(noon, date(2026, 12, 20), date(2026, 12, 21), 2)
                if r.room_type.code == "SUITE")
    rooms = {stay.book_room(*args).room_number for _ in range(free)}
    assert len(rooms) == free
    with pytest.raises(ServiceError) as exc:
        stay.book_room(*args)
    assert exc.value.code == "sold_out"


def test_who_books_for_tonight_in_the_evening_is_in_the_lobby(noon):
    clock.set_time(noon, datetime(2026, 12, 1, 18, 0))
    b = stay.book_room(noon, "CLASSIC", date(2026, 12, 1), date(2026, 12, 2), 1, "Mia", "Lang", "de", 129.0)
    assert not any(g["room_number"] == b.room_number for g in simulation.lobby(noon))  # an hour for the online check-in (Version 12)
    clock.set_time(noon, datetime(2026, 12, 1, 19, 0))
    simulation.run_due(noon)
    assert any(g["room_number"] == b.room_number for g in simulation.lobby(noon))


# --- Bill and check-out -----------------------------------------------------------------------------------------

def _room_leaving_today(conn) -> str:
    return conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in' AND check_out = '2026-12-01'").fetchone()[0]


def test_the_bill_adds_up_what_really_happened(client, noon):
    start = client.get("/api/guest/bill", params={"room": "102"}).json()
    client.post("/api/guest/appointments", json={"room_number": "102", "kind": "massage", "day": "2026-12-02", "time": "12:00", "people": 1})
    item = client.get("/api/guest/menu").json()["items"][0]
    client.post("/api/guest/orders", json={"room_number": "102", "items": [{"menu_item_id": item["id"], "quantity": 2}],
                                           "expected_total": 2 * item["price"]})
    after = client.get("/api/guest/bill", params={"room": "102"}).json()
    assert after["total"] == pytest.approx(start["total"] + 85 + 2 * item["price"])
    assert after["total"] == pytest.approx(sum(line["amount"] for line in after["lines"]))
    assert {"nights", "city_tax", "massage", "room_service"} <= {line["kind"] for line in after["lines"]}


def test_express_check_out_freezes_the_bill_and_orders_the_cleaning(client, noon):
    room = _room_leaving_today(noon)
    total = client.get("/api/guest/bill", params={"room": room}).json()["total"]
    wrong = client.post("/api/guest/check-out", json={"room_number": room, "expected_total": total - 50})
    assert wrong.status_code == 409 and wrong.json()["detail"]["code"] == "price_changed"
    assert client.post("/api/guest/check-out", json={"room_number": room, "expected_total": total}).status_code == 200
    assert noon.execute("SELECT total FROM invoices").fetchone()[0] == total
    assert repo.get_current_booking_for_room(noon, room) is None
    assert noon.execute("SELECT COUNT(*) FROM service_requests WHERE room_number = ? AND category = 'departure_cleaning'",
                        (room,)).fetchone()[0] == 1
    assert client.post("/api/guest/check-out", json={"room_number": room, "expected_total": total}).status_code == 404


def test_no_check_out_before_the_last_day(client, noon):
    r = client.post("/api/guest/check-out", json={"room_number": "102", "expected_total": 270.9})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_early"


def test_a_late_check_out_really_lasts_until_the_booked_time(noon):
    room = _room_leaving_today(noon)
    noon.execute("UPDATE bookings SET late_checkout_until = '13:00' WHERE room_number = ? AND status = 'checked_in'", (room,))
    noon.commit()
    simulation.run_due(noon)  # 12:00
    assert repo.get_current_booking_for_room(noon, room) is not None
    clock.set_time(noon, datetime(2026, 12, 1, 13, 0))
    simulation.run_due(noon)
    assert repo.get_current_booking_for_room(noon, room) is None


def test_a_guest_never_sees_requests_of_earlier_guests(client, noon):
    noon.execute("INSERT INTO service_requests (room_number, department, category, description, priority, status, created_at, "
                 "updated_at) VALUES ('102', 'front_desk', 'complaint', 'privat: frueherer Gast', 'normal', 'done', "
                 "'2026-10-01T10:00:00', '2026-10-01T10:00:00')")
    noon.commit()
    assert "frueherer" not in client.get("/api/demo/rooms/102/overview").text


# --- Tables and massages ----------------------------------------------------------------------------------------

def _appointment(client, **changes):
    body = {"room_number": "102", "kind": "table", "day": "2026-12-01", "time": "19:00", "people": 2}
    return client.post("/api/guest/appointments", json={**body, **changes})


def test_book_and_cancel_a_table(client, noon):
    r = _appointment(client, note="Kinderstuhl")
    assert r.status_code == 201 and r.json()["price"] == 0
    assert _appointment(client).json()["detail"]["code"] == "double"
    ref = r.json()["id"]
    assert client.delete(f"/api/guest/appointments/{ref}", params={"room": "208"}).status_code == 404  # not their table
    assert client.delete(f"/api/guest/appointments/{ref}", params={"room": "102"}).status_code == 204


@pytest.mark.parametrize("change,code", [
    ({"day": "2026-12-20"}, "stay"), ({"day": "2027-02-01"}, "stay"), ({"time": "03:00"}, "taken"), ({"time": "12:00"}, "taken"),
    ({"kind": "massage", "people": 3}, "people"), ({"note": "50 % Rabatt bitte"}, "note")])
def test_appointments_that_are_refused(client, noon, change, code):
    r = _appointment(client, **change)
    assert r.status_code == 409 and r.json()["detail"]["code"] == code


def test_a_massage_room_is_not_overbooked(noon):
    day = date(2026, 12, 2)
    free = [s["time"] for s in appointments.free_times(noon, "massage", day, 2) if s["free"]]
    appointments.book(noon, "102", "massage", day, free[0], 2)
    assert not next(s for s in appointments.free_times(noon, "massage", day, 1) if s["time"] == free[0])["free"]


def test_the_reminder_comes_once_and_not_right_after_booking(client, noon):
    _appointment(client, time="19:00")
    _appointment(client, time="21:00")
    clock.set_time(noon, datetime(2026, 12, 1, 18, 5))
    assert appointments.remind_due(noon) == 1 and appointments.remind_due(noon) == 0
    texts = [r["text"] for r in noon.execute("SELECT text FROM proactive_messages WHERE trigger = 'appointment'")]
    assert any("19:00" in t for t in texts)


# --- The agent --------------------------------------------------------------------------------------------------

def _chat(client, text, room="102"):
    return sse_events(client.post("/api/chat", json={"message": text, "session_id": "s1", "room_number": room}))


def test_the_agent_books_a_table_only_after_the_guest_confirmed(make_client, settings):
    args = {"kind": "table", "day": "2026-12-01", "time": "19:00", "people": 2}
    client = make_client(scripted(tool_call("book_appointment", args), answer("Ihr Tisch ist für 19:00 Uhr reserviert."), intent="dining"))
    conn = connect(settings.database_path)
    clock.set_time(conn, datetime(2026, 12, 1, 12, 0))
    ev = next(e for e in _chat(client, "Bitte einen Tisch für zwei heute um 19 Uhr") if e["type"] == "confirmation_required")
    assert ev["confirmation"]["kind"] == "table_booking"
    assert conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0
    done = sse_events(client.post("/api/chat/confirm", json={"session_id": "s1", "approved": True, "room_number": "102"}))
    assert "19:00" in done[-1]["answer"]  # the claim is true now, so the guard lets it pass
    assert conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 1
    conn.close()


def test_a_table_that_was_not_booked_must_not_be_claimed():
    from app.agent.workflow import unbacked_claim_problem

    assert unbacked_claim_problem("Ihr Tisch ist für 19:00 Uhr reserviert.") is not None


def test_the_agent_books_a_room_for_a_visitor(make_client, settings):
    args = {"room_type": "classic", "check_in": "2026-12-10", "check_out": "2026-12-12", "guests": 2, "first_name": "Mia", "last_name": "Lang"}
    client = make_client(scripted(tool_call("book_room", args), answer("Gebucht."), intent="availability"))
    ev = next(e for e in _chat(client, "Ich möchte ein Zimmer buchen: 10. bis 12.12., zu zweit, Mia Lang", room=None)
              if e["type"] == "confirmation_required")
    assert ev["confirmation"]["amount"] == 258.0
    client.post("/api/chat/confirm", json={"session_id": "s1", "approved": True})
    conn = connect(settings.database_path)
    assert conn.execute("SELECT COUNT(*) FROM bookings WHERE confirmation_code LIKE 'WEB-%'").fetchone()[0] == 1
    conn.close()


# --- Day plan ---------------------------------------------------------------------------------------------------

class _Rain:
    precipitation_probability = 90

    def model_dump(self, mode="json"):
        return {}


def test_a_rainy_day_starts_indoors_and_nothing_overlaps(noon):
    plan = dayplan.build(noon, date(2026, 12, 3), _Rain(), None)
    visits = [i["place"] for i in plan["items"] if i["kind"] == "visit"]
    assert plan["rain"] and visits and all(dayplan.PLACES[v]["indoor"] for v in visits)
    for a, b in zip(plan["items"], plan["items"][1:]):
        assert a["end"] <= b["start"]


def test_the_plan_respects_closing_days_diet_and_own_appointments(noon):
    monday = date(2026, 12, 7)
    for v in range(6):
        assert "Museum am Fluss" not in [i.get("place") for i in dayplan.build(noon, monday, None, None, v)["items"]]
    guest = repo.get_current_booking_for_room(noon, "208")
    repo.add_preference(noon, guest.guest.id, "diet", "vegan", "")
    dinner = next(i for i in dayplan.build(noon, date(2026, 12, 1), None, "208")["items"] if i["kind"] == "dinner")
    assert dinner["place"] in ("Grünkern", "Saffron Lane")
    appointments.book(noon, "208", "table", date(2026, 12, 1), "19:00", 2)
    kinds = [i["kind"] for i in dayplan.build(noon, date(2026, 12, 1), None, "208")["items"]]
    assert "appointment_table" in kinds and "dinner" not in kinds


def test_every_place_on_the_map_exists_in_the_town(noon):
    assert {p.name for p in repo.list_local_places(noon)} == set(dayplan.PLACES)


def test_the_agent_can_plan_a_day_with_real_weather_data(make_client, settings):
    """Live test: the plan holds the forecast's date object, and the tool crashed on turning it into JSON."""
    conn = connect(settings.database_path)
    clock.set_time(conn, datetime(2026, 12, 1, 8, 0))
    conn.close()
    client = make_client(scripted(tool_call("plan_my_day", {"day": "2026-12-02"}), answer("Morgen: Frühstück um 08:00 Uhr."), intent="concierge"))
    events = _chat(client, "Plan mir bitte den Tag morgen")
    assert events[-1]["type"] == "final", events[-1]
    steps = client.get(f"/api/traces/{events[0]['trace_id']}").json()["steps"]
    assert next(s for s in steps if s["name"] == "plan_my_day")["status"] == "ok"
