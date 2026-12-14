"""Hotel clock and staff autopilot (Version 7.1)."""

from datetime import datetime, time, timedelta

import pytest

from app.db.connection import connect
from app.db.seed import build_database
from app.hotel import clock, simulation, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF


@pytest.fixture
def frozen(monkeypatch):
    """Real time stands still – only `at()` moves the hotel clock. Makes every run reproducible."""
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def at(conn, hh: int, mm: int = 0, day=REF) -> datetime:
    when = datetime.combine(day, time(hh, mm))
    clock.set_time(conn, when)
    return when


def _staff(conn, department, role):
    return next(s for s in team.list_staff(conn) if s.department == department and s.role == role)


def _clear_open(conn, department):
    conn.execute("UPDATE service_requests SET status = 'cancelled' WHERE department = ? AND status IN ('open', 'in_progress')",
                 (department,))
    conn.commit()


# --- Clock --------------------------------------------------------------------------------------------------

def test_seed_starts_the_clock_at_eight(conn):
    assert clock.now(conn).date() == REF and clock.now(conn).hour == 8 and clock.speed(conn) == 1


def test_clock_speeds(conn, monkeypatch):
    real = [1000.0]
    monkeypatch.setattr(clock, "_real", lambda: real[0])
    start = at(conn, 10)
    clock.set_speed(conn, 60)  # one hotel minute per real second
    real[0] += 2
    assert clock.now(conn) == start + timedelta(minutes=2)
    clock.set_speed(conn, 0)  # pause: the time is kept, nothing moves
    real[0] += 100
    assert clock.now(conn) == start + timedelta(minutes=2)
    clock.set_speed(conn, 1)
    real[0] += 30
    assert clock.now(conn) == start + timedelta(minutes=2, seconds=30)
    with pytest.raises(ValueError):
        clock.set_speed(conn, 7)


def test_timestamps_come_from_the_hotel_clock(conn, frozen):
    at(conn, 9, 30)
    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="401", department="housekeeping",
                                                                 category="towels", description="Handtücher"))
    assert req.created_at == f"{REF.isoformat()}T09:30:00"
    detail = team.get_request(conn, req.id)
    assert {e.created_at for e in detail.events} == {f"{REF.isoformat()}T09:30:00"}


def test_old_database_gets_a_running_clock(tmp_path):
    path = tmp_path / "old.db"
    build_database(path, REF)
    c = connect(path)
    c.execute("UPDATE simulation SET clock_anchor_sim = NULL, clock_anchor_real = NULL")
    c.commit()
    from app.db.connection import migrate

    migrate(c)
    assert clock.now(c).date() == REF and clock.speed(c) == 1
    c.close()


# --- The day follows the clock ------------------------------------------------------------------------------

def test_check_out_at_eleven_and_check_in_at_three(conn, frozen):
    at(conn, 10, 59)
    assert simulation.run_due(conn)["departures"] == []
    at(conn, 11)
    done = simulation.run_due(conn)
    assert "105" in [d["room"] for d in done["departures"]]  # seed: booking 3 leaves today
    assert conn.execute("SELECT cleaning_status FROM rooms WHERE number = '105'").fetchone()[0] == "dirty"
    assert simulation.run_due(conn)["departures"] == []  # once per day
    at(conn, 15)
    simulation.run_due(conn)
    assert conn.execute("SELECT arrivals_done_on FROM simulation").fetchone()[0] == REF.isoformat()
    at(conn, 0, 5, day=REF + timedelta(days=1))  # midnight: a new hotel day starts
    assert simulation.run_due(conn)["days"] == [(REF + timedelta(days=1)).isoformat()]
    assert simulation.current_date(conn) == REF + timedelta(days=1)


def test_next_day_by_hand_sets_the_clock_to_the_morning(conn, frozen):
    at(conn, 18)
    simulation.advance_day(conn)
    assert clock.now(conn) == datetime.combine(REF + timedelta(days=1), clock.DAY_START)
    assert simulation.run_due(conn) == {"days": [], "departures": [], "arrivals": []}  # nothing runs twice


def test_dirty_room_becomes_urgent_when_its_guest_arrives(conn, frozen):
    at(conn, 11)
    simulation.run_due(conn)
    conn.execute("INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) "
                 "VALUES ('Test', 'Gast', 't@example.com', 'de', 'none')")
    gid = conn.execute("SELECT MAX(id) FROM guests").fetchone()[0]
    conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, children, "
                 "status, rate_per_night, breakfast_included) VALUES ('T-1', ?, '105', ?, ?, 1, 0, 'confirmed', 100, 0)",
                 (gid, REF.isoformat(), (REF + timedelta(days=2)).isoformat()))
    conn.commit()
    at(conn, 15)
    simulation.run_due(conn)
    cleaning = conn.execute("SELECT priority, description FROM service_requests WHERE room_number = '105' "
                            "AND category = 'departure_cleaning'").fetchone()
    assert cleaning["priority"] == "urgent" and "wartet" in cleaning["description"]


# --- Simulated staff ----------------------------------------------------------------------------------------

def test_shifts_start_and_end(conn, frozen):
    staff_sim.set_enabled(conn, True)
    at(conn, 5)
    staff_sim.tick(conn)  # whoever is still on a task finishes it first (seed: Sven in room 304) …
    staff_sim.tick(conn)  # … and then goes home
    on_duty = [s.first_name for s in team.list_staff(conn) if s.presence != "off"]
    assert on_duty == ["Kemal"]  # at night only the night porter (Version 7.4)
    at(conn, 7, 5)
    staff_sim.tick(conn)
    mara, ali = _staff(conn, "housekeeping", "lead"), _staff(conn, "housekeeping", "staff")
    assert mara.presence == "on_duty" and mara.shift == "07:00–15:30"
    assert ali.presence == "off"  # starts at 10:30


def test_break_after_four_hours_and_back_after_thirty_minutes(conn, frozen):
    _clear_open(conn, "maintenance")
    staff_sim.set_enabled(conn, True)
    sven = _staff(conn, "maintenance", "staff")  # 13:30–22:30, break at 17:30
    at(conn, 17, 31)
    staff_sim.tick(conn)
    assert team.get_staff(conn, sven.id).presence == "break"
    at(conn, 17, 50)
    staff_sim.tick(conn)
    assert team.get_staff(conn, sven.id).presence == "break"
    at(conn, 18, 2)
    staff_sim.tick(conn)
    assert team.get_staff(conn, sven.id).presence == "on_duty"
    at(conn, 19)
    staff_sim.tick(conn)
    assert team.get_staff(conn, sven.id).presence == "on_duty"  # one break per shift


def test_alert_is_answered_and_the_task_done(conn, frozen):
    _clear_open(conn, "housekeeping")
    staff_sim.set_enabled(conn, True)
    at(conn, 10)
    staff_sim.tick(conn)  # presence follows the shifts
    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="401", department="housekeeping",
                                                                 category="towels", description="Zwei Handtücher"))
    assert team.get_request(conn, req.id).alerts
    for minute in range(2, 60, 2):
        at(conn, 10, minute)
        staff_sim.hotel_tick(conn, 2)
    done = team.get_request(conn, req.id)
    assert done.status == "done" and done.resolution_note.endswith("(simuliert)")
    kinds = [e.kind for e in done.events]
    assert "claimed" in kinds and "completed" in kinds


def test_a_person_can_take_over(conn, frozen):
    staff_sim.set_enabled(conn, True)
    ali = _staff(conn, "housekeeping", "staff")
    staff_sim.set_staff_autopilot(conn, ali.id, False)
    at(conn, 5)
    staff_sim.tick(conn)
    assert team.get_staff(conn, ali.id).presence == "on_duty"  # untouched: a human plays Ali
    assert team.get_staff(conn, ali.id).autopilot is False


def _run_day(conn) -> list[tuple]:
    staff_sim.set_enabled(conn, True)
    when = datetime.combine(REF, time(6, 0))
    while when <= datetime.combine(REF, time(23, 30)):
        clock.set_time(conn, when)
        staff_sim.hotel_tick(conn, 2)
        when += timedelta(minutes=3)
    return conn.execute("SELECT id, department, status, assigned_staff_id FROM service_requests ORDER BY id").fetchall()


def test_a_whole_day_is_worked_through_and_reproducible(conn, frozen, tmp_path):
    result = _run_day(conn)
    cleanings = conn.execute("SELECT status FROM service_requests WHERE category = 'departure_cleaning'").fetchall()
    assert cleanings and all(c[0] == "done" for c in cleanings)  # every departed room is clean again
    assert not [g for g in simulation.lobby(conn) if g["room_ready"]]  # nobody waits for a ready room
    assert not conn.execute("SELECT 1 FROM service_requests WHERE status = 'in_progress' AND department = 'housekeeping'").fetchall()
    # same start, same day: the same things happen (seeded randomness, hotel clock)
    other_path = tmp_path / "other.db"
    build_database(other_path, REF)
    other = connect(other_path)
    try:
        assert [tuple(r) for r in _run_day(other)] == [tuple(r) for r in result]
    finally:
        other.close()


def test_clock_and_autopilot_api(client, settings):
    state = client.get("/api/team/clock").json()
    assert state["autopilot"] is False and state["date"] == REF.isoformat()
    assert client.put("/api/team/clock", json={"speed": 300}).status_code == 405  # no time-lapse in the app
    assert client.put("/api/team/simulation/autopilot", json={"enabled": True}).json()["autopilot"] is True
    ali = next(s for s in client.get("/api/team/staff").json() if s["first_name"] == "Ali")
    assert client.put(f"/api/team/staff/{ali['id']}/autopilot", json={"enabled": False}).json()["autopilot"] is False
    reset = client.post("/api/team/simulation/reset").json()
    assert reset["backup"] and (settings.database_path.parent / "backups" / reset["backup"]).exists()
    assert client.get("/api/team/clock").json()["autopilot"] is False  # fresh hotel


def test_live_app_runs_on_the_real_clock(make_client, settings, monkeypatch):
    from app.db.connection import connect
    from app.main import sync_clock

    sync_clock(settings.model_copy(update={"real_time_clock": True}))
    conn = connect(settings.database_path)
    try:
        assert abs((clock.now(conn) - datetime.now()).total_seconds()) < 5 and clock.speed(conn) == 1
    finally:
        conn.close()


# --- Night shift and stand-in (Version 7.4) -----------------------------------------------------------------

def test_night_shift_arithmetic():
    from app.hotel.shifts import of

    night = of("22:30", "07:00", "02:30")
    assert night.length == 510 and night.break_after == 240 and night.label == "22:30–07:00"
    assert night.minutes_in(datetime.combine(REF, time(23, 0))) == 30
    assert night.minutes_in(datetime.combine(REF, time(2, 0))) == 210  # still the shift of the evening before
    assert night.day(datetime.combine(REF, time(2, 0))) == REF - timedelta(days=1)
    assert night.minutes_in(datetime.combine(REF, time(12, 0))) is None
    assert night.covers(time(3, 0)) and not night.covers(time(8, 0))


def test_night_porter_takes_towels_at_two_in_the_morning(conn, frozen):
    staff_sim.set_enabled(conn, True)
    at(conn, 2, 0)
    staff_sim.tick(conn)
    kemal = next(s for s in team.list_staff(conn) if s.first_name == "Kemal")
    assert kemal.presence == "on_duty" and kemal.covers == ["housekeeping", "maintenance"]
    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="401", department="housekeeping",
                                                                 category="towels", description="Zwei Handtücher"))
    alert = team.get_request(conn, req.id).alerts[0]
    assert alert.staff_id == kemal.id and "Nachtdienst" in alert.reason
    for minute in range(2, 40, 2):
        at(conn, 2, minute)
        staff_sim.tick(conn)
    done = team.get_request(conn, req.id)
    assert done.status == "done" and done.department == "housekeeping"  # stays a housekeeping task


def test_night_porter_break_comes_after_midnight(conn, frozen):
    staff_sim.set_enabled(conn, True)
    kemal = next(s for s in team.list_staff(conn) if s.first_name == "Kemal")
    at(conn, 23, 0)
    staff_sim.tick(conn)
    assert team.get_staff(conn, kemal.id).presence == "on_duty"  # no break at the start of the shift
    at(conn, 2, 35, day=REF + timedelta(days=1))
    staff_sim.tick(conn)  # first finishes what he took from the board at 23:00 (no new task: the break is due) …
    staff_sim.tick(conn)  # … then the break
    assert team.get_staff(conn, kemal.id).presence == "break"
    at(conn, 3, 10, day=REF + timedelta(days=1))
    staff_sim.tick(conn)
    assert team.get_staff(conn, kemal.id).presence == "on_duty"
    taken = conn.execute("SELECT break_taken_on FROM staff WHERE id = ?", (kemal.id,)).fetchone()[0]
    assert taken == REF.isoformat()  # the shift started the evening before


def test_stand_in_cannot_do_other_departments_by_day(conn):
    nils = next(s for s in team.list_staff(conn) if s.first_name == "Nils")
    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="401", department="housekeeping",
                                                                 category="towels", description="Handtücher"))
    with pytest.raises(team.TeamError):
        team.claim(conn, req.id, nils.id)  # only the night porter stands in, not every front-desk colleague
