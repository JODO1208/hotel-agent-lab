"""Version 11: runs survive a restart, contain no contact data, can be exported, and warn only with evidence."""

from datetime import datetime, timedelta, timezone

import pytest

from app.agent.trace import Trace
from app.observability import MIN_RUNS, PersistentTraceStore, report, to_otlp, warnings
from tests.fake_model import answer, scripted, tool_call

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    return PersistentTraceStore(tmp_path / "t.db", retention_days=3650)


def _runs(store, n, hours_ago, ms=5000, status="ok", intent="hotel_info", bad=0):
    for i in range(n):
        store.save(Trace(session_id="s", user_input="x", room_number=None, model="m", intent=intent, duration_ms=ms,
                         status="error" if i < bad else status, started_at=(NOW - timedelta(hours=hours_ago)).isoformat()))


def test_a_run_survives_a_restart_and_appears_in_the_report(make_client, settings):
    client = make_client(scripted(tool_call("get_hotel_information", {}), answer("Check-in ab 15:00 Uhr."), intent="hotel_info"))
    client.post("/api/chat", json={"message": "Ruft mich an: +49 151 23456789. Ich komme zum Check-in", "session_id": "s1"})
    trace_id = client.get("/api/traces").json()[0]["id"]
    again = make_client()  # a new app on the same files
    found = again.get(f"/api/traces/{trace_id}").json()
    assert found["final_answer"].startswith("Check-in") and "23456789" not in found["user_input"]
    r = again.get("/api/lab/observability").json()
    assert r["total"]["runs"] == 1 and r["tools"][0]["tool"] == "get_hotel_information"
    assert again.delete("/api/lab/observability").json() == {"deleted": 1}


def test_the_export_is_a_tree_and_keeps_guest_texts_out(make_client):
    client = make_client(scripted(tool_call("get_hotel_information", {}), answer("Geheime Antwort"), intent="hotel_info"))
    client.post("/api/chat", json={"message": "Geheime Frage", "session_id": "s1"})
    r = client.get("/api/lab/observability/otel")
    assert "Geheime" not in r.text and "attachment" in r.headers["content-disposition"]
    spans = r.json()["resourceSpans"][0]["scopeSpans"][0]["spans"]
    ids = {s["spanId"] for s in spans}
    assert [s for s in spans if "parentSpanId" not in s] == [spans[0]]
    assert all(s["parentSpanId"] in ids for s in spans[1:]) and all(len(s["traceId"]) == 32 for s in spans)
    tool = next(s for s in spans if s["name"] == "execute_tool get_hotel_information")
    assert next(s for s in spans if s["spanId"] == tool["parentSpanId"])["name"] == "tools"
    assert "Geheime Frage" in client.get("/api/lab/observability/otel", params={"content": True}).text


def test_old_runs_are_deleted(tmp_path):
    s = PersistentTraceStore(tmp_path / "t.db", retention_days=30)
    s.save(Trace(session_id="s", user_input="alt", room_number=None, model="m", started_at="2020-01-01T00:00:00+00:00"))
    assert s.purge() == 1


def test_warnings_need_enough_runs_and_a_real_difference(store):
    _runs(store, 100, 100, bad=2)
    _runs(store, MIN_RUNS - 1, 2, bad=10)
    assert report(store, now=NOW)["warnings"] == []  # too few recent runs
    _runs(store, 20, 1, bad=10)
    kinds = {w["kind"] for w in report(store, now=NOW)["warnings"]}
    assert kinds == {"error_rate"}


def test_slower_answers_and_other_questions_are_noticed(store):
    _runs(store, 60, 100, ms=5000)
    _runs(store, 30, 1, ms=9000, intent="complaint")
    assert {w["kind"] for w in report(store, now=NOW)["warnings"]} == {"latency", "intent_drift"}


def test_no_warning_when_nothing_changed(store):
    _runs(store, 60, 100, bad=3)
    _runs(store, 30, 1, bad=2)
    assert report(store, now=NOW)["warnings"] == []


def test_the_export_covers_failed_runs(store):
    _runs(store, 1, 1, status="timeout")
    assert to_otlp(store, NOW - timedelta(hours=3), False, "1")["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["status"]["code"] == 2
