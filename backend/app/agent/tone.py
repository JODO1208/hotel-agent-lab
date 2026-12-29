"""Is this guest upset? (Version 12)

Learning notes
- The same building block for the third time: a small logistic regression on the sentence vector (router 8.5, extraction guard 9.5). The vector is
  there anyway, so the tone costs a fraction of a millisecond – a model call would cost seconds, on every single message.
- The near misses decide about the quality: "The heating is broken, could you send someone?" is a problem, not an angry guest. Without such
  sentences in the training the classifier would only learn "something is broken = upset".
- A test set can be too kind (12.13). On 35 sentences of its own the first version looked perfect, in the hotel it called "Do you still have soap? I forgot
  mine" angry: 24 of 260 everyday sentences were false alarms, because the calm examples were nearly all about broken things. Now half of the
  router's everyday sentences are trained as calm, the other half checks it.
- Three levels instead of a percentage as a measure of anger: the probability says how SURE the classifier is, not how angry the guest is.
- A missed message is no drama: waiting times and ratings speak for the guest as well (app/hotel/satisfaction.py).
"""

import asyncio
import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from app.agent.router import LinearRouter, training_set

log = logging.getLogger("hotel_agent_lab.agent")
TRAINING = Path(__file__).parent / "tone_training.json"
THRESHOLD = 0.6
LEVELS = ("furious", "upset", "calm")


def data() -> dict:
    return json.loads(TRAINING.read_text(encoding="utf-8"))


def everyday() -> tuple[list[str], list[str]]:
    """Everyday sentences of the router: (trained as calm, kept back for checking)."""
    kept = {t for texts in data()["test"].values() for t in texts}
    calm = [t for t, intent in training_set() if intent != "complaint"]
    return [t for t in calm[::2] if t not in kept], calm[1::2]


def base_set() -> tuple[list[str], list[str]]:
    """The sentences written at the desk, with their labels."""
    d = data()
    d["calm"] = d["calm"] + everyday()[0]
    return [t for k in LEVELS for t in d[k]], [k for k in LEVELS for _ in d[k]]


def base_version(settings) -> str:
    return hashlib.sha256(json.dumps([settings.embedding_model, *base_set()]).encode()).hexdigest()[:12]


def base_model(settings, embeddings) -> LinearRouter:
    path = Path(settings.router_model_path).parent / f"tone-{base_version(settings)}.npz"
    if path.exists():
        return LinearRouter.load(path)
    texts, labels = base_set()
    model = LinearRouter.train(np.array(embeddings.embed_documents(texts)), labels, settings.embedding_model)
    model.save(path)
    return model


class ToneDetector:
    def __init__(self, model: LinearRouter, embeddings):
        self.model, self.embeddings = model, embeddings  # `model` may be swapped while the app runs (tone_learning.py)

    @classmethod
    def from_settings(cls, settings, embeddings) -> "ToneDetector | None":
        from app.agent import tone_learning

        try:
            return cls(tone_learning.load(settings) or base_model(settings, embeddings), embeddings)
        except Exception as exc:  # noqa: BLE001 – embedding model down: waiting times and ratings still count
            log.warning("Tone detector not available (%s)", type(exc).__name__)
            return None

    def levels(self, vectors: np.ndarray) -> list[tuple[str, float]]:
        """(level, how sure) per message. Calm unless the two angry levels together are clearly ahead."""
        out = []
        for p in self.model.probabilities(vectors):
            by = dict(zip(self.model.labels, map(float, p), strict=True))
            angry = by["upset"] + by["furious"]
            out.append(("calm", by["calm"]) if angry < THRESHOLD else (max(("upset", "furious"), key=by.get), angry))
        return out

    def judge(self, messages: list[str], vectors: np.ndarray) -> list[tuple[str, float]]:
        """The classifier decides WHETHER somebody is angry, shouting decides about upset or furious as well: two exclamation marks do
        not make a calm message angry ("Thank you!! Great!"), but an angry one loud."""
        return [("furious", p) if level == "upset" and text.count("!") >= 2 else (level, p)
                for text, (level, p) in zip(messages, self.levels(vectors), strict=True)]

    async def level(self, message: str) -> tuple[str, float]:
        return self.judge([message], np.array(await self.embeddings.aembed_documents([message])))[0]


async def listen(detector: ToneDetector | None, trace, connect) -> None:
    """After an answer: note an upset message. Runs behind the guest's back in the best sense – nobody waits for it."""
    from app.hotel import satisfaction

    if detector is None or not trace.room_number or trace.resumed_from or trace.status == "running" or len(trace.user_input) < 8:
        return
    try:
        level, strength = await detector.level(trace.user_input[:1000])
        if level == "calm":
            return

        def store() -> None:
            conn = connect()
            try:
                satisfaction.note_tone(conn, trace.room_number, trace.user_input, strength, trace.id, level)
            finally:
                conn.close()

        await asyncio.to_thread(store)
    except Exception as exc:  # noqa: BLE001 – never break the chat for this
        log.warning("Tone of run %s not noted: %s", trace.id, exc)
