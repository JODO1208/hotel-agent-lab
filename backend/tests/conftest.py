import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.connection import connect
from app.db.seed import build_database
from app.main import create_app
from tests.fake_model import HashingEmbeddings, answer, scripted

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
    # Own vector store dir per test: tests never touch the real index in data/vectorstore.
    # The hashing fake has no query instruction and lower absolute scores, hence the lower threshold.
    return Settings(database_path=db_path, hotel_today=REF.isoformat(), vector_store_dir=db_path.parent / "vs",
                    eval_dir=db_path.parent / "evals", knowledge_extra_dir=db_path.parent / "knowledge",
                    embedding_query_instruction="", rag_min_score=0.1,
                    real_time_clock=False, instant_wishes=False, simulation_always_on=False, tts_enabled=False, small_model="off", intent_router="llm", output_guard_meaning=False,
                    trace_db_path=db_path.parent / "traces.db", conversation_db_path=db_path.parent / "conversations.db",
                    checked_answers=False, answers_cache_path=db_path.parent / "answers.npz",
                    router_model_path=db_path.parent / "router" / "intent_router.npz",
                    _env_file=None)


@pytest.fixture
def make_client(settings):
    """Build a TestClient whose agent uses the given scripted model."""
    clients = []

    def _make(model=None):
        app = create_app(settings, chat_model=model or scripted(answer("Hello!")), embeddings=HashingEmbeddings())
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
