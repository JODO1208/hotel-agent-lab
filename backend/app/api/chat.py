"""Chat and trace endpoints.

POST /api/chat streams Server-Sent Events (SSE): one `data: {...}` line per
event (run_started, node_start/end, intent, model_start, token, model_end,
tool_start, tool_end, confirmation_required, final, error).

Human-in-the-loop: if a tool needs the guest's approval, the stream ends with
`confirmation_required`. The guest's decision goes to POST /api/chat/confirm,
which resumes the paused workflow and streams the rest of the run.
"""

import json
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from langgraph.checkpoint.memory import InMemorySaver
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.context import GuestContext
from app.agent.runner import AgentRunner
from app.agent.trace import Trace, TraceStore
from app.config import Settings, get_settings

router = APIRouter(tags=["agent"])
# Lab-only: traces contain full tool inputs/outputs. Not mounted in production.
lab_router = APIRouter(tags=["lab"])


class VoiceMeta(BaseModel):
    """Speech-to-text facts the browser forwards with a spoken message – shown in the AI Lab trace."""
    model: str = Field(max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    language: str | None = Field(default=None, max_length=8, pattern=r"^[a-z-]+$")
    confidence: float = Field(ge=0, le=1)
    audio_seconds: float = Field(ge=0, le=600)
    transcribe_ms: float = Field(ge=0, le=600_000)
    edited: bool = False  # the guest corrected the transcript before sending


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    room_number: str | None = Field(default=None, pattern=r"^[0-9]{3}$", description="Simulated logged-in guest room")
    channel: Literal["text", "voice"] = "text"
    voice: VoiceMeta | None = None
    # The client shows earlier messages of this session. If the server no longer has them (restart,
    # architecture switch), the stream starts with a `context_lost` event instead of silently pretending.
    continues: bool = False


def get_runner(request: Request) -> AgentRunner:
    return request.app.state.runner


def get_trace_store(request: Request) -> TraceStore:
    return request.app.state.traces


class ConfirmRequest(BaseModel):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    room_number: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    approved: bool
    trace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{12}$")
    channel: Literal["text", "voice"] = "text"


def _bind_session(request: Request, session_id: str, room_number: str | None) -> None:
    """A session belongs to one room. Switching rooms within a session is refused, so a paused action of
    one guest can never be confirmed or continued in the context of another room."""
    rooms: dict[str, str | None] = request.app.state.session_rooms
    if session_id in rooms and rooms[session_id] != room_number:
        raise HTTPException(status_code=409, detail="This session belongs to another room. Start a new conversation.")
    rooms[session_id] = room_number


def build_context(state, settings: Settings, room_number: str | None, channel: str = "text",
                  message: str | None = None) -> GuestContext:
    """The agent's view of one guest turn. `state` is the app state (also used by the guest simulation, 7.2)."""
    return GuestContext(
        db_path=str(settings.database_path), today=hotel_today(settings), room_number=room_number,
        knowledge=state.knowledge if settings.rag_enabled else None,
        rag_top_k=settings.rag_top_k, rag_min_score=settings.rag_min_score, channel=channel,
        integrations=state.integrations, guest_message=message,
    )


def _context(request: Request, settings: Settings, room_number: str | None, channel: str = "text",
             message: str | None = None) -> GuestContext:
    return build_context(request.app.state, settings, room_number, channel, message)


def _sse(stream) -> StreamingResponse:
    async def events():
        async for event in stream:
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def hotel_today(settings: Settings) -> date:
    """HOTEL_TODAY (tests, demos) wins; otherwise the simulated hotel date from the database (Version 6.4)."""
    if settings.hotel_today:
        return date.fromisoformat(settings.hotel_today)
    from app.db.connection import connect
    from app.hotel.simulation import current_date

    try:
        conn = connect(settings.database_path)
        try:
            return current_date(conn)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 – a missing table must never break the chat
        return date.today()


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    runner: AgentRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    session_id = body.session_id or uuid.uuid4().hex
    _bind_session(request, session_id, body.room_number)
    if (alarm := _emergency_answer(settings, body.room_number)) is not None:
        return _sse(_fixed(alarm, session_id))
    if await runner.pending_confirmation(session_id) is not None:
        raise HTTPException(status_code=409, detail="Please confirm or cancel the pending action first.")
    context = _context(request, settings, body.room_number, body.channel, body.message)
    voice = body.voice.model_dump() if body.channel == "voice" and body.voice else None
    stream = runner.stream(body.message, session_id, context, voice=voice)
    if body.continues and not await runner.has_history(session_id):
        stream = _prepend({"type": "context_lost", "session_id": session_id}, stream)
    return _sse(stream)


def _emergency_answer(settings: Settings, room_number: str | None) -> str | None:
    """Version 8.1: during a fire alarm the agent is bypassed – the guest gets the fixed escape plan from code,
    never a text the language model made up."""
    from app.db.connection import connect
    from app.hotel import emergency

    try:
        conn = connect(settings.database_path)
        try:
            return emergency.chat_answer(conn, room_number) if emergency.active(conn) else None
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 – without the table (older database) the chat works as before
        return None


async def _fixed(answer: str, session_id: str):
    yield {"type": "run_started", "trace_id": None, "session_id": session_id, "model": "Notfallplan (fest, ohne KI)"}
    yield {"type": "final", "trace_id": None, "answer": answer, "duration_ms": 0, "intent": "emergency"}


async def _prepend(event: dict, stream):
    yield event
    async for item in stream:
        yield item


@router.post("/chat/confirm")
async def confirm(
    body: ConfirmRequest,
    request: Request,
    runner: AgentRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """The guest's decision on a pending action. Only this endpoint can resume a paused workflow."""
    _bind_session(request, body.session_id, body.room_number)
    if await runner.pending_confirmation(body.session_id) is None:
        raise HTTPException(status_code=409, detail="There is no pending action in this session.")
    context = _context(request, settings, body.room_number, body.channel)
    return _sse(runner.stream(None, body.session_id, context, resume={"approved": body.approved},
                              resumed_from=body.trace_id))


@router.delete("/chat/sessions/{session_id}", status_code=204)
async def reset_session(
    request: Request, session_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
):
    """Forget the conversation (short-term memory) of a session – including a pending action."""
    await request.app.state.checkpointer.adelete_thread(session_id)
    request.app.state.session_rooms.pop(session_id, None)


@lab_router.get("/chat/sessions/{session_id}/state")
async def session_state(
    request: Request, session_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
):
    """The workflow state saved by the checkpointer (= short-term memory) – for the AI Lab."""
    state = await request.app.state.runner.workflow.aget_state({"configurable": {"thread_id": session_id}})
    values = state.values or {}
    messages = []
    for m in values.get("messages", []):
        content = m.content if isinstance(m.content, str) else str(m.content)
        messages.append({
            "type": m.type, "name": getattr(m, "name", None), "content": content[:600],
            "tool_calls": [{"name": tc["name"], "args": tc["args"]} for tc in getattr(m, "tool_calls", []) or []],
        })
    return {
        "session_id": session_id,
        "exists": bool(values),
        "next": list(state.next or []),
        "pending_confirmation": state.interrupts[0].value if state.interrupts else None,
        "fields": {k: values.get(k) for k in ("intent", "language", "intent_summary", "intent_source",
                                              "model_calls", "retried", "validation")},
        "message_count": len(messages),
        "messages": messages,
    }


@lab_router.get("/traces", response_model=list[Trace])
def list_traces(session_id: str | None = None, limit: int = 50, store: TraceStore = Depends(get_trace_store)):
    return store.list(session_id, min(limit, 200))


@lab_router.get("/traces/{trace_id}", response_model=Trace)
def get_trace(trace_id: str, store: TraceStore = Depends(get_trace_store)):
    trace = store.get(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace


class AgentMode(BaseModel):
    mode: Literal["workflow", "multi", "hybrid", "simple"]


@lab_router.get("/agent/mode", response_model=AgentMode)
def get_agent_mode(request: Request):
    return AgentMode(mode=request.app.state.agent_mode)


@lab_router.put("/agent/mode", response_model=AgentMode)
async def set_agent_mode(body: AgentMode, request: Request):
    """Switch the agent architecture at runtime (lab only) – handy to ask the same question to each variant.

    The architectures keep different state shapes, so all conversations start fresh after a switch.
    """
    from app.services import build_runner  # local import: services imports the API's dependencies

    state = request.app.state
    settings = state.settings.model_copy(update={"agent_mode": body.mode})
    state.checkpointer = InMemorySaver()
    state.session_rooms.clear()
    state.runner = build_runner(settings, state.checkpointer, state.traces, state.chat_model)
    state.agent_mode = body.mode
    return AgentMode(mode=body.mode)
