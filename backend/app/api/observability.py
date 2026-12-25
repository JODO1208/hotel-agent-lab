"""AI Lab: stored runs, warnings and export (Version 11). Lab-only – runs contain what guests wrote."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app import observability

lab_router = APIRouter(prefix="/lab/observability", tags=["lab"])


def _store(request: Request) -> observability.PersistentTraceStore:
    store = request.app.state.traces
    if not isinstance(store, observability.PersistentTraceStore):
        raise HTTPException(status_code=404, detail="Runs are not stored (TRACE_RETENTION_DAYS=0)")
    return store


@lab_router.get("")
def report(request: Request, days: Annotated[int, Query(ge=2, le=90)] = 14):
    return observability.report(_store(request), days)


@lab_router.get("/otel")
def export(request: Request, hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24, content: bool = False):
    """OTLP/JSON. Without `content` the file holds times, tokens and names of steps – not what guests wrote."""
    data = observability.to_otlp(_store(request), datetime.now(timezone.utc) - timedelta(hours=hours), content, request.app.version)
    return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="hotel-agent-traces.otlp.json"'})


@lab_router.delete("")
def delete_all(request: Request):
    return {"deleted": _store(request).clear()}
