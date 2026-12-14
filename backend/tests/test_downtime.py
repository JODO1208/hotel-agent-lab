"""Operating pauses and the lobby priority (Version 7.9)."""

from datetime import datetime, time, timedelta

import pytest

from app.hotel import analytics, clock, day_report, downtime, simulation, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def at(conn, hh: int, mm: int = 0, day=REF) -> datetime:
    when = datetime.combine(day, time(hh, mm))
    clock.set_time(conn, when)
    return when


def _towels(conn, room="401"):
    return repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department="housekeeping", category="towels", description="Zwei Handtücher"))


def test_a_short_gap_is_no_pause(conn, frozen):
    at(conn, 10)
    assert downtime.check(conn) is None  # first heartbeat
    at(conn, 10, 25)
    assert downtime.check(conn) is None
    assert downtime.pauses(conn) == []


def test_a_long_gap_is_closed_instead_of_replayed(conn, frozen):
    at(conn, 10)
    downtime.check(conn)
    req = _towels(conn)
    assert team.get_request(conn, req.id).alerts
    end = at(conn, 18, 15, day=REF + timedelta(days=3))
    pause = downtime.check(conn)
    assert pause["days"] == 3 and pause["closed_requests"] >= 1
    closed = team.get_request(conn, req.id)
    assert closed.status == "cancelled" and closed.resolution_note == downtime.PAUSE_NOTE
    assert all(a.status == "cancelled" for a in closed.alerts)
    # nobody waits in the lobby, no room is dirty, nothing that fell due is left over
    assert simulation.lobby(conn) == []
    assert not conn.execute("SELECT 1 FROM rooms WHERE cleaning_status = 'dirty'").fetchall()
    assert not conn.execute("SELECT 1 FROM bookings WHERE status = 'checked_in' AND check_out <= ?",
                            (end.date().isoformat(),)).fetchall()
    assert not conn.execute("SELECT 1 FROM bookings WHERE status = 'confirmed' AND check_in <= ?",
                            (end.date().isoformat(),)).fetchall()
    # the hotel loop does not replay today's check-out and check-in
    done = simulation.run_due(conn)
    assert done["departures"] == [] and done["arrivals"] == []
    assert not conn.execute("SELECT 1 FROM service_requests WHERE category = 'departure_cleaning' "
                            "AND status = 'open'").fetchall()
    assert len(downtime.pauses(conn)) == 1


def test_a_pause_before_check_in_time_leaves_todays_arrivals(conn, frozen):
    at(conn, 9)
    downtime.check(conn)
    at(conn, 13, day=REF + timedelta(days=1))  # back before 15:00: today's arrivals still come
    downtime.check(conn)
    arriving = conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'confirmed' AND check_in = ?",
                            ((REF + timedelta(days=1)).isoformat(),)).fetchone()[0]
    assert arriving >= 1
    at(conn, 15, 5, day=REF + timedelta(days=1))
    assert len(simulation.run_due(conn)["arrivals"]) == arriving


def test_pause_work_is_left_out_of_the_statistics(conn, frozen):
    at(conn, 10)
    downtime.check(conn)
    req = _towels(conn)
    at(conn, 10, 10)
    assert req.id in team.escalate_overdue(conn, 2)  # nobody answered: escalated before the computer went off
    at(conn, 9, day=REF + timedelta(days=2))
    downtime.check(conn)
    report = day_report.build(conn, REF)
    assert report["totals"]["paused"] >= 1 and report["totals"]["escalations"] == 0
    assert any("Betriebspause" in f for f in report["findings"])
    data = analytics.build(conn, days=7)
    assert data["pauses"] and all(p["alerts"] == 0 for p in data["staff"]["people"])


def test_hotel_tick_detects_a_pause_only_in_the_live_app(conn, frozen):
    at(conn, 10)
    staff_sim.hotel_tick(conn, 2, detect_pause=True)
    at(conn, 10, day=REF + timedelta(days=2))
    staff_sim.hotel_tick(conn, 2)  # day simulation / tests: time jumps are wanted, no pause
    assert downtime.pauses(conn) == []
    at(conn, 10, day=REF + timedelta(days=4))
    staff_sim.hotel_tick(conn, 2, detect_pause=True)
    assert len(downtime.pauses(conn)) == 1
    assert any("Betriebspause" in text for _, text in staff_sim.recent)


def test_a_waiting_guest_gets_the_next_cleaning(conn, frozen):
    staff_sim.set_enabled(conn, True)
    conn.execute("UPDATE staff SET break_taken_on = ?", (REF.isoformat(),))  # breaks are done: both stay on duty
    at(conn, 16)
    staff_sim.tick(conn)  # presence follows the shifts: Ali and Paula are on duty
    conn.execute("UPDATE service_requests SET status = 'cancelled' WHERE status IN ('open', 'in_progress')")
    conn.execute("UPDATE alerts SET status = 'cancelled' WHERE status = 'pending'")
    conn.commit()
    housekeepers = [s for s in team.list_staff(conn) if s.handles("housekeeping") and s.presence == "on_duty"]
    assert len(housekeepers) == 2  # Ali and Paula
    busy = []
    for s, room in zip(housekeepers, ["301", "302", "303"]):
        r = repo.create_service_request(conn, ServiceRequestCreate(
            room_number=room, department="housekeeping", category="cleaning", description="Zwischenreinigung"))
        team.claim(conn, r.id, s.id)
        busy.append(r.id)
    # a guest waits in the lobby for room 405, which is still dirty
    conn.execute("INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) "
                 "VALUES ('Test', 'Gast', 'test@example.com', 'de', 'none')")
    gid = conn.execute("SELECT MAX(id) FROM guests").fetchone()[0]
    conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, status, "
                 "rate_per_night, arrived_at) VALUES ('T-9', ?, '405', ?, ?, 1, 'confirmed', 100, ?)",
                 (gid, REF.isoformat(), (REF + timedelta(days=2)).isoformat(), clock.iso(conn)))
    conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = '405'")
    conn.commit()
    urgent = repo.create_service_request(conn, ServiceRequestCreate(
        room_number="405", department="housekeeping", category="departure_cleaning", description="Abreise-Reinigung"))
    assert simulation.prioritise_lobby(conn) == [urgent.id]
    assert team.get_request(conn, urgent.id).priority == "urgent"
    at(conn, 16, 1)
    staff_sim.tick(conn)
    assert team.get_request(conn, urgent.id).status == "in_progress"
    assert sum(team.get_request(conn, i).status == "open" for i in busy) == 1  # one cleaning was interrupted
    assert any("unterbricht" in text for _, text in staff_sim.recent)
