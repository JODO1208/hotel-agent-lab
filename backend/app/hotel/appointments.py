"""Tables at Restaurant Lene and massages in the spa (Version 11).

Learning notes
- One place decides what is free. The calendar in the guest app and the agent's tool both call `free_times` and
  `book` – the agent cannot promise a table that the calendar would refuse.
- Other guests of the restaurant are simulated: a fixed pseudo-random load per slot (seeded with day and time), so
  the calendar looks real and is still the same after every reload.
- The reminder is a fixed text per language. A date and a time are all it contains – nothing a model could improve,
  only something it could get wrong.
"""

import json
import random
import sqlite3
from datetime import date, datetime, timedelta

from app.hotel import changes, clock
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, current_booking

TABLE_TIMES = ["12:00", "12:30", "13:00", "13:30", "18:00", "18:30", "19:00", "19:30", "20:00", "20:30", "21:00"]
MASSAGE_TIMES = [f"{h}:00" for h in range(10, 20)]
TIMES = {"table": TABLE_TIMES, "massage": MASSAGE_TIMES}
CAPACITY = {"table": 24, "massage": 2}  # seats arriving per half hour · therapists per hour
MAX_PEOPLE = {"table": 8, "massage": 2}
MAX_DAYS_AHEAD = 21
REMIND_MINUTES = 60
CANCEL_HOURS = {"table": 0, "massage": 6}  # massage: free cancellation until 6 hours before (spa-wellness.md)


def _others(kind: str, day: date, at: str) -> int:
    """Simulated guests from outside: busier in the evening and at the weekend."""
    rng = random.Random(f"{kind}:{day.isoformat()}:{at}")
    if kind == "massage":
        return rng.choice([0, 0, 1, 1, 2])
    peak = at in ("19:00", "19:30", "20:00")
    return min(24, rng.randint(6, 16) + (6 if peak else 0) + (3 if day.weekday() >= 4 else 0))


def _used(conn: sqlite3.Connection, kind: str, day: date, at: str) -> int:
    booked = conn.execute("SELECT COALESCE(SUM(people), 0) FROM appointments WHERE kind = ? AND day = ? AND time = ? "
                          "AND status = 'booked'", (kind, day.isoformat(), at)).fetchone()[0]
    return booked + _others(kind, day, at)


def _start(day: date, at: str) -> datetime:
    return datetime.fromisoformat(f"{day.isoformat()}T{at}")


def massage_price(conn: sqlite3.Connection) -> float:
    return float(conn.execute("SELECT price FROM concierge_offers WHERE category = 'wellness' ORDER BY id LIMIT 1").fetchone()[0])


def _check_day(conn: sqlite3.Connection, kind: str, day: date, people: int) -> None:
    today = clock.now(conn).date()
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise ServiceError("day", f"Bookable from today up to {MAX_DAYS_AHEAD} days ahead")
    if not 1 <= people <= MAX_PEOPLE[kind]:
        raise ServiceError("people", f"1 to {MAX_PEOPLE[kind]} people")


def free_times(conn: sqlite3.Connection, kind: str, day: date, people: int) -> list[dict]:
    _check_day(conn, kind, day, people)
    now = clock.now(conn)
    return [{"time": at, "free": _start(day, at) > now + timedelta(minutes=15)
             and _used(conn, kind, day, at) + people <= CAPACITY[kind]} for at in TIMES[kind]]


def book(conn: sqlite3.Connection, room_number: str, kind: str, day: date, at: str, people: int,
         note: str | None = None) -> dict:
    booking = current_booking(conn, room_number)
    note = " ".join((note or "").split())[:200] or None
    if note and (repo.looks_sensitive(note) or repo.PRICE_CLAIM.search(note)):
        raise ServiceError("note", "The note cannot contain prices, discounts or contact data")
    if not booking.check_in <= day <= booking.check_out:
        raise ServiceError("stay", "Appointments are possible during your stay")
    conn.execute("BEGIN IMMEDIATE")  # check and insert together: the last slot is given away only once
    try:
        slot = next((s for s in free_times(conn, kind, day, people) if s["time"] == at), None)
        if slot is None or not slot["free"]:
            raise ServiceError("taken", "This time is not available")
        if conn.execute("SELECT 1 FROM appointments WHERE booking_id = ? AND day = ? AND time = ? AND status = 'booked'",
                        (booking.id, day.isoformat(), at)).fetchone():
            raise ServiceError("double", "You already have an appointment at this time")
        price = massage_price(conn) * people if kind == "massage" else 0
        new = conn.execute(
            "INSERT INTO appointments (booking_id, room_number, kind, day, time, people, price, note, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?)",
            (booking.id, room_number, kind, day.isoformat(), at, people, price, note, clock.iso(conn))).lastrowid
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    changes.bump()
    return get(conn, new)


def get(conn: sqlite3.Connection, appointment_id: int) -> dict:
    row = conn.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
    if row is None:
        raise repo.NotFoundError("Unknown appointment")
    return _view(conn, row)


def _view(conn: sqlite3.Connection, row) -> dict:
    a = {k: row[k] for k in ("id", "kind", "day", "time", "people", "price", "note", "status")}
    start = _start(date.fromisoformat(a["day"]), a["time"])
    a["can_cancel"] = a["status"] == "booked" and clock.now(conn) < start - timedelta(hours=CANCEL_HOURS[a["kind"]])
    a["past"] = start < clock.now(conn)
    return a


def for_booking(conn: sqlite3.Connection, booking_id: int) -> list[dict]:
    return [_view(conn, r) for r in conn.execute(
        "SELECT * FROM appointments WHERE booking_id = ? AND status = 'booked' ORDER BY day, time", (booking_id,))]


def cancel(conn: sqlite3.Connection, room_number: str, appointment_id: int) -> None:
    booking = current_booking(conn, room_number)
    row = conn.execute("SELECT * FROM appointments WHERE id = ? AND booking_id = ? AND status = 'booked'",
                       (appointment_id, booking.id)).fetchone()
    if row is None:
        raise repo.NotFoundError("Unknown appointment")  # does not reveal whether it exists for someone else
    if not _view(conn, row)["can_cancel"]:
        raise ServiceError("too_late", "This can no longer be cancelled here – please ask the front desk")
    conn.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ?", (appointment_id,))
    conn.commit()
    changes.bump()


def for_day(conn: sqlite3.Connection, day: date) -> list[dict]:
    """For the team: who comes when."""
    return [dict(r) for r in conn.execute("""
        SELECT a.id, a.kind, a.time, a.people, a.note, b.room_number, g.last_name AS guest FROM appointments a
        JOIN bookings b ON b.id = a.booking_id JOIN guests g ON g.id = b.guest_id
        WHERE a.day = ? AND a.status = 'booked' ORDER BY a.time, a.id""", (day.isoformat(),))]


REMINDER = {
    "table": {"de": "Zur Erinnerung: Ihr Tisch im Restaurant Lene ist heute um {time} Uhr für {people} reserviert.",
              "en": "A reminder: your table at Restaurant Lene is reserved for {people} today at {time}.",
              "fr": "Petit rappel : votre table au Restaurant Lene est réservée aujourd'hui à {time} pour {people}.",
              "es": "Un recordatorio: su mesa en el Restaurant Lene está reservada hoy a las {time} para {people}.",
              "it": "Un promemoria: il suo tavolo al Restaurant Lene è prenotato oggi alle {time} per {people}."},
    "massage": {"de": "Zur Erinnerung: Ihre Massage im Quellraum Spa beginnt heute um {time} Uhr. Bitte kommen Sie 10 Minuten früher.",
                "en": "A reminder: your massage at Quellraum Spa starts today at {time}. Please arrive 10 minutes early.",
                "fr": "Petit rappel : votre massage au Quellraum Spa commence aujourd'hui à {time}. Merci d'arriver 10 minutes avant.",
                "es": "Un recordatorio: su masaje en el Quellraum Spa empieza hoy a las {time}. Venga 10 minutos antes, por favor.",
                "it": "Un promemoria: il suo massaggio al Quellraum Spa inizia oggi alle {time}. La preghiamo di arrivare 10 minuti prima."},
}


def remind_due(conn: sqlite3.Connection) -> int:
    """One hour before: a message in the guest's chat. Called by the hotel loop."""
    now = clock.now(conn)
    rows = conn.execute("""
        SELECT a.*, g.language FROM appointments a JOIN bookings b ON b.id = a.booking_id JOIN guests g ON g.id = b.guest_id
        WHERE a.status = 'booked' AND a.reminded_at IS NULL AND a.day = ? AND b.status = 'checked_in'""",
                        (now.date().isoformat(),)).fetchall()
    sent = 0
    for r in rows:
        left = (_start(now.date(), r["time"]) - now).total_seconds() / 60
        if not 0 < left <= REMIND_MINUTES:
            continue
        text = REMINDER[r["kind"]][r["language"]].format(time=r["time"], people=r["people"])
        stamp = now.isoformat(timespec="seconds")
        conn.execute("UPDATE appointments SET reminded_at = ? WHERE id = ?", (stamp, r["id"]))
        if (_start(now.date(), r["time"]) - datetime.fromisoformat(r["created_at"])).total_seconds() <= REMIND_MINUTES * 60:
            continue  # booked just now – nobody needs a reminder of what they did minutes ago
        conn.execute(
            "INSERT OR IGNORE INTO proactive_messages (created_at, trigger, dedupe_key, booking_id, room_number, "
            "language, facts, status, text, source, sent_at) VALUES (?, 'appointment', ?, ?, ?, ?, ?, 'sent', ?, 'template', ?)",
            (stamp, f"appointment:{r['id']}", r["booking_id"], r["room_number"], r["language"],
             json.dumps({"kind": r["kind"], "time": r["time"], "people": r["people"]}), text, stamp))
        sent += 1
    if rows:
        conn.commit()
    if sent:
        changes.bump()
    return sent
