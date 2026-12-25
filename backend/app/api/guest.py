"""Guest self-service API (Version 10): menu, orders and ratings.

The guest login is simulated (a room number), so like the other demo endpoints these exist only in development –
with a real login the room would come from the session instead of the request body.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import guest_service
from app.hotel.models import OrderLine, RoomServiceOrder
from app.hotel.repository import MAX_ORDER_LINES, NotFoundError

lab_router = APIRouter(tags=["lab"])
RoomNumber = Annotated[str, Field(pattern=r"^[0-9]{3}$")]
Comment = Annotated[str | None, Field(max_length=guest_service.MAX_COMMENT)]


class OrderBody(BaseModel):
    room_number: RoomNumber
    items: list[OrderLine] = Field(min_length=1, max_length=MAX_ORDER_LINES)
    special_requests: str | None = Field(default=None, max_length=300)
    expected_total: float = Field(ge=0, le=100_000)


class ServiceRating(BaseModel):
    room_number: RoomNumber
    kind: Literal["request", "order"]
    ref: int = Field(ge=1, le=10_000_000)
    score: int = Field(ge=1, le=5)
    comment: Comment = None


class AnswerRating(BaseModel):
    room_number: RoomNumber | None = None
    trace_id: str = Field(pattern=r"^[a-f0-9]{12}$")
    helpful: bool
    comment: Comment = None


def _run(action, *args):
    try:
        return action(*args)
    except guest_service.ServiceError as exc:
        raise HTTPException(status_code=409, detail={"code": exc.code, "message": str(exc)}) from None
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.get("/guest/menu")
def menu(conn: Db):
    return guest_service.menu(conn)


@lab_router.post("/guest/orders", response_model=RoomServiceOrder, status_code=201)
def order(conn: Db, body: OrderBody):
    return _run(guest_service.place_order, conn, body.room_number, body.items, body.special_requests,
                body.expected_total)


@lab_router.put("/guest/ratings/service")
def rate_service(conn: Db, body: ServiceRating):
    return _run(guest_service.rate_service, conn, body.room_number, body.kind, body.ref, body.score, body.comment)


@lab_router.put("/guest/ratings/answer")
def rate_answer(request: Request, conn: Db, body: AnswerRating):
    trace = request.app.state.traces.get(body.trace_id)
    return _run(guest_service.rate_answer, conn, trace, body.room_number, body.helpful, body.comment)


@lab_router.get("/lab/ratings")
def ratings(conn: Db):
    """Both kinds for the team report (stars) and the AI Lab (thumbs)."""
    return {"service": guest_service.service_summary(conn), "answers": guest_service.answer_summary(conn)}
