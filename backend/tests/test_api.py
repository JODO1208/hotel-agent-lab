from app.api import health
from tests.conftest import REF


def test_health_reports_models(client, monkeypatch):
    async def fake_models(_base_url):
        return {"qwen3:8b", "qwen3-embedding:0.6b"}

    monkeypatch.setattr(health, "_ollama_models", fake_models)
    data = client.get("/api/health").json()
    assert data["status"] == "ok"
    assert data["database"] is True
    assert data["llm"] == {"provider": "ollama", "name": "qwen3:8B", "installed": True}


def test_health_degraded_without_ollama(client, monkeypatch):
    async def unreachable(_base_url):
        return None

    monkeypatch.setattr(health, "_ollama_models", unreachable)
    data = client.get("/api/health").json()
    assert data["status"] == "degraded"
    assert data["ollama_reachable"] is False
    assert data["llm"]["installed"] is None


def test_hotel_endpoint(client):
    assert client.get("/api/hotel").json()["city"] == "Altenbrück"


def test_availability_endpoint(client):
    resp = client.get("/api/availability", params={"check_in": REF.isoformat(), "check_out": "2026-12-03", "guests": 2})
    assert resp.status_code == 200
    assert {r["room_type"]["code"] for r in resp.json()} == {"CLASSIC", "SUPERIOR", "DELUXE", "FAMILY", "SUITE"}

    bad = client.get("/api/availability", params={"check_in": "2026-12-03", "check_out": REF.isoformat()})
    assert bad.status_code == 422


def test_booking_endpoint(client):
    assert client.get("/api/bookings/LUM-4K7Q2").json()["guest"]["first_name"] == "Lena"
    assert client.get("/api/bookings/LUM-00000").status_code == 404


def test_menu_endpoint_with_allergen_filter(client):
    items = client.get("/api/menu", params=[("exclude_allergens", "gluten"), ("exclude_allergens", "milk")]).json()
    assert items and all(not {"gluten", "milk"} & set(i["allergens"]) for i in items)


def test_demo_guests_and_stay_overview(client):
    guests = client.get("/api/demo/guests").json()
    assert "102" in [g["room_number"] for g in guests]
    assert all("email" not in g for g in guests)

    overview = client.get("/api/demo/rooms/101/overview").json()
    assert overview["guest_first_name"] == "Lena" and overview["check_out_time"] == "11:00"
    assert client.get("/api/demo/rooms/106/overview").status_code == 404
    assert client.get("/api/demo/rooms/abc/overview").status_code == 422


def test_specials_endpoint(client):
    assert len(client.get("/api/specials", params={"day": REF.isoformat()}).json()) == 1


def test_context_lost_is_reported_when_server_forgot_the_session(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted

    client = make_client(scripted(answer("Hallo!"), answer("Gern."), answer("Wie bitte?"), intent="smalltalk"))
    first = sse_events(client.post("/api/chat", json={"message": "Hallo", "session_id": "ctx"}))
    assert first[0]["type"] != "context_lost"
    # Same session, server still has the history → no warning
    second = sse_events(client.post("/api/chat", json={"message": "Danke", "session_id": "ctx", "continues": True}))
    assert all(e["type"] != "context_lost" for e in second)
    # Server forgot the session (like after a restart or an architecture switch)
    client.delete("/api/chat/sessions/ctx")
    third = sse_events(client.post("/api/chat", json={"message": "Und um 18 Uhr?", "session_id": "ctx",
                                                      "continues": True}))
    assert third[0]["type"] == "context_lost" and third[-1]["type"] == "final"


def test_architecture_switch_resets_conversations(client):
    from tests.conftest import sse_events

    sse_events(client.post("/api/chat", json={"message": "Hallo", "session_id": "sw"}))
    assert client.get("/api/chat/sessions/sw/state").json()["exists"] is True
    client.put("/api/agent/mode", json={"mode": "hybrid"})
    assert client.get("/api/chat/sessions/sw/state").json()["exists"] is False
