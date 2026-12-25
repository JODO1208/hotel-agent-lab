"""Version 11: management overview, shift plan, handover, preventive maintenance."""

import asyncio
from datetime import date, datetime, timedelta

import pytest

from app.db.connection import connect, create_schema
from app.hotel import clock, dashboard, handover, shift_plan, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.fake_model import answer, scripted

DAY = date(2026, 12, 1)


def _staff(conn, name) -> int:
    return conn.execute("SELECT id FROM staff WHERE first_name = ?", (name,)).fetchone()[0]


def test_a_changed_shift_counts_only_on_its_day_and_survives_a_restart(conn):
    clock.set_time(conn, datetime(2026, 12, 1, 9, 0))
    ali = _staff(conn, "Ali")
    usual = team.get_staff(conn, ali).shift
    shift_plan.set_shift(conn, ali, DAY, "10:00", "18:00", "14:00")
    assert team.get_staff(conn, ali).shift == "10:00–18:00"
    create_schema(conn)  # what happens at every start of the app
    shift_plan.apply(conn)
    assert team.get_staff(conn, ali).shift == "10:00–18:00"
    clock.set_time(conn, datetime(2026, 12, 2, 9, 0))
    shift_plan.apply(conn)
    assert team.get_staff(conn, ali).shift == usual


def test_a_day_off_sends_the_person_home(conn):
    clock.set_time(conn, datetime(2026, 12, 1, 10, 0))
    tom = _staff(conn, "Tom")
    shift_plan.set_shift(conn, tom, DAY, None, None, None)
    staff_sim.tick(conn)
    assert team.get_staff(conn, tom).presence == "off"


def test_a_running_night_shift_is_not_cut_at_midnight(conn):
    kemal = _staff(conn, "Kemal")
    usual = team.get_staff(conn, kemal).shift
    clock.set_time(conn, datetime(2026, 12, 1, 12, 0))
    shift_plan.set_shift(conn, kemal, DAY + timedelta(days=1), None, None, None)
    clock.set_time(conn, datetime(2026, 12, 2, 2, 0))
    shift_plan.apply(conn)
    assert team.get_staff(conn, kemal).shift == usual
    clock.set_time(conn, datetime(2026, 12, 2, 12, 0))
    shift_plan.apply(conn)
    assert team.get_staff(conn, kemal).shift is None


def test_the_plan_names_gaps_and_its_suggestions_close_them(client, conn):
    w = client.get("/api/team/shifts", params={"start": "2026-12-01"}).json()
    assert w["start"] == "2026-11-30" and len(w["days"]) == 7
    gaps = lambda week: [p for p in week["problems"] if p["kind"] == "gap" and p["day"] >= "2026-12-01"]  # noqa: E731
    assert gaps(w)
    for s in [s for s in w["suggestions"] if s["kind"] == "shift"]:
        for day in s["days"]:
            body = {"staff_id": s["staff_id"], "day": day, "start": s["shift_start"], "end": s["shift_end"], "break_at": s["break_at"]}
            assert client.put("/api/team/shifts", json=body).status_code == 204
    assert len(gaps(client.get("/api/team/shifts", params={"start": "2026-12-01"}).json())) < len(gaps(w))


def test_suggested_days_off_open_no_new_gap(client):
    before = client.get("/api/team/shifts", params={"start": "2026-12-07"}).json()
    free = [s for s in before["suggestions"] if s["kind"] == "day_off"]
    assert free
    for s in free:
        client.put("/api/team/shifts", json={"staff_id": s["staff_id"], "day": s["days"][0]})
    after = client.get("/api/team/shifts", params={"start": "2026-12-07"}).json()
    count = lambda w: sum(p["kind"] == "gap" for p in w["problems"])  # noqa: E731
    assert count(after) <= count(before)


def test_impossible_shifts_are_refused_and_warnings_mention_short_rest(client, conn):
    ali = _staff(conn, "Ali")
    put = lambda **b: client.put("/api/team/shifts", json={"staff_id": ali, "day": "2026-12-03", **b})  # noqa: E731
    assert put(start="06:00", end="20:00").status_code == 409
    assert client.put("/api/team/shifts", json={"staff_id": ali, "day": "2026-11-01"}).status_code == 409
    assert client.put("/api/team/shifts", json={"staff_id": 9999, "day": "2026-12-03"}).status_code == 409
    assert put(start="25:00", end="20:00").status_code == 422
    put(start="15:00", end="23:00")
    client.put("/api/team/shifts", json={"staff_id": ali, "day": "2026-12-04", "start": "06:00", "end": "14:00"})
    problems = client.get("/api/team/shifts", params={"start": "2026-12-03"}).json()["problems"]
    assert any(p["kind"] == "rest" and p["staff_id"] == ali for p in problems)
    assert client.delete(f"/api/team/shifts/{ali}/2026-12-03").status_code == 204


# --- Overview and maintenance -----------------------------------------------------------------------------------

def test_the_overview_shows_the_same_numbers_as_the_hotel(client, conn):
    d = client.get("/api/team/dashboard").json()
    assert d["guests"]["in_house"] == conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in'").fetchone()[0]
    assert len(d["occupancy"]["next"]) == 14 and len(d["requests"]["days"]) == 7
    assert d["revenue"]["total"] == pytest.approx(sum(d["revenue"][k] for k in ("rooms", "room_service", "spa")))


def _defect(conn, room, text):
    return repo.create_service_request(conn, ServiceRequestCreate(room_number=room, department="maintenance", category="ac",
                                                                  description=text, priority="normal"))


def test_repeated_defects_become_one_preventive_job(client, conn):
    _defect(conn, "205", "Klimaanlage kühlt nicht")
    assert not client.get("/api/team/dashboard").json()["maintenance"]
    _defect(conn, "205", "The air conditioning is broken again")
    hint = client.get("/api/team/dashboard").json()["maintenance"][0]
    assert (hint["room"], hint["count"]) == ("205", 2)
    body = {"room": "205", "device": hint["device"]}
    assert client.post("/api/team/maintenance", json=body).status_code == 201
    assert client.post("/api/team/maintenance", json=body).status_code == 404  # already ordered
    assert not client.get("/api/team/dashboard").json()["maintenance"]


# --- Handover ---------------------------------------------------------------------------------------------------

def test_a_handover_with_invented_numbers_is_replaced(conn):
    facts = handover.facts(conn)
    good = handover.template(facts)
    assert handover.check(good, facts) is None
    text, source, note = asyncio.run(handover.write(scripted(answer("In Zimmer 999 warten 17 Gäste auf ein neues Handtuch.")), facts))
    assert (text, source) == (good, "template") and "999" in note


def test_an_urgent_task_must_be_mentioned(conn):
    _defect(conn, "303", "Wasser läuft aus")
    conn.execute("UPDATE service_requests SET priority = 'urgent' WHERE room_number = '303'")
    facts = handover.facts(conn)
    assert "303" in handover.check("Es ist alles ruhig, die Gäste sind zufrieden und es gibt nichts zu tun.", facts)
    assert "303" in handover.template(facts)


def test_one_note_per_shift_change(client, conn):
    clock.set_time(conn, datetime(2026, 12, 1, 14, 35))
    slot = handover.due_slot(conn)
    assert slot == "2026-12-01 14:30"
    handover.store(conn, slot, handover.facts(conn), ("Text", "template", None))
    assert handover.due_slot(conn) is None
    assert client.post("/api/team/handover").status_code == 201
    assert len(client.get("/api/team/handover").json()) == 2


def test_a_timeout_is_an_outage_not_a_wrong_routing(conn):
    from app.hotel import analytics, day_report, guest_sim

    now = clock.now(conn).isoformat(timespec="seconds")
    for outcome in ("correct", "error", "error"):
        conn.execute("INSERT INTO guest_messages (created_at, room_number, language, scenario, expected, message, status, departments, "
                     "outcome, latency_ms) VALUES (?, '102', 'de', 'towels', 'housekeeping', 'x', ?, ?, ?, 1000)",
                     (now, "error" if outcome == "error" else "done", "[]" if outcome == "error" else '["housekeeping"]', outcome))
    conn.commit()
    ai = day_report.build(conn, clock.now(conn).date())["ai"]
    assert (ai["accuracy"], ai["graded"], ai["failed"], ai["messages"]) == (1.0, 1, 2, 3)
    routing = analytics._routing(conn, "2000-01-01")
    assert routing["accuracy"] == 1.0 and analytics._model(conn, "2000-01-01")["errors"] == 2
    assert guest_sim.overview(conn)["accuracy"] == 1.0
