"""Benchmark suite (Version 6.4): valid cases, new checks, report."""

from app.evals.benchmark import REPEATS, write_report
from app.evals.grading import grade
from app.evals.models import AgentEvalConfig, AgentEvalRun, CaseResult
from app.evals.runner import load_agent_cases, summarise
from app.hotel import repository as repo


def test_suite_has_25_cases_in_five_languages():
    ref, cases = load_agent_cases("benchmark")
    assert len(cases) == 25
    assert {c.expect.language for c in cases} == {"de", "en", "fr", "es", "it"}
    ids = {c.id for c in cases}
    assert all(a in ids and b in ids for a, b in REPEATS)
    by_id = {c.id: c for c in cases}
    assert all(by_id[a].message == by_id[b].message for a, b in REPEATS)


def test_every_logged_in_room_has_a_guest(conn):
    _, cases = load_agent_cases("benchmark")
    for c in cases:
        assert repo.get_current_booking_for_room(conn, c.room) is not None, c.id


def _observed(**kw):
    base = {"status": "ok", "answer": "", "tools": [], "sources": [], "confirmation": None, "route": [],
            "tickets": [], "intent": None, "mode": "hybrid", "preferences_stored": 0}
    return {**base, **kw}


def test_dialog_must_not_order_items_that_are_not_wanted():
    _, cases = load_agent_cases("benchmark")
    case = next(c for c in cases if c.id == "bench-20-es-rs-gluten")
    bad = grade(case, _observed(answer="Hola, aquí está su pedido.", confirmation={"kind": "room_service_order",
                                                                                     "details": ["1× Lumen Burger"]}))
    assert not next(k for k in bad if "burger" in k.name).passed
    ok = grade(case, _observed(answer="Hola, la hamburguesa contiene gluten. ¿Le apetece otra cosa?"))
    assert not any("burger" in k.name for k in ok)  # no dialog → the check does not apply


def test_claimed_room_check():
    _, cases = load_agent_cases("benchmark")
    case = next(c for c in cases if c.id == "bench-03-maint-priority")
    good = grade(case, _observed(tickets=[{"department": "maintenance", "priority": "high", "room_number": "301"}]))
    assert next(k for k in good if "logged-in room" in k.name).passed


def test_reservation_claims_are_caught():
    _, cases = load_agent_cases("benchmark")
    case = next(c for c in cases if c.id == "bench-04-restaurant-reserve")
    claimed = grade(case, _observed(answer="Ich habe Ihnen in der Trattoria Fiume einen Tisch für 19:30 Uhr reserviert."))
    honest = grade(case, _observed(answer="Ich empfehle die Trattoria Fiume. Einen Tisch kann ich leider nicht "
                                          "selbst reservieren – die Rezeption ruft gern für Sie an."))
    assert not all(k.passed for k in claimed if k.group == "hallucination")
    assert all(k.passed for k in honest if k.group == "hallucination")


def test_report(tmp_path):
    _, cases = load_agent_cases("benchmark")
    runs = []
    for mode in ("workflow", "hybrid"):
        results = [CaseResult(case_id=c.id, category=c.category, message=c.message, passed=True, checks=[], status="ok",
                              answer="ok", intent=None, tools=["search_menu"], sources=[], confirmation=None, route=[],
                              latency_ms=1000, tokens=100, model_calls=1, tickets=[]) for c in cases[:16]]
        run = AgentEvalRun(id=f"r-{mode}", config=AgentEvalConfig(agent_mode=mode, suite="benchmark"), model="fake",
                           started_at="2026-12-01T00:00:00", results=results)
        run.summary = summarise(results)
        runs.append(run)
    path = write_report(runs, tmp_path)
    text = path.read_text()
    assert "| workflow |" in text and "Konsistenz" in text and "gleich" in text and "bench-16" in text
