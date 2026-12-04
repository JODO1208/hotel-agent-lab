"""Read-only REST endpoints to inspect the simulated hotel.

The guest never calls these directly – the agent will use the repository via
tools. The endpoints exist so the AI Lab (and you) can look at the same data
the agent sees.
"""

import sqlite3
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_db
from app.hotel import repository as repo
from app.hotel.models import (
    AvailabilityResult,
    Booking,
    ConciergeOffer,
    DailySpecial,
    Facility,
    HotelInfo,
    LocalPlace,
    MenuItem,
    Policy,
    Room,
    RoomType,
    ServiceRequest,
)

router = APIRouter(tags=["hotel"])
# Lab-only: lists all (fictional) guest data. Not mounted in production (see Settings.lab_enabled).
lab_router = APIRouter(tags=["lab"])
Db = Annotated[sqlite3.Connection, Depends(get_db)]


@router.get("/hotel", response_model=HotelInfo)
def hotel_info(conn: Db):
    return repo.get_hotel_info(conn)


@router.get("/policies", response_model=list[Policy])
def policies(conn: Db):
    return repo.list_policies(conn)


@router.get("/room-types", response_model=list[RoomType])
def room_types(conn: Db):
    return repo.list_room_types(conn)


@lab_router.get("/rooms", response_model=list[Room])
def rooms(conn: Db):
    return repo.list_rooms(conn)


@router.get("/availability", response_model=list[AvailabilityResult])
def availability(conn: Db, check_in: date, check_out: date, guests: Annotated[int, Query(ge=1, le=6)] = 1):
    try:
        return repo.check_availability(conn, check_in, check_out, guests)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@lab_router.get("/bookings", response_model=list[Booking])
def bookings(conn: Db, last_name: str | None = None, room_number: str | None = None, status: str | None = None):
    return repo.find_bookings(conn, last_name=last_name, room_number=room_number, status=status)


@lab_router.get("/bookings/{code}", response_model=Booking)
def booking(conn: Db, code: str):
    try:
        return repo.get_booking_by_code(conn, code)
    except repo.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/facilities", response_model=list[Facility])
def facilities(conn: Db):
    return repo.list_facilities(conn)


@router.get("/menu", response_model=list[MenuItem])
def menu(
    conn: Db,
    q: str | None = None,
    category: str | None = None,
    room_service_only: bool = False,
    exclude_allergens: Annotated[list[str] | None, Query()] = None,
    tags: Annotated[list[str] | None, Query()] = None,
):
    return repo.search_menu(conn, q, category, room_service_only, exclude_allergens, tags)


@router.get("/specials", response_model=list[DailySpecial])
def specials(conn: Db, day: date | None = None):
    from app.hotel.simulation import current_date

    return repo.get_daily_specials(conn, day or current_date(conn))


@lab_router.get("/service-requests", response_model=list[ServiceRequest])
def service_requests(conn: Db, room_number: str | None = None, open_only: bool = False):
    return repo.list_service_requests(conn, room_number, open_only)


@router.get("/concierge/offers", response_model=list[ConciergeOffer])
def concierge_offers(conn: Db, category: str | None = None):
    return repo.list_concierge_offers(conn, category)


@router.get("/concierge/places", response_model=list[LocalPlace])
def local_places(conn: Db, category: str | None = None, cuisine: str | None = None):
    return repo.list_local_places(conn, category, cuisine)
