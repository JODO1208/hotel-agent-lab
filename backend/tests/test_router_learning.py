"""Learning loop of the own router (Version 8.6): queue, review, gate, promote/reject, rollback, live recording."""

import hashlib
import json

import numpy as np
import pytest

from app.agent import router_learning as rl
from app.agent.router import LinearRouter

KEYWORDS = {"towel": 0, "broken": 1, "bulb": 2, "menu": 3}


class KeywordEmbeddings:
    """Deterministic fake: one strong dimension per keyword + a little text-dependent noise."""

    calls = 0

    def _vec(self, text):
        v = np.zeros(8)
        for word, dim in KEYWORDS.items():
            if word in text.lower():
                v[dim] = 5.0
        noise = np.frombuffer(hashlib.sha256(text.encode()).digest()[:8], dtype=np.uint8) / 255.0
        return list(v + noise * 0.8)

    def embed_documents(self, texts):
        KeywordEmbeddings.calls += len(texts)
        return [self._vec(t) for t in texts]

    async def aembed_documents(self, texts):
        return self.embed_documents(texts)


TRAIN = [(f"towel please {i}", "housekeeping") for i in range(8)] + \
        [(f"broken heater {i}", "maintenance") for i in range(8)] + \
        [(f"menu tonight {i}", "dining") for i in range(8)]
TEST = [{"text": f"need a towel now {i}", "intents": ["housekeeping"]} for i in range(4)] + \
       [{"text": f"something broken here {i}", "intents": ["maintenance"]} for i in range(4)] + \
       [{"text": f"the bulb is out {i}", "intents": ["housekeeping"]} for i in range(4)]

HOLDOUT = [{"text": f"what is on the menu {i}", "intents": ["dining"]} for i in range(3)] + \
          [{"text": f"another towel {i}", "intents": ["housekeeping"]} for i in range(3)]


@pytest.fixture
def learning(settings, monkeypatch):
    monkeypatch.setattr(rl, "training_set", lambda: TRAIN)
    monkeypatch.setattr(rl, "test_set", lambda: TEST)
    monkeypatch.setattr(rl, "holdout_set", lambda: HOLDOUT)
    s = settings.model_copy(update={"intent_router": "cascade", "router_learn_min_new": 3})
    x = np.array(KeywordEmbeddings().embed_documents([t for t, _ in TRAIN]))
    LinearRouter.train(x, [i for _, i in TRAIN], s.embedding_model).save(s.router_model_path)
    return s, rl.LearningStore(s.router_model_path.parent)


def test_test_training_sensitive_and_unknown_examples_are_never_queued(learning):
    _, store = learning
    assert store.add("the bulb is out 0", "housekeeping", "teacher", status="pending") == "test_set"
    assert store.add("towel please 1", "housekeeping", "teacher", status="pending") == "in_training"
    assert store.add("call me at +49 170 1234567", "my_stay", "teacher", status="pending") == "sensitive"
    assert store.add("feuer im flur", "emergency", "teacher", status="pending") == "not_learnable"
    assert store.add("light bulb broke", "maintenance", "teacher", status="pending") == "added"
    assert store.add("Light  bulb broke", "maintenance", "teacher", status="pending") == "duplicate"
    data = store.load()
    assert len(data["candidates"]) == 1 and data["skipped"] == {
        "test_set": 1, "in_training": 1, "sensitive": 1, "not_learnable": 1}


def test_a_team_label_overrides_the_teacher_and_review_corrects(learning):
    _, store = learning
    store.add("light bulb broke", "maintenance", "teacher", status="pending", router_guess="housekeeping", router_p=0.5)
    assert store.add("light bulb broke", "housekeeping", "team", status="accepted", request_id=7) == "updated"
    c = store.load()["candidates"][0]
    assert c["source"] == "team" and c["label"] == "housekeeping" and c["status"] == "accepted"
    assert "Lehrer sagte maintenance" in c["note"]
    store.add("a fresh bulb please", "maintenance", "teacher", status="pending")
    cid = next(x["id"] for x in store.load()["candidates"] if x["text"] == "a fresh bulb please")
    reviewed = store.review(cid, "accept", "housekeeping")
    assert reviewed["label"] == "housekeeping" and reviewed["status"] == "accepted" and "korrigiert" in reviewed["note"]
    with pytest.raises(ValueError):
        store.review(cid, "accept", "teleport")
    data = store.load()  # a label corrected after training is new again (the live model learned the old one)
    next(x for x in data["candidates"] if x["id"] == cid)["trained_in"] = 3
    store.save(data)
    assert store.review(cid, "accept", "maintenance")["trained_in"] is None


def test_waits_for_enough_new_examples(learning):
    s, store = learning
    store.add("bulb gone dark", "housekeeping", "team", status="accepted")
    assert rl.learn(s, KeywordEmbeddings())["status"] == "waiting"
    store.add("a pending one with bulb", "housekeeping", "teacher", status="pending")  # pending does not count
    assert rl.learn(s, KeywordEmbeddings())["status"] == "waiting"


def test_good_examples_are_promoted_and_the_live_router_swapped(learning):
    s, store = learning
    for t in ("bulb gone dark", "new bulb please", "bulb replacement", "bulb flickers"):
        store.add(t, "housekeeping", "team", status="accepted")

    class Live:
        model = None

    live = Live()
    rl.register_live(live)
    result = rl.learn(s, KeywordEmbeddings())
    assert result["status"] == "promoted" and result["version"] == 1 and result["from_version"] == 0
    assert result["after"]["accuracy"] >= result["before"]["accuracy"]
    assert result["after"]["correct"] == 12  # the bulb test messages are learned
    assert result["holdout_after"]["total"] == 6 and "Kontrollmenge" in result["reason"]
    assert any(c["better"] for c in result["changed"])
    assert live.model is not None and isinstance(live.model, LinearRouter)
    data = store.load()
    assert data["live_version"] == 1 and all(c["trained_in"] == 1 for c in data["candidates"])
    assert (store.versions / "v0.npz").exists() and (store.versions / "v1.npz").exists()
    # the cache: a second pass only embeds what is new
    KeywordEmbeddings.calls = 0
    store.add("one more bulb", "housekeeping", "team", status="accepted")
    rl.learn(s, KeywordEmbeddings(), force=True)
    assert KeywordEmbeddings.calls == 1  # only the new example – everything else comes from the cache


def test_wrong_labels_are_rejected_by_the_gate_and_held(learning):
    s, store = learning
    before = LinearRouter.load(s.router_model_path).weights.copy()
    for i in range(12):  # the teacher's mistake, learned blindly: towels are "maintenance"
        store.add(f"towel request number {i}", "maintenance", "teacher", status="accepted")
    result = rl.learn(s, KeywordEmbeddings())
    assert result["status"] == "rejected" and not result["promoted"]
    assert "sinkt" in result["reason"] or "sichere Fehler" in result["reason"]
    assert np.allclose(LinearRouter.load(s.router_model_path).weights, before)  # live model unchanged
    data = store.load()
    assert all(c["status"] == "held" for c in data["candidates"]) and data["live_version"] == 0


def test_rollback_restores_the_previous_version(learning):
    s, store = learning
    with pytest.raises(ValueError):
        rl.rollback(s)
    for t in ("bulb gone dark", "new bulb please", "bulb replacement"):
        store.add(t, "housekeeping", "team", status="accepted")
    rl.learn(s, KeywordEmbeddings())
    v0 = LinearRouter.load(store.versions / "v0.npz")
    assert rl.rollback(s)["live_version"] == 0
    assert np.allclose(LinearRouter.load(s.router_model_path).weights, v0.weights)
    data = store.load()
    assert all(c["status"] == "held" and c["trained_in"] is None for c in data["candidates"])
    assert data["history"][-1]["rollback"]
    # learning goes on after a rollback with the next free version number
    for c in data["candidates"]:
        store.review(c["id"], "accept")
    assert rl.learn(s, KeywordEmbeddings())["version"] == 2


def test_team_corrections_become_examples(learning, monkeypatch):
    _, store = learning
    rows = [
        {"request_id": 1, "to_department": "housekeeping", "from_department": "maintenance", "created_by": "agent",
         "source_message": "bulb in the bathroom"},
        {"request_id": 2, "to_department": "front_desk", "from_department": "maintenance", "created_by": "agent",
         "source_message": "something for reception"},
        {"request_id": 3, "to_department": "maintenance", "from_department": "housekeeping", "created_by": "staff",
         "source_message": "broken by staff"},
        {"request_id": 4, "to_department": "maintenance", "from_department": "housekeeping", "created_by": "agent",
         "source_message": "something broken here 1"},  # a test sentence (the guest simulation writes those)
    ]
    import app.evals.feedback as feedback

    monkeypatch.setattr(feedback, "corrections", lambda conn: rows)
    counts = rl.sync_team_corrections(store, conn=None)
    assert counts == {"added": 1, "no_intent": 1, "test_set": 1}
    c = store.load()["candidates"]
    assert len(c) == 1 and c[0]["label"] == "housekeeping" and c[0]["status"] == "accepted"
    assert rl.sync_team_corrections(store, conn=None) == {"no_intent": 1, "test_set": 1}  # added once


def test_an_unsure_live_router_records_the_llm_as_teacher(make_client, settings):
    from tests.fake_model import answer, scripted
    from tests.test_router import _router_client, _trace

    client = _router_client(make_client, settings, "cascade",
                            scripted(answer("Gern."), answer("Gern."), intent="hotel_info"))
    try:
        trace = _trace(client, "vielleicht etwas", "l1")
        assert trace["intent_source"] == "llm"
        path = settings.vector_store_dir.parent / "learning.json"
        c = json.loads(path.read_text())["candidates"]
        assert len(c) == 1 and c[0]["text"] == "vielleicht etwas" and c[0]["label"] == "hotel_info"
        assert c[0]["source"] == "teacher" and c[0]["status"] == "pending" and c[0]["router_p"] < 0.7
        # sure decisions are not recorded
        _trace(client, "Zwei Handtücher bitte", "l2")
        assert len(json.loads(path.read_text())["candidates"]) == 1
        # the lab API: queue, review
        overview = client.get("/api/evals/router/learning").json()
        assert overview["counts"]["pending"] == 1 and overview["enabled"]
        r = client.put(f"/api/evals/router/learning/{c[0]['id']}", json={"action": "reject"})
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        assert client.put("/api/evals/router/learning/000000000000", json={"action": "reject"}).status_code == 404
        assert client.post("/api/evals/router/learning/rollback").status_code == 409
    finally:
        client.__exit__(None, None, None)


def test_evaluations_never_feed_the_live_router(settings):
    from app.services import build_graph  # noqa: F401

    import inspect

    from app.evals import runner

    assert '"router_learning": False' in inspect.getsource(runner)


def test_the_gate_checks_the_holdout_too():
    good = {"accuracy": 0.9, "sure_errors": 0}
    # better on the test set, but more confident mistakes on fresh messages (what happened in 8.6 with v1)
    ok, reason = rl.gate(good, {"accuracy": 0.99, "sure_errors": 0}, {"accuracy": 0.93, "sure_errors": 2},
                         {"accuracy": 0.82, "sure_errors": 4})
    assert not ok and "Kontrollmenge" in reason
    ok, reason = rl.gate(good, good, good, {"accuracy": 0.95, "sure_errors": 0})
    assert ok and "Kontrollmenge" in reason


def test_holdout_is_disjoint_from_training_and_test():
    from app.agent.router import holdout_set

    items = holdout_set()  # raises on overlap
    assert len(items) >= 25 and {"housekeeping", "hotel_info"} <= {i for x in items for i in x["intents"]}


def test_holdout_messages_are_never_learned(learning):
    _, store = learning
    assert store.add("what is on the menu 1", "dining", "teacher", status="pending") == "test_set"


def test_new_hand_written_sentences_trigger_one_retraining(settings, monkeypatch):
    """Version 11: after an update with new base sentences a model that has learned before is retrained – once."""
    from app.agent import router_learning as rl
    from tests.conftest import HashingEmbeddings

    store = rl.LearningStore(settings.router_model_path.parent)
    assert rl.learn(settings, HashingEmbeddings())["status"] == "waiting"  # nothing learned yet: no reason
    data = store.load()
    data["live_version"] = 0
    store.save(data)
    first = rl.learn(settings, HashingEmbeddings())
    assert first["status"] in ("promoted", "rejected") and first["new"] == 0
    assert rl.learn(settings, HashingEmbeddings())["status"] == "waiting"
