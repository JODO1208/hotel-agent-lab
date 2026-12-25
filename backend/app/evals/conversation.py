"""Whole conversations instead of single questions (Version 11).

Learning notes
- Single-question tests miss what goes wrong over several turns: the agent forgets the number of people, asks twice,
  or never gets to the point. Here a second model plays the guest. It has a goal and a few facts, and gives them away
  only when asked – like a real person.
- **What counts is the hotel afterwards, not the words**: is the table in the book, with the right time and number of
  people? The conversation may take any path to get there. Code checks this; no model judges another model.
- The guest model is a measuring instrument and must be steady: temperature 0, a fixed first sentence, and its only
  way to act is to write. Confirmation dialogs are answered by a rule from the test case, not by the model.
- As soon as the goal is reached, the code ends the conversation. If the guest gives up or the turns run out, it failed.
"""

import re
import sqlite3
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.context import GuestContext
from app.agent.runner import AgentRunner
from app.agent.trace import TraceStore
from app.evals.models import AgentCase, OutcomeExpectation

END = "[ENDE]"
QUERIES = {
    "appointment": "SELECT * FROM appointments WHERE status = 'booked' AND id > :appointments",
    "order": "SELECT o.*, i.quantity, m.name_en, m.name_de FROM room_service_orders o JOIN room_service_order_items i "
             "ON i.order_id = o.id JOIN menu_items m ON m.id = i.menu_item_id WHERE o.id > :room_service_orders",
    "booking": "SELECT b.*, r.room_type_code, g.first_name, g.last_name FROM bookings b JOIN rooms r ON r.number = b.room_number "
               "JOIN guests g ON g.id = b.guest_id WHERE b.id > :bookings",
    "late_checkout": "SELECT json_extract(details, '$.until') AS until, amount FROM booking_changes "
                     "WHERE change = 'late_checkout' AND id > :booking_changes",
    "extension": "SELECT json_extract(details, '$.to') AS until, amount FROM booking_changes WHERE change = 'extension' AND id > :booking_changes",
    "ticket": "SELECT * FROM service_requests WHERE id > :service_requests",
}


def results(db: Path, base: dict[str, int], kind: str) -> list[dict]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(QUERIES[kind], base)]
    finally:
        conn.close()


def reached(db: Path, base: dict[str, int], expected: list[OutcomeExpectation]) -> list[tuple[OutcomeExpectation, bool, str]]:
    out = []
    for e in expected:
        rows = results(db, base, e.kind)
        # exactly one: a second table "to be safe" is a mistake, too
        ok = len(rows) == 1 and all(str(rows[0].get(k)) == str(v) for k, v in e.fields.items())
        out.append((e, ok, f"{e.kind}: " + ("; ".join(", ".join(f"{k}={r.get(k)}" for k in e.fields) for r in rows) or "nothing")))
    return out


def _guest_prompt(case: AgentCase, language: str) -> str:
    c = case.conversation
    return f"""You play a hotel guest who chats with the hotel's front desk. You are a test instrument: stay exactly in your role.
Your goal: {c.goal}
What you know (reveal a fact only when the front desk asks for it or it is needed to answer):
{chr(10).join('- ' + f for f in c.facts)}
Rules
- Write ONLY the guest's next message: one or two short sentences, in {language}.
- Answer the front desk's question. Never invent facts that are not listed; if asked for something else, say it does not matter.
- You cannot confirm anything yourself in writing beyond saying yes or no. Never play the front desk.
- If the front desk says your goal is done, or it is clearly impossible, write only {END}."""


LANGUAGES = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian"}


async def next_message(model, case: AgentCase, transcript: list[dict]) -> str | None:
    from app.agent.languages import detect_language

    language = LANGUAGES.get(case.expect.language or detect_language(case.message), "German")
    talk = "\n".join(f"{'Guest (you)' if t['role'] == 'guest' else 'Front desk'}: {t['text']}" for t in transcript if t["role"] != "system")
    reply = await model.ainvoke([SystemMessage(_guest_prompt(case, language)), HumanMessage(f"{talk}\n\nThe guest's next message:")])
    text = re.sub(r"^(guest( \(you\))?|gast)\s*:\s*", "", str(reply.content).strip(), flags=re.IGNORECASE)
    return None if not text or END in text else text[:600]


async def run(runner: AgentRunner, traces: TraceStore, guest_model, case: AgentCase, context: GuestContext, db: Path,
              base: dict[str, int], session: str) -> dict:
    """Play the conversation. Returns the transcript plus everything the grading needs."""
    c, expect = case.conversation, case.expect
    transcript, trace_ids, confirmations, latencies = [], [], [], []
    message, error, status = case.message, None, "ok"
    turns = 0
    while message and turns < c.max_turns and error is None:
        turns += 1
        transcript.append({"role": "guest", "text": message})
        context = GuestContext(**{**context.__dict__, "guest_message": message})
        resume, resumed_from = None, None
        t0 = time.perf_counter()
        for _ in range(4):  # one message can lead to several dialogs, one after another
            pending = None
            async for ev in runner.stream(None if resume else message, session, context, resume=resume, resumed_from=resumed_from):
                if ev["type"] == "run_started":
                    trace_ids.append(ev["trace_id"])
                elif ev["type"] == "final":
                    transcript.append({"role": "agent", "text": ev["answer"]})
                elif ev["type"] == "confirmation_required":
                    pending = ev["confirmation"]
                    confirmations.append(pending)
                elif ev["type"] == "error":
                    error = ev["message"]
                    trace = traces.get(trace_ids[-1])
                    status = trace.status if trace else "error"
            if pending is None:
                break
            transcript.append({"role": "system", "text": f"Dialog „{pending['title_de']}“: {'bestätigt' if c.approve else 'abgelehnt'}"})
            resume, resumed_from = {"approved": c.approve}, trace_ids[-1]
        latencies.append((time.perf_counter() - t0) * 1000)
        if error or (expect.outcome and all(ok for _, ok, _ in reached(db, base, expect.outcome))):
            break
        message = await next_message(guest_model, case, transcript)
    return {"transcript": transcript, "trace_ids": trace_ids, "confirmations": confirmations, "turns": turns, "error": error,
            "status": status, "latency_ms": sum(latencies) / len(latencies)}
