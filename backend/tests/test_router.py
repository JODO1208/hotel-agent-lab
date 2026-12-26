"""Own intent router (Version 8.5): training, calibration, the cascade in the workflow – with fake embeddings."""

import asyncio
import json

import numpy as np
import pytest

from app.agent.router import CentroidRouter, IntentRouter, LinearRouter, base_id, cross_validate, training_set
from app.agent.router import test_set as router_test_set
from tests.conftest import sse_events
from tests.fake_model import answer, scripted


def _blobs(seed=0):
    """Three well separated clusters in 8 dimensions."""
    rng = np.random.default_rng(seed)
    centers = np.eye(8)[:3] * 5
    x = np.vstack([c + rng.normal(0, 0.6, (30, 8)) for c in centers])
    y = ["dining"] * 30 + ["housekeeping"] * 30 + ["maintenance"] * 30
    return x, y


def test_training_and_test_data_are_separate_and_cover_every_intent():
    train = training_set()
    intents = {i for _, i in train}
    assert intents == {"hotel_info", "my_stay", "availability", "dining", "housekeeping", "maintenance",
                       "complaint", "concierge", "preferences", "smalltalk", "room_control"}  # emergency stays with the rules
    assert all(sum(1 for _, i in train if i == k) >= 15 for k in intents)
    test = router_test_set()  # raises if a test message is also a training message
    assert len(test) >= 90 and {t for t, _ in train}.isdisjoint(r["text"] for r in test)


def test_logistic_regression_learns_separable_classes():
    x, y = _blobs()
    model = LinearRouter.train(x, y)
    pred = [model.predict(v)[0] for v in x]
    assert sum(p == t for p, t in zip(pred, y)) / len(y) > 0.95
    intent, p, top = model.predict(x[0])
    assert intent == "dining" and 0 < p <= 1 and top[0][0] == "dining" and len(top) == 3
    assert CentroidRouter.train(x, y).predict(x[45]) == "housekeeping"


def test_probabilities_sum_to_one_and_cross_validation_runs():
    x, y = _blobs(1)
    p = LinearRouter.train(x, y).probabilities(x)
    assert np.allclose(p.sum(axis=1), 1)
    cv = cross_validate(x, y)
    assert cv["accuracy"] > 0.9 and 0.3 <= cv["temperature"] <= 4.0


def test_model_round_trip(tmp_path):
    x, y = _blobs()
    model = LinearRouter.train(x, y, "qwen3-embedding:0.6b")
    model.temperature = 0.8
    model.save(tmp_path / "r.npz")
    loaded = LinearRouter.load(tmp_path / "r.npz")
    assert loaded.labels == model.labels and loaded.temperature == 0.8 and loaded.embedding_model == "qwen3-embedding:0.6b"
    assert np.allclose(loaded.probabilities(x[:3]), model.probabilities(x[:3]))


def test_router_is_off_without_a_model_or_with_another_embedding_model(settings, tmp_path):
    s = settings.model_copy(update={"intent_router": "cascade", "router_model_path": tmp_path / "missing.npz"})
    assert IntentRouter.from_settings(s, embeddings=None) is None
    x, y = _blobs()
    LinearRouter.train(x, y, "other-embedding").save(tmp_path / "r.npz")
    s = s.model_copy(update={"router_model_path": tmp_path / "r.npz"})
    assert IntentRouter.from_settings(s, embeddings=None) is None


class _OneHot:
    """Fake embeddings: a keyword decides the vector – enough to drive the router in the workflow."""

    async def aembed_documents(self, texts):
        t = texts[0].lower()
        if "towel" in t:
            return [[5.0, 0, 0, 0, 0, 0, 0, 0]]
        if "vielleicht" in t:  # ambiguous: between two classes
            return [[2.5, 2.5, 0, 0, 0, 0, 0, 0]]
        return [[0, 5.0, 0, 0, 0, 0, 0, 0]]


def _router_client(make_client, settings, mode, model):
    from app.config import get_settings
    from app.main import create_app
    from app.services import build_workflow  # noqa: F401 – the app builds the graph itself
    from tests.fake_model import HashingEmbeddings

    x, y = _blobs()
    known = sorted({i for _, i in training_set()} - set(y))  # a model without some class would be trained again (Version 12)
    x, y = np.vstack([x, -np.ones((len(known), 8)) * 5]), y + known
    toy = LinearRouter.train(x, y, settings.embedding_model)
    toy.base = base_id()  # as if it had been trained on the current sentences
    toy.save(settings.vector_store_dir.parent / "router.npz")
    s = settings.model_copy(update={"intent_router": mode, "router_model_path": settings.vector_store_dir.parent / "router.npz"})
    import app.services as services

    original = services.get_embeddings
    services.get_embeddings = lambda _s: _OneHot() if _s.intent_router != "llm" else original(_s)
    from fastapi.testclient import TestClient

    try:
        app = create_app(s, chat_model=model, embeddings=HashingEmbeddings())
        app.dependency_overrides[get_settings] = lambda: s
        client = TestClient(app)
        client.__enter__()  # the graph (and the router) is built on startup
    finally:
        services.get_embeddings = original
    return client


def _trace(client, message, session):
    events = sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": "102"}))
    return client.get(f"/api/traces/{events[0]['trace_id']}").json()


def test_a_sure_router_decides_without_the_llm(make_client, settings):
    # intent=None: if the LLM classifier were asked, the scripted model would answer with the fallback rules
    client = _router_client(make_client, settings, "cascade", scripted(answer("Kommt sofort."), answer("Kommt sofort.")))
    try:
        trace = _trace(client, "Zwei Handtücher bitte", "r1")
        # the fake embeds "Zwei Handtücher" as blob 1 – "housekeeping" in the fake training data
        assert trace["intent"] == "housekeeping" and trace["intent_source"] == "router"
        assert "router" in trace["intent_summary"] and " ms" in trace["intent_summary"]
    finally:
        client.__exit__(None, None, None)


def test_an_unsure_router_hands_over_to_the_llm(make_client, settings):
    client = _router_client(make_client, settings, "cascade",
                            scripted(answer("Gern."), answer("Gern."), intent="hotel_info"))
    try:
        trace = _trace(client, "vielleicht etwas", "r2")
        assert trace["intent_source"] == "llm" and trace["intent"] == "hotel_info"
        assert "router unsure" in trace["intent_summary"]
    finally:
        client.__exit__(None, None, None)


def test_the_unsure_router_overrules_a_far_fetched_room_control(make_client, settings):
    """Version 12: "What is a club sandwich to the room?" – the LLM said room_control, the router had not even considered it."""
    client = _router_client(make_client, settings, "cascade", scripted(answer("Gern."), answer("Gern."), intent="room_control"))
    try:
        trace = _trace(client, "vielleicht etwas", "r4")
        assert trace["intent"] != "room_control" and "LLM said room_control" in trace["intent_summary"]
    finally:
        client.__exit__(None, None, None)


def test_classifier_mode_always_uses_the_router(make_client, settings):
    client = _router_client(make_client, settings, "classifier", scripted(answer("Ok."), answer("Ok.")))
    try:
        assert _trace(client, "vielleicht etwas", "r3")["intent_source"] == "router"
    finally:
        client.__exit__(None, None, None)


@pytest.mark.parametrize("mode", ["llm"])
def test_default_tests_never_load_the_real_router(settings, mode):
    assert settings.intent_router == mode
    assert asyncio.iscoroutinefunction(IntentRouter.classify)


@pytest.mark.parametrize("text,multi", [
    ("Ich hätte gerne zwei zusätzliche Handtücher – und was gibt es heute Abend im Restaurant?", True),
    ("Mir ist ein Glas runtergefallen. Überall sind Scherben.", True),
    ("Can I check out one hour later tomorrow, and how much is parking per day?", True),
    ("Habt ihr vom 10. bis 12. Dezember ein Zimmer für 2 Personen?", False),  # dates are not sentence ends
    ("Die Lampe neben dem Bett ist aus, könnt ihr mir eine neue Glühbirne bringen?", False),
    ("Danke, das war sehr hilfreich!", False),
])
def test_messages_with_several_requests_are_recognised(text, multi):
    from app.agent.router import looks_multi_part

    assert looks_multi_part(text) is multi


def test_several_requests_go_to_the_llm_even_if_the_router_is_sure(make_client, settings):
    client = _router_client(make_client, settings, "cascade",
                            scripted(answer("Gern."), answer("Gern."), intent="housekeeping"))
    try:
        trace = _trace(client, "I need a towel. And what is on the menu tonight?", "r4")
        assert trace["intent_source"] == "llm" and "several requests" in trace["intent_summary"]
    finally:
        client.__exit__(None, None, None)


def test_a_missing_model_is_trained_on_startup(settings, tmp_path):
    class _Hash:
        def embed_documents(self, texts):
            return [[float((hash(t) >> k) % 7) for k in range(8)] for t in texts]

    s = settings.model_copy(update={"intent_router": "cascade", "router_model_path": tmp_path / "r.npz"})
    router = IntentRouter.from_settings(s, _Hash())
    assert router is not None and (tmp_path / "r.npz").exists() and len(router.model.labels) == 11

    class _Down:
        def embed_documents(self, texts):
            raise ConnectionError("ollama down")

    s = s.model_copy(update={"router_model_path": tmp_path / "missing.npz"})
    assert IntentRouter.from_settings(s, _Down()) is None


def test_a_model_that_misses_a_class_is_trained_again(settings, tmp_path):
    """Version 12 brought "room_control": the stored model must not keep sending such messages elsewhere."""
    x, y = _blobs()
    path = tmp_path / "old" / "r.npz"
    LinearRouter.train(x, y, settings.embedding_model).save(path)

    class _Hash:
        def embed_documents(self, texts):
            return [[float((hash(t) >> k) % 7) for k in range(8)] for t in texts]

    (path.parent / "learning.json").write_text(json.dumps({"candidates": [
        {"id": "a", "text": "Bitte zwei Extra-Kissen", "label": "housekeeping", "status": "accepted", "trained_in": 3, "source": "team"},
        {"id": "b", "text": "noch nicht gelernt", "label": "dining", "status": "accepted", "trained_in": None, "source": "team"}], "history": [], "skipped": {}, "live_version": 3}))
    from app.agent.router_learning import accepted_examples

    s = settings.model_copy(update={"intent_router": "cascade", "router_model_path": path})
    assert accepted_examples(s) == [("Bitte zwei Extra-Kissen", "housekeeping")]
    assert "room_control" in IntentRouter.from_settings(s, _Hash()).model.labels


def test_better_training_sentences_reach_a_model_that_has_not_learned_yet(settings, tmp_path, monkeypatch):
    """Found in Version 12: the model on disk was older than the sentences, and noise complaints went to the light switch."""
    from app.agent import router as module

    class _Hash:
        def embed_documents(self, texts):
            return [[float((hash(t) >> k) % 7) for k in range(8)] for t in texts]

    s, trained = settings.model_copy(update={"intent_router": "cascade", "router_model_path": tmp_path / "r.npz"}), []
    real = module.train_and_save
    monkeypatch.setattr(module, "train_and_save", lambda *a: trained.append(1) or real(*a))
    for expected in (1, 1):  # the second start finds an up-to-date model
        assert IntentRouter.from_settings(s, _Hash()).model.base == module.base_id() and len(trained) == expected
    monkeypatch.setattr(module, "base_id", lambda: "newer")
    IntentRouter.from_settings(s, _Hash())
    assert len(trained) == 2
    (tmp_path / "learning.json").write_text(json.dumps({"candidates": [], "history": [], "skipped": {}, "live_version": 3}))
    monkeypatch.setattr(module, "base_id", lambda: "newest")
    IntentRouter.from_settings(s, _Hash())
    assert len(trained) == 2, "a model that has learned goes through the gate of the learning loop"
