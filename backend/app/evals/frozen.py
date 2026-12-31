"""The sealed test set (Version 14).

Learning notes
- After Version 13 the hard messages went from 60 to 75 of 83 – but the rules had been written while looking at those very sentences.
  A number like that measures how well somebody studied for the test, not how well the agent understands guests.
- So these messages are sealed: written BEFORE the improvement, and the run prints only counts per kind, never which sentence failed. Whoever
  reads the failures and fixes them has spent the set. `--show` breaks the seal: then write new sentences.
- They are also protected from the router's learning loop.
"""

import json
import statistics
from pathlib import Path

from app.hotel.hard_guests import Hard

PATH = Path(__file__).with_name("frozen_messages.json")
KIND = {"plain": "Einfache Wünsche", "trap": "Kein Auftrag gewollt", "typo": "Tippfehler", "several": "Mehreres auf einmal", "repair": "Heizt nicht", "limit": "Mit Preisgrenze"}


def messages() -> list[dict]:
    return json.loads(PATH.read_text(encoding="utf-8"))


async def run(settings, on_result=None, rows: list[dict] | None = None, runner=None) -> list[dict]:
    """Every message in its own conversation, in a fresh demo hotel with the kitchen open."""
    import shutil
    import tempfile
    from datetime import date

    from langgraph.checkpoint.memory import InMemorySaver

    from app.agent.context import GuestContext
    from app.agent.trace import TraceStore
    from app.db.connection import connect
    from app.db.seed import build_database
    from app.hotel import guest_sim
    from app.integrations.services import build_integrations
    from app.llm.providers import get_chat_model
    from app.services import build_knowledge_base, build_runner

    day, tmp, out = date.today(), Path(tempfile.mkdtemp(prefix="hal-frozen-")), []
    variant = settings.model_copy(update={"hotel_today": day.isoformat(), "router_learning": False, "weather_mode": "simulated", "currency_mode": "simulated"})
    knowledge, traces = None, TraceStore(max_traces=500)
    if runner is None:
        knowledge = build_knowledge_base(variant)
        knowledge.ensure_index()
        runner = build_runner(variant, InMemorySaver(), traces, get_chat_model(variant), knowledge)
    try:
        db = tmp / "hotel.db"
        build_database(db, day)
        conn = connect(db)
        rooms = [r["room_number"] for r in conn.execute("SELECT DISTINCT room_number FROM bookings WHERE status = 'checked_in' ORDER BY room_number")]
        for i, m in enumerate(rows if rows is not None else messages()):
            room = rooms[i % len(rooms)]
            conn.execute("UPDATE service_requests SET status = 'cancelled' WHERE room_number = ? AND status != 'cancelled'", (room,))
            conn.commit()
            base = conn.execute("SELECT COALESCE(MAX(id), 0) FROM service_requests").fetchone()[0]
            context = GuestContext(db_path=str(db), today=day, room_number=room, knowledge=knowledge, rag_top_k=variant.rag_top_k, rag_min_score=variant.rag_min_score,
                                   integrations=build_integrations(variant), guest_message=m["text"])
            answer, status, trace_id, error, ms = await guest_sim.ask_agent(runner, m["text"], f"frozen-{i}", context)
            tickets = conn.execute("SELECT department, category || ' ' || description AS text FROM service_requests WHERE id > ? AND room_number = ? "
                                   "AND created_by = 'agent' AND status != 'cancelled'", (base, room)).fetchall()
            outcome = guest_sim.grade(m["expected"], [t["department"] for t in tickets], status)
            said = " · ".join(t["text"] for t in tickets)
            if outcome == "correct" and not guest_sim._right_content(Hard("frozen", m["expected"], {}, m.get("wants"), m.get("never")), said):
                outcome = "wrong_content"
            trace = traces.get(trace_id) if trace_id else None
            out.append({**m, "outcome": outcome, "seconds": round(ms / 1000, 1), "tickets": said, "answer": answer, "error": error, "served_from": getattr(trace, "served_from", None)})
            if on_result:
                on_result(out[-1])
        conn.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def summary(results: list[dict]) -> dict:
    """What may be looked at without breaking the seal."""
    kinds = {}
    for r in results:
        k = kinds.setdefault(r["kind"], {"n": 0, "correct": 0, "errors": 0, "without_model": 0, "seconds": []})
        k["n"] += 1
        k["correct"] += r["outcome"] == "correct"
        k["errors"] += r["outcome"] == "error"
        k["without_model"] += r.get("served_from") == "fallback"  # the model did not answer in time: says something about the computer, not about the agent
        k["seconds"].append(r["seconds"])
    return {"n": len(results), "correct": sum(r["outcome"] == "correct" for r in results), "median_seconds": statistics.median(r["seconds"] for r in results) if results else None,
            "kinds": {k: {**v, "seconds": round(statistics.median(v["seconds"]), 1)} for k, v in kinds.items()}}
