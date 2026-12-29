"""Demo endpoints for the guest UI: pick a (fictional) in-house guest and show their stay.

There is no real authentication yet – the "logged-in guest" is simulated by a
room number. Anyone who knows a room number could read its overview, so these
endpoints are lab-only (development) like traces and booking lists.
"""

import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel

from app.api.deps import get_db
from app.hotel import appointments, guest_service, proactive
from app.hotel import repository as repo
from app.hotel.models import BookingChange, GuestPreference, RoomServiceOrder, ServiceRequest

lab_router = APIRouter(prefix="/demo", tags=["lab"])
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Room = Annotated[str, Path(pattern=r"^[0-9]{3}$")]


class DemoGuest(BaseModel):
    room_number: str
    first_name: str
    last_name: str
    language: str
    loyalty_tier: str
    check_in: date
    check_out: date


class StayOverview(BaseModel):
    room_number: str
    guest_first_name: str
    guest_last_name: str
    loyalty_tier: str
    room_type: str
    check_in: date
    check_out: date
    nights: int
    breakfast_included: bool
    check_out_time: str
    service_requests: list[ServiceRequest]
    orders: list[RoomServiceOrder]
    booking_changes: list[BookingChange]
    preferences: list[GuestPreference]  # long-term memory, visible to the guest
    appointments: list[dict] = []  # Version 11: tables and massages
    room_type_code: str = ""
    ratings: dict[str, int] = {}  # Version 10.3: 'request:12' → stars the guest already gave


@lab_router.get("/guests", response_model=list[DemoGuest])
def demo_guests(conn: Db):
    return [
        DemoGuest(room_number=b.room_number, first_name=b.guest.first_name, last_name=b.guest.last_name,
                  language=b.guest.language, loyalty_tier=b.guest.loyalty_tier,
                  check_in=b.check_in, check_out=b.check_out)
        for b in sorted(repo.find_bookings(conn, status="checked_in"), key=lambda b: b.room_number)
    ]


@lab_router.get("/rooms/{room_number}/overview", response_model=StayOverview)
def stay_overview(conn: Db, room_number: Room):
    booking = repo.get_current_booking_for_room(conn, room_number)
    if booking is None:
        raise HTTPException(status_code=404, detail="No in-house guest in this room")
    room_type = next(rt for rt in repo.list_room_types(conn) if rt.code == booking.room_type_code)
    return StayOverview(
        room_number=room_number, guest_first_name=booking.guest.first_name,
        guest_last_name=booking.guest.last_name, loyalty_tier=booking.guest.loyalty_tier,
        room_type=room_type.name_en, check_in=booking.check_in, check_out=booking.check_out,
        nights=booking.nights, breakfast_included=booking.breakfast_included,
        check_out_time=booking.late_checkout_until or repo.get_hotel_info(conn).check_out_until,
        service_requests=repo.list_service_requests(conn, booking_id=booking.id),
        orders=repo.list_room_service_orders(conn, booking.id),
        booking_changes=repo.list_booking_changes(conn, booking.id),
        preferences=repo.list_preferences(conn, booking.guest.id),
        appointments=appointments.for_booking(conn, booking.id),
        room_type_code=booking.room_type_code,
        ratings=guest_service.ratings_for_booking(conn, booking.id),
    )


class LanguageBody(BaseModel):
    language: Literal["de", "en", "fr", "es", "it"]


@lab_router.put("/rooms/{room_number}/language", status_code=204)
def guest_language(conn: Db, room_number: Room, body: LanguageBody):
    """Version 12.15: the guest reads the app in this language, so the hotel writes in it, too."""
    proactive.note_language(conn, room_number, body.language)


def _guest_id(conn, room_number: str) -> int:
    booking = repo.get_current_booking_for_room(conn, room_number)
    if booking is None:
        raise HTTPException(status_code=404, detail="No in-house guest in this room")
    return booking.guest.id


@lab_router.get("/rooms/{room_number}/memories", response_model=list[GuestPreference])
def memories(conn: Db, room_number: Room):
    return repo.list_preferences(conn, _guest_id(conn, room_number))


@lab_router.delete("/rooms/{room_number}/memories/{preference_id}", status_code=204)
def forget_one(conn: Db, room_number: Room, preference_id: Annotated[int, Path(ge=1)]):
    if not repo.delete_preference(conn, _guest_id(conn, room_number), preference_id):
        raise HTTPException(status_code=404, detail="Unknown memory")


@lab_router.delete("/rooms/{room_number}/memories", status_code=204)
def forget_all(conn: Db, room_number: Room):
    repo.delete_preferences(conn, _guest_id(conn, room_number))
