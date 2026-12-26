"""Guest simulation (Version 6.4): hotel date, departures, arrivals, new bookings, walk-ins."""

from datetime import date, timedelta

from app.db.connection import connect
from app.hotel import simulation, team
from tests.conftest import REF


def _status(conn, booking_id):
    return conn.execute("SELECT status FROM bookings WHERE id = ?", (booking_id,)).fetchone()[0]


def test_seed_sets_the_hotel_date(conn):
    assert simulation.current_date(conn) == REF


def test_advance_runs_departures_arrivals_and_new_bookings(conn):
    # Seed: booking 3 (room 105) departs today → leaves when the next day starts;
    # booking 6 (room 201) arrives tomorrow.
    events = simulation.advance_day(conn)
    assert events["date"] == (REF + timedelta(days=1)).isoformat()
    assert simulation.current_date(conn) == REF + timedelta(days=1)
    assert _status(conn, 3) == "checked_out" and "105" in [d["room"] for d in events["departures"]]
    # arrivals wait in the lobby until the front desk checks them in
    assert _status(conn, 6) == "confirmed" and "201" in [a["room"] for a in events["arrivals"]]
    assert any(g["booking_id"] == 6 for g in simulation.lobby(conn))
    assert len(events["new_bookings"]) > 20  # Version 12: the market fills the nights ahead
    # departure cleaning: dirty room + housekeeping request with an alert
    assert conn.execute("SELECT cleaning_status FROM rooms WHERE number = '105'").fetchone()[0] == "dirty"
    req = team.get_request(conn, events["cleaning_requests"][0])
    assert req.department == "housekeeping" and req.category == "departure_cleaning" and req.alerts


def test_departed_guest_requests_are_closed(conn):
    from app.hotel import repository as repo
    from app.hotel.models import ServiceRequestCreate

    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="105", department="housekeeping",
                                                                 category="towels", description="Handtücher",
                                                                 booking_id=3))
    simulation.advance_day(conn)
    assert team.get_request(conn, req.id).status == "cancelled"


def test_same_day_is_reproducible(tmp_path):
    from app.db.connection import connect
    from app.db.seed import build_database

    results = []
    for name in ("a.db", "b.db"):
        build_database(tmp_path / name, REF)
        c = connect(tmp_path / name)
        results.append([(b["guest"], b["room"]) for b in simulation.advance_day(c)["new_bookings"]])
        c.close()
    assert results[0] == results[1]


def test_new_bookings_never_overlap(conn):
    for _ in range(10):
        simulation.advance_day(conn)
    rows = conn.execute("SELECT room_number, check_in, check_out FROM bookings "
                        "WHERE status IN ('confirmed', 'checked_in') ORDER BY room_number, check_in").fetchall()
    for a, b in zip(rows, rows[1:]):
        if a[0] == b[0]:
            assert a[2] <= b[1], f"overlap in room {a[0]}"


def test_walk_in_waits_in_the_lobby(conn):
    booking = simulation.walk_in(conn)
    assert booking["check_in"] == simulation.current_date(conn).isoformat()
    waiting = next(g for g in simulation.lobby(conn) if g["room_number"] == booking["room"])
    assert waiting["room_ready"]  # walk-ins only get clean rooms


def test_walk_in_never_gets_a_room_that_is_being_cleaned(conn):
    # regression: walk_in used to exclude only 'dirty' rooms, so 'in_progress' ones failed check-in at random
    conn.execute("UPDATE rooms SET cleaning_status = 'in_progress' WHERE cleaning_status != 'dirty'")
    conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = (SELECT MIN(number) FROM rooms "
                 "WHERE status = 'in_service' AND number NOT IN (SELECT room_number FROM bookings "
                 "WHERE status IN ('confirmed', 'checked_in')))")
    for _ in range(3):
        try:
            booking = simulation.walk_in(conn)
        except ValueError:
            break  # no clean room left – correct, too
        status = conn.execute("SELECT cleaning_status FROM rooms WHERE number = ?", (booking["room"],)).fetchone()[0]
        assert status in ("clean", "inspected")


def test_check_in_needs_front_desk_and_a_clean_room(conn):
    lea = next(s for s in team.list_staff(conn) if s.department == "front_desk")
    tom = next(s for s in team.list_staff(conn) if s.department == "maintenance")
    mara = next(s for s in team.list_staff(conn) if s.department == "housekeeping")
    # Next day: room 105's guest left; put a new guest into 105 who arrives the same day
    conn.execute("INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) "
                 "VALUES ('Test', 'Gast', 'test@example.com', 'de', 'none')")
    gid = conn.execute("SELECT MAX(id) FROM guests").fetchone()[0]
    nxt = (REF + timedelta(days=1)).isoformat()
    conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, status, "
                 "rate_per_night) VALUES ('T-1', ?, '105', ?, ?, 1, 'confirmed', 100)",
                 (gid, nxt, (REF + timedelta(days=3)).isoformat()))
    conn.commit()
    events = simulation.advance_day(conn)
    booking_id = next(g["booking_id"] for g in simulation.lobby(conn) if g["room_number"] == "105")
    cleaning = team.get_request(conn, next(i for i in events["cleaning_requests"]
                                           if team.get_request(conn, i).room_number == "105"))
    assert cleaning.priority == "urgent" and "wartet" in cleaning.description  # a guest is waiting (7.9: urgent)
    import pytest

    with pytest.raises(team.TeamError):
        team.check_in_guest(conn, booking_id, tom.id)  # not front desk
    with pytest.raises(team.TeamError, match="cleaned"):
        team.check_in_guest(conn, booking_id, lea.id)  # room still dirty
    team.claim(conn, cleaning.id, mara.id)
    team.complete(conn, cleaning.id, mara.id, "Zimmer fertig")
    assert team.check_in_guest(conn, booking_id, lea.id)["room"] == "105"
    assert _status(conn, booking_id) == "checked_in"
    assert all(g["booking_id"] != booking_id for g in simulation.lobby(conn))


def test_simulation_api_and_chat_uses_hotel_date(make_client, settings):
    client = make_client()
    before = client.get("/api/team/simulation").json()
    assert client.post("/api/team/simulation/advance").status_code == 404  # 7.3.1: the day follows the real clock
    conn = connect(settings.database_path)
    simulation.advance_day(conn)  # still used by tests and the step-by-step day simulation
    conn.close()
    after = {"state": client.get("/api/team/simulation").json()}
    assert date.fromisoformat(after["state"]["date"]) == date.fromisoformat(before["date"]) + timedelta(days=1)
    assert client.post("/api/team/simulation/walk-in").status_code in (200, 409)
    # Without HOTEL_TODAY the chat context follows the simulated date
    from app.api.chat import hotel_today

    assert hotel_today(settings.model_copy(update={"hotel_today": None})) == date.fromisoformat(after["state"]["date"])


def test_plan_shows_occupancy(conn):
    plan = team.hotel_plan(conn)
    room = next(r for f in plan["floors"] for r in f["rooms"] if r["number"] == "204")
    assert room["occupied"] and room["guest"]
