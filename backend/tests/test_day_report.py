"""Daily report and day simulation (Version 7.3)."""

import asyncio
from datetime import time

import pytest

from app.hotel import clock, day_report
from app.hotel import repository as repo
from app.hotel.day_run import run_day
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def fake_agent(conn, wrong: set[str] = frozenset()):
    """Stand-in for the AI front desk: creates the right ticket – except for scenarios in `wrong`."""
    async def ask(message: dict):
        expected = message["expected"]
        if expected not in ("none", "open"):
            department = "housekeeping" if message["scenario"] in wrong and expected != "housekeeping" else expected
            repo.create_service_request(conn, ServiceRequestCreate(
                room_number=message["room_number"], department=department, category=message["scenario"],
                description=message["message"], booking_id=message["booking_id"]))
        return "Erledigt.", "ok", None, None, 1200.0
    return ask


def _simulate(conn, wrong=frozenset()):
    asyncio.run(run_day(conn, fake_agent(conn, wrong), REF, time(6), time(23, 30)))
    return day_report.build(conn, REF)


def test_a_simulated_day_produces_a_complete_report(conn, frozen):
    r = _simulate(conn, wrong={"drain", "air-conditioning", "tv"})
    t = r["totals"]
    assert t["requests"] > 0 and t["by_source"].get("Abreise", 0) >= 1  # departure cleanings at 11:00
    assert r["reaction"]["n"] > 0 and r["completion"]["median"] is not None
    assert sum(r["hourly"]) == t["requests"]
    ai = r["ai"]
    assert ai["graded"] == ai["messages"] > 0 and ai["skipped"] == 0  # the clock waits for the agent
    if ai["outcomes"].get("wrong_department"):
        # the simulated staff reassigned the misrouted tickets – visible in the report
        assert t["reassigned"] >= 1 and any(x["to_department"] == "maintenance" for x in r["reassigned"])
        assert any(f.startswith("KI-Zuordnung") for f in r["findings"])
    assert r["lobby"]["arrivals"] == r["lobby"]["checked_in"] + r["lobby"]["still_waiting"]
    md = day_report.to_markdown(r)
    assert md.startswith(f"# Tagesbericht – {REF:%d.%m.%Y}") and "## Abteilungen" in md


def test_same_day_same_report(conn, frozen, tmp_path):
    from app.db.connection import connect
    from app.db.seed import build_database

    first = _simulate(conn)
    path = tmp_path / "b.db"
    build_database(path, REF)
    other = connect(path)
    try:
        second = _simulate(other)
    finally:
        other.close()
    for key in ("totals", "reaction", "completion", "hourly", "lobby"):
        assert first[key] == second[key]


def test_requests_outside_shift_hours_are_a_finding(conn, frozen):
    from datetime import datetime

    # a gap in the plan: the late housekeeping shift ends at 19:00, the night porter only starts at 22:30
    conn.execute("UPDATE staff SET shift_end = '19:00' WHERE first_name = 'Paula'")
    conn.commit()
    clock.set_time(conn, datetime.combine(REF, time(21, 0)))
    repo.create_service_request(conn, ServiceRequestCreate(room_number="401", department="housekeeping",
                                                           category="towels", description="Handtücher"))
    report = day_report.build(conn, REF)
    assert any("Housekeeping-Anfrage" in f and "21 Uhr" in f for f in report["findings"])


def test_stats_use_median_and_p90():
    s = day_report._stats([1, 2, 3, 4, 100])
    assert s["median"] == 3 and s["max"] == 100 and 4 < s["p90"] < 100


def test_comparison_markdown(conn, frozen):
    r = _simulate(conn)
    md = day_report.comparison_markdown({"workflow": r, "hybrid": r}, REF)
    assert "| Kennzahl | workflow | hybrid |" in md and "KI-Zuordnung richtig" in md


def test_report_api(client):
    r = client.get("/api/team/report").json()
    assert r["date"] == REF.isoformat() and "findings" in r
    md = client.get("/api/team/report.md", params={"day": REF.isoformat()})
    assert md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"]
    assert client.get("/api/team/report", params={"day": "gestern"}).status_code == 422


def test_check_in_time_is_recorded(conn, frozen):
    from app.hotel import simulation, team

    simulation.advance_day(conn)
    waiting = next(g for g in simulation.lobby(conn) if g["room_ready"])
    lea = next(s for s in team.list_staff(conn) if s.department == "front_desk")
    team.check_in_guest(conn, waiting["booking_id"], lea.id)
    row = conn.execute("SELECT checked_in_at FROM bookings WHERE id = ?", (waiting["booking_id"],)).fetchone()
    assert row[0] == clock.iso(conn)


# --- AI Lab analytics (Version 7.5) -------------------------------------------------------------------------

def test_analytics_from_a_simulated_day(conn, frozen):
    from app.hotel import analytics

    _simulate(conn, wrong={"drain"})
    a = analytics.build(conn, days=1)
    people = {p["name"]: p for p in a["staff"]["people"]}
    assert a["staff"]["most_completed"] in people and people[a["staff"]["most_completed"]]["completed"] >= 3
    assert any(p["speed_index"] for p in people.values())  # enough tasks for a fair comparison
    assert a["model"]["answers"] == a["routing"]["graded"] > 0 and a["model"]["seconds"]["median"] == 1.2
    assert sum(b["count"] for b in a["model"]["bins"]) == a["model"]["answers"]
    labels, rows = a["routing"]["confusion"]["labels"], a["routing"]["confusion"]["rows"]
    drain = next((s for s in a["routing"]["by_scenario"] if s["scenario"] == "drain"), None)
    if drain:  # the fake agent sends every drain to housekeeping
        assert drain["accuracy"] == 0
        assert rows[labels.index("maintenance")][labels.index("housekeeping")] == drain["total"]
        if drain["total"] >= 2:
            assert any("drain" in p["finding"] for p in a["potential"])
    assert len(a["operations"]["reaction_by_hour"]) == 24


def test_analytics_api(client):
    r = client.get("/api/lab/analytics", params={"days": 7}).json()
    assert r["period"]["days"] == 7 and {"staff", "model", "routing", "operations", "potential"} <= set(r)
    assert client.get("/api/lab/analytics", params={"days": 500}).status_code == 422


def test_simulations_are_switched_on_at_start(settings):
    from app.db.connection import connect
    from app.hotel import guest_sim, staff_sim
    from app.main import sync_clock

    sync_clock(settings.model_copy(update={"simulation_always_on": True}))
    c = connect(settings.database_path)
    try:
        assert staff_sim.enabled(c) and guest_sim.enabled(c)
    finally:
        c.close()
