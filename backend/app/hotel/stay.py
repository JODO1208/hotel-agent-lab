"""Booking a room, the running bill and express check-out (Version 11).

Learning notes
- The bill is never stored while the guest stays: it is CALCULATED from what really happened (nights, orders,
  appointments, late check-out). A stored running total could drift away from its parts. Only at check-out it is
  frozen as an invoice, because an invoice must not change afterwards.
- As with room service (10.2), the browser sends the total the guest has seen only so the server can compare it.
- Booking a room is the one action a visitor without a stay can do. It asks for nothing but a name: no e-mail, no
  phone, no card. What the app does not collect, it cannot lose.
"""

import json
import re
import secrets
import sqlite3
from datetime import date, time, timedelta

from app.hotel import changes, clock
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, current_booking
from app.hotel.models import Booking

MAX_NIGHTS = 21
MAX_DAYS_AHEAD = 365
_NAME = re.compile(r"^[^\W\d_](?:[^\W\d_]|[ '’.-]){0,39}$")
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I – read out on the phone


# --- Booking ---------------------------------------------------------------------------------------------------

def quote_room(conn: sqlite3.Connection, room_type: str, check_in: date, check_out: date, guests: int) -> dict:
    """Price of a stay, or a ServiceError that says why it is not possible."""
    today = clock.now(conn).date()
    nights = (check_out - check_in).days
    if check_in < today:
        raise ServiceError("past", "The arrival date lies in the past")
    if (check_in - today).days > MAX_DAYS_AHEAD:
        raise ServiceError("too_far", "Bookings are possible up to one year ahead")
    if not 1 <= nights <= MAX_NIGHTS:
        raise ServiceError("nights", f"A stay has 1 to {MAX_NIGHTS} nights")
    if not 1 <= guests <= 4:
        raise ServiceError("guests", "A room takes 1 to 4 guests")
    match = next((r for r in repo.check_availability(conn, check_in, check_out, guests)
                  if r.room_type.code == room_type), None)
    if match is None:
        raise ServiceError("guests", "This room type does not exist or is too small for the number of guests")
    if match.available_rooms < 1:
        raise ServiceError("sold_out", "This room type is fully booked for these dates")
    return {"room_type": match.room_type, "nights": nights, "rate": match.price_per_night, "nightly": match.nightly,
            "total": match.total_price, "available": match.available_rooms}


def clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not _NAME.match(value):
        raise ServiceError("name", "Please give a name with letters only (at most 40)")
    return value


def book_room(conn: sqlite3.Connection, room_type: str, check_in: date, check_out: date, guests: int,
              first_name: str, last_name: str, language: str, expected_total: float) -> Booking:
    first, last = clean_name(first_name), clean_name(last_name)
    conn.execute("BEGIN IMMEDIATE")  # two visitors must not get the last room at the same moment
    try:
        quote = quote_room(conn, room_type, check_in, check_out, guests)
        if abs(quote["total"] - expected_total) > 0.005:
            raise ServiceError("price_changed", "The price has changed – please check it again")
        room = conn.execute("""
            SELECT number FROM rooms WHERE room_type_code = ? AND status = 'in_service' AND number NOT IN (
                SELECT room_number FROM bookings WHERE status IN ('confirmed', 'checked_in')
                AND check_in < ? AND check_out > ?)
            ORDER BY CASE cleaning_status WHEN 'inspected' THEN 0 WHEN 'clean' THEN 1 ELSE 2 END, number LIMIT 1""",
                            (room_type, check_out.isoformat(), check_in.isoformat())).fetchone()["number"]
        code = "WEB-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
        guest_id = conn.execute(
            "INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) VALUES (?, ?, ?, ?, 'none')",
            (first, last, f"{code.lower()}@example.com", "de" if language == "de" else "en")).lastrowid
        now = clock.now(conn)
        # booked for tonight: an hour for the online check-in, then the guest is in the lobby (Version 12; before: at once)
        soon = now + timedelta(hours=1)
        arrival = None if check_in != now.date() or now.time() < time(14) else f"{soon:%H:%M}" if soon.date() == now.date() else "23:59"
        conn.execute(
            "INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, children, "
            "status, rate_per_night, breakfast_included, notes, arrival_time) "
            "VALUES (?, ?, ?, ?, ?, ?, 0, 'confirmed', ?, 0, 'Online gebucht', ?)",
            (code, guest_id, room, check_in.isoformat(), check_out.isoformat(), guests, quote["rate"], arrival))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    changes.bump()
    return repo.get_booking_by_code(conn, code)


# --- Bill ------------------------------------------------------------------------------------------------------

def _line(kind: str, amount: float, **data) -> dict:
    return {"kind": kind, "amount": round(amount, 2), **data}


def bill(conn: sqlite3.Connection, booking: Booking) -> dict:
    """Everything on the room so far. `kind` + data instead of ready-made text: the guest UI translates."""
    lines = [_line("nights", booking.nights * booking.rate_per_night, count=booking.nights,
                   unit_price=booking.rate_per_night, day=booking.check_in.isoformat())]
    tax = float(repo.get_policy(conn, "city_tax_percent").value)
    lines.append(_line("city_tax", booking.nights * booking.rate_per_night * tax / 100, percent=tax))
    if early := conn.execute("SELECT early_fee FROM bookings WHERE id = ?", (booking.id,)).fetchone()[0]:
        lines.append(_line("early_checkin", early, day=booking.check_in.isoformat()))
    for r in conn.execute("SELECT * FROM booking_changes WHERE booking_id = ? AND change = 'late_checkout' "
                          "ORDER BY id DESC LIMIT 1", (booking.id,)):  # an extension is already in the nights
        if r["amount"]:
            lines.append(_line("late_checkout", r["amount"], until=json.loads(r["details"]).get("until"),
                               day=booking.check_out.isoformat()))
    for o in conn.execute("SELECT id, total, created_at FROM room_service_orders WHERE booking_id = ? "
                          "AND status != 'cancelled' ORDER BY created_at", (booking.id,)):
        items = [dict(i) for i in conn.execute(
            "SELECT i.quantity, m.name_de, m.name_en FROM room_service_order_items i "
            "JOIN menu_items m ON m.id = i.menu_item_id WHERE i.order_id = ?", (o["id"],))]
        lines.append(_line("room_service", o["total"], day=o["created_at"][:10], items=items))
    for a in conn.execute("SELECT * FROM appointments WHERE booking_id = ? AND status = 'booked' AND price > 0 "
                          "ORDER BY day, time", (booking.id,)):
        lines.append(_line("massage", a["price"], day=a["day"], time=a["time"], people=a["people"]))
    from app.hotel import satisfaction

    lines += [_line("goodwill", -c["cost"], day=c["created_at"][:10]) for c in satisfaction.credits(conn, booking.id)]
    return {"confirmation_code": booking.confirmation_code, "room_number": booking.room_number,
            "check_in": booking.check_in, "check_out": booking.check_out, "lines": lines,
            "breakfast_included": booking.breakfast_included,
            "total": round(sum(line["amount"] for line in lines), 2),
            "can_check_out": clock.now(conn).date() >= booking.check_out, "simulated": True}


# --- Check-out -------------------------------------------------------------------------------------------------

def leave(conn: sqlite3.Connection, booking_id: int, room: str) -> None:
    """The guest is gone: freeze the bill, close their requests and appointments, the room needs cleaning.
    Used by express check-out and by the 11:00 departures; the caller commits and orders the cleaning."""
    row = conn.execute("SELECT confirmation_code FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    final = bill(conn, repo.get_booking_by_code(conn, row[0]))
    now = clock.iso(conn)
    conn.execute("INSERT OR IGNORE INTO invoices (booking_id, created_at, total, lines) VALUES (?, ?, ?, ?)",
                 (booking_id, now, final["total"], json.dumps(final["lines"], ensure_ascii=False)))
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE id = ?", (booking_id,))
    conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = ?", (room,))
    # Requests of a guest who left are closed – nobody should knock on an empty room
    conn.execute("UPDATE service_requests SET status = 'cancelled', updated_at = ? WHERE booking_id = ? "
                 "AND status IN ('open', 'in_progress')", (now, booking_id))


def express_checkout(conn: sqlite3.Connection, room_number: str, expected_total: float) -> dict:
    from app.hotel.simulation import order_departure_cleaning

    booking = current_booking(conn, room_number)
    current = bill(conn, booking)
    if not current["can_check_out"]:
        raise ServiceError("too_early", "Express check-out opens on the day of departure")
    if abs(current["total"] - expected_total) > 0.005:
        raise ServiceError("price_changed", "The bill has changed – please check it again")
    leave(conn, booking.id, room_number)
    conn.commit()
    order_departure_cleaning(conn, room_number, f"{booking.guest.first_name} {booking.guest.last_name}")
    changes.bump()
    return {**current, "checked_out_at": clock.iso(conn)}


def calendar(conn: sqlite3.Connection, start: date, days: int) -> list[dict]:
    """Free rooms per night and the cheapest price – for the booking calendar."""
    total = conn.execute("SELECT COUNT(*) FROM rooms WHERE status = 'in_service'").fetchone()[0]
    out = []
    for i in range(days):
        day = start + timedelta(days=i)
        free = [r for r in repo.check_availability(conn, day, day + timedelta(days=1), 1) if r.available_rooms]
        out.append({"day": day, "free": sum(r.available_rooms for r in free), "total": total,
                    "from_price": min((r.price_per_night for r in free), default=None)})
    return out
