"""Fire alarm drill (Version 8.1): escape routes, pausing, head count, state machine, guest privacy."""

from datetime import datetime, time, timedelta

import pytest

from app.hotel import clock, day_report, emergency, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF, scripted, answer, sse_events


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def at(conn, hh: int, mm: int = 0, day=REF) -> datetime:
    when = datetime.combine(day, time(hh, mm))
    clock.set_time(conn, when)
    return when


def _guest_in(conn, room: str, lang: str = "de") -> int:
    conn.execute("INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) "
                 "VALUES ('Test', 'Gast', 'test@example.com', ?, 'none')", (lang,))
    gid = conn.execute("SELECT MAX(id) FROM guests").fetchone()[0]
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE room_number = ? AND status = 'checked_in'", (room,))
    cur = conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, "
                       "status, rate_per_night) VALUES (?, ?, ?, ?, ?, 1, 'checked_in', 100)",
                       (f"T-{room}", gid, room, REF.isoformat(), (REF + timedelta(days=2)).isoformat()))
    conn.commit()
    return cur.lastrowid


# --- Escape routes: plain code, no language model ----------------------------------------------------------

def test_routes_avoid_the_staircase_on_the_fire_side():
    # fire in 304 (3rd floor, west): west staircase is not used at or above the 3rd floor
    assert emergency.route(4, "West", 3, "West") == {"stair": "Ost", "exit": "Ost"}
    assert emergency.route(3, "West", 3, "West")["stair"] == "Ost"
    assert emergency.route(2, "West", 3, "West")["stair"] == "West"  # below the fire: own staircase
    assert emergency.route(4, "Ost", 3, "West")["stair"] == "Ost"
    # fire in the kitchen (ground floor, east): nobody uses the east staircase, exit via the main entrance
    assert emergency.route(2, "Ost", 0, "Ost") == {"stair": "West", "exit": "West"}
    assert emergency.route(0, None, 0, "Ost")["exit"] == "Haupteingang"
    assert emergency.route(0, None, 0, "Mitte")["exit"] == "West"  # fire at the front desk: not through the lobby


def test_messages_are_fixed_texts_in_the_guests_language():
    r = emergency.route(3, "West", 3, "West")
    de = emergency.message("de", "304", r, fire_room=True)
    assert de.startswith("ÜBUNG – Feueralarm (Zimmer 304)") and "Treppenhaus Ost" in de and "Aufzug" in de
    assert "Tür" in de and "Parkplatz" in de
    en = emergency.message("en", "Küche", emergency.route(2, "Ost", 0, "Ost"))
    assert en.startswith("DRILL – fire alarm (kitchen)") and "west staircase" in en
    for lang in emergency.LANGS:
        assert emergency.message(lang, "304", r)  # every language has every text


# --- The drill ---------------------------------------------------------------------------------------------

def test_alarm_pauses_work_and_notifies_everyone(conn, frozen):
    staff_sim.set_enabled(conn, True)
    at(conn, 16)
    staff_sim.tick(conn)
    booking = _guest_in(conn, "305", "en")
    req = repo.create_service_request(conn, ServiceRequestCreate(
        room_number="401", department="housekeeping", category="towels", description="Zwei Handtücher"))
    worker = team.get_request(conn, req.id).alerts[0].staff_id
    team.claim(conn, req.id, worker)
    state = emergency.start(conn, "304")
    assert state["status"] == "alarm" and state["drill"] is True
    guest = next(p for p in state["people"] if p["kind"] == "guest" and p["ref_id"] == booking)
    assert guest["stair"] == "Ost" and guest["message"].startswith("DRILL")  # 305 is next to the fire
    staff = [p for p in state["people"] if p["kind"] == "staff"]
    assert staff and all(p["message"] for p in staff)
    assert sorted(f for p in staff for f in (p["floors"] or "").split(",") if f) == ["1", "2", "3", "4"]  # every floor checked
    paused = team.get_request(conn, req.id)
    assert paused.status == "open" and not [a for a in paused.alerts if a.status in ("pending", "accepted")]
    with pytest.raises(emergency.EmergencyError):
        emergency.start(conn, "101")  # one alarm at a time


def test_the_drill_runs_to_the_all_clear(conn, frozen):
    staff_sim.set_enabled(conn, True)
    at(conn, 16)
    staff_sim.tick(conn)
    _guest_in(conn, "304")
    start = at(conn, 16, 1)
    emergency.start(conn, "304")
    desk = next(s for s in team.list_staff(conn) if s.department == "front_desk" and s.presence == "on_duty")
    with pytest.raises(emergency.EmergencyError, match="fire out"):
        emergency.all_clear(conn, desk.id)  # guard: not while it is burning
    minute = 0
    while emergency.active(conn) and minute < 60:
        minute += 1
        clock.set_time(conn, start + timedelta(minutes=minute))
        staff_sim.hotel_tick(conn, 2)
    last = emergency.last(conn)
    assert last["status"] == "over" and last["count"]["assembled"] == last["count"]["total"]
    assert last["extinguished_at"] and last["brigade_at"]
    # the fire room is closed, its guest moved, the damage goes to maintenance
    assert conn.execute("SELECT status FROM rooms WHERE number = '304'").fetchone()[0] == "out_of_service"
    assert last["moved_to"] and last["moved_to"] != "304"
    assert conn.execute("SELECT 1 FROM service_requests WHERE room_number = '304' AND department = 'maintenance' "
                        "AND status = 'open'").fetchone()
    damage = conn.execute("SELECT id FROM service_requests WHERE room_number = '304' AND category = 'fire_damage'").fetchone()[0]
    tom = next(s for s in team.list_staff(conn) if s.department == "maintenance")
    team.claim(conn, damage, tom.id)
    team.complete(conn, damage, tom.id, "Rauchmelder getauscht")
    room = conn.execute("SELECT status, cleaning_status FROM rooms WHERE number = '304'").fetchone()
    assert tuple(room) == ("in_service", "dirty")  # back in service after a cleaning
    assert conn.execute("SELECT 1 FROM service_requests WHERE room_number = '304' AND department = 'housekeeping' "
                        "AND status = 'open'").fetchone()
    assert emergency.for_room(conn, last["moved_to"])["text"].startswith("Entwarnung") and last["moved_to"] in \
        emergency.for_room(conn, last["moved_to"])["text"]


def test_a_person_reports_and_the_fire_can_be_put_out_by_hand(conn, frozen):
    at(conn, 16)
    _guest_in(conn, "207")
    emergency.start(conn, "Küche")
    info = emergency.guest_assembled(conn, "207")
    assert info["assembled"] is True and info["active"] is True
    state = emergency.extinguish(conn)
    assert state["status"] == "extinguished"
    with pytest.raises(emergency.EmergencyError):
        emergency.extinguish(conn)
    maintenance = next(s for s in team.list_staff(conn) if s.department == "maintenance")
    with pytest.raises(emergency.EmergencyError, match="front desk"):
        emergency.all_clear(conn, maintenance.id)
    desk = next(s for s in team.list_staff(conn) if s.department == "front_desk")
    with pytest.raises(emergency.EmergencyError, match="not at the assembly point"):
        emergency.all_clear(conn, desk.id)  # guard: people are still missing
    done = emergency.all_clear(conn, desk.id, accept_missing=True)
    assert done["status"] == "over" and done["count"]["assembled"] < done["count"]["total"]
    assert conn.execute("SELECT status FROM rooms WHERE number = '207'").fetchone()[0] == "in_service"  # kitchen fire


def test_alarm_time_is_not_waiting_time(conn, frozen):
    spans = [(datetime(2026, 12, 1, 10, 0), datetime(2026, 12, 1, 10, 30))]
    assert emergency.net_minutes("2026-12-01T09:50:00", "2026-12-01T10:40:00", spans) == 20
    assert emergency.net_minutes("2026-12-01T10:40:00", "2026-12-01T10:50:00", spans) == 10
    at(conn, 10)
    req = repo.create_service_request(conn, ServiceRequestCreate(
        room_number="401", department="housekeeping", category="towels", description="Zwei Handtücher"))
    emergency.start(conn, "Wäscherei")
    at(conn, 10, 30)
    emergency.extinguish(conn)
    desk = next(s for s in team.list_staff(conn) if s.department == "front_desk")
    emergency.all_clear(conn, desk.id, accept_missing=True)
    at(conn, 10, 35)
    mara = next(s for s in team.list_staff(conn) if s.department == "housekeeping")
    team.claim(conn, req.id, mara.id)
    report = day_report.build(conn, REF)
    assert report["reaction"]["max"] == 5  # 35 minutes on the clock, 30 of them alarm


# --- API: the guest sees only their own plan, the chat bypasses the agent ---------------------------------

def test_guest_api_shows_only_the_own_plan_and_chat_uses_no_model(make_client, settings, conn):
    _guest_in(conn, "305", "en")
    client = make_client(scripted(answer("This must not be sent during the alarm.")))
    assert client.get("/api/emergency", params={"room": "305"}).json() == {"active": False}
    started = client.post("/api/team/emergency", json={"location": "304"})
    assert started.status_code == 200 and started.json()["count"]["guests"] >= 1
    assert client.post("/api/team/emergency", json={"location": "304"}).status_code == 409
    assert client.post("/api/team/emergency", json={"location": "Keller; DROP TABLE"}).status_code == 422
    mine = client.get("/api/emergency", params={"room": "305"}).json()
    assert mine["active"] and mine["text"].startswith("DRILL") and "east staircase" in mine["text"]
    assert "people" not in mine and "missing" not in mine  # no other guests' names or rooms
    events = sse_events(client.post("/api/chat", json={"message": "Can I order a pizza?", "room_number": "305"}))
    final = next(e for e in events if e["type"] == "final")
    assert final["answer"].startswith("DRILL") and "must not" not in final["answer"]
    assert client.post("/api/emergency/assembled", json={"room_number": "305"}).json()["assembled"] is True
    assert client.post("/api/team/emergency/extinguish").status_code == 200
    desk = next(s for s in client.get("/api/team/staff").json() if s["department"] == "front_desk")
    assert client.post("/api/team/emergency/all-clear", json={"staff_id": desk["id"], "accept_missing": True}).json()["status"] == "over"
    events = sse_events(client.post("/api/chat", json={"message": "Hello", "room_number": "305"}))
    assert events[0]["model"] != "Notfallplan (fest, ohne KI)"  # after the all-clear the agent answers again
