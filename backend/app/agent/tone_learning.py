"""The tone detector learns from "that was not meant that way" (Version 13).

Learning notes
- Each click is a label by a person who knows the situation – the most valuable kind of training data, and it costs nobody extra work.
- But only ONE kind of mistake is ever reported: false alarms. Nobody clicks on a message that was missed. Trained on that alone the detector
  would slowly learn "everything is calm" and have no false alarms any more. That is why the fixed test with really angry sentences decides.
- The rule is written down before measuring: in none of the three checks worse, in at least one better. Every third click is kept back and never
  trained – being right about sentences one has learned by heart is no achievement.
- Only the sentence is stored, without room, name or booking, and for 90 days at most. Sentences with contact or payment data are left out.
"""

import json
import logging
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from app.agent import tone
from app.agent.router import LinearRouter
from app.hotel.repository import looks_sensitive

log = logging.getLogger("hotel_agent_lab.agent")
NEW_NEEDED = 5  # new clicks before another attempt is worth it
WEIGHT = 3  # one sentence from the hotel counts like three from the desk
KEEP_DAYS = 90
_lock = threading.Lock()


def note(conn: sqlite3.Connection, signal_id: int, text: str | None, dismissed: bool) -> None:
    """The caller commits. Taking the click back also takes the example back."""
    conn.execute("DELETE FROM tone_examples WHERE created_at < ?", ((datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"),))
    if not dismissed:
        conn.execute("DELETE FROM tone_examples WHERE signal_id = ?", (signal_id,))
        return
    text = re.sub(r"\d+", "0", (text or "").rstrip("…")).strip()
    if len(text) < 8 or looks_sensitive(text):
        return
    conn.execute("INSERT OR IGNORE INTO tone_examples (signal_id, created_at, text, label) VALUES (?, ?, ?, 'calm')", (signal_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), text))


def _paths(settings) -> tuple[Path, Path]:
    folder = Path(settings.router_model_path).parent
    return folder / "tone-learned.npz", folder / "tone-learning.json"


def _state(settings) -> dict:
    path = _paths(settings)[1]
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"tried": 0, "history": []}
    except ValueError:
        return {"tried": 0, "history": []}


def _write(settings, state: dict) -> None:
    path = _paths(settings)[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    fresh.replace(path)


def load(settings) -> LinearRouter | None:
    """The learned model – only if it was built on today's base (other sentences or another embedding model: start again)."""
    path = _paths(settings)[0]
    try:
        model = LinearRouter.load(path) if path.exists() else None
    except Exception as exc:  # noqa: BLE001 – a damaged file must not stop the app
        log.warning("Learned tone model not readable (%s)", type(exc).__name__)
        return None
    return model if model is not None and model.base == tone.base_version(settings) else None


def _examples(conn: sqlite3.Connection) -> tuple[list[str], list[str], int]:
    """(to train, kept back, id of the newest)."""
    test = {t for texts in tone.data()["test"].values() for t in texts} | set(tone.everyday()[1])
    rows = [r for r in conn.execute("SELECT id, text FROM tone_examples ORDER BY id") if r["text"] not in test]
    return [r["text"] for r in rows if r["id"] % 3], [r["text"] for r in rows if r["id"] % 3 == 0], max((r["id"] for r in rows), default=0)


def _check(model: LinearRouter, vectors: dict[str, np.ndarray]) -> dict:
    d = tone.ToneDetector(model, None)
    angry, calm = d.levels(vectors["angry"]), d.levels(vectors["calm"])
    return {"found": sum(x != "calm" for x, _ in angry), "angry": len(angry), "alarms": sum(x != "calm" for x, _ in calm), "calm": len(calm),
            "kept_right": sum(x == "calm" for x, _ in d.levels(vectors["kept"])) if len(vectors["kept"]) else 0, "kept": len(vectors["kept"])}


def better(new: dict, old: dict) -> tuple[bool, str]:
    """The rule: nowhere worse, somewhere better."""
    if new["found"] < old["found"]:
        return False, f"Sie übersieht mehr verärgerte Nachrichten ({new['found']} statt {old['found']} von {old['angry']} erkannt)."
    if new["alarms"] > old["alarms"]:
        return False, f"Sie schlägt öfter falschen Alarm ({new['alarms']} statt {old['alarms']} von {old['calm']})."
    if new["kept_right"] < old["kept_right"]:
        return False, "Sie versteht die zurückgelegten Nachrichten schlechter."
    if new == old:
        return False, "Sie ist genauso gut wie die bisherige, also bleibt die bisherige."
    return True, "Sie ist in keiner Prüfung schlechter und in mindestens einer besser."


def learn(settings, embeddings, conn: sqlite3.Connection, detector: "tone.ToneDetector", force: bool = False) -> dict:
    with _lock:
        state = _state(settings)
        train, kept, newest = _examples(conn)
        fresh = conn.execute("SELECT COUNT(*) FROM tone_examples WHERE id > ?", (state["tried"],)).fetchone()[0]
        if not train or (fresh < NEW_NEEDED and not force):
            return {"status": "waiting"}
        texts, labels = tone.base_set()
        test = tone.data()["test"]
        parts = {"base": texts, "train": train, "angry": test["furious"] + test["upset"], "calm": test["calm"] + tone.everyday()[1], "kept": kept}
        flat = np.array(embeddings.embed_documents([t for p in parts.values() for t in p]))
        vectors, at = {}, 0
        for k, p in parts.items():
            vectors[k], at = flat[at:at + len(p)], at + len(p)
        candidate = LinearRouter.train(np.concatenate([vectors["base"], *[vectors["train"]] * WEIGHT]), labels + ["calm"] * (len(train) * WEIGHT), settings.embedding_model)
        candidate.base = tone.base_version(settings)
        new, old = _check(candidate, vectors), _check(detector.model, vectors)
        accepted, reason = better(new, old)
        if accepted:
            fresh_file = _paths(settings)[0].with_name("tone-candidate.npz")
            candidate.save(fresh_file)
            fresh_file.replace(_paths(settings)[0])
            detector.model = candidate
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "accepted": accepted, "reason": reason, "examples": len(train), "new": new, "old": old}
        _write(settings, {"tried": newest, "history": [entry, *state["history"]][:10]})
        return {"status": "accepted" if accepted else "rejected", "reason": reason}


def reset(settings, detector: "tone.ToneDetector") -> None:
    """Back to the version from the desk. The examples stay, the next attempt may do better."""
    with _lock:
        _paths(settings)[0].unlink(missing_ok=True)
        detector.model = tone.base_model(settings, detector.embeddings)


def overview(settings, conn: sqlite3.Connection, detector) -> dict:
    state = _state(settings)
    rows = conn.execute("SELECT id, text, created_at FROM tone_examples ORDER BY id DESC").fetchall()
    return {"available": detector is not None, "learned": load(settings) is not None, "examples": len(rows), "new": sum(r["id"] > state["tried"] for r in rows), "needed": NEW_NEEDED,
            "keep_days": KEEP_DAYS, "latest": [{"text": r["text"], "at": r["created_at"]} for r in rows[:6]], "history": state["history"]}
