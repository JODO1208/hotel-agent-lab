"""Guest self-service API (Version 10): menu, orders and ratings.

The guest login is simulated (a room number), so like the other demo endpoints these exist only in development –
with a real login the room would come from the session instead of the request body.
"""

import sqlite3
import time as timer
from collections import defaultdict, deque
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.api.hotel import Db
from app.hotel import allergies, appointments, clock, dayplan, guest_service, journey, kitchen, room_control, stay, take_back
from app.hotel import repository as repo
from app.hotel.models import OrderLine, RoomServiceOrder, ServiceRequest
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
    # Version 16: an allergy named in this guest's chat counts here, too. `allergy_ok` is the separate yes to the warning.
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    allergy_ok: bool = False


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
    except guest_service.AllergyError as exc:
        raise HTTPException(status_code=409, detail={"code": exc.code, "message": str(exc), "allergy": exc.warning.model_dump()}) from None
    except guest_service.ServiceError as exc:
        raise HTTPException(status_code=409, detail={"code": exc.code, "message": str(exc)}) from None
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.get("/guest/menu")
def menu(conn: Db):
    return guest_service.menu(conn)


async def _said_in_chat(request: Request, body: OrderBody) -> list[str]:
    """The guest's own messages – only if the conversation belongs to the room that orders."""
    if body.session_id is None or request.app.state.session_rooms.get(body.session_id) != body.room_number:
        return []
    return await request.app.state.runner.guest_messages(body.session_id)


SaidInChat = Annotated[list[str], Depends(_said_in_chat)]


def _allergies(conn: sqlite3.Connection, room: str, said: list[str]) -> allergies.Known:
    booking = repo.get_current_booking_for_room(conn, room)
    return allergies.known(conn, booking.guest.id if booking else None, said)


@lab_router.get("/guest/orders/wait")
def order_wait(conn: Db, items: Annotated[str, Query(pattern=r"^\d{1,6}:\d{1,2}(,\d{1,6}:\d{1,2}){0,19}$")], order: Annotated[int | None, Query(ge=1, le=10_000_000)] = None):
    """Version 17: how long these dishes would take right now (`12:2,5:1` = dish:portions). `order`: this order would be replaced."""
    wanted = dict(pair.split(":") for pair in items.split(","))
    found = {r[0]: r[1] for r in conn.execute(f"SELECT id, category FROM menu_items WHERE id IN ({','.join('?' * len(wanted))})", [int(k) for k in wanted])}
    minutes = kitchen.estimate(conn, [(found[int(k)], int(n)) for k, n in wanted.items() if int(k) in found], order) if found else None
    return {"wait_minutes": kitchen.as_range(minutes * kitchen.pace(conn)) if minutes is not None else None}


@lab_router.post("/guest/orders", response_model=RoomServiceOrder, status_code=201)
def order(conn: Db, body: OrderBody, said: SaidInChat):
    return _run(guest_service.place_order, conn, body.room_number, body.items, body.special_requests,
                body.expected_total, _allergies(conn, body.room_number, said), body.allergy_ok)


Id = Annotated[int, Path(ge=1, le=10_000_000)]


class StillThereBody(BaseModel):
    room_number: RoomNumber
    comment: Comment = None


@lab_router.put("/guest/orders/{order_id}", response_model=RoomServiceOrder)
def change_order(conn: Db, order_id: Id, body: OrderBody, said: SaidInChat):
    """Version 13: until the kitchen starts."""
    return _run(take_back.change_order, conn, body.room_number, order_id, body.items, body.special_requests, body.expected_total,
                _allergies(conn, body.room_number, said), body.allergy_ok)


@lab_router.delete("/guest/orders/{order_id}", response_model=RoomServiceOrder)
def cancel_order(conn: Db, order_id: Id, room: Annotated[str, Query(pattern=r"^[0-9]{3}$")]):
    return _run(take_back.cancel_order, conn, room, order_id)


@lab_router.delete("/guest/requests/{request_id}", response_model=ServiceRequest)
def cancel_request(conn: Db, request_id: Id, room: Annotated[str, Query(pattern=r"^[0-9]{3}$")]):
    return _run(take_back.cancel_request, conn, room, request_id)


@lab_router.post("/guest/requests/{request_id}/still-there", response_model=ServiceRequest)
def still_there(conn: Db, request_id: Id, body: StillThereBody):
    return _run(take_back.still_there, conn, body.room_number, request_id, body.comment)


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


# --- Version 12: the room itself – light, temperature, curtains, door sign, key -----------------------------------------

class RoomBody(BaseModel):
    room_number: RoomNumber
    scene: Literal["bright", "cosy", "reading", "movie", "night", "off", "morning"] | None = None
    ceiling: int | None = Field(default=None, ge=0, le=100)
    bedside: int | None = Field(default=None, ge=0, le=100)
    curtain: int | None = Field(default=None, ge=0, le=100)
    target_temp: float | None = Field(default=None, ge=10, le=35)
    door_sign: Literal["none", "dnd", "clean"] | None = None


class DoorBody(BaseModel):
    room_number: RoomNumber


@lab_router.get("/guest/room")
def room_state(conn: Db, room: Room):
    _run(guest_service.current_booking, conn, room)
    return {**room_control.state(conn, room), "key": room_control.key(conn, room), "now": clock.iso(conn)}


@lab_router.put("/guest/room")
def change_room(conn: Db, body: RoomBody):
    changes = body.model_dump(exclude={"room_number"}, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Nothing to change")
    return {**_run(lambda: room_control.change(conn, body.room_number, **changes)), "now": clock.iso(conn)}


@lab_router.post("/guest/room/open")
def open_door(conn: Db, body: DoorBody):
    """The digital key. A button only – the agent has no tool for this (see room_control.py)."""
    return _run(room_control.open_door, conn, body.room_number)


# --- Version 12: the journey – online check-in, arrival, welcome, look back ---------------------------------------------
# The booking code and the last name open a booking. They come in the body, never in the address: addresses end up in logs.

MAX_WRONG, WRONG_SECONDS = 10, 300


class Trip(BaseModel):
    code: str = Field(pattern=r"^\s*[A-Za-z0-9-]{5,14}\s*$")
    last_name: str = Field(min_length=1, max_length=40)


class OnlineCheckIn(Trip):
    room: RoomNumber
    arrival: Time
    wishes: list[Literal["baby_cot", "allergy_pillow", "extra_blanket", "kettle"]] = Field(default=[], max_length=4)


class Arrival(Trip):
    accept_fee: float = Field(default=0, ge=0, le=1000)


class StayRating(Trip):
    score: int = Field(ge=1, le=5)


def _trip(request: Request, action):
    """Run `action`, and slow down whoever keeps guessing codes."""
    state = request.app.state
    if not hasattr(state, "wrong_codes"):
        state.wrong_codes = defaultdict(deque)
    who = request.client.host if request.client else "?"
    wrong, now = state.wrong_codes[who], timer.monotonic()
    while wrong and now - wrong[0] > WRONG_SECONDS:
        wrong.popleft()
    if len(wrong) >= MAX_WRONG:
        raise HTTPException(status_code=429, detail={"code": "slow_down", "message": "Too many attempts, please wait a few minutes"})
    try:
        return action()
    except guest_service.ServiceError as exc:
        if exc.code == "no_booking":
            wrong.append(now)
        raise HTTPException(status_code=409, detail={"code": exc.code, "message": str(exc)}) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@lab_router.post("/guest/trip")
def trip(request: Request, conn: Db, body: Trip):
    def look():
        booking = journey.find(conn, body.code, body.last_name)
        data = journey.overview(conn, booking)
        return {**data, "rooms": journey.floor_plan(conn, booking) if data["phase"] in ("checkin", "ready") else [],
                "look_back": journey.look_back(conn, booking) if data["phase"] == "left" else None}

    return _trip(request, look)


@lab_router.post("/guest/trip/check-in")
def online_check_in(request: Request, conn: Db, body: OnlineCheckIn):
    return _trip(request, lambda: journey.check_in_online(conn, body.code, body.last_name, body.room, body.arrival, body.wishes))


@lab_router.post("/guest/trip/arrive")
def arrive(request: Request, conn: Db, body: Arrival):
    return _trip(request, lambda: journey.arrive(conn, body.code, body.last_name, body.accept_fee))


@lab_router.put("/guest/trip/rating", status_code=204)
def rate_stay(request: Request, conn: Db, body: StayRating):
    _trip(request, lambda: journey.rate_stay(conn, journey.find(conn, body.code, body.last_name), body.score))


@lab_router.get("/guest/welcome")
def welcome(conn: Db, room: Room):
    """null when the guest has been here for a while."""
    return _run(lambda: journey.welcome(conn, guest_service.current_booking(conn, room)))
