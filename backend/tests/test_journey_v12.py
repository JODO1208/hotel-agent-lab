"""Version 12: the journey – online check-in with a room of one's choice, arrival, welcome, look back."""

from datetime import date, datetime, timedelta

import pytest

from app.hotel import clock, journey, room_control, simulation, staff_sim, stay
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError

DAY = date(2026, 12, 10)


def _time(conn, day: date, hour: int, minute: int = 0) -> None:
    clock.set_time(conn, datetime(day.year, day.month, day.day, hour, minute))


@pytest.fixture
def trip(conn):
    """Mia has booked a Classic room for 10–12 December; today is the 8th."""
    clock.set_speed(conn, 0)
    _time(conn, date(2026, 12, 8), 10)
    b = stay.book_room(conn, "CLASSIC", DAY, DAY + timedelta(days=2), 2, "Mia", "O'Neill", "en", 258.0)
    return {"code": b.confirmation_code, "last_name": "O'Neill"}


def _free(conn, trip) -> str:
    return next(r["number"] for r in journey.floor_plan(conn, journey.find(conn, **trip)) if r["state"] == "free")


def _check_in(conn, trip, room=None, wishes=()):
    return journey.check_in_online(conn, trip["code"], trip["last_name"], room or _free(conn, trip), "16:00", list(wishes))


# --- Who is it? -------------------------------------------------------------------------------------------------

def test_code_and_name_belong_together(conn, trip):
    assert journey.find(conn, trip["code"].lower(), " o'neill ").guest.first_name == "Mia"
    said = set()
    for code, name in ((trip["code"], "Miller"), ("WEB-AAAAAA", "O'Neill")):
        with pytest.raises(ServiceError) as exc:
            journey.find(conn, code, name)
        said.add((exc.value.code, str(exc.value)))
    assert len(said) == 1  # a stranger does not learn which codes exist


def test_guessing_codes_is_slowed_down(client):
    answers = [client.post("/api/guest/trip", json={"code": "WEB-AAAAAA", "last_name": "Meier"}).status_code for _ in range(12)]
    assert answers == [409] * 10 + [429] * 2
    assert client.post("/api/guest/trip", json={"code": "x' OR 1=1", "last_name": "Meier"}).status_code == 422


# --- Online check-in ---------------------------------------------------------------------------------------------

def test_check_in_opens_three_days_before(conn, trip):
    _time(conn, date(2026, 12, 6), 10)
    assert journey.overview(conn, journey.find(conn, **trip))["phase"] == "booked"
    with pytest.raises(ServiceError, match="opens 3 days"):
        _check_in(conn, trip)
    _time(conn, date(2026, 12, 7), 0, 1)
    o = journey.overview(conn, journey.find(conn, **trip))
    assert o["phase"] == "checkin" and o["room_number"] is None  # no promise before the check-in


def test_only_free_rooms_of_the_booked_type_can_be_chosen(conn, trip):
    plan = journey.floor_plan(conn, journey.find(conn, **trip))
    assert {r["type"] for r in plan if r["state"] in ("free", "mine", "taken")} == {"CLASSIC"}
    assert len(plan) == conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
    suite = next(r["number"] for r in plan if r["type"] == "SUITE")
    with pytest.raises(ServiceError) as exc:
        _check_in(conn, trip, suite)
    assert exc.value.code == "room_taken"
    room = _free(conn, trip)
    assert _check_in(conn, trip, room)["room_number"] == room
    other = stay.book_room(conn, "CLASSIC", DAY, DAY + timedelta(days=1), 1, "Ben", "Zweit", "de", 129.0)
    with pytest.raises(ServiceError) as exc:  # the plan on Ben's screen was a minute old
        journey.check_in_online(conn, other.confirmation_code, "Zweit", room, "15:00", [])
    assert exc.value.code == "room_taken"


def test_wishes_become_one_task_on_the_day_of_arrival(conn, trip):
    _check_in(conn, trip, wishes=["baby_cot"])
    tasks = lambda: conn.execute("SELECT * FROM service_requests WHERE category = 'preparation' AND status != 'cancelled'").fetchall()  # noqa: E731
    assert tasks() == []
    _time(conn, DAY, 0, 5)
    simulation.run_due(conn)
    mine = [t for t in tasks() if t["booking_id"] == journey.find(conn, **trip).id]
    assert len(mine) == 1 and "Babybett" in mine[0]["description"]
    _check_in(conn, trip, journey.find(conn, **trip).room_number, ["baby_cot", "kettle"])  # changed one's mind
    mine = [t for t in tasks() if t["booking_id"] == journey.find(conn, **trip).id]
    assert len(mine) == 1 and "Wasserkocher" in mine[0]["description"]


def test_the_next_day_button_prepares_the_room_as_well(conn, trip):
    _check_in(conn, trip, wishes=["baby_cot"])
    while simulation.current_date(conn) < DAY:
        simulation.advance_day(conn)
    mine = conn.execute("SELECT description FROM service_requests WHERE category = 'preparation' AND booking_id = ?", (journey.find(conn, **trip).id,)).fetchall()
    assert len(mine) == 1 and "Babybett" in mine[0][0]


# --- Arrival ------------------------------------------------------------------------------------------------------

def test_the_phone_is_the_key(conn, trip):
    _check_in(conn, trip)
    with pytest.raises(ServiceError, match="not started"):
        journey.arrive(conn, **trip)
    _time(conn, DAY, 15, 30)
    room = journey.find(conn, **trip).room_number
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE room_number = ? AND status = 'checked_in'", (room,))
    conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (room,))
    assert journey.arrive(conn, **trip)["phase"] == "in_house"
    assert room_control.open_door(conn, room)["opened"]
    w = journey.welcome(conn, journey.find(conn, **trip))
    assert w["digital"] and w["room_number"] == room and w["returning"] == 0
    _time(conn, DAY + timedelta(days=1), 12)
    assert journey.welcome(conn, journey.find(conn, **trip)) is None


def test_room_not_ready_means_lobby_and_then_straight_up(conn, trip):
    _check_in(conn, trip)
    _time(conn, DAY, 15, 30)
    room = journey.find(conn, **trip).room_number
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE room_number = ? AND status = 'checked_in'", (room,))
    conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = ?", (room,))
    assert journey.arrive(conn, **trip)["phase"] == "lobby"
    assert journey.tick(conn) == []
    conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (room,))
    assert len(journey.tick(conn)) == 1 and journey.find(conn, **trip).status == "checked_in"


def test_coming_early_costs_what_the_house_rules_say(conn, trip):
    _check_in(conn, trip)
    room = journey.find(conn, **trip).room_number
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE room_number = ? AND status = 'checked_in'", (room,))
    conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (room,))
    _time(conn, DAY, 11, 30)
    with pytest.raises(ServiceError) as exc:
        journey.arrive(conn, **trip)
    assert exc.value.code == "too_early_today"
    _time(conn, DAY, 13)
    with pytest.raises(ServiceError) as exc:  # the fee has to be seen first
        journey.arrive(conn, **trip)
    assert exc.value.code == "price_changed"
    journey.arrive(conn, **trip, accept_fee=30)
    bill = stay.bill(conn, journey.find(conn, **trip))
    assert next(line for line in bill["lines"] if line["kind"] == "early_checkin")["amount"] == 30


def test_simulated_guests_come_one_after_the_other(conn):
    clock.set_speed(conn, 0)
    for n in range(12):
        day = simulation.current_date(conn) + timedelta(days=1)
        _time(conn, day, 15, 1)
        staff_sim.advance(conn, 5, staff=False)
        early = {r[0] for r in conn.execute("SELECT id FROM bookings WHERE check_in = ? AND arrived_at IS NOT NULL", (day.isoformat(),))}
        later = journey.expected(conn)
        _time(conn, day, 21)
        staff_sim.advance(conn, 5, staff=False)
        assert journey.expected(conn) == []
        if early and later:
            assert all(g["arrival_time"] > "15:01" for g in later)
            return
    pytest.fail("no day with arrivals at different times")


# --- Look back -----------------------------------------------------------------------------------------------------

def test_the_look_back_repeats_only_what_happened(conn):
    clock.set_speed(conn, 0)
    room = conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in' AND check_out > '2026-12-01' ORDER BY id").fetchone()[0]
    b = repo.get_current_booking_for_room(conn, room)
    with pytest.raises(ServiceError):
        journey.look_back(conn, b)
    before = {r[0] for r in conn.execute("SELECT id FROM service_requests WHERE booking_id = ? AND status = 'done'", (b.id,))}
    stay.leave(conn, b.id, room)
    b = repo.get_booking_by_code(conn, b.confirmation_code)
    back = journey.look_back(conn, b)
    assert back["helped"] == len(before) and back["rating"] is None and back["nights"] == b.nights
    journey.rate_stay(conn, b, 5)
    journey.rate_stay(conn, b, 4)
    assert journey.look_back(conn, b)["rating"] == 4


def test_the_whole_way_over_the_api(client, conn):
    clock.set_speed(conn, 0)
    _time(conn, date(2026, 12, 8), 10)
    b = client.post("/api/guest/bookings", json={"room_type": "DELUXE", "check_in": "2026-12-10", "check_out": "2026-12-11", "guests": 2, "first_name": "Lea",
                                                 "last_name": "Sommer", "language": "de", "expected_total": 199.0}).json()
    me = {"code": b["confirmation_code"], "last_name": "Sommer"}
    t = client.post("/api/guest/trip", json=me).json()
    assert t["phase"] == "checkin" and len(t["rooms"]) == 38 and t["look_back"] is None
    room = next(r["number"] for r in t["rooms"] if r["state"] == "free")
    r = client.post("/api/guest/trip/check-in", json={**me, "room": room, "arrival": "15:30", "wishes": ["kettle"]})
    assert r.status_code == 200 and r.json()["phase"] == "ready"
    assert client.post("/api/guest/trip/check-in", json={**me, "room": room, "arrival": "15:30", "wishes": ["champagne"]}).status_code == 422
    assert client.get("/api/guest/welcome", params={"room": "102"}).status_code == 200
