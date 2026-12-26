"""Measure the own intent router against the LLM classifier and the keyword rules (Version 8.5).

    python -m app.evals.cli router --train      # train on router_training.json, save the model, evaluate
    python -m app.evals.cli router              # evaluate the saved model (and the LLM, unless --no-llm)
"""

import asyncio
import json
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import numpy as np

from app.agent.intents import IntentResult, classify_by_rules, classifier_prompt
from app.agent.router import (
    CentroidRouter,
    LinearRouter,
    cross_validate,
    looks_multi_part,
    test_set,
    base_id,
    training_set,
)

THRESHOLDS = [0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def _embed(embeddings, texts: list[str]) -> np.ndarray:
    return np.array(embeddings.embed_documents(texts))


def train(settings, embeddings) -> tuple[LinearRouter, dict, tuple]:
    data = training_set()
    texts, labels = [t for t, _ in data], [i for _, i in data]
    started = time.perf_counter()
    vectors = _embed(embeddings, texts)
    embed_s = time.perf_counter() - started
    cv = cross_validate(vectors, labels)
    model = LinearRouter.train(vectors, labels, settings.embedding_model)
    model.temperature = cv["temperature"]  # fitted on held-out folds, not on data the model has seen
    model.base = base_id()
    model.save(settings.router_model_path)
    info = {"examples": len(texts), "per_intent": dict(Counter(labels)), "cv_accuracy": cv["accuracy"],
            "temperature": round(model.temperature, 2), "embed_seconds": round(embed_s, 1)}
    return model, info, (vectors, labels)


def _scores(rows: list[dict], key: str) -> dict:
    """Accuracy and per-intent recall for one predictor."""
    ok = [r[key] in r["intents"] for r in rows]
    per = defaultdict(lambda: [0, 0])
    for r, good in zip(rows, ok):
        per[r["intents"][0]][1] += 1
        per[r["intents"][0]][0] += good
    return {"accuracy": round(sum(ok) / len(ok), 3), "correct": sum(ok), "total": len(ok),
            "per_intent": {k: {"correct": v[0], "total": v[1]} for k, v in sorted(per.items())}}


async def _llm_intents(model, texts: list[str]) -> tuple[list[str | None], list[float]]:
    from langchain_core.messages import HumanMessage, SystemMessage

    classifier = model.with_structured_output(IntentResult, method="json_schema")
    out, lat = [], []
    for text in texts:
        started = time.perf_counter()
        try:
            r = await asyncio.wait_for(classifier.ainvoke([SystemMessage(classifier_prompt()), HumanMessage(text)]), 60)
            out.append(r.intent)
        except Exception:  # noqa: BLE001
            out.append(None)
        lat.append((time.perf_counter() - started) * 1000)
    return out, lat


def evaluate(settings, embeddings, model: LinearRouter, training: tuple | None, chat_model=None) -> dict:
    rows = test_set()
    texts = [r["text"] for r in rows]
    lat = []
    vectors = []
    for t in texts:  # one by one, as in the live app – that is the latency a guest feels
        started = time.perf_counter()
        vectors.append(embeddings.embed_documents([t])[0])
        lat.append((time.perf_counter() - started) * 1000)
    vectors = np.array(vectors)
    probs = model.probabilities(vectors)
    for r, p in zip(rows, probs):
        order = np.argsort(-p)
        r["router"], r["p"] = model.labels[order[0]], round(float(p[order[0]]), 3)
        r["router_top"] = [(model.labels[i], round(float(p[i]), 3)) for i in order[:3]]
        r["rules"] = classify_by_rules(r["text"]).intent
    if training is not None:
        centroid = CentroidRouter.train(*training)
        for r, v in zip(rows, vectors):
            r["centroid"] = centroid.predict(v)

    result = {
        "id": datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "embedding_model": settings.embedding_model, "llm_model": settings.llm_model,
        "test_size": len(rows), "test_sources": dict(Counter(r["source"] for r in rows)),
        "router": {**_scores(rows, "router"), "latency_p50_ms": round(statistics.median(lat), 1)},
        "rules": _scores(rows, "rules"),
    }
    if training is not None:
        result["centroid"] = _scores(rows, "centroid")

    if chat_model is not None:
        llm, llm_lat = asyncio.run(_llm_intents(chat_model, texts))
        for r, i in zip(rows, llm):
            r["llm"] = i
        result["llm"] = {**_scores(rows, "llm"), "latency_p50_ms": round(statistics.median(llm_lat), 1),
                         "failed": sum(i is None for i in llm)}
        # Cascade: router decides when p >= threshold, else the LLM
        cascade = []
        for r in rows:
            r["multi"] = looks_multi_part(r["text"])  # several requests always go to the LLM (as in the workflow)
        for t in THRESHOLDS:
            sure = [r["p"] >= t and not r["multi"] for r in rows]
            picks = [r["router"] if ok else r["llm"] for r, ok in zip(rows, sure)]
            covered = sum(sure)
            acc = sum(p in r["intents"] for p, r in zip(picks, rows)) / len(rows)
            routed = [r for r, ok in zip(rows, sure) if ok]
            cascade.append({"threshold": t, "accuracy": round(acc, 3), "router_share": round(covered / len(rows), 3),
                            "router_accuracy_when_sure": round(sum(r["router"] in r["intents"] for r in routed)
                                                               / len(routed), 3) if routed else None})
        result["cascade"] = cascade
    result["errors"] = [{k: r.get(k) for k in ("text", "intents", "source", "router", "p", "router_top", "llm", "rules")}
                        for r in rows if r["router"] not in r["intents"] or ("llm" in r and r["llm"] not in r["intents"])]
    return result


def save(settings, result: dict) -> None:
    folder = settings.eval_dir / "router"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{result['id']}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
