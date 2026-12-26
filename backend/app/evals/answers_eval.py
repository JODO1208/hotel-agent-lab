"""Do the checked answers hit the right question – and only that? (Version 12)

Two kinds of mistakes with very different costs: a *miss* costs the guest a few seconds (the model answers as before), a *false hit* gives
a wrong answer with full confidence. So the report counts them separately, and the gate for the live app is "no false hit".
"""

import json
from pathlib import Path

import numpy as np

from app.agent.answers import CheckedAnswers

CASES = Path(__file__).with_name("checked_answers_test.json")


def load(part: str) -> tuple[list[dict], list[dict]]:
    d = json.loads(CASES.read_text(encoding="utf-8"))[part]
    return d["hits"], d["misses"]


def measure(answers: CheckedAnswers, embeddings, router=None, part: str = "test") -> dict:
    """With the embedding model and the intent router, exactly as in the live workflow."""
    hits, misses = load(part)
    vectors = np.array(embeddings.embed_documents([c["text"] for c in hits + misses]))
    found, missed, false = 0, [], []
    for case, vector in zip(hits + misses, vectors):
        departments = router.model.predict(vector)[2] if router is not None else None
        m = answers.judge(case["text"], vector, departments)
        if m.hit and m.entry.topic == case.get("topic"):
            found += 1
        elif m.hit:
            false.append({"text": case["text"], "answered": m.entry.topic, "similarity": m.similarity, "why": case.get("why", f"should be {case.get('topic')}")})
        elif "topic" in case:
            missed.append({"text": case["text"], "topic": case["topic"], "similarity": m.similarity, "reason": m.reason, "unknown": m.unknown})
    return {"part": part, "questions": len(hits), "answered": found, "traps": len(misses), "false": false, "missed": missed}


def measure_words(answers: CheckedAnswers, part: str = "test") -> dict:
    """Without the embedding model – the emergency mode."""
    hits, misses = load(part)
    found = sum(bool((e := answers.find_by_words(c["text"])) and e.topic == c["topic"]) for c in hits)
    false = [{"text": c["text"], "answered": e.topic} for c in hits + misses
             if (e := answers.find_by_words(c["text"])) is not None and e.topic != c.get("topic")]
    return {"part": part, "questions": len(hits), "answered": found, "traps": len(misses), "false": false}
