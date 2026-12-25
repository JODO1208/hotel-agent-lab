"""Routing feedback (Version 6.2): human corrections from the team view, turned into metrics and test cases.

Learning notes
- When a staff member marks a request as "wrong department", they label the AI's routing decision. Collected,
  these labels give a **misrouting rate** from real operations – something no hand-written test can measure.
- One click turns a correction into an **evaluation case**: the guest's original message, and the department
  the team says is right. The case is stored locally (`data/runtime/evals/feedback_cases.json`, git-ignored)
  and can be run as the suite "feedback" – a classic human-in-the-loop data flywheel.
"""

import json
import sqlite3
from collections import Counter
from pathlib import Path

from app.agent.languages import detect_language

FEEDBACK_FILE = "feedback_cases.json"
DEPARTMENT_LABEL = {"housekeeping": "Housekeeping", "maintenance": "Technik", "front_desk": "Rezeption"}


def corrections(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("""
        SELECT e.id AS event_id, e.request_id, e.from_department, e.to_department, e.text AS reason, e.created_at,
               s.first_name || ' ' || substr(s.last_name, 1, 1) || '.' AS staff, r.room_number, r.description,
               r.source_message,
               CASE WHEN r.category = 'departure_cleaning' THEN 'system' ELSE r.created_by END AS created_by
        FROM request_events e
        JOIN service_requests r ON r.id = e.request_id
        LEFT JOIN staff s ON s.id = e.staff_id
        WHERE e.kind = 'reassigned' ORDER BY e.id DESC""").fetchall()
    return [dict(r) for r in rows]


def summary(conn: sqlite3.Connection, eval_dir: Path) -> dict:
    """Misrouting rate of requests the AI created, the most common mix-ups, and every correction."""
    # departure cleanings are created by the simulation, not by the AI – they must not dilute the rate
    agent_total = conn.execute("SELECT COUNT(*) FROM service_requests WHERE created_by = 'agent' "
                               "AND category != 'departure_cleaning'").fetchone()[0]
    items = corrections(conn)
    first_per_request = {}
    for c in reversed(items):  # the FIRST correction tells what the AI got wrong
        first_per_request.setdefault(c["request_id"], c)
    agent_wrong = [c for c in first_per_request.values() if c["created_by"] == "agent"]
    pairs = Counter((c["from_department"], c["to_department"]) for c in agent_wrong)
    in_suite = {c.get("source_request_id") for c in load_cases(eval_dir)}
    return {
        "agent_requests": agent_total,
        "misrouted": len(agent_wrong),
        "misrouting_rate": round(len(agent_wrong) / agent_total, 3) if agent_total else None,
        "pairs": [{"from": f, "to": t, "count": n} for (f, t), n in pairs.most_common()],
        "items": [{**c, "case_added": c["request_id"] in in_suite} for c in items],
        "cases_in_suite": len(in_suite - {None}),
    }


def load_cases(eval_dir: Path) -> list[dict]:
    path = eval_dir / FEEDBACK_FILE
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("cases", [])


def add_case(conn: sqlite3.Connection, eval_dir: Path, request_id: int) -> dict:
    """Turn the latest correction of a request into an evaluation case (idempotent)."""
    c = next((x for x in corrections(conn) if x["request_id"] == request_id), None)
    if c is None:
        raise LookupError("This request has no 'wrong department' correction.")
    message = c["source_message"] or c["description"]
    if not message:
        raise ValueError("The request has no text to test with.")
    cases = load_cases(eval_dir)
    if any(x.get("source_request_id") == request_id for x in cases):
        return next(x for x in cases if x.get("source_request_id") == request_id)
    case = {
        "id": f"feedback-{request_id}",
        "category": "feedback",
        "room": c["room_number"],
        "message": message,
        "expect": {"tickets_all": [c["to_department"]], "language": detect_language(message)},
        "note": f"Team correction: {DEPARTMENT_LABEL.get(c['from_department'], c['from_department'])} → "
                f"{DEPARTMENT_LABEL.get(c['to_department'], c['to_department'])}"
                + (f" – {c['reason']}" if c["reason"] else "") + (f" ({c['staff']})" if c["staff"] else ""),
        "source_request_id": request_id,
    }
    write_cases(eval_dir, [*cases, case])
    return case


def write_cases(eval_dir: Path, cases: list[dict]) -> None:
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / FEEDBACK_FILE).write_text(json.dumps(
        {"reference_date": "2026-12-01", "notes": "Created from team corrections (AI Lab → Team-Feedback).",
         "cases": cases}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
