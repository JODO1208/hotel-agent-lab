"""The guest's journey from A to Z (Version 12): online check-in with a room of one's choice, arrival, welcome, look back.

Learning notes
- Who is this? A visitor has no account. The booking code TOGETHER with the last name opens the booking – and both answers "wrong code" and
  "wrong name" sound the same, otherwise the app would tell a stranger which codes exist. The API counts failed attempts (guest.py).
- Choosing a room is a race: two guests may look at the same plan. The plan is only a picture; whether the room is still free is decided
  once more in the database, inside a transaction.
- The wishes come from a fixed list. A free text field would be one more place for personal data, and for instructions to a language model.
- The look back only repeats what really happened (orders, appointments, requests). It is computed, no model writes it: a kind sentence
  about a massage that never took place would spoil the last impression.
"""

import json
import random
import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta

from app.hotel import changes, clock
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError
from app.hotel.models import Booking, ServiceRequestCreate

OPENS_DAYS_BEFORE = 3
WISHES = {"baby_cot": "Babybett", "allergy_pillow": "Allergiker-Kissen", "extra_blanket": "zusätzliche Decke", "kettle": "Wasserkocher"}
ARRIVALS = [f"{h:02d}:{m:02d}" for h in range(12, 24) for m in (0, 30)]
WELCOME_HOURS = 16
READY = ("clean", "inspected")


def find(conn: sqlite3.Connection, code: str, last_name: str) -> Booking:
    try:
        booking = repo.get_booking_by_code(conn, code)
    except repo.NotFoundError:
        booking = None
    if booking is None or booking.status == "cancelled" or booking.guest.last_name.casefold() != " ".join(last_name.split()).casefold():
        raise ServiceError("no_booking", "No booking with this code and name")
    return booking


def _extra(conn: sqlite3.Connection, booking_id: int) -> sqlite3.Row:
    return conn.execute("SELECT online_checkin_at, arrival_time, wishes, early_fee, arrived_at, checked_in_at FROM bookings WHERE id = ?", (booking_id,)).fetchone()


def _room_ready(conn: sqlite3.Connection, room: str) -> bool:
    return (repo.get_current_booking_for_room(conn, room) is None
            and conn.execute("SELECT cleaning_status FROM rooms WHERE number = ?", (room,)).fetchone()[0] in READY)


def early_check_in(conn: sqlite3.Connection, booking: Booking) -> dict | None:
    """Arriving now: None = normal, otherwise what coming early means."""
    now, regular = clock.now(conn), time.fromisoformat(repo.get_policy(conn, "check_in_from").value)
    if now.date() != booking.check_in or now.time() >= regular:
        return None
    earliest = time.fromisoformat(repo.get_policy(conn, "early_check_in_earliest").value)
    return {"possible": now.time() >= earliest and _room_ready(conn, booking.room_number), "from": f"{earliest:%H:%M}", "regular": f"{regular:%H:%M}",
            "fee": float(repo.get_policy(conn, "early_check_in_fee").value)}


def overview(conn: sqlite3.Connection, booking: Booking) -> dict:
    """Where the guest stands: booked → checkin (online check-in is open) → ready (done, on the way) → lobby → in_house → left."""
    x, today = _extra(conn, booking.id), clock.now(conn).date()
    opens = booking.check_in - timedelta(days=OPENS_DAYS_BEFORE)
    if booking.status != "confirmed":
        phase = "in_house" if booking.status == "checked_in" else "left"
    elif x["arrived_at"]:
        phase = "lobby"
    elif x["online_checkin_at"]:
        phase = "ready"
    else:
        phase = "checkin" if today >= opens else "booked"
    room = conn.execute("SELECT floor, view FROM rooms WHERE number = ?", (booking.room_number,)).fetchone()
    rt = conn.execute("SELECT name_de, name_en FROM room_types WHERE code = ?", (booking.room_type_code,)).fetchone()
    return {
        "phase": phase, "confirmation_code": booking.confirmation_code, "first_name": booking.guest.first_name, "last_name": booking.guest.last_name,
        "check_in": booking.check_in, "check_out": booking.check_out, "nights": booking.nights, "guests": booking.adults + booking.children,
        "room_type": booking.room_type_code, "room_type_de": rt["name_de"], "room_type_en": rt["name_en"],
        # the room is a promise only after online check-in or at the front desk
        "room_number": booking.room_number if phase not in ("booked", "checkin") else None, "floor": room["floor"], "view": room["view"],
        "opens_on": opens, "days_left": (booking.check_in - today).days, "arrival_time": x["arrival_time"], "wishes": json.loads(x["wishes"] or "[]"),
        "can_arrive": phase == "ready" and today >= booking.check_in, "early": early_check_in(conn, booking) if phase == "ready" else None,
        "room_ready": _room_ready(conn, booking.room_number) if phase in ("ready", "lobby") else None,
        "total": round(booking.nights * booking.rate_per_night, 2),
    }


def _taken(conn: sqlite3.Connection, booking: Booking) -> set[str]:
    return {r[0] for r in conn.execute("SELECT room_number FROM bookings WHERE status IN ('confirmed', 'checked_in') AND id != ? AND check_in < ? AND check_out > ?",
                                       (booking.id, booking.check_out.isoformat(), booking.check_in.isoformat()))}


def floor_plan(conn: sqlite3.Connection, booking: Booking) -> list[dict]:
    """All rooms with what the guest needs to choose: only rooms of the booked type are free to take (the price stays the same)."""
    taken, out = _taken(conn, booking), []
    for r in conn.execute("SELECT number, floor, room_type_code, view, status FROM rooms ORDER BY number"):
        place = int(r["number"][1:])
        per_side = 5 if r["floor"] < 4 else 4
        state = ("other" if r["room_type_code"] != booking.room_type_code else
                 "mine" if r["number"] == booking.room_number else
                 "taken" if r["number"] in taken or r["status"] != "in_service" else "free")
        out.append({"number": r["number"], "floor": r["floor"], "type": r["room_type_code"], "view": r["view"], "state": state,
                    "lift": (place - 1) % per_side == 0, "quiet": (place - 1) % per_side >= per_side - 2})
    return out


def check_in_online(conn: sqlite3.Connection, code: str, last_name: str, room: str, arrival: str, wishes: list[str]) -> dict:
    booking = find(conn, code, last_name)
    current = overview(conn, booking)
    if current["phase"] == "booked":
        raise ServiceError("too_soon", f"Online check-in opens {OPENS_DAYS_BEFORE} days before arrival")
    if current["phase"] not in ("checkin", "ready"):
        raise ServiceError("checked_in", "This booking has already arrived")
    if unknown := set(wishes) - WISHES.keys():
        raise ValueError(f"Unknown wish: {sorted(unknown)[0]}")
    conn.execute("BEGIN IMMEDIATE")  # the plan on the screen may be a minute old
    try:
        free = {r["number"] for r in floor_plan(conn, booking) if r["state"] in ("free", "mine")}
        if room not in free:
            raise ServiceError("room_taken", "This room has just been taken")
        conn.execute("UPDATE bookings SET room_number = ?, arrival_time = ?, wishes = ?, online_checkin_at = ? WHERE id = ?",
                     (room, arrival, json.dumps(sorted(set(wishes))), clock.iso(conn), booking.id))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    prepare(conn, booking.id)
    changes.bump()
    return overview(conn, find(conn, code, last_name))


def prepare(conn: sqlite3.Connection, booking_id: int, today: date | None = None) -> int | None:
    """On the day of arrival housekeeping puts the wishes into the room – once; a changed wish changes the open request."""
    b = conn.execute("SELECT b.*, g.last_name FROM bookings b JOIN guests g ON g.id = b.guest_id WHERE b.id = ?", (booking_id,)).fetchone()
    wishes = [WISHES[w] for w in json.loads(b["wishes"] or "[]")]
    if b["check_in"] > (today or clock.now(conn).date()).isoformat() or b["status"] != "confirmed":
        return None
    old = conn.execute("SELECT id, status, room_number, description FROM service_requests WHERE booking_id = ? AND category = 'preparation' ORDER BY id DESC LIMIT 1",
                       (booking_id,)).fetchone()
    text = f"Zimmer für die Anreise vorbereiten: {', '.join(wishes)}"
    if old and old["room_number"] == b["room_number"] and old["description"] == text:
        return old["id"]
    if old and old["status"] in ("open", "in_progress"):
        conn.execute("UPDATE service_requests SET status = 'cancelled', updated_at = ? WHERE id = ?", (clock.iso(conn), old["id"]))
        conn.commit()
    if not wishes:
        return None
    return repo.create_service_request(conn, ServiceRequestCreate(room_number=b["room_number"], department="housekeeping", category="preparation",
                                                                  booking_id=booking_id, description=text)).id


def prepare_day(conn: sqlite3.Connection, day: date) -> None:
    for (booking_id,) in conn.execute("SELECT id FROM bookings WHERE status = 'confirmed' AND check_in = ? AND wishes IS NOT NULL", (day.isoformat(),)).fetchall():
        prepare(conn, booking_id, day)  # "next day" by hand moves the clock only afterwards


def arrive(conn: sqlite3.Connection, code: str, last_name: str, accept_fee: float = 0) -> dict:
    """"I am here": straight up to the room if everything is done and the room is ready, otherwise into the lobby."""
    booking = find(conn, code, last_name)
    now = overview(conn, booking)
    if now["phase"] != "ready":
        raise ServiceError("checked_in" if now["phase"] in ("lobby", "in_house", "left") else "no_checkin", "Online check-in comes first")
    if not now["can_arrive"]:
        raise ServiceError("too_soon", "The stay has not started yet")
    if early := now["early"]:
        if not early["possible"]:
            raise ServiceError("too_early_today", f"The room is ready from {early['regular']}")
        if abs(accept_fee - early["fee"]) > 0.005:
            raise ServiceError("price_changed", "Early check-in has a fee that must be accepted first")
        conn.execute("UPDATE bookings SET early_fee = ? WHERE id = ?", (early["fee"], booking.id))
    conn.execute("UPDATE bookings SET arrived_at = ? WHERE id = ?", (clock.iso(conn), booking.id))
    conn.commit()
    if not go_up(conn, booking.id):
        from app.hotel import simulation  # local: simulation imports this module's callers

        simulation.prioritise_lobby(conn)
    changes.bump()
    return overview(conn, find(conn, code, last_name))


def go_up(conn: sqlite3.Connection, booking_id: int) -> bool:
    """Online check-in is done: as soon as the room is ready, the phone is the key – nobody queues at the desk."""
    b = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if b["status"] != "confirmed" or not b["arrived_at"] or not b["online_checkin_at"] or not _room_ready(conn, b["room_number"]):
        return False
    conn.execute("UPDATE bookings SET status = 'checked_in', checked_in_at = ? WHERE id = ?", (clock.iso(conn), booking_id))
    conn.commit()
    changes.bump()
    return True


def tick(conn: sqlite3.Connection) -> list[str]:
    """Guests with online check-in whose room has just become ready."""
    out = []
    for b in conn.execute("""SELECT b.id, b.room_number, g.first_name || ' ' || g.last_name AS name FROM bookings b JOIN guests g ON g.id = b.guest_id
                             WHERE b.status = 'confirmed' AND b.arrived_at IS NOT NULL AND b.online_checkin_at IS NOT NULL""").fetchall():
        if go_up(conn, b["id"]):
            out.append(f"{b['name']} geht mit dem digitalen Schlüssel direkt in Zimmer {b['room_number']}")
    return out


def simulate_online(conn: sqlite3.Connection, day: date) -> None:
    """Some of the simulated guests who arrive on `day` have checked in online and say when they come."""
    rng = random.Random(f"online:{day.isoformat()}")
    for b in conn.execute("SELECT id, children, arrival_time FROM bookings WHERE status = 'confirmed' AND check_in = ? AND online_checkin_at IS NULL "
                          "AND confirmation_code LIKE 'SIM-%' ORDER BY id", (day.isoformat(),)).fetchall():
        online, minutes = rng.random() < 0.5, rng.choice([0, 0, 20, 45, 60, 90, 120, 150, 200, 260, 330])
        wishes = [w for w in WISHES if rng.random() < 0.18 and (w != "baby_cot" or b["children"])]
        at = (datetime.combine(day, time(15)) + timedelta(minutes=minutes)).strftime("%H:%M")
        conn.execute("UPDATE bookings SET arrival_time = ?, online_checkin_at = ?, wishes = ? WHERE id = ?",
                     (at, clock.iso(conn) if online else None, json.dumps(wishes) if online and wishes else None, b["id"]))
    conn.commit()


def expected(conn: sqlite3.Connection) -> list[dict]:
    """For the front desk: who is still on the way today."""
    today = clock.now(conn).date().isoformat()
    return [{**dict(r), "online": bool(r["online"]), "ready": r["cleaning_status"] in READY, "wishes": [WISHES[w] for w in json.loads(r["wishes"] or "[]")]}
            for r in conn.execute("""SELECT b.id AS booking_id, b.room_number, b.arrival_time, b.online_checkin_at IS NOT NULL AS online, b.wishes, r.cleaning_status,
                                     g.id AS guest_id, g.first_name || ' ' || g.last_name AS guest FROM bookings b JOIN guests g ON g.id = b.guest_id
                                     JOIN rooms r ON r.number = b.room_number WHERE b.status = 'confirmed' AND b.check_in = ? AND b.arrived_at IS NULL
                                     ORDER BY COALESCE(b.arrival_time, '15:00'), b.room_number""", (today,))]


# --- Welcome and look back ------------------------------------------------------------------------------------------------------------------

def welcome(conn: sqlite3.Connection, booking: Booking) -> dict | None:
    """The first hours in the house: what has been prepared, and what is good to know tonight."""
    x, now = _extra(conn, booking.id), clock.now(conn)
    if not x["checked_in_at"] or now - datetime.fromisoformat(x["checked_in_at"]) > timedelta(hours=WELCOME_HOURS):
        return None
    done = conn.execute("SELECT status FROM service_requests WHERE booking_id = ? AND category = 'preparation' ORDER BY id DESC LIMIT 1", (booking.id,)).fetchone()
    special = conn.execute("SELECT name_de, name_en, price FROM daily_specials WHERE date = ?", (now.date().isoformat(),)).fetchone()
    room = conn.execute("SELECT floor, view FROM rooms WHERE number = ?", (booking.room_number,)).fetchone()
    return {"room_number": booking.room_number, "floor": room["floor"], "view": room["view"], "wishes": json.loads(x["wishes"] or "[]"),
            "prepared": done is not None and done["status"] == "done", "digital": bool(x["online_checkin_at"]),
            "special": dict(special) if special and now.time() < time(21) else None,
            "remembered": len(repo.list_preferences(conn, booking.guest.id)), "returning": conn.execute(
                "SELECT COUNT(*) FROM bookings WHERE guest_id = ? AND status = 'checked_out'", (booking.guest.id,)).fetchone()[0]}


def look_back(conn: sqlite3.Connection, booking: Booking) -> dict:
    """The stay in facts – nothing that did not happen."""
    if booking.status != "checked_out":
        raise ServiceError("not_left", "The look back opens after the stay")
    dishes: Counter[tuple[str, str]] = Counter()
    for i in conn.execute("""SELECT m.name_de, m.name_en, i.quantity FROM room_service_orders o JOIN room_service_order_items i ON i.order_id = o.id
                             JOIN menu_items m ON m.id = i.menu_item_id WHERE o.booking_id = ? AND o.status = 'delivered'""", (booking.id,)):
        dishes[(i["name_de"], i["name_en"])] += i["quantity"]
    left = conn.execute("SELECT created_at, total FROM invoices WHERE booking_id = ?", (booking.id,)).fetchone()
    until = left["created_at"] if left else f"{booking.check_out.isoformat()}T11:00:00"
    visits = [dict(a) for a in conn.execute("SELECT kind, day, time, people FROM appointments WHERE booking_id = ? AND status = 'booked' "
                                            "AND day || 'T' || time <= ? ORDER BY day, time", (booking.id, until[:16]))]
    helped = conn.execute("""SELECT r.id, s.first_name FROM service_requests r LEFT JOIN staff s ON s.id = r.assigned_staff_id
                             WHERE r.booking_id = ? AND r.status = 'done' AND r.category != 'departure_cleaning'""", (booking.id,)).fetchall()
    room = conn.execute("SELECT floor, view FROM rooms WHERE number = ?", (booking.room_number,)).fetchone()
    favourite = dishes.most_common(1)[0] if dishes else None
    return {"first_name": booking.guest.first_name, "room_number": booking.room_number, "floor": room["floor"], "view": room["view"], "check_in": booking.check_in,
            "check_out": booking.check_out, "nights": booking.nights, "dishes": sum(dishes.values()),
            "favourite": {"name_de": favourite[0][0], "name_en": favourite[0][1], "times": favourite[1]} if favourite else None,
            "visits": visits, "helped": len(helped), "people": sorted({h["first_name"] for h in helped if h["first_name"]}),
            "total": left["total"] if left else None, "rating": _stay_rating(conn, booking.id)}


def _stay_rating(conn: sqlite3.Connection, booking_id: int) -> int | None:
    row = conn.execute("SELECT score FROM stay_ratings WHERE booking_id = ?", (booking_id,)).fetchone()
    return row[0] if row else None


def rate_stay(conn: sqlite3.Connection, booking: Booking, score: int) -> None:
    if booking.status != "checked_out":
        raise ServiceError("not_left", "The stay can be rated after it")
    conn.execute("INSERT INTO stay_ratings (booking_id, created_at, score) VALUES (?, ?, ?) ON CONFLICT (booking_id) DO UPDATE SET score = excluded.score, "
                 "created_at = excluded.created_at", (booking.id, clock.iso(conn), score))
    conn.commit()
    changes.bump()
