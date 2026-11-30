"""Chat and trace endpoints.

POST /api/chat streams Server-Sent Events (SSE): one `data: {...}` line per
event (run_started, model_start, token, model_end, tool_start, tool_end,
final, error). The frontend renders tokens for the guest and the other
events for the trace view.
"""

import json
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.context import GuestContext
from app.agent.runner import AgentRunner
from app.agent.trace import Trace, TraceStore
from app.config import Settings, get_settings

router = APIRouter(tags=["agent"])
# Lab-only: traces contain full tool inputs/outputs. Not mounted in production.
lab_router = APIRouter(tags=["lab"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    room_number: str | None = Field(default=None, pattern=r"^[0-9]{3}$", description="Simulated logged-in guest room")


def get_runner(request: Request) -> AgentRunner:
    return request.app.state.runner


def get_trace_store(request: Request) -> TraceStore:
    return request.app.state.traces


def hotel_today(settings: Settings) -> date:
    return date.fromisoformat(settings.hotel_today) if settings.hotel_today else date.today()


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    runner: AgentRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    session_id = body.session_id or uuid.uuid4().hex
    context = GuestContext(
        db_path=str(settings.database_path), today=hotel_today(settings), room_number=body.room_number,
        knowledge=request.app.state.knowledge, rag_top_k=settings.rag_top_k, rag_min_score=settings.rag_min_score,
    )

    async def events():
        async for event in runner.stream(body.message, session_id, context):
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.delete("/chat/sessions/{session_id}", status_code=204)
async def reset_session(
    request: Request, session_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
):
    """Forget the conversation (short-term memory) of a session."""
    await request.app.state.checkpointer.adelete_thread(session_id)


@lab_router.get("/traces", response_model=list[Trace])
def list_traces(session_id: str | None = None, limit: int = 50, store: TraceStore = Depends(get_trace_store)):
    return store.list(session_id, min(limit, 200))


@lab_router.get("/traces/{trace_id}", response_model=Trace)
def get_trace(trace_id: str, store: TraceStore = Depends(get_trace_store)):
    trace = store.get(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace
