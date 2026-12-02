"""Chat with the hotel agent in the terminal (until the web UI exists).

    python -m app.cli --room 102

Tool calls are shown in grey so you can watch the agent work. Type /reset to
clear the conversation, /trace for the last run's summary, /quit to leave.
"""

import argparse
import asyncio
import json
import uuid
from datetime import date

from langgraph.checkpoint.memory import InMemorySaver

from app.agent.context import GuestContext
from app.agent.trace import TraceStore
from app.config import get_settings
from app.integrations.services import build_integrations
from app.main import ensure_database
from app.services import build_services

GREY, BOLD, RESET = "\033[90m", "\033[1m", "\033[0m"


async def main(room: str | None) -> None:
    settings = get_settings()
    ensure_database(settings)
    checkpointer = InMemorySaver()
    traces = TraceStore()
    services = build_services(settings, checkpointer, traces)
    runner = services.runner
    if services.knowledge_error:
        print(f"{GREY}{services.knowledge_error}{RESET}")
    today = date.fromisoformat(settings.hotel_today) if settings.hotel_today else date.today()
    context = GuestContext(db_path=str(settings.database_path), today=today, room_number=room,
                           knowledge=services.knowledge, rag_top_k=settings.rag_top_k,
                           rag_min_score=settings.rag_min_score, integrations=build_integrations(settings))
    session = uuid.uuid4().hex
    print(f"{BOLD}Maison Lumen – digital front desk{RESET}  (model {settings.llm_model}, room {room or '–'})")
    print(f"{GREY}/reset · /trace · /quit{RESET}\n")

    while True:
        try:
            message = input(f"{BOLD}You:{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not message:
            continue
        if message == "/quit":
            break
        if message == "/reset":
            await checkpointer.adelete_thread(session)
            print(f"{GREY}Conversation cleared.{RESET}\n")
            continue
        if message == "/trace":
            last = traces.list(session, 1)
            if last:
                t = last[0]
                print(f"{GREY}{t.status} · intent {t.intent} ({t.intent_source}) · {t.duration_ms} ms · "
                      f"{t.iterations} model calls · {t.tokens.total_tokens} tokens")
                print(f"  route: {' → '.join(t.route)} · validation: {t.validation}")
                for s in t.steps:
                    print(f"  {s.type:<10} {s.name:<26} {s.duration_ms} ms {s.error or ''}")
                print(RESET)
            continue

        print(f"{BOLD}Lumen:{RESET} ", end="", flush=True)
        async for ev in runner.stream(message, session, context):
            if ev["type"] == "token":
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "tool_start":
                print(f"\n{GREY}  → {ev['name']}({json.dumps(ev['input'], ensure_ascii=False)}){RESET}", flush=True)
            elif ev["type"] == "tool_end":
                print(f"{GREY}  ← {ev['status']}{RESET}\n      ", end="", flush=True)
            elif ev["type"] == "intent":
                print(f"{GREY}[{ev['intent']} · {ev['source']}]{RESET} ", end="", flush=True)
            elif ev["type"] == "final" and ev.get("sources"):
                print(f"\n{GREY}  Quellen: {', '.join(s['source'] + ' › ' + s['section'] for s in ev['sources'])}{RESET}", end="")
            elif ev["type"] == "error":
                print(f"\n[error] {ev['message']}", end="")
        print("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Terminal chat with the hotel agent")
    parser.add_argument("--room", help="Simulated guest room, e.g. 102 (see GET /api/bookings)")
    asyncio.run(main(parser.parse_args().room))
