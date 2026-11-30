import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.connection import connect
from app.db.seed import build_database
from app.main import create_app
from tests.fake_model import answer, scripted

# Fixed simulated "today" so tests are deterministic.
REF = date(2026, 12, 1)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "hotel.db"
    build_database(path, REF)
    return path


@pytest.fixture
def conn(db_path):
    c = connect(db_path)
    yield c
    c.close()


@pytest.fixture
def settings(db_path):
    return Settings(database_path=db_path, hotel_today=REF.isoformat(), _env_file=None)


@pytest.fixture
def make_client(settings):
    """Build a TestClient whose agent uses the given scripted model."""
    clients = []

    def _make(model=None):
        app = create_app(settings, chat_model=model or scripted(answer("Hello!")))
        app.dependency_overrides[get_settings] = lambda: settings
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


def sse_events(response) -> list[dict]:
    return [json.loads(line[len("data: "):]) for line in response.text.splitlines() if line.startswith("data: ")]
