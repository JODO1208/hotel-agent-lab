"""Routing feedback (Version 6.2): corrections become metrics and evaluation cases."""

from app.evals import feedback
from app.evals.runner import load_agent_cases
from app.hotel import repository as repo
from app.hotel import team
from app.hotel.models import ServiceRequestCreate


def _staff(conn, department):
    return next(s for s in team.list_staff(conn) if s.department == department)


def test_correction_becomes_metric_and_case(conn, tmp_path):
    req = repo.create_service_request(conn, ServiceRequestCreate(
        room_number="208", department="housekeeping", category="tv", description="Fernseher geht nicht",
        source_message="Mein Fernseher zeigt nur noch ein schwarzes Bild."))
    team.reassign(conn, req.id, _staff(conn, "housekeeping").id, "maintenance", "Technikthema")
    s = feedback.summary(conn, tmp_path)
    assert s["misrouted"] == 1 and s["misrouting_rate"] > 0
    assert s["pairs"] == [{"from": "housekeeping", "to": "maintenance", "count": 1}]
    assert s["items"][0]["source_message"].startswith("Mein Fernseher")

    case = feedback.add_case(conn, tmp_path, req.id)
    assert case["expect"]["tickets_all"] == ["maintenance"] and case["expect"]["language"] == "de"
    assert feedback.add_case(conn, tmp_path, req.id)["id"] == case["id"]  # idempotent
    _, cases = load_agent_cases("feedback", tmp_path)
    assert [c.id for c in cases] == [f"feedback-{req.id}"] and cases[0].message.startswith("Mein Fernseher")
    assert feedback.summary(conn, tmp_path)["items"][0]["case_added"]


def test_staff_created_requests_do_not_count_as_ai_mistakes(conn, tmp_path):
    tom = _staff(conn, "maintenance")
    req = repo.create_service_request(conn, ServiceRequestCreate(
        room_number="208", department="maintenance", category="tv", description="TV"))
    team.claim(conn, req.id, tom.id)
    child = team.follow_up(conn, req.id, tom.id, "front_desk", "Gast informieren")
    team.reassign(conn, child.id, _staff(conn, "front_desk").id, "housekeeping")
    assert feedback.summary(conn, tmp_path)["misrouted"] == 0


def test_feedback_api_and_source_message_from_chat(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(
        tool_call("create_service_request", {"department": "housekeeping", "category": "picture",
                                             "description": "Bild schief", "priority": "normal"}),
        answer("Ich habe eine Anfrage erstellt."), intent="housekeeping"))
    sse_events(client.post("/api/chat", json={"message": "Das Bild in meinem Zimmer hängt schief.",
                                               "room_number": "208", "session_id": "fb"}))
    req = next(r for r in client.get("/api/team/requests").json() if r["description"] == "Bild schief")
    staff = client.get("/api/team/staff").json()
    hk = next(s for s in staff if s["department"] == "housekeeping")
    client.post(f"/api/team/requests/{req['id']}/reassign", json={"staff_id": hk["id"], "department": "maintenance"})
    data = client.get("/api/lab/feedback").json()
    assert data["items"][0]["source_message"] == "Das Bild in meinem Zimmer hängt schief."
    assert client.post(f"/api/lab/feedback/{req['id']}/case").json()["expect"]["tickets_all"] == ["maintenance"]
    assert client.post("/api/lab/feedback/999999/case").status_code == 404
