"""Guest generator (Version 7.2): scenarios with ground truth, daily rhythm, grading, staff correct misrouting."""

import asyncio
from datetime import datetime, time

import pytest

from app.db.connection import connect
from app.db.seed import build_database
from app.evals import feedback
from app.hotel import clock, guest_sim, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF
from tests.fake_model import answer, scripted, tool_call


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def at(conn, hh: int, mm: int = 0):
    clock.set_time(conn, datetime.combine(REF, time(hh, mm)))


def _messages(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM guest_messages ORDER BY id")]


def test_off_by_default_and_no_backlog_when_switched_on(conn, frozen):
    at(conn, 8)
    assert guest_sim.generate_due(conn) == []  # off
    guest_sim.set_enabled(conn, True)
    assert guest_sim.generate_due(conn) == []  # starts from now – no flood for the past
    at(conn, 8, 5)
    guest_sim.generate_due(conn)
    assert all(m["created_at"] > f"{REF.isoformat()}T08:00:00" for m in _messages(conn))


def _morning(conn) -> list[dict]:
    guest_sim.set_enabled(conn, True)
    for minute in range(0, 180, 10):
        at(conn, 7 + minute // 60, minute % 60)
        guest_sim.generate_due(conn)
        while (m := guest_sim.take_next(conn)) is not None:  # pretend the agent answered
            guest_sim.finish(conn, m, "ok", "ok", None, 1.0)
    return _messages(conn)


def test_guests_follow_the_daily_rhythm_and_scenarios(conn, frozen):
    at(conn, 7)
    messages = _morning(conn)
    assert messages, "a busy morning produces guest messages"
    for m in messages:
        scenario = guest_sim.SCENARIO_BY_ID[m["scenario"]]
        hour = datetime.fromisoformat(m["created_at"]).hour
        assert scenario.hours[0] <= hour < scenario.hours[1]  # e.g. no noise complaints at breakfast
        assert m["message"] in scenario.texts[m["language"]] and m["expected"] == scenario.expected
        assert m["language"] in guest_sim.LANGUAGES


def test_same_day_same_guests(conn, frozen, tmp_path):
    at(conn, 7)
    first = [(m["created_at"], m["room_number"], m["message"]) for m in _morning(conn)]
    path = tmp_path / "b.db"
    build_database(path, REF)
    other = connect(path)
    try:
        at(other, 7)
        assert [(m["created_at"], m["room_number"], m["message"]) for m in _morning(other)] == first
    finally:
        other.close()


def test_queue_limit_records_skipped_messages(conn, frozen):
    guest_sim.set_enabled(conn, True)
    at(conn, 7)
    guest_sim.set_enabled(conn, True)
    at(conn, 8)  # one hour at once, nobody answering
    guest_sim.generate_due(conn)
    statuses = [m["status"] for m in _messages(conn)]
    assert statuses.count("queued") <= guest_sim.MAX_QUEUE
    if len(statuses) > guest_sim.MAX_QUEUE:
        assert "skipped" in statuses


def test_writing_language_is_fixed_per_booking():
    assert guest_sim.writing_language(7, "de") == "de"
    assert len({guest_sim.writing_language(3, "en") for _ in range(5)}) == 1
    assert {guest_sim.writing_language(b, "en") for b in range(60)} == {"en", "fr", "es", "it"}


@pytest.mark.parametrize(("expected", "departments", "status", "outcome"), [
    ("housekeeping", ["housekeeping"], "ok", "correct"),
    ("housekeeping", ["maintenance"], "ok", "wrong_department"),
    ("maintenance", [], "ok", "missing_ticket"),
    ("none", [], "ok", "correct"),
    ("none", ["front_desk"], "ok", "unexpected_ticket"),
    ("front_desk", [], "waiting", "confirmation"),
    ("front_desk", [], "error", "error"),
])
def test_grading_against_ground_truth(expected, departments, status, outcome):
    assert guest_sim.grade(expected, departments, status) == outcome


def _queued_message(conn, scenario="air-conditioning", room="208"):
    s = guest_sim.SCENARIO_BY_ID[scenario]
    conn.execute("INSERT INTO guest_messages (created_at, room_number, language, scenario, expected, message, status) "
                 "VALUES (?, ?, 'de', ?, ?, ?, 'queued')", (clock.iso(conn), room, s.id, s.expected, s.texts["de"][0]))
    conn.commit()
    return guest_sim.take_next(conn)


def test_misrouted_ticket_is_graded_and_reassigned_by_staff(conn, frozen):
    at(conn, 10)
    msg = _queued_message(conn)  # AC broken -> maintenance
    # the "agent" sends it to housekeeping instead
    req = repo.create_service_request(conn, ServiceRequestCreate(room_number="208", department="housekeeping",
                                                                 category="air_conditioning", description="Klimaanlage"))
    assert guest_sim.finish(conn, msg, "Ist unterwegs.", "ok", None, 900)["outcome"] == "wrong_department"
    assert guest_sim.expected_department(conn, req.id) == "maintenance"
    # simulated housekeeping takes it, notices the mistake and reassigns it – a label for routing feedback
    staff_sim.set_enabled(conn, True)
    for minute in range(1, 15):
        at(conn, 10, minute)
        staff_sim.tick(conn)
    moved = team.get_request(conn, req.id)
    assert moved.department == "maintenance"
    assert any(e.kind == "reassigned" and "Technik" in (e.text or "") for e in moved.events)
    stats = feedback.summary(conn, conn_path_dir(conn))
    assert stats["misrouted"] >= 1


def conn_path_dir(conn):
    from pathlib import Path

    return Path(conn.execute("PRAGMA database_list").fetchone()["file"]).parent / "evals"


def test_real_agent_run_is_graded(make_client, settings):
    """End to end with the app's agent (scripted model): the simulated guest's message creates a ticket."""
    client = make_client(scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                             "description": "2 Handtücher", "priority": "normal"}),
        answer("Die Handtücher sind unterwegs."), intent="housekeeping"))
    conn = connect(settings.database_path)
    try:
        msg = _queued_message(conn, "towels", "208")
        from app.api.chat import build_context

        state = client.app.state
        context = build_context(state, settings, "208", "text", msg["message"])
        result = asyncio.run(guest_sim.ask_agent(state.runner, msg["message"], "sim-test", context))
        assert result[1] == "ok"
        graded = guest_sim.finish(conn, msg, *result[:3], result[4], result[3])
        assert graded == {"outcome": "correct", "departments": ["housekeeping"]}
    finally:
        conn.close()
    overview = client.get("/api/team/simulation/guests").json()
    assert overview["graded"] == 1 and overview["accuracy"] == 1.0
    assert overview["items"][0]["answer"].startswith("Die Handtücher")


def test_guest_switch_api(client):
    assert client.put("/api/team/simulation/guests", json={"enabled": True}).json()["guests"] is True
    assert client.get("/api/team/clock").json()["guests"] is True
