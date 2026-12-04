"""Security baseline: headers, input validation, production lockdown, secret handling."""

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from tests.fake_model import HashingEmbeddings, answer, scripted


def test_security_headers_on_api(client):
    resp = client.get("/api/hotel")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in resp.headers["Content-Security-Policy"]


def test_cors_allows_only_configured_origins(client):
    ok = client.options("/api/chat", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    evil = client.options("/api/chat", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in evil.headers


def test_chat_input_validation(client):
    assert client.post("/api/chat", json={"message": "x" * 2001}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "room_number": "101 OR 1=1"}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "session_id": "../../etc"}).status_code == 422


def test_production_hides_docs_and_lab_endpoints(db_path):
    settings = Settings(database_path=db_path, app_env="production", vector_store_dir=db_path.parent / "vs",
                        _env_file=None)
    app = create_app(settings, chat_model=scripted(answer("hi")), embeddings=HashingEmbeddings())
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/api/bookings").status_code == 404
        assert client.get("/api/traces").status_code == 404
        assert client.get("/api/demo/guests").status_code == 404
        assert client.get("/api/rag/status").status_code == 404
        assert client.get("/api/agent/mode").status_code == 404
        assert client.get("/api/evals/runs").status_code == 404
        assert client.get("/api/integrations").status_code == 404
        assert client.get("/api/lab/feedback").status_code == 404
        assert client.get("/api/team/events").status_code == 404
        assert client.put("/api/integrations/weather/mode", json={"mode": "live"}).status_code in (404, 405)
        assert client.get("/api/hotel").status_code == 200  # public hotel info stays available


def test_lab_endpoints_available_in_development(client):
    assert client.get("/api/bookings").status_code == 200
    assert client.get("/api/traces").status_code == 200


def test_api_keys_are_secret_strings():
    settings = Settings(openai_api_key="placeholder-value-for-test", _env_file=None)
    assert "placeholder-value-for-test" not in repr(settings)
    assert "placeholder-value-for-test" not in str(settings.model_dump())
