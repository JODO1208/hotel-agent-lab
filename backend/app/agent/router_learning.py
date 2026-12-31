"""Automatic learning loop for the own intent router (Version 8.6).

Learning notes
- A trained model is never "done": real guests write things the hand-written training data did not foresee. The
  loop turns operation into new training data – a DATA FLYWHEEL:

      live message ──router unsure──▶ LLM decides (teacher label) ──▶ queue ──human review──┐
      team "wrong department" (human label) ──────────────────────────────▶ accepted ◀────┘
      accepted examples ──▶ retrain a CANDIDATE ──▶ GATE on the fixed test set ──▶ promote or reject

- Two kinds of labels, two levels of trust:
  * TEAM corrections are human labels → accepted directly.
  * TEACHER labels come from the LLM (distillation). The LLM makes mistakes too (8.5: it sent every foreign-language
    light-bulb message to maintenance). Learning them blindly would copy its errors into the router, so by default a
    human approves or corrects them first (setting ROUTER_LEARN_TEACHER_AUTO).
- The GATE is the part that makes it safe to run automatically: a candidate replaces the live model only if it is
  not worse – same or higher accuracy and no more confident mistakes (the ones the cascade cannot catch) – on the
  test set AND on a second, independent check set (router_holdout.json). The rule is fixed in code before measuring.
  Measured in 8.6: with the test set alone, one wrong teacher label got through and made fresh messages worse.
- Test messages never become training data. The guest simulation writes exactly the test sentences, so its traffic
  is skipped (counted, not learned) – otherwise the test would only measure what the model memorised.
- Every model is kept as a version; the live router is swapped without a restart, and a rollback is one click.
"""

import hashlib
import json
import logging
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.agent.router import LinearRouter, base_id as base_fingerprint, cross_validate, holdout_set, test_set, training_set
from app.evals.frozen import messages as frozen_messages  # Version 14: the sealed set
from app.hotel.hard_guests import HARD  # Version 13: test sentences as well

log = logging.getLogger("hotel_agent_lab.router_learning")
_LOCK = threading.RLock()

LEARNABLE = {"hotel_info", "my_stay", "availability", "dining", "housekeeping", "maintenance", "concierge",
             "complaint", "preferences", "smalltalk", "room_control"}  # the router's classes – emergencies stay with the rules
TEAM_INTENT = {"housekeeping": "housekeeping", "maintenance": "maintenance"}  # front desk = many intents → skipped
MAX_TEXT = 300
MAX_PENDING = 300


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _key(text: str) -> str:
    return hashlib.sha1(" ".join(text.lower().split()).encode()).hexdigest()[:12]


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


# --- Store --------------------------------------------------------------------------------------------------

class LearningStore:
    """data/runtime/router/learning.json (git-ignored: it holds live guest messages) + versions/vN.npz."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "learning.json"
        self.versions = self.folder / "versions"

    def load(self) -> dict:
        if not self.path.exists():
            return {"candidates": [], "history": [], "skipped": {}, "live_version": None}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # Known texts: the hand-written training data, the test set (never learned) and the queue itself
    @staticmethod
    def _protected() -> tuple[set[str], set[str]]:
        return ({_norm(t) for t, _ in training_set()},
                {_norm(x["text"]) for x in test_set() + holdout_set()} | {_norm(turn) for h in HARD for texts in h.texts.values() for t in texts for turn in t.split("\n")}
                | {_norm(m["text"]) for m in frozen_messages()})

    def _skip(self, data: dict, reason: str) -> None:
        data["skipped"][reason] = data["skipped"].get(reason, 0) + 1

    def add(self, text: str, intent: str, source: str, *, status: str, router_guess: str | None = None,
            router_p: float | None = None, note: str | None = None, request_id: int | None = None,
            protected: tuple[set[str], set[str]] | None = None) -> str:
        """Add one example; returns what happened (added / updated / a skip reason)."""
        from app.hotel.repository import looks_sensitive

        text = " ".join(str(text).split())
        with _LOCK:
            data = self.load()
            train, test = protected or self._protected()
            reason = None
            if intent not in LEARNABLE:
                reason = "not_learnable"
            elif not 3 <= len(text) <= MAX_TEXT:
                reason = "length"
            elif looks_sensitive(text):  # phone numbers, e-mail, card data never go into training data
                reason = "sensitive"
            elif _norm(text) in test:
                reason = "test_set"
            elif _norm(text) in train:
                reason = "in_training"
            if reason:
                self._skip(data, reason)
                self.save(data)
                return reason
            key = _key(text)
            existing = next((c for c in data["candidates"] if c["id"] == key), None)
            if existing:
                if source == "team" and existing["source"] != "team":  # a human label beats the teacher
                    note_old = f"Lehrer sagte {existing['label']}" if existing["label"] != intent else None
                    existing.update(source="team", label=intent, status="accepted", request_id=request_id,
                                    note="; ".join(x for x in (note, note_old) if x) or None, trained_in=None)
                    self.save(data)
                    return "updated"
                existing["seen"] = existing.get("seen", 1) + 1
                self.save(data)
                return "duplicate"
            if status == "pending" and sum(c["status"] == "pending" for c in data["candidates"]) >= MAX_PENDING:
                self._skip(data, "queue_full")
                self.save(data)
                return "queue_full"
            data["candidates"].append({
                "id": key, "text": text, "label": intent, "source": source, "status": status,
                "router_guess": router_guess, "router_p": router_p, "note": note, "request_id": request_id,
                "created_at": _now(), "trained_in": None, "seen": 1,
            })
            self.save(data)
            return "added"

    def review(self, candidate_id: str, action: str, intent: str | None = None) -> dict:
        """Human review: accept (optionally with a corrected intent), reject, or put back into the queue."""
        if action not in {"accept", "reject", "reset"}:
            raise ValueError("action must be accept, reject or reset")
        if intent is not None and intent not in LEARNABLE:
            raise ValueError(f"unknown intent {intent}")
        with _LOCK:
            data = self.load()
            c = next((x for x in data["candidates"] if x["id"] == candidate_id), None)
            if c is None:
                raise LookupError("unknown example")
            if c.get("trained_in") is not None and action != "accept":
                raise ValueError("This example is part of the live model – roll back first.")
            if intent and intent != c["label"]:
                c["note"] = f"korrigiert: {c['label']} → {intent}"
                c["label"] = intent
                c["trained_in"] = None  # the live model learned the old label – the corrected one is new again
            c["status"] = {"accept": "accepted", "reject": "rejected", "reset": "pending"}[action]
            c["reviewed_at"] = _now()
            self.save(data)
            return c


# --- Recording from the live workflow -----------------------------------------------------------------------

class Recorder:
    """Called by the workflow when the router was unsure and the LLM decided – the LLM becomes the teacher."""

    def __init__(self, store: LearningStore, teacher_auto: bool = False):
        self.store, self.teacher_auto = store, teacher_auto
        self._protected: tuple[set[str], set[str]] | None = None

    def teacher(self, text: str, llm_intent: str, router_guess: str, router_p: float) -> str:
        if self._protected is None:
            self._protected = LearningStore._protected()
        try:
            return self.store.add(text, llm_intent, "teacher", status="accepted" if self.teacher_auto else "pending",
                                  router_guess=router_guess, router_p=round(router_p, 3), protected=self._protected)
        except Exception as exc:  # noqa: BLE001 – learning must never break a guest's answer
            log.warning("Could not record a learning example: %s", exc)
            return "error"


def sync_team_corrections(store: LearningStore, conn) -> dict:
    """'Wrong department' corrections of AI-created tickets → human-labelled examples."""
    from app.evals.feedback import corrections

    counts: dict[str, int] = {}
    protected = LearningStore._protected()
    done = {c.get("request_id") for c in store.load()["candidates"] if c["source"] == "team"}
    first: dict[int, dict] = {}
    for c in reversed(corrections(conn)):  # the latest correction says where the ticket really belongs
        first[c["request_id"]] = c
    for c in first.values():
        if c["request_id"] in done or c["created_by"] != "agent":
            continue
        intent = TEAM_INTENT.get(c["to_department"])
        text = c["source_message"]
        if not intent or not text:
            result = "no_intent"
        else:
            result = store.add(text, intent, "team", status="accepted", request_id=c["request_id"],
                               note=f"Team: {c['from_department']} → {c['to_department']}", protected=protected)
        counts[result] = counts.get(result, 0) + 1
    return counts


# --- Retraining with a gate ---------------------------------------------------------------------------------

class EmbeddingCache:
    """Embeddings per text, so a retrain only embeds what is new (~250 texts otherwise take a few seconds)."""

    def __init__(self, path: Path, model_name: str):
        self.path, self.model_name, self.vectors = path, model_name, {}
        if path.exists():
            d = np.load(path, allow_pickle=False)
            if str(d["model"]) == model_name:
                self.vectors = dict(zip(d["keys"].tolist(), d["vectors"]))

    def get(self, embeddings, texts: list[str]) -> np.ndarray:
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        missing = [(k, t) for k, t in zip(keys, texts) if k not in self.vectors]
        if missing:
            for (k, _), v in zip(missing, embeddings.embed_documents([t for _, t in missing])):
                self.vectors[k] = np.array(v, dtype=np.float32)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(self.path, model=np.array(self.model_name), keys=np.array(list(self.vectors)),
                     vectors=np.stack(list(self.vectors.values())))
        return np.stack([self.vectors[k] for k in keys])


def score(model: LinearRouter, vectors: np.ndarray, accepted: list[list[str]], threshold: float) -> dict:
    p = model.probabilities(vectors)
    best = p.argmax(axis=1)
    right = [model.labels[b] in ok for b, ok in zip(best, accepted)]
    sure = p.max(axis=1) >= threshold
    return {
        "accuracy": round(float(np.mean(right)), 3), "correct": int(sum(right)), "total": len(right),
        "router_share": round(float(sure.mean()), 3),
        "sure_errors": int(sum(1 for r, s in zip(right, sure) if s and not r)),
        "right": right, "predicted": [model.labels[b] for b in best],
    }


def gate(current: dict, candidate: dict, current_holdout: dict | None = None,
         candidate_holdout: dict | None = None) -> tuple[bool, str]:
    """Fixed BEFORE measuring: on EACH check set not worse overall and no additional confident mistake.

    8.6 lesson: with the test set alone, a model trained on one wrong teacher label ("light bulb → maintenance") got
    through – the new examples resembled the test messages and lifted the test score, while fresh messages got
    worse. A second, independent set (router_holdout.json) catches that."""
    checks = [("Testmenge", current, candidate)]
    if current_holdout is not None and candidate_holdout is not None:
        checks.append(("Kontrollmenge", current_holdout, candidate_holdout))
    for name, cur, cand in checks:
        if cand["accuracy"] < cur["accuracy"]:
            return False, f"{name}: Genauigkeit sinkt ({cur['accuracy']:.1%} → {cand['accuracy']:.1%})"
        if cand["sure_errors"] > cur["sure_errors"]:
            return False, (f"{name}: mehr sichere Fehler ({cur['sure_errors']} → {cand['sure_errors']}) – "
                           "die Kaskade könnte sie nicht mehr abfangen")
    return True, "nicht schlechter auf " + " und ".join(n for n, _, _ in checks)


_LIVE: list = []  # IntentRouter objects of the running app that take part in learning (see swap_live)


def register_live(router) -> None:
    _LIVE.append(router)
    del _LIVE[:-4]  # mode switches rebuild the graph – keep only the newest few


def swap_live(model: LinearRouter) -> int:
    for r in _LIVE:
        r.model = model
    return len(_LIVE)


def _version_path(store: LearningStore, n: int) -> Path:
    return store.versions / f"v{n}.npz"


def has_learned(settings) -> bool:
    return LearningStore(settings.router_model_path.parent).load().get("live_version") is not None


def accepted_examples(settings) -> list[tuple[str, str]]:
    """What the live model has learned so far (Version 12: kept when a new class forces a fresh training)."""
    data, known = LearningStore(settings.router_model_path.parent).load(), {_norm(t) for t, _ in training_set()}
    return [(c["text"], c["label"]) for c in data["candidates"] if c["status"] == "accepted" and c.get("trained_in") is not None and _norm(c["text"]) not in known]


def learn(settings, embeddings, conn=None, force: bool = False) -> dict:
    """One pass of the loop: collect team labels, retrain on everything accepted, gate, promote or reject."""
    store = LearningStore(settings.router_model_path.parent)
    if conn is not None:
        sync_team_corrections(store, conn)
    with _LOCK:
        data = store.load()
        new = [c for c in data["candidates"] if c["status"] == "accepted" and c.get("trained_in") is None]
        # Version 11: an update of the app can bring new hand-written sentences (tables, massages, bills). A model that has
        # already learned something keeps its version line and is retrained behind the same gate.
        base = training_set()
        base_id = base_fingerprint()
        base_new = data.get("live_version") is not None and data.get("base_id") != base_id
        if not force and not base_new and len(new) < settings.router_learn_min_new:
            return {"status": "waiting", "new": len(new), "needed": settings.router_learn_min_new}
        if not new and not base_new:
            return {"status": "nothing_new", "new": 0}
        learned = [c for c in data["candidates"] if c["status"] == "accepted"]

    texts = [t for t, _ in base] + [c["text"] for c in learned]
    labels = [i for _, i in base] + [c["label"] for c in learned]
    tests, holdout = test_set(), holdout_set()
    test_texts = {_norm(x["text"]) for x in tests + holdout}
    if leaked := [t for t in texts if _norm(t) in test_texts]:  # second guard, right before training
        raise ValueError(f"test messages in the training data: {leaked[:3]}")

    cache = EmbeddingCache(store.folder / "embedding_cache.npz", settings.embedding_model)
    vectors = cache.get(embeddings, texts)
    test_vectors = cache.get(embeddings, [x["text"] for x in tests])
    accepted = [x["intents"] for x in tests]
    holdout_vectors = cache.get(embeddings, [x["text"] for x in holdout]) if holdout else None

    model_path = Path(settings.router_model_path)
    if not model_path.exists():
        from app.agent.router import train_and_save

        train_and_save(settings, embeddings)
    current = LinearRouter.load(model_path)
    candidate = LinearRouter.train(vectors, labels, settings.embedding_model)
    candidate.temperature, candidate.base = cross_validate(vectors, labels)["temperature"], base_id

    th = settings.router_threshold
    cur, cand = score(current, test_vectors, accepted, th), score(candidate, test_vectors, accepted, th)
    knew = {"correct": 0, "total": 0}  # did the old model already get the new ones?
    if new:
        knew = score(current, cache.get(embeddings, [c["text"] for c in new]), [[c["label"]] for c in new], th)
    cur_h = cand_h = None
    if holdout:
        h_accepted = [x["intents"] for x in holdout]
        cur_h, cand_h = score(current, holdout_vectors, h_accepted, th), score(candidate, holdout_vectors, h_accepted, th)
    ok, reason = gate(cur, cand, cur_h, cand_h)
    changed = [{"text": x["text"], "want": "/".join(x["intents"]), "before": c["predicted"][i],
                "after": n["predicted"][i], "better": n["right"][i], "set": name}
               for name, items, c, n in (("test", tests, cur, cand), ("holdout", holdout, cur_h, cand_h)) if c
               for i, x in enumerate(items) if c["right"][i] != n["right"][i]]

    with _LOCK:
        data = store.load()
        live = data.get("live_version")
        if live is None:  # first pass: keep the starting model as v0 for a rollback
            store.versions.mkdir(parents=True, exist_ok=True)
            shutil.copy(model_path, _version_path(store, 0))
            live = 0
        n = max([h["version"] for h in data["history"] if h.get("version") is not None] + [0]) + 1  # rollbacks: None
        entry = {
            "version": n, "at": _now(), "from_version": live, "examples": len(texts), "learned": len(learned),
            "new": len(new), "new_sources": {s: sum(c["source"] == s for c in new) for s in ("team", "teacher")},
            "old_model_on_new": {"correct": knew["correct"], "total": knew["total"]},
            "before": {k: cur[k] for k in ("accuracy", "correct", "total", "router_share", "sure_errors")},
            "after": {k: cand[k] for k in ("accuracy", "correct", "total", "router_share", "sure_errors")},
            "holdout_before": {k: cur_h[k] for k in ("accuracy", "correct", "total", "router_share", "sure_errors")}
            if cur_h else None,
            "holdout_after": {k: cand_h[k] for k in ("accuracy", "correct", "total", "router_share", "sure_errors")}
            if cand_h else None,
            "changed": changed, "promoted": ok, "reason": reason, "trigger": "manual" if force else "auto",
        }
        ids = {c["id"] for c in new}
        if ok:
            candidate.save(_version_path(store, n))
            candidate.save(model_path)
            data["live_version"] = n
            for c in data["candidates"]:
                if c["id"] in ids:
                    c["trained_in"] = n
            entry["swapped"] = swap_live(candidate)
        else:
            data["live_version"] = live
            for c in data["candidates"]:  # quarantine: a human looks at them before they are tried again
                if c["id"] in ids:
                    c["status"], c["note"] = "held", f"Gate v{n}: {reason}"
        data["base_id"] = base_id  # tried once – a rejected attempt is not repeated every 30 minutes
        data["history"].append(entry)
        store.save(data)
    log.info("Router learning v%d: %s (%s)", n, "promoted" if ok else "rejected", reason)
    return {"status": "promoted" if ok else "rejected", **entry}


def rollback(settings) -> dict:
    """Back to the version the live one was trained from; its new examples go back into review ('held')."""
    store = LearningStore(settings.router_model_path.parent)
    with _LOCK:
        data = store.load()
        live = data.get("live_version")
        entry = next((h for h in reversed(data["history"]) if h["version"] == live and h["promoted"]), None)
        if entry is None:
            raise ValueError("Nothing to roll back – the live model is the starting model.")
        target = entry["from_version"]
        model = LinearRouter.load(_version_path(store, target))
        model.save(Path(settings.router_model_path))
        for c in data["candidates"]:
            if c.get("trained_in") == live:
                c["trained_in"], c["status"], c["note"] = None, "held", f"Rollback von v{live}"
        data["live_version"] = target
        data["history"].append({"version": None, "at": _now(), "rollback": True, "from_version": live,
                                "to_version": target, "promoted": True, "reason": f"Rollback v{live} → v{target}"})
        store.save(data)
    swap_live(model)
    return {"live_version": target}


def overview(settings, conn=None) -> dict:
    store = LearningStore(settings.router_model_path.parent)
    if conn is not None:
        sync_team_corrections(store, conn)
    data = store.load()
    cands = data["candidates"]
    counts = {s: sum(c["status"] == s for c in cands) for s in ("pending", "accepted", "held", "rejected")}
    counts["untrained"] = sum(c["status"] == "accepted" and c.get("trained_in") is None for c in cands)
    order = {"pending": 0, "held": 1, "accepted": 2, "rejected": 3}
    return {
        "enabled": settings.router_learning and settings.intent_router != "llm",
        "min_new": settings.router_learn_min_new, "interval_minutes": settings.router_learn_interval_minutes,
        "teacher_auto": settings.router_learn_teacher_auto, "live_version": data.get("live_version"),
        "counts": counts, "skipped": data["skipped"], "labels": sorted(LEARNABLE),
        "candidates": sorted(sorted(cands, key=lambda c: c["created_at"], reverse=True),
                             key=lambda c: order.get(c["status"], 9))[:200],
        "history": list(reversed(data["history"]))[:30],
    }
