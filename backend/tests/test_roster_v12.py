"""Version 12: a duty roster at the push of a button."""

from datetime import datetime, timedelta

import pytest

from app.hotel import clock, roster, shift_plan, simulation, staff_sim, team

MONDAY = datetime(2026, 12, 7).date()


@pytest.fixture
def proposal(conn):
    simulation.start_day(conn, simulation.current_date(conn))
    return roster.propose(conn, MONDAY)


def test_the_plan_keeps_every_rule(proposal):
    before, after = proposal["before"], proposal["after"]
    assert before["no_day_off"] == 10 and before["most_hours"] > 48
    assert after == {"gap_hours": 0, "rest": 0, "no_day_off": 0, "most_hours": after["most_hours"], "over_48": 0} and after["most_hours"] <= 45
    for row in proposal["week"]["staff"]:
        assert sum(bool(c["start"]) for c in row["days"]) <= roster.MAX_SHIFTS


def test_nights_are_only_for_those_who_can_run_the_house(proposal):
    night = {r["name"] for r in proposal["week"]["staff"] for c in r["days"] if c["start"] == "22:30"}
    assert night <= {"Kemal A.", "Samira H."}


def test_housekeeping_follows_the_occupancy(conn):
    quiet = roster.needs(conn, [MONDAY])[MONDAY]
    conn.execute("UPDATE bookings SET check_in = ?, check_out = ? WHERE status = 'confirmed'", ((MONDAY - timedelta(days=1)).isoformat(), MONDAY.isoformat()))
    for room, start, nights in [(r[0], MONDAY - timedelta(days=1), 1) for r in conn.execute("SELECT number FROM rooms WHERE status = 'in_service'").fetchall()]:
        simulation._book(conn, __import__("random").Random(room), room, start, nights, "confirmed")
    busy = roster.needs(conn, [MONDAY])[MONDAY]
    hands = lambda n: sum(v for (d, k), v in n.items() if d == "housekeeping")  # noqa: E731
    assert hands(busy) > hands(quiet) >= 2


def test_nothing_is_saved_before_the_team_agrees(client, conn, proposal):
    assert conn.execute("SELECT COUNT(*) FROM shift_overrides").fetchone()[0] == 0
    cells = [{**c, "day": c["day"].isoformat()} for c in proposal["cells"]]
    assert client.put("/api/team/roster", json={"start": MONDAY.isoformat(), "cells": cells}).status_code == 204
    week = client.get("/api/team/shifts", params={"start": MONDAY.isoformat()}).json()
    assert [p for p in week["problems"]] == [] and max(r["hours"] for r in week["staff"]) == proposal["after"]["most_hours"]
    assert client.delete(f"/api/team/roster/{MONDAY.isoformat()}").status_code == 204
    assert conn.execute("SELECT COUNT(*) FROM shift_overrides").fetchone()[0] == 0


def test_a_tampered_plan_is_refused(client, proposal):
    cell = {**proposal["cells"][0], "day": proposal["cells"][0]["day"].isoformat()}
    for change in ({"start": "03:00", "end": "23:00"}, {"day": "2026-12-20"}, {"staff_id": 999}):
        assert client.put("/api/team/roster", json={"start": MONDAY.isoformat(), "cells": [{**cell, **change}]}).status_code in (400, 409, 422)


def test_days_that_have_begun_stay_as_they_are(conn):
    today = simulation.current_date(conn)
    clock.set_time(conn, datetime.combine(today, datetime.min.time()).replace(hour=12))
    r = roster.propose(conn, today - timedelta(days=today.weekday()))
    assert min(c["day"] for c in r["cells"]) == today + timedelta(days=1)
    usual = {p["id"]: p["usual"] for p in shift_plan._people(conn)}
    row = r["week"]["staff"][0]
    assert row["days"][today.weekday()]["start"] == usual[row["id"]][0]


def test_a_stand_in_works_when_called_and_is_off_otherwise(conn):
    today = simulation.current_date(conn)
    clock.set_time(conn, datetime.combine(today, datetime.min.time()).replace(hour=10))
    ines = conn.execute("SELECT id FROM staff WHERE first_name = 'Ines'").fetchone()[0]
    assert team.get_staff(conn, ines).presence == "off" and shift_plan.day_off(conn, ines)
    shift_plan.set_shift(conn, ines, today, "07:00", "15:30", "12:00")
    staff_sim.tick(conn)
    assert team.get_staff(conn, ines).presence == "on_duty" and not shift_plan.day_off(conn, ines)
