"""A thumbs-down becomes a test case – after a person has said what the right answer looks like (Version 11).

Learning note: a thumbs-down says THAT something was wrong, not what would have been right. A test case generated
automatically from the bad answer would only freeze the mistake. So the app drafts the case (question, room, language,
observed intent) and a person adds the expectation: words that must or must not appear, the right topic.
"""

import re
import sqlite3
from pathlib import Path

from app.agent.languages import detect_language
from app.evals.feedback import load_cases, write_cases

FIELDS = ("must_contain", "must_not_contain")


def drafts(conn: sqlite3.Connection, eval_dir: Path, get_trace) -> list[dict]:
    """Every answer that did not help and could become a test case."""
    done = {c.get("source_trace_id") for c in load_cases(eval_dir)}
    out = []
    for r in conn.execute("SELECT ref, created_at, room_number, comment, question, answer FROM guest_ratings "
                          "WHERE kind = 'answer' AND score = 0 ORDER BY created_at DESC LIMIT 50"):
        trace = get_trace(r["ref"])
        out.append({"trace_id": r["ref"], "created_at": r["created_at"], "room": r["room_number"], "comment": r["comment"],
                    "question": r["question"], "answer": r["answer"], "intent": trace.intent if trace else None,
                    "tools": [s.name for s in trace.steps if s.type == "tool_call"] if trace else [],
                    "case_added": r["ref"] in done, "possible": bool(r["question"])})
    return out


def _patterns(words: list[str]) -> list[str]:
    return [re.escape(" ".join(w.split())) for w in words if w.strip()]


def add_case(conn: sqlite3.Connection, eval_dir: Path, trace_id: str, intent: str | None, must_contain: list[str],
             must_not_contain: list[str], note: str | None) -> dict:
    row = conn.execute("SELECT * FROM guest_ratings WHERE kind = 'answer' AND ref = ? AND score = 0", (trace_id,)).fetchone()
    if row is None:
        raise LookupError("There is no thumbs-down for this answer.")
    if not row["question"]:
        raise ValueError("The question contained contact or payment data and was not stored.")
    good, bad = _patterns(must_contain), _patterns(must_not_contain)
    if not (good or bad or intent):
        raise ValueError("Say what the right answer looks like: a topic, or words that must or must not appear.")
    cases = [c for c in load_cases(eval_dir) if c.get("source_trace_id") != trace_id]  # saving again replaces the case
    expect = {"answer_regex": good, "forbidden_regex": bad, "language": detect_language(row["question"])}
    if intent:
        expect["intent"] = [intent]
    case = {"id": f"thumb-{trace_id}", "category": "daumen", "room": row["room_number"], "message": row["question"],
            "expect": expect, "note": note or row["comment"], "source_trace_id": trace_id}
    write_cases(eval_dir, [*cases, case])
    return case


def remove_case(eval_dir: Path, trace_id: str) -> bool:
    cases = load_cases(eval_dir)
    kept = [c for c in cases if c.get("source_trace_id") != trace_id]
    if len(kept) == len(cases):
        return False
    write_cases(eval_dir, kept)
    return True
