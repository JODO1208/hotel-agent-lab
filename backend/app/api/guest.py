"""Guest self-service API (Version 10): menu, orders and ratings.

The guest login is simulated (a room number), so like the other demo endpoints these exist only in development –
with a real login the room would come from the session instead of the request body.
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import appointments, clock, dayplan, guest_service, stay
from app.hotel.models import OrderLine, RoomServiceOrder
from app.hotel.repository import MAX_ORDER_LINES, NotFoundError
from app.integrations.http import IntegrationError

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


# --- Version 11: book a room, bill, check-out, appointments, day plan --------------------------------------------

Room = Annotated[str, Query(pattern=r"^[0-9]{3}$")]
Kind = Literal["table", "massage"]
Time = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class BookingBody(BaseModel):
    room_type: str = Field(pattern=r"^[A-Z]{3,12}$")
    check_in: date
    check_out: date
    guests: int = Field(ge=1, le=4)
    first_name: str = Field(min_length=1, max_length=40)
    last_name: str = Field(min_length=1, max_length=40)
    language: str = Field(default="de", pattern=r"^[a-z]{2}$")
    expected_total: float = Field(ge=0, le=1_000_000)


class CheckOutBody(BaseModel):
    room_number: RoomNumber
    expected_total: float = Field(ge=0, le=1_000_000)


class AppointmentBody(BaseModel):
    room_number: RoomNumber
    kind: Kind
    day: date
    time: Time
    people: int = Field(ge=1, le=8)
    note: str | None = Field(default=None, max_length=200)


@lab_router.get("/guest/calendar")
def booking_calendar(conn: Db, start: date | None = None, days: Annotated[int, Query(ge=1, le=62)] = 42):
    first = max(start or clock.now(conn).date(), clock.now(conn).date())
    return {"today": clock.now(conn).date(), "days": stay.calendar(conn, first, days)}


@lab_router.post("/guest/bookings", status_code=201)
def book_room(conn: Db, body: BookingBody):
    b = _run(stay.book_room, conn, body.room_type, body.check_in, body.check_out, body.guests, body.first_name,
             body.last_name, body.language, body.expected_total)
    return {"confirmation_code": b.confirmation_code, "check_in": b.check_in, "check_out": b.check_out,
            "room_type": b.room_type_code, "guests": body.guests, "first_name": b.guest.first_name,
            "last_name": b.guest.last_name, "total": body.expected_total, "simulated": True}


@lab_router.get("/guest/bill")
def bill(conn: Db, room: Room):
    return _run(lambda: stay.bill(conn, guest_service.current_booking(conn, room)))


@lab_router.post("/guest/check-out")
def check_out(conn: Db, body: CheckOutBody):
    return _run(stay.express_checkout, conn, body.room_number, body.expected_total)


@lab_router.get("/guest/appointments/times")
def appointment_times(conn: Db, kind: Kind, day: date, people: Annotated[int, Query(ge=1, le=8)] = 2):
    return {"day": day, "times": _run(appointments.free_times, conn, kind, day, people),
            "price_per_person": appointments.massage_price(conn) if kind == "massage" else 0}


@lab_router.post("/guest/appointments", status_code=201)
def book_appointment(conn: Db, body: AppointmentBody):
    return _run(appointments.book, conn, body.room_number, body.kind, body.day, body.time, body.people, body.note)


@lab_router.delete("/guest/appointments/{appointment_id}", status_code=204)
def cancel_appointment(conn: Db, appointment_id: Annotated[int, Path(ge=1, le=10_000_000)], room: Room):
    _run(appointments.cancel, conn, room, appointment_id)


@lab_router.get("/guest/day-plan")
def day_plan(request: Request, conn: Db, day: date, room: Annotated[str | None, Query(pattern=r"^[0-9]{3}$")] = None,
             variant: Annotated[int, Query(ge=0, le=20)] = 0):
    today = clock.now(conn).date()
    if not 0 <= (day - today).days <= 6:
        raise HTTPException(status_code=422, detail="A plan is possible for today and the next six days")
    forecast, simulated = None, True
    try:
        result = request.app.state.integrations.weather.forecast(today)
        forecast, simulated = next((d for d in result.days if d.date == day), None), result.simulated
    except IntegrationError:
        pass  # the plan works without the weather
    return {**dayplan.build(conn, day, forecast, room, variant), "weather_simulated": simulated,
            "places": dayplan.map_places(conn), "hotel": dayplan.HOTEL_POSITION}
