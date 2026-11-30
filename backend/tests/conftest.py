from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.connection import connect
from app.db.seed import build_database
from app.main import create_app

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
def client(db_path):
    settings = Settings(database_path=db_path, _env_file=None)
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
