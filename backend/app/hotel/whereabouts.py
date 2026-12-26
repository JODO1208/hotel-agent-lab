"""Where are the guests right now? (Version 12) – simulated, for the hotel plan and the room controls.

Learning notes
- Nobody is tracked, not even inside the simulation: the place is COMPUTED from the booking number and the day (a
  seeded daily rhythm). The same question gives the same answer after every reload, and no table stores movements.
- What is really known wins over the simulated rhythm: a reserved table, a massage, or a request the guest has just
  sent from the room.
"""

import random
import sqlite3
from datetime import date, datetime, timedelta

from app.hotel import clock

LABEL_DE = {"room": "im Zimmer", "restaurant": "Restaurant Lene", "bar": "Kupferbar", "spa": "Quellraum Spa", "town": "in der Stadt"}
STAY = {"table": ("restaurant", 90), "massage": ("spa", 60)}  # appointment → place, minutes
JUST_WROTE_MINUTES = 20


def _m(h: int, m: int = 0) -> int:
    return h * 60 + m


def rhythm(booking_id: int, day: date, children: bool = False) -> list[tuple[int, int, str]]:
    """The simulated day outside the room: (from, to, place) in minutes since midnight."""
    rng = random.Random(f"rhythm:{booking_id}:{day.isoformat()}")
    plan: list[tuple[int, int, str]] = []
    late = 30 if day.weekday() >= 5 else 0
    if rng.random() < 0.85:
        at = rng.randrange(_m(7, 15), _m(9, 30), 15) + late
        plan.append((at, at + 45, "restaurant"))
    if rng.random() < 0.7:
        at = rng.randrange(_m(10, 15), _m(11, 45), 15)
        plan.append((at, at + rng.randrange(150, 345, 15), "town"))
    if rng.random() < 0.3 and not children:  # spa and bar are for adults
        at = rng.randrange(_m(16), _m(17, 30), 15)
        plan.append((at, at + 75, "spa"))
    evening = rng.random()
    if evening < 0.7:
        at = rng.randrange(_m(18, 15), _m(20), 15)
        plan.append((at, at + 90, "restaurant") if evening < 0.4 else (at, at + rng.randrange(120, 200, 15), "town"))
    if rng.random() < 0.3 and not children:
        at = rng.randrange(_m(21, 45), _m(22, 30), 15)
        plan.append((at, at + 60, "bar"))
    return plan


def sleep_window(booking_id: int, day: date) -> tuple[int, int]:
    """(asleep until, asleep from) in minutes since midnight."""
    rng = random.Random(f"sleep:{booking_id}:{day.isoformat()}")
    return _m(6, 30) + rng.randrange(0, 60, 10), _m(22, 50) + rng.randrange(0, 65, 5)


def places(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, dict]:
    """Room number → {place, asleep} for every occupied room."""
    now = now or clock.now(conn)
    today, minute = now.date(), now.hour * 60 + now.minute
    known: dict[int, list[tuple[int, int, str]]] = {}
    for a in conn.execute("SELECT booking_id, kind, time FROM appointments WHERE status = 'booked' AND day = ?", (today.isoformat(),)):
        place, length = STAY[a["kind"]]
        start = _m(int(a["time"][:-3]), int(a["time"][-2:]))
        known.setdefault(a["booking_id"], []).append((start, start + length, place))
    wrote = {r[0] for r in conn.execute(
        "SELECT DISTINCT booking_id FROM service_requests WHERE booking_id IS NOT NULL AND created_by = 'agent' AND created_at >= ?",
        ((now - timedelta(minutes=JUST_WROTE_MINUTES)).isoformat(timespec="seconds"),))}
    out: dict[str, dict] = {}
    for b in conn.execute("SELECT id, room_number, check_out, children FROM bookings WHERE status = 'checked_in'"):
        def at(plan: list[tuple[int, int, str]]) -> str | None:
            return next((place for start, end, place in plan if start <= minute < end), None)

        wake, bed = sleep_window(b["id"], today)
        leaving = b["check_out"] <= today.isoformat() and minute >= _m(10)  # packing
        place = at(known.get(b["id"], []))
        if place is None:
            place = "room" if b["id"] in wrote or leaving else at(rhythm(b["id"], today, bool(b["children"]))) or "room"
        out[b["room_number"]] = {"place": place, "asleep": place == "room" and b["id"] not in wrote and not wake <= minute < bed}
    return out
