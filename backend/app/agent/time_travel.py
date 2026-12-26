"""Time travel (Version 12): go back to one step of a finished run, change something there and let it run on.

Learning notes
- LangGraph saves the whole state after every step, and not only the last one. A run is therefore a list of save games. That makes the
  question "what would have happened if …" answerable: load save game 4, change the tool result, continue.
- **It is a copy.** The saved state is loaded into a new conversation in memory, and the tools work on a copy of the hotel database. A changed run can
  create as many requests as it wants – no housekeeper will ever hear of it.
- `aupdate_state(…, as_node="tools")` means "pretend that the node *tools* has just produced this". The conditional edges are then evaluated
  again: with another intent the run may take a completely different way.
- A model with a temperature above zero does not say the same thing twice. That is why a run can also be repeated without any change: the difference
  between two identical runs is the noise every other comparison has to be measured against.
"""

import json
import sqlite3
import tempfile
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.context import GuestContext
from app.agent.intents import INTENT_GUIDES
from app.agent.trace import Trace, TraceStore

MAX_RESULT = 20_000
START = "start"
# After these nodes a change can still make a difference. After "agent → validate" the answer is already there.
EDITABLE = {"classify_intent", "lookup", "tools", "validate"}


class NotPossible(ValueError):
    """Shown to the user as it is."""


async def _turn(workflow, trace: Trace) -> tuple[list, object | None]:
    """The save games of this run, oldest first, and the last one before it."""
    if trace.architecture != "hotel_workflow":
        raise NotPossible("Zeitreisen gibt es nur für Läufe des Workflows.")
    if trace.status == "running" or trace.ended_at is None:
        raise NotPossible("Dieser Lauf ist noch nicht fertig.")
    config = {"configurable": {"thread_id": trace.session_id}}
    history = [s async for s in workflow.aget_state_history(config)][::-1]
    if not history:
        raise NotPossible("Das Gespräch zu diesem Lauf ist nicht mehr gespeichert.")
    begin, end = datetime.fromisoformat(trace.started_at) - timedelta(milliseconds=5), datetime.fromisoformat(trace.ended_at) + timedelta(milliseconds=5)
    inside = [s for s in history if begin <= datetime.fromisoformat(s.created_at) <= end]
    if not inside:
        raise NotPossible("Das Gespräch zu diesem Lauf ist nicht mehr gespeichert.")
    before = [s for s in history if datetime.fromisoformat(s.created_at) < begin]
    return inside, before[-1] if before else None


def _points(inside: list) -> list[tuple[str, object]]:
    """(node that has just run, state after it) – without the ones where nothing can be changed any more."""
    out = []
    for earlier, now in zip(inside, inside[1:]):
        node = earlier.next[0] if earlier.next else None
        if node in EDITABLE and now.next and now.next != earlier.next:
            out.append((node, now))
    return out


def _results(state) -> list[dict]:
    """Tool results since the guest's last message."""
    out = []
    for m in reversed(state.values.get("messages", [])):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, ToolMessage):
            out.append({"id": m.tool_call_id, "name": m.name, "content": m.content if isinstance(m.content, str) else json.dumps(m.content, ensure_ascii=False)})
    return out[::-1]


async def points(workflow, trace: Trace, guides: dict[str, str]) -> dict:
    inside, _ = await _turn(workflow, trace)
    out = [] if trace.resumed_from else [{"id": START, "node": START, "next": "safety_check", "intent": None, "results": []}]
    for node, s in _points(inside):
        out.append({"id": s.config["configurable"]["checkpoint_id"], "node": node, "next": s.next[0], "intent": s.values.get("intent"),
                    "results": _results(s) if node == "tools" else []})
    if not out:
        raise NotPossible("In diesem Lauf gibt es keinen Schritt, ab dem sich etwas ändern ließe.")
    return {"points": out, "guides": {**INTENT_GUIDES, **guides}, "question": trace.user_input}


def _copy_database(source: Path | str, target: Path) -> None:
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)  # consistent even while the live app is writing
    finally:
        src.close()
        dst.close()


def _edited(messages: list, changes: dict[str, str]) -> list:
    known = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    if unknown := set(changes) - known:
        raise NotPossible(f"Dieses Tool-Ergebnis gibt es hier nicht: {sorted(unknown)[0]}")
    out = []
    for m in messages:
        if isinstance(m, ToolMessage) and m.tool_call_id in changes:
            text = changes[m.tool_call_id]
            if isinstance(m.content, str) and m.content.lstrip().startswith(("{", "[")):
                try:
                    json.loads(text)
                except ValueError as exc:
                    raise NotPossible(f"Das geänderte Ergebnis ist kein gültiges JSON (Zeile {getattr(exc, 'lineno', 1)}).") from None
            m = m.model_copy(update={"content": text, "status": "success"})
        out.append(m)
    return out


async def rerun(settings, live_workflow, trace: Trace, context: GuestContext, model, knowledge, point: str, *, question: str | None = None,
                intent: str | None = None, guide: str | None = None, results: dict[str, str] | None = None) -> Trace:
    """Continue the run from `point` with the given changes. Returns the trace of the copy; nothing is stored."""
    from app.services import build_runner

    inside, before = await _turn(live_workflow, trace)
    chosen = next((x for x in _points(inside) if x[1].config["configurable"]["checkpoint_id"] == point), None)
    if point != START and chosen is None:
        raise NotPossible("Diesen Schritt gibt es nicht mehr.")
    topic = intent or (chosen[1].values.get("intent") if chosen else trace.intent) or "hotel_info"
    if intent is not None and intent not in INTENT_GUIDES:
        raise NotPossible("Dieses Thema gibt es nicht.")
    update: dict = {"router_learning": False, "agent_mode": "workflow"}
    if guide is not None:
        update["guide_overrides"] = {**settings.guide_overrides, topic: guide}
    traces, thread = TraceStore(5), {"configurable": {"thread_id": "copy"}}
    runner = build_runner(settings.model_copy(update=update), InMemorySaver(), traces, model, knowledge)
    with tempfile.TemporaryDirectory(prefix="hal-travel-") as tmp:
        db = Path(tmp) / "hotel.db"
        _copy_database(context.db_path, db)
        message = question or trace.user_input
        context = replace(context, db_path=str(db), guest_message=message, channel=trace.channel)
        if point == START:
            if before is not None and before.values:
                await runner.workflow.aupdate_state(thread, before.values, as_node="escalate")
            stream = runner.stream(message, "copy", context)
        else:
            node, state = chosen
            values = {**state.values, "messages": _edited(state.values["messages"], results or {})}
            if intent is not None and intent != values.get("intent"):
                values |= {"intent": intent, "second_intent": None, "departments": [(intent, 1.0)], "intent_source": "rules"}
            await runner.workflow.aupdate_state(thread, values, as_node=node)
            stream = runner.stream(trace.user_input, "copy", context, from_here=True)
        async for _ in stream:
            pass
    out = traces.list()[0]
    out.intent, out.language = out.intent or topic, out.language or trace.language
    return out
