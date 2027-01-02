"""Chat and trace endpoints.

POST /api/chat streams Server-Sent Events (SSE): one `data: {...}` line per
event (run_started, node_start/end, intent, model_start, token, model_end,
tool_start, tool_end, confirmation_required, final, error).

Human-in-the-loop: if a tool needs the guest's approval, the stream ends with
`confirmation_required`. The guest's decision goes to POST /api/chat/confirm,
which resumes the paused workflow and streams the rest of the run.

Version 12: a run belongs to the session, not to the HTTP request. If the connection breaks, GET /api/chat/sessions/{id}/run delivers
the same events again from the beginning; POST /api/chat/stop ends a run.
"""

import json
import logging
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from langgraph.checkpoint.memory import InMemorySaver
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent import time_travel
from app.agent.context import GuestContext
from app.agent.memory import DiskSaver
from app.agent.runner import AgentRunner
from app.agent.trace import Trace, TraceStore
from app.config import Settings, get_settings

log = logging.getLogger("hotel_agent_lab.chat")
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
    # Version 12: chosen by the client. The same message sent again after a lost connection joins the run instead of starting a second one.
    run_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


def get_runner(request: Request) -> AgentRunner:
    return request.app.state.runner


def get_trace_store(request: Request) -> TraceStore:
    return request.app.state.traces


class ConfirmRequest(BaseModel):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    room_number: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    approved: bool
    allergy_ok: bool = False  # Version 16: the separate yes to an allergy warning
    trace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{12}$")
    channel: Literal["text", "voice"] = "text"
    run_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


def _bind_session(request: Request, session_id: str, room_number: str | None) -> None:
    """A session belongs to one room. Switching rooms within a session is refused, so a paused action of
    one guest can never be confirmed or continued in the context of another room."""
    rooms: dict[str, str | None] = request.app.state.session_rooms
    if session_id in rooms and rooms[session_id] != room_number:
        raise HTTPException(status_code=409, detail="This session belongs to another room. Start a new conversation.")
    if session_id not in rooms:
        rooms[session_id] = room_number
        if isinstance(request.app.state.checkpointer, DiskSaver):
            request.app.state.checkpointer.bind(session_id, room_number)


def _start(request: Request, session_id: str, stream, run_id: str | None = None) -> StreamingResponse:
    """The run gets its own task; this response only listens."""
    hub = request.app.state.hub
    # Checked again: between the first check and here the request had to wait for the disk, and the same message may have come in twice
    if run_id and (same := hub.get(session_id, run_id)) is not None:
        return _sse(same.follow())
    _refuse_if_busy(request, session_id)
    return _sse(hub.start(session_id, stream, run_id).follow())


def _refuse_if_busy(request: Request, session_id: str) -> None:
    hub = request.app.state.hub
    if hub.busy(session_id):
        raise HTTPException(status_code=409, detail="The last message is still being answered.")
    if hub.full:
        raise HTTPException(status_code=429, detail="The front desk is very busy right now. Please try again in a moment.")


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
    if body.run_id and (same := request.app.state.hub.get(session_id, body.run_id)) is not None:
        return _sse(same.follow())
    _refuse_if_busy(request, session_id)
    if await runner.pending_confirmation(session_id) is not None:
        raise HTTPException(status_code=409, detail="Please confirm or cancel the pending action first.")
    _note_language(settings, body.room_number, body.message)
    context = _context(request, settings, body.room_number, body.channel, body.message)
    voice = body.voice.model_dump() if body.channel == "voice" and body.voice else None
    stream = runner.stream(body.message, session_id, context, voice=voice)
    if body.continues and not await runner.has_history(session_id):
        stream = _prepend({"type": "context_lost", "session_id": session_id}, stream)
    return _start(request, session_id, stream, body.run_id)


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


def _note_language(settings: Settings, room_number: str | None, message: str) -> None:
    """Later messages of the hotel use the language the guest writes in. "Duschseife" or "OK" says too little: then nothing changes."""
    from app.agent.languages import detect_language
    from app.db.connection import connect
    from app.hotel.proactive import note_language

    if room_number is None or not (language := detect_language(message, default="")):
        return
    try:
        conn = connect(settings.database_path)
        try:
            note_language(conn, room_number, language)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 – a convenience, never a reason to fail the chat
        log.warning("The guest's language could not be stored", exc_info=True)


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
    if body.run_id and (same := request.app.state.hub.get(body.session_id, body.run_id)) is not None:
        return _sse(same.follow())
    _refuse_if_busy(request, body.session_id)
    if (pending := await runner.pending_confirmation(body.session_id)) is None:
        raise HTTPException(status_code=409, detail="There is no pending action in this session.")
    if body.approved and pending.get("allergy") and not body.allergy_ok:  # the dialog stays open
        raise HTTPException(status_code=409, detail={"code": "allergy", "message": "The guest has to confirm the allergy warning separately."})
    context = _context(request, settings, body.room_number, body.channel)
    return _start(request, body.session_id, runner.stream(None, body.session_id, context, resume={"approved": body.approved, "allergy_ok": body.allergy_ok},
                                                          resumed_from=body.trace_id), body.run_id)


class SessionRef(BaseModel):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    room_number: str | None = Field(default=None, pattern=r"^[0-9]{3}$")


def _own_run(request: Request, session_id: str, room_number: str | None, run_id: str | None = None):
    """The session's latest run – only for the room the session belongs to."""
    rooms = request.app.state.session_rooms
    if session_id not in rooms or rooms[session_id] != room_number:
        return None
    return request.app.state.hub.get(session_id, run_id)


@router.get("/chat/sessions/{session_id}/run")
async def follow_run(request: Request, session_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
                     room_number: Annotated[str | None, Query(pattern=r"^[0-9]{3}$")] = None,
                     run_id: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_-]{8,64}$")] = None):
    """The connection was lost or the page reloaded: the same events once more, then the rest as it comes."""
    run = _own_run(request, session_id, room_number, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="There is no recent run in this session.")
    return _sse(run.follow())


@router.post("/chat/warmup", status_code=202)
async def warm_up(request: Request) -> dict:
    """Version 12: the guest opened the chat – load the model now, not after the first question."""
    return {"started": request.app.state.warm_up.start()}


@router.post("/chat/stop")
async def stop_run(body: SessionRef, request: Request, runner: AgentRunner = Depends(get_runner)):
    """The guest pressed "stop". Closing the page does NOT end a run any more."""
    if _own_run(request, body.session_id, body.room_number) is None:
        return {"stopped": False}
    stopped = await request.app.state.hub.stop(body.session_id)
    if stopped:
        await runner.close_stopped(body.session_id)
    return {"stopped": stopped}


@router.delete("/chat/sessions/{session_id}", status_code=204)
async def reset_session(
    request: Request, session_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
):
    """Forget the conversation (short-term memory) of a session – including a pending action, also on disk."""
    await request.app.state.hub.stop(session_id)
    request.app.state.hub.forget(session_id)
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


class TimeTravel(BaseModel):
    point: str = Field(pattern=r"^[a-f0-9-]{5,40}$|^start$")
    question: str | None = Field(default=None, min_length=1, max_length=2000)
    intent: str | None = Field(default=None, max_length=30)
    guide: str | None = Field(default=None, min_length=5, max_length=4000)
    results: dict[Annotated[str, Field(max_length=80)], Annotated[str, Field(max_length=time_travel.MAX_RESULT)]] = Field(default_factory=dict, max_length=8)


TravelId = Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]


@lab_router.get("/traces/{trace_id}/travel")
async def travel_points(trace_id: TravelId, request: Request, store: TraceStore = Depends(get_trace_store)):
    """The saved steps of a run from which it can be continued with a change (Version 12)."""
    trace = get_trace(trace_id, store)
    try:
        return await time_travel.points(request.app.state.runner.workflow, trace, request.app.state.settings.guide_overrides)
    except time_travel.NotPossible as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@lab_router.post("/traces/{trace_id}/travel", response_model=Trace)
async def travel(trace_id: TravelId, body: TimeTravel, request: Request, store: TraceStore = Depends(get_trace_store)):
    state, trace = request.app.state, get_trace(trace_id, store)
    if state.eval_task is not None and not state.eval_task.done():
        raise HTTPException(status_code=409, detail="Gerade läuft eine Messung. Danach geht es wieder.")
    if getattr(state, "travelling", False):
        raise HTTPException(status_code=409, detail="Es läuft schon eine Zeitreise.")
    state.travelling = True
    try:
        return await time_travel.rerun(state.settings, state.runner.workflow, trace, build_context(state, state.settings, trace.room_number, trace.channel),
                                       state.chat_model, state.knowledge if state.settings.rag_enabled else None, body.point,
                                       question=body.question, intent=body.intent, guide=body.guide, results=body.results)
    except time_travel.NotPossible as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    finally:
        state.travelling = False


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
    if isinstance(state.checkpointer, DiskSaver):
        state.checkpointer.clear()
    else:
        state.checkpointer = InMemorySaver()
    state.session_rooms.clear()
    state.runner = build_runner(settings, state.checkpointer, state.traces, state.chat_model, state.knowledge)
    state.agent_mode = body.mode
    return AgentMode(mode=body.mode)
