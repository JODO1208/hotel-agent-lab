"""Is this guest upset? (Version 12)

Learning notes
- The same building block for the third time: a small logistic regression on the sentence vector (router 8.5, extraction guard 9.5). The vector is
  there anyway, so the tone costs a fraction of a millisecond – a model call would cost seconds, on every single message.
- The near misses decide about the quality: "The heating is broken, could you send someone?" is a problem, not an angry guest. Without such
  sentences in the training the classifier would only learn "something is broken = upset".
- On the 35 sentences kept back it finds 13 of 15 upset messages and raises no false alarm on 20 calm ones. A missed one is no drama: waiting times
  and ratings speak for the guest as well (app/hotel/satisfaction.py).
"""

import asyncio
import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from app.agent.router import LinearRouter

log = logging.getLogger("hotel_agent_lab.agent")
TRAINING = Path(__file__).parent / "tone_training.json"
THRESHOLD = 0.6


class ToneDetector:
    def __init__(self, model: LinearRouter, embeddings):
        self.model, self.embeddings = model, embeddings

    @classmethod
    def from_settings(cls, settings, embeddings) -> "ToneDetector | None":
        data = json.loads(TRAINING.read_text(encoding="utf-8"))
        texts, labels = data["upset"] + data["calm"], ["upset"] * len(data["upset"]) + ["calm"] * len(data["calm"])
        version = hashlib.sha256(json.dumps([settings.embedding_model, texts, labels]).encode()).hexdigest()[:12]
        path = Path(settings.router_model_path).parent / f"tone-{version}.npz"
        try:
            if path.exists():
                return cls(LinearRouter.load(path), embeddings)
            model = LinearRouter.train(np.array(embeddings.embed_documents(texts)), labels, settings.embedding_model)
            model.save(path)
        except Exception as exc:  # noqa: BLE001 – embedding model down: waiting times and ratings still count
            log.warning("Tone detector not available (%s)", type(exc).__name__)
            return None
        return cls(model, embeddings)

    async def upset(self, message: str) -> float:
        vector = np.array(await self.embeddings.aembed_documents([message]))
        return float(self.model.probabilities(vector)[0, self.model.labels.index("upset")])


async def listen(detector: ToneDetector | None, trace, connect) -> None:
    """After an answer: note an upset message. Runs behind the guest's back in the best sense – nobody waits for it."""
    from app.hotel import satisfaction

    if detector is None or not trace.room_number or trace.resumed_from or trace.status == "running" or len(trace.user_input) < 8:
        return
    try:
        strength = await detector.upset(trace.user_input[:1000])
        if strength < THRESHOLD:
            return

        def store() -> None:
            conn = connect()
            try:
                satisfaction.note_tone(conn, trace.room_number, trace.user_input, strength, trace.id)
            finally:
                conn.close()

        await asyncio.to_thread(store)
    except Exception as exc:  # noqa: BLE001 – never break the chat for this
        log.warning("Tone of run %s not noted: %s", trace.id, exc)
