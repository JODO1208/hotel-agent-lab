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

from app.agent.agent import build_agent
from app.agent.context import GuestContext
from app.agent.runner import AgentRunner
from app.agent.trace import TraceStore
from app.config import get_settings
from app.llm.providers import get_chat_model
from app.main import ensure_database

GREY, BOLD, RESET = "\033[90m", "\033[1m", "\033[0m"


async def main(room: str | None) -> None:
    settings = get_settings()
    ensure_database(settings)
    checkpointer = InMemorySaver()
    traces = TraceStore()
    runner = AgentRunner(build_agent(get_chat_model(settings), settings, checkpointer), traces,
                         settings.llm_model, settings.agent_timeout_seconds)
    today = date.fromisoformat(settings.hotel_today) if settings.hotel_today else date.today()
    context = GuestContext(db_path=str(settings.database_path), today=today, room_number=room)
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
                print(f"{GREY}{t.status} · {t.duration_ms} ms · {t.iterations} model calls · {t.tokens.total_tokens} tokens")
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
            elif ev["type"] == "error":
                print(f"\n[error] {ev['message']}", end="")
        print("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Terminal chat with the hotel agent")
    parser.add_argument("--room", help="Simulated guest room, e.g. 102 (see GET /api/bookings)")
    asyncio.run(main(parser.parse_args().room))
