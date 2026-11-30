"""Data access for the simulated hotel.

Every function takes an open connection and returns Pydantic models. The agent
tools in the next step will be thin wrappers around these functions – the
business logic (e.g. what "available" means) lives here, not in prompts.
"""

import json
import sqlite3
from datetime import date, datetime

from app.hotel.models import (
    AvailabilityResult,
    Booking,
    ConciergeOffer,
    DailySpecial,
    Facility,
    Guest,
    HotelInfo,
    LocalPlace,
    MenuItem,
    Policy,
    Room,
    RoomType,
    ServiceRequest,
    ServiceRequestCreate,
)

# Bookings in these states block a room for their date range.
ACTIVE_BOOKING_STATES = ("confirmed", "checked_in")


class NotFoundError(LookupError):
    pass


def _row(row: sqlite3.Row, json_fields: tuple[str, ...] = ()) -> dict:
    data = dict(row)
    for field in json_fields:
        data[field] = json.loads(data[field])
    return data


# --- Hotel & policies -------------------------------------------------------

def get_hotel_info(conn: sqlite3.Connection) -> HotelInfo:
    return HotelInfo(**_row(conn.execute("SELECT * FROM hotel WHERE id = 1").fetchone()))


def list_policies(conn: sqlite3.Connection) -> list[Policy]:
    return [Policy(**_row(r)) for r in conn.execute("SELECT * FROM policies ORDER BY key")]


def get_policy(conn: sqlite3.Connection, key: str) -> Policy:
    row = conn.execute("SELECT * FROM policies WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise NotFoundError(f"Unknown policy '{key}'")
    return Policy(**_row(row))


# --- Rooms & availability ---------------------------------------------------

def list_room_types(conn: sqlite3.Connection) -> list[RoomType]:
    rows = conn.execute("SELECT * FROM room_types ORDER BY base_price")
    return [RoomType(**_row(r, ("amenities",))) for r in rows]


def get_room(conn: sqlite3.Connection, number: str) -> Room:
    row = conn.execute("SELECT * FROM rooms WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise NotFoundError(f"Room {number} does not exist")
    return Room(**_row(row))


def list_rooms(conn: sqlite3.Connection) -> list[Room]:
    return [Room(**_row(r)) for r in conn.execute("SELECT * FROM rooms ORDER BY number")]


def check_availability(
    conn: sqlite3.Connection, check_in: date, check_out: date, guests: int = 1
) -> list[AvailabilityResult]:
    """Free rooms per room type for [check_in, check_out).

    Two stays overlap if one starts before the other ends: a guest departing on
    the 5th does not block a guest arriving on the 5th.
    """
    if check_out <= check_in:
        raise ValueError("check_out must be after check_in")
    nights = (check_out - check_in).days
    rows = conn.execute(
        f"""
        SELECT rt.*, COUNT(r.number) AS free
        FROM room_types rt
        LEFT JOIN rooms r
               ON r.room_type_code = rt.code
              AND r.status = 'in_service'
              AND r.number NOT IN (
                    SELECT b.room_number FROM bookings b
                    WHERE b.status IN ({",".join("?" * len(ACTIVE_BOOKING_STATES))})
                      AND b.check_in < ? AND b.check_out > ?
              )
        WHERE rt.max_guests >= ?
        GROUP BY rt.code
        ORDER BY rt.base_price
        """,
        (*ACTIVE_BOOKING_STATES, check_out.isoformat(), check_in.isoformat(), guests),
    ).fetchall()
    results = []
    for r in rows:
        data = _row(r, ("amenities",))
        free = data.pop("free")
        room_type = RoomType(**data)
        results.append(
            AvailabilityResult(
                room_type=room_type,
                available_rooms=free,
                nights=nights,
                total_price=round(room_type.base_price * nights, 2),
            )
        )
    return results


# --- Bookings ---------------------------------------------------------------

_BOOKING_SELECT = """
    SELECT b.*, r.room_type_code,
           g.id AS g_id, g.first_name, g.last_name, g.email, g.language, g.loyalty_tier
    FROM bookings b
    JOIN guests g ON g.id = b.guest_id
    JOIN rooms r ON r.number = b.room_number
"""


def _booking(row: sqlite3.Row) -> Booking:
    d = dict(row)
    guest = Guest(
        id=d["g_id"], first_name=d["first_name"], last_name=d["last_name"],
        email=d["email"], language=d["language"], loyalty_tier=d["loyalty_tier"],
    )
    check_in, check_out = date.fromisoformat(d["check_in"]), date.fromisoformat(d["check_out"])
    return Booking(
        id=d["id"], confirmation_code=d["confirmation_code"], guest=guest,
        room_number=d["room_number"], room_type_code=d["room_type_code"],
        check_in=check_in, check_out=check_out, nights=(check_out - check_in).days,
        adults=d["adults"], children=d["children"], status=d["status"],
        rate_per_night=d["rate_per_night"], breakfast_included=bool(d["breakfast_included"]),
        late_checkout_until=d["late_checkout_until"], notes=d["notes"],
    )


def get_booking_by_code(conn: sqlite3.Connection, code: str) -> Booking:
    row = conn.execute(
        _BOOKING_SELECT + " WHERE b.confirmation_code = ?", (code.strip().upper(),)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"No booking with confirmation code {code}")
    return _booking(row)


def find_bookings(
    conn: sqlite3.Connection,
    last_name: str | None = None,
    room_number: str | None = None,
    status: str | None = None,
) -> list[Booking]:
    clauses, params = [], []
    if last_name:
        clauses.append("g.last_name LIKE ? COLLATE NOCASE")
        params.append(last_name.strip())
    if room_number:
        clauses.append("b.room_number = ?")
        params.append(room_number.strip())
    if status:
        clauses.append("b.status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(_BOOKING_SELECT + where + " ORDER BY b.check_in", params)
    return [_booking(r) for r in rows]


def get_current_booking_for_room(conn: sqlite3.Connection, room_number: str) -> Booking | None:
    row = conn.execute(
        _BOOKING_SELECT + " WHERE b.room_number = ? AND b.status = 'checked_in'", (room_number,)
    ).fetchone()
    return _booking(row) if row else None


# --- Facilities & dining ----------------------------------------------------

def list_facilities(conn: sqlite3.Connection) -> list[Facility]:
    rows = conn.execute("SELECT * FROM facilities ORDER BY name")
    return [Facility(**_row(r, ("opening_hours",))) for r in rows]


def search_menu(
    conn: sqlite3.Connection,
    query: str | None = None,
    category: str | None = None,
    room_service_only: bool = False,
    exclude_allergens: list[str] | None = None,
    tags: list[str] | None = None,
) -> list[MenuItem]:
    """Filter the menu. Allergen/tag filtering happens in Python on the stored JSON lists."""
    clauses, params = ["available = 1"], []
    if query:
        clauses.append("(name_de LIKE ? OR name_en LIKE ? OR description_de LIKE ? OR description_en LIKE ?)")
        params.extend([f"%{query}%"] * 4)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if room_service_only:
        clauses.append("room_service = 1")
    rows = conn.execute(f"SELECT * FROM menu_items WHERE {' AND '.join(clauses)} ORDER BY id", params)
    items = [MenuItem(**_row(r, ("allergens", "tags"))) for r in rows]
    if exclude_allergens:
        excluded = {a.lower() for a in exclude_allergens}
        items = [i for i in items if not excluded & set(i.allergens)]
    if tags:
        wanted = {t.lower() for t in tags}
        items = [i for i in items if wanted <= set(i.tags)]
    return items


def get_daily_specials(conn: sqlite3.Connection, day: date) -> list[DailySpecial]:
    rows = conn.execute("SELECT * FROM daily_specials WHERE date = ? ORDER BY meal", (day.isoformat(),))
    return [DailySpecial(**_row(r, ("allergens",))) for r in rows]


# --- Service requests -------------------------------------------------------

def list_service_requests(
    conn: sqlite3.Connection, room_number: str | None = None, open_only: bool = False
) -> list[ServiceRequest]:
    clauses, params = [], []
    if room_number:
        clauses.append("room_number = ?")
        params.append(room_number)
    if open_only:
        clauses.append("status IN ('open', 'in_progress')")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM service_requests{where} ORDER BY created_at DESC", params)
    return [ServiceRequest(**_row(r)) for r in rows]


def create_service_request(conn: sqlite3.Connection, req: ServiceRequestCreate) -> ServiceRequest:
    """Create a (simulated) ticket for a hotel department."""
    get_room(conn, req.room_number)  # raises NotFoundError for unknown rooms
    now = datetime.now().isoformat(timespec="seconds")
    cur = conn.execute(
        "INSERT INTO service_requests (booking_id, room_number, department, category, description, priority, "
        "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)",
        (req.booking_id, req.room_number, req.department, req.category, req.description, req.priority, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM service_requests WHERE id = ?", (cur.lastrowid,)).fetchone()
    return ServiceRequest(**_row(row))


# --- Concierge --------------------------------------------------------------

def list_concierge_offers(conn: sqlite3.Connection, category: str | None = None) -> list[ConciergeOffer]:
    sql, params = "SELECT * FROM concierge_offers", []
    if category:
        sql += " WHERE category = ?"
        params.append(category)
    return [ConciergeOffer(**_row(r)) for r in conn.execute(sql + " ORDER BY id", params)]


def list_local_places(
    conn: sqlite3.Connection, category: str | None = None, cuisine: str | None = None
) -> list[LocalPlace]:
    clauses, params = [], []
    if category:
        clauses.append("category = ?")
        params.append(category)
    if cuisine:
        clauses.append("cuisine = ? COLLATE NOCASE")
        params.append(cuisine)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM local_places{where} ORDER BY distance_km", params)
    return [LocalPlace(**_row(r)) for r in rows]
