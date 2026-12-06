"""AI Lab: routing feedback from the team view (Version 6.2). Lab-only – contains guests' messages."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request

from app.api.hotel import Db
from app.evals import feedback

lab_router = APIRouter(tags=["lab"])


@lab_router.get("/lab/feedback")
def routing_feedback(request: Request, conn: Db):
    return feedback.summary(conn, request.app.state.settings.eval_dir)


@lab_router.post("/lab/feedback/{request_id}/case")
def add_case(request: Request, conn: Db, request_id: Annotated[int, Path(ge=1, le=10_000_000)]):
    try:
        return feedback.add_case(conn, request.app.state.settings.eval_dir, request_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.get("/lab/analytics")
def analytics(conn: Db, days: Annotated[int, Query(ge=1, le=90)] = 14):
    """Version 7.5: staff ranking, model speed, routing quality and improvement potential over several days."""
    from app.hotel import analytics as a

    return a.build(conn, days)
