"""Own intent router (Version 8.5): a small trained classifier instead of the LLM for routing.

Learning notes
- Routing ("which department / which toolset?") is a classic CLASSIFICATION problem with 10 fixed answers. For that a
  general LLM call is expensive: 1–3 s on qwen3:8B, and the answer can vary between runs. A trained classifier
  answers in milliseconds and always the same way for the same message.
- How it works: every message becomes a vector with the embedding model we already use for RAG
  (qwen3-embedding:0.6b, multilingual). On top sits a tiny model trained by us: multinomial LOGISTIC REGRESSION
  (softmax), written in numpy – no extra library. Training data: router_training.json, hand-written, ~200
  sentences in five languages.
- Train/test separation: the test messages (evaluation cases, guest simulation, router_test.json) are never in the
  training data. Otherwise the accuracy would only show what the model memorised.
- The classifier also gives a PROBABILITY. That enables a CASCADE: if it is sure (p ≥ threshold), it decides; if
  not, the LLM decides as before. That is how production systems combine a cheap and an expensive model.
- Emergencies stay with the deterministic rules in front of everything (safety_check) – no learned model decides
  about fire or smoke.
"""

import hashlib
import json
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger("hotel_agent_lab.router")
HERE = Path(__file__).parent
TRAINING = HERE / "router_training.json"
EXTRA_TEST = HERE / "router_test.json"
HOLDOUT = HERE / "router_holdout.json"  # Version 8.6: second check of the learning gate


# --- Data ---------------------------------------------------------------------------------------------------

def training_set() -> list[tuple[str, str]]:
    data = json.loads(TRAINING.read_text(encoding="utf-8"))["examples"]
    return [(text, intent) for intent, texts in data.items() for text in texts]


def base_id() -> str:
    return hashlib.sha256(json.dumps(sorted(training_set()), ensure_ascii=False).encode()).hexdigest()[:12]


# Guest simulation scenario → intent (the scenario knows the department; the intent follows from it)
_SCENARIO_INTENT = {
    "towels": "housekeeping", "pillow": "housekeeping", "light-bulb": "housekeeping",
    "air-conditioning": "maintenance", "tv": "maintenance", "drain": "maintenance",
    "noise": "complaint", "breakfast-question": "hotel_info", "wifi-question": "hotel_info",
    "parking-question": "hotel_info",
}


def test_set() -> list[dict]:
    """Labelled messages NOT used for training: {text, intents (all accepted answers), source}."""
    from app.hotel.guest_sim import SCENARIOS

    items: dict[str, dict] = {}
    cases = json.loads((HERE.parent / "evals" / "agent_cases.json").read_text(encoding="utf-8"))["cases"]
    for c in cases:
        if c["expect"].get("intent"):
            items[c["message"]] = {"text": c["message"], "intents": c["expect"]["intent"], "source": "eval"}
    for s in SCENARIOS:
        if s.id not in _SCENARIO_INTENT:  # Version 12: questions about things nobody has written down belong to no area
            continue
        for texts in s.texts.values():
            for t in texts:
                items.setdefault(t, {"text": t, "intents": [_SCENARIO_INTENT[s.id]], "source": "guest_sim"})
    for e in json.loads(EXTRA_TEST.read_text(encoding="utf-8"))["examples"]:
        items.setdefault(e["text"], {"text": e["text"], "intents": [e["intent"]], "source": "extra"})
    train = {t for t, _ in training_set()}
    leaked = [t for t in items if t in train]
    if leaked:  # guard against the most common evaluation mistake
        raise ValueError(f"test messages found in the training data: {leaked[:3]}")
    return list(items.values())


def holdout_set() -> list[dict]:
    """Version 8.6: a second labelled set, disjoint from training AND test – the learning gate checks both."""
    items = [{"text": e["text"], "intents": [e["intent"]], "source": "holdout"}
             for e in json.loads(HOLDOUT.read_text(encoding="utf-8"))["examples"]]
    known = {t for t, _ in training_set()} | {x["text"] for x in test_set()}
    if overlap := [x["text"] for x in items if x["text"] in known]:
        raise ValueError(f"holdout messages found in training or test data: {overlap[:3]}")
    return items


# --- Model --------------------------------------------------------------------------------------------------

def _normalise(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


@dataclass
class LinearRouter:
    """Multinomial logistic regression on normalised sentence embeddings."""

    labels: list[str]
    weights: np.ndarray  # (dim, classes)
    bias: np.ndarray  # (classes,)
    embedding_model: str = ""
    temperature: float = 1.0  # calibration: divides the logits (fitted on held-out data, see calibrate())
    base: str = ""  # Version 12: fingerprint of the hand-written sentences it was trained on

    @classmethod
    def train(cls, vectors: np.ndarray, labels: list[str], embedding_model: str = "", l2: float = 1e-3,
              lr: float = 2.0, steps: int = 600, scale: float = 10.0) -> "LinearRouter":
        """Full-batch gradient descent on the cross-entropy loss. `scale` stretches the cosine space – normalised
        embeddings lie close together, without it the softmax stays too flat."""
        classes = sorted(set(labels))
        x = _normalise(vectors) * scale
        y = np.zeros((len(labels), len(classes)))
        y[np.arange(len(labels)), [classes.index(label) for label in labels]] = 1
        w, b = np.zeros((x.shape[1], len(classes))), np.zeros(len(classes))
        for _ in range(steps):
            p = _softmax(x @ w + b)
            grad = (p - y) / len(x)
            w -= lr * (x.T @ grad + l2 * w)
            b -= lr * grad.sum(axis=0)
        return cls(classes, w * scale, b, embedding_model)

    def probabilities(self, vectors: np.ndarray) -> np.ndarray:
        return _softmax((_normalise(vectors) @ self.weights + self.bias) / self.temperature)

    def predict(self, vector: np.ndarray) -> tuple[str, float, list[tuple[str, float]]]:
        p = self.probabilities(vector.reshape(1, -1))[0]
        order = np.argsort(-p)
        return self.labels[order[0]], float(p[order[0]]), [(self.labels[i], round(float(p[i]), 3)) for i in order[:3]]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, weights=self.weights, bias=self.bias, labels=np.array(self.labels),
                 embedding_model=np.array(self.embedding_model), temperature=np.array(self.temperature), base=np.array(self.base))

    @classmethod
    def load(cls, path: Path) -> "LinearRouter":
        d = np.load(path, allow_pickle=False)
        return cls(list(d["labels"]), d["weights"], d["bias"], str(d["embedding_model"]), float(d["temperature"]), str(d["base"]) if "base" in d else "")


@dataclass
class CentroidRouter:
    """Baseline: the class whose average training vector is closest (no training at all)."""

    labels: list[str]
    centroids: np.ndarray

    @classmethod
    def train(cls, vectors: np.ndarray, labels: list[str]) -> "CentroidRouter":
        classes = sorted(set(labels))
        x = _normalise(vectors)
        cents = np.stack([x[[i for i, label in enumerate(labels) if label == c]].mean(axis=0) for c in classes])
        return cls(classes, _normalise(cents))

    def predict(self, vector: np.ndarray) -> str:
        return self.labels[int(np.argmax(self.centroids @ _normalise(vector.reshape(1, -1))[0]))]


def fit_temperature(logits: np.ndarray, label_idx: list[int]) -> float:
    """Pick the temperature that makes the probabilities honest on held-out data (lowest log loss): a model that
    says "90 % sure" should be right about 9 times in 10 – only then is a cascade threshold meaningful."""
    idx = np.array(label_idx)
    best, best_loss = 1.0, float("inf")
    for t in np.linspace(0.3, 4.0, 38):
        p = _softmax(logits / t)
        loss = float(-np.log(np.maximum(p[np.arange(len(idx)), idx], 1e-12)).mean())
        if loss < best_loss:
            best, best_loss = float(t), loss
    return best


def cross_validate(vectors: np.ndarray, labels: list[str], folds: int = 5, seed: int = 7) -> dict:
    """k-fold on the TRAINING data: accuracy estimate + held-out predictions for the temperature."""
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(labels))
    correct, logits, held_labels = 0, [], []
    for k in range(folds):
        test_idx = order[k::folds]
        train_idx = np.setdiff1d(order, test_idx)
        r = LinearRouter.train(vectors[train_idx], [labels[i] for i in train_idx])
        fold_logits = _normalise(vectors[test_idx]) @ r.weights + r.bias
        for row, i in zip(fold_logits, test_idx):
            correct += r.labels[int(np.argmax(row))] == labels[i]
        # all folds see every class (≥16 examples each), so the label order is the same
        logits.append(fold_logits)
        held_labels += [labels[i] for i in test_idx]
    classes = sorted(set(labels))
    return {"accuracy": round(correct / len(labels), 3),
            "temperature": fit_temperature(np.vstack(logits), [classes.index(x) for x in held_labels])}


# --- Out-of-distribution guard ------------------------------------------------------------------------------

import re  # noqa: E402

# First end-to-end run: "Zwei Handtücher – und was gibt es heute Abend im Restaurant?" went to "dining" with high
# confidence, and the towel ticket was lost. The router only ever saw ONE request per sentence; for several it is
# confidently wrong. Such messages go to the LLM – a model is only trustworthy on inputs like its training data.
_JOINED_QUESTION = re.compile(
    r"\b(und|and|et|y|e|sowie|außerdem|also|aussi|también|anche)\b[ ,]+(\w+ ){0,2}"
    r"(was|wie|wann|wo|kannst|könnt|können|habt|gibt|darf|what|how|when|where|can|could|do|is|are|quel\w*|que|qu'|"
    r"quand|où|qué|cuándo|cuánto|dónde|puede\w*|cosa|come|quando|dove|quanto|potete|posso)\b",
    re.IGNORECASE)


# "May I bring my dog, and what does it cost?" is one question (Version 12)
_PRICE_TAIL = re.compile(
    r"[\s,–-]*\b(und|and|et|y|e)\b,? *(was|wie ?viel|what|how much|combien|cuánto|quanto|ça|c'est) *(does|do|would|is|will|are)? *(das|es|it|that|this|ça|cela|c'est|dann)? *"
    r"(kostet|kosten|costs?|charge[ds]?|cost|coûte(-t-il)?|coûterait|combien|cuesta|costa|price)? *(das|es|it|that|this|ça|cela|dann|denn|mich|pro nacht|per night|par nuit|por noche|a notte)*\s*\?*\s*$",
    re.IGNORECASE)


def without_price_tail(text: str) -> tuple[str, bool]:
    """(the question without "… and what does it cost?", whether there was such an ending)"""
    m = _PRICE_TAIL.search(text)
    if m is None or len(text[:m.start()].split()) < 2 or not re.search(r"kost|cost|charge|coût|cuesta|price|combien|how much|cuánto|quanto|wie ?viel", m.group(0), re.IGNORECASE):
        return text, False
    return text[:m.start()].rstrip(" ,–-") + "?", True


def looks_multi_part(text: str) -> bool:
    """Several sentences or questions, or a second request joined with 'und/and' – the LLM decides."""
    text, _ = without_price_tail(text)
    sentences = [x for x in re.split(r"(?<=[^\d.][.!?])\s+", text.strip()) if len(x.split()) >= 3]
    return len(sentences) >= 2 or text.count("?") >= 2 or bool(_JOINED_QUESTION.search(text))


def train_and_save(settings, embeddings, extra: list[tuple[str, str]] = ()) -> LinearRouter:
    """Train on router_training.json (plus what the learning loop has accepted) and save the model (also used at startup when no model exists yet)."""
    data = training_set() + list(extra)
    texts, labels = [t for t, _ in data], [i for _, i in data]
    vectors = np.array(embeddings.embed_documents(texts))
    model = LinearRouter.train(vectors, labels, settings.embedding_model)
    model.temperature, model.base = cross_validate(vectors, labels)["temperature"], base_id()
    model.save(Path(settings.router_model_path))
    log.info("Intent router trained on %d examples", len(texts))
    return model


# --- Runtime: what the workflow uses ------------------------------------------------------------------------

class IntentRouter:
    """Loaded classifier + the embedding model it was trained with."""

    def __init__(self, model: LinearRouter, embeddings, threshold: float):
        self.model, self.embeddings, self.threshold = model, embeddings, threshold
        self.recorder = None  # Version 8.6: learning loop (set for the live app only)
        self._vectors: OrderedDict[str, np.ndarray] = OrderedDict()  # Version 12: the checked answers use the same vector

    @classmethod
    def from_settings(cls, settings, embeddings) -> "IntentRouter | None":
        path = Path(settings.router_model_path)
        if settings.intent_router == "llm":
            return None
        if not path.exists():  # fresh checkout: the model is local data (data/runtime), not in the repository
            try:
                train_and_save(settings, embeddings)
            except Exception as exc:  # noqa: BLE001 – embedding model down: the LLM routes
                log.warning("Intent router could not be trained (%s) – using the LLM", exc)
                return None
        try:
            model = LinearRouter.load(path)
        except (OSError, ValueError, KeyError) as exc:
            log.warning("Intent router could not be loaded (%s) – using the LLM", exc)
            return None
        # Version 12: an update brought a new kind of request, or better sentences. A model that has learned from guests gets the better sentences from the
        # learning loop, behind its gate; one that has not learned anything is nothing but these sentences and is simply trained again.
        from app.agent.router_learning import accepted_examples, has_learned

        missing = {i for _, i in training_set()} - set(model.labels)
        if missing or (model.base != base_id() and not has_learned(settings)):
            log.info("Intent router: the training sentences have changed%s – training again", f" (new: {', '.join(sorted(missing))})" if missing else "")
            try:
                model = train_and_save(settings, embeddings, accepted_examples(settings))
            except Exception as exc:  # noqa: BLE001
                log.warning("Intent router could not be retrained (%s)%s", exc, " – using the LLM" if missing else "")
                if missing:
                    return None
        if model.embedding_model and model.embedding_model != settings.embedding_model:
            log.warning("Intent router was trained with %s, not %s – using the LLM", model.embedding_model,
                        settings.embedding_model)
            return None
        router = cls(model, embeddings, settings.router_threshold)
        router.watch(path)
        return router

    def watch(self, path: Path) -> None:
        """Version 8.6: the learning loop (or `cli learn`, another process) may write a new model – reload it."""
        self._path, self._mtime = path, path.stat().st_mtime

    def _reload_if_changed(self) -> None:
        path = getattr(self, "_path", None)
        try:
            if path is not None and path.stat().st_mtime != self._mtime:
                self.model, self._mtime = LinearRouter.load(path), path.stat().st_mtime
                log.info("Intent router reloaded from %s", path)
        except (OSError, ValueError, KeyError) as exc:
            log.warning("Intent router could not be reloaded (%s) – keeping the loaded one", exc)

    async def vector(self, text: str) -> np.ndarray:
        if text not in self._vectors:
            self._vectors[text] = np.array((await self.embeddings.aembed_documents([text]))[0])
            while len(self._vectors) > 32:
                self._vectors.popitem(last=False)
        return self._vectors[text]

    async def classify(self, text: str) -> tuple[str, float, list[tuple[str, float]], float]:
        started = time.perf_counter()
        self._reload_if_changed()
        vector = await self.vector(text)
        intent, p, top = self.model.predict(vector)
        return intent, p, top, (time.perf_counter() - started) * 1000
