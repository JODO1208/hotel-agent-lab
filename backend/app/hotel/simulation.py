"""Guest simulation (Version 6.4): the hotel has its own date, guests arrive and leave.

Learning notes
- The hotel date lives in the database (`simulation.current_date`), not in the system clock. Advancing it by one
  day runs the daily operations deterministically: departures (rooms become dirty, housekeeping is alerted for
  the departure cleaning), arrivals of confirmed bookings, a few new reservations, the next daily special.
- Randomness is seeded with the date, so the same day always produces the same new guests – reproducible
  for tests and demos.
- All guests are fictional (names from fixed lists, e-mail addresses @example.com).
"""

import random
import sqlite3
from datetime import date, datetime, timedelta

from app.hotel.models import ServiceRequestCreate

FIRST = ["Anna", "Ben", "Clara", "David", "Elif", "Finn", "Greta", "Hugo", "Ida", "Jan", "Kira", "Leon", "Maya",
         "Nico", "Olivia", "Paul", "Rosa", "Sami", "Tilda", "Vito", "Wanda", "Yara", "Zoe", "Emma", "Louis",
         "Chloé", "Lucía", "Matteo", "Sofia", "James"]
LAST = ["Albers", "Brückner", "Castellano", "Dubois", "Eriksen", "Fischer", "García", "Hansen", "Ivanova",
        "Jansen", "Keller", "Lombardi", "Moreau", "Nowak", "Okafor", "Petersen", "Quint", "Romero", "Schäfer",
        "Thompson", "Urban", "Vogel", "Wagner", "Yilmaz", "Zimmermann", "Bianchi", "Martin", "Walsh"]
NOTES = [None, None, None, "Late arrival", "Allergiker-Kissen gewünscht", "Hochzeitstag", "Business trip",
         "Travelling with a small dog", "Ruhiges Zimmer gewünscht"]


def current_date(conn: sqlite3.Connection, fallback: date | None = None) -> date:
    row = conn.execute("SELECT current_date_value FROM simulation WHERE id = 1").fetchone()
    if row is None:
        return fallback or date.today()
    return date.fromisoformat(row[0])


def set_current_date(conn: sqlite3.Connection, day: date) -> None:
    conn.execute("INSERT INTO simulation (id, current_date_value) VALUES (1, ?) "
                 "ON CONFLICT(id) DO UPDATE SET current_date_value = excluded.current_date_value", (day.isoformat(),))


def _free_rooms(conn: sqlite3.Connection, check_in: date, check_out: date) -> list[str]:
    rows = conn.execute("""
        SELECT r.number FROM rooms r WHERE r.status = 'in_service' AND r.number NOT IN (
            SELECT b.room_number FROM bookings b WHERE b.status IN ('confirmed', 'checked_in')
            AND b.check_in < ? AND b.check_out > ?)
        ORDER BY r.number""", (check_out.isoformat(), check_in.isoformat()))
    return [r[0] for r in rows]


def _new_guest(conn: sqlite3.Connection, rng: random.Random) -> tuple[int, str]:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    lang = rng.choice(["de", "de", "en", "en", "de"])
    cur = conn.execute(
        "INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) VALUES (?, ?, ?, ?, ?)",
        (first, last, f"{first.lower()}.{last.lower()}.{rng.randint(100, 999)}@example.com".encode("ascii", "ignore").decode(),
         lang, rng.choice(["none", "none", "none", "silver", "gold"])))
    return cur.lastrowid, f"{first} {last}"


def _book(conn: sqlite3.Connection, rng: random.Random, room: str, check_in: date, nights: int, status: str) -> dict:
    guest_id, name = _new_guest(conn, rng)
    rate = conn.execute("SELECT rt.base_price FROM rooms r JOIN room_types rt ON rt.code = r.room_type_code "
                        "WHERE r.number = ?", (room,)).fetchone()[0]
    code = f"SIM-{rng.randint(10000, 99999)}"
    while conn.execute("SELECT 1 FROM bookings WHERE confirmation_code = ?", (code,)).fetchone():
        code = f"SIM-{rng.randint(10000, 99999)}"
    conn.execute(
        "INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, children, "
        "status, rate_per_night, breakfast_included, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (code, guest_id, room, check_in.isoformat(), (check_in + timedelta(days=nights)).isoformat(),
         rng.choice([1, 2, 2, 2]), rng.choice([0, 0, 0, 1, 2]), status, rate, rng.choice([0, 1]), rng.choice(NOTES)))
    return {"guest": name, "room": room, "check_in": check_in.isoformat(), "nights": nights}


def advance_day(conn: sqlite3.Connection) -> dict:
    """Move the hotel to the next day and run the daily operations. Returns what happened."""
    from app.hotel import repository as repo  # local: repository imports team, team imports repository

    today = current_date(conn)
    new = today + timedelta(days=1)
    rng = random.Random(new.toordinal())
    events: dict[str, list] = {"departures": [], "arrivals": [], "new_bookings": [], "cleaning_requests": []}

    # Departures: everyone whose stay ends today (or earlier) leaves
    for b in conn.execute("""SELECT b.id, b.room_number, g.first_name || ' ' || g.last_name AS name FROM bookings b
                             JOIN guests g ON g.id = b.guest_id
                             WHERE b.status = 'checked_in' AND b.check_out <= ?""", (new.isoformat(),)).fetchall():
        conn.execute("UPDATE bookings SET status = 'checked_out' WHERE id = ?", (b["id"],))
        conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = ?", (b["room_number"],))
        # Requests of a guest who left are closed – nobody should knock on an empty room
        conn.execute("UPDATE service_requests SET status = 'cancelled', updated_at = ? WHERE booking_id = ? "
                     "AND status IN ('open', 'in_progress')", (datetime.now().isoformat(timespec="seconds"), b["id"]))
        events["departures"].append({"guest": b["name"], "room": b["room_number"]})
    conn.commit()

    # Arrivals: guests with a booking for the new day arrive in the LOBBY. Checking in is a front-desk task –
    # and only possible once their room is clean (see team.check_in_guest).
    now = datetime.now().isoformat(timespec="seconds")
    for b in conn.execute("""SELECT b.id, b.room_number, g.first_name || ' ' || g.last_name AS name FROM bookings b
                             JOIN guests g ON g.id = b.guest_id
                             WHERE b.status = 'confirmed' AND b.arrived_at IS NULL
                             AND b.check_in <= ? AND b.check_out > ?""",
                          (new.isoformat(), new.isoformat())).fetchall():
        conn.execute("UPDATE bookings SET arrived_at = ? WHERE id = ?", (now, b["id"]))
        events["arrivals"].append({"guest": b["name"], "room": b["room_number"]})
    conn.commit()
    waiting_rooms = {a["room"] for a in events["arrivals"]}

    # Every departed room must be cleaned before the next guest – urgent if someone is already waiting for it
    for d in events["departures"]:
        waiting = d["room"] in waiting_rooms
        req = repo.create_service_request(conn, ServiceRequestCreate(
            room_number=d["room"], department="housekeeping", category="departure_cleaning",
            description=f"Abreise-Reinigung Zimmer {d['room']} (Gast {d['guest']} ist abgereist)"
                        + (" – neuer Gast wartet in der Lobby!" if waiting else ""),
            priority="high" if waiting else "normal"))
        events["cleaning_requests"].append(req.id)

    # New reservations: 1–3 guests book a stay starting in the next days
    for _ in range(rng.randint(1, 3)):
        start = new + timedelta(days=rng.randint(1, 4))
        nights = rng.randint(1, 5)
        free = _free_rooms(conn, start, start + timedelta(days=nights))
        if free:
            events["new_bookings"].append(_book(conn, rng, rng.choice(free), start, nights, "confirmed"))

    _ensure_special(conn, new + timedelta(days=6))
    set_current_date(conn, new)
    conn.commit()
    from app.hotel import changes

    changes.bump()
    return {"date": new.isoformat(), **events}


def walk_in(conn: sqlite3.Connection) -> dict:
    """A guest without reservation arrives today and waits in the lobby (a free, clean room is reserved)."""
    today = current_date(conn)
    rng = random.Random(datetime.now().timestamp())
    nights = rng.randint(1, 4)
    free = [r for r in _free_rooms(conn, today, today + timedelta(days=nights))
            if conn.execute("SELECT cleaning_status FROM rooms WHERE number = ?", (r,)).fetchone()[0]
            in ("clean", "inspected")]  # same rule as check-in: a room being cleaned is not ready either
    if not free:
        raise ValueError("No clean room is free for a walk-in guest.")
    booking = _book(conn, rng, rng.choice(free), today, nights, "confirmed")
    conn.execute("UPDATE bookings SET arrived_at = ? WHERE room_number = ? AND check_in = ? AND status = 'confirmed'",
                 (datetime.now().isoformat(timespec="seconds"), booking["room"], booking["check_in"]))
    conn.commit()
    from app.hotel import changes

    changes.bump()
    return booking  # waits in the lobby until the front desk checks them in


def _ensure_special(conn: sqlite3.Connection, day: date) -> None:
    if conn.execute("SELECT 1 FROM daily_specials WHERE date = ?", (day.isoformat(),)).fetchone():
        return
    from app.db.seed import SPECIALS
    import json

    special = SPECIALS[day.toordinal() % len(SPECIALS)]
    conn.execute("INSERT INTO daily_specials VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (day.isoformat(), *special[:6], json.dumps(special[6], ensure_ascii=False)))


def summary(conn: sqlite3.Connection) -> dict:
    today = current_date(conn)
    q = lambda sql: conn.execute(sql, (today.isoformat(),)).fetchone()[0]  # noqa: E731
    return {
        "date": today.isoformat(),
        "in_house": conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in'").fetchone()[0],
        "arrivals_today": q("SELECT COUNT(*) FROM bookings WHERE status = 'confirmed' AND check_in = ? "
                            "AND arrived_at IS NULL"),
        "departures_today": q("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in' AND check_out = ?"),
        "upcoming": q("SELECT COUNT(*) FROM bookings WHERE status = 'confirmed' AND check_in > ?"),
        "in_lobby": conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'confirmed' "
                                 "AND arrived_at IS NOT NULL").fetchone()[0],
        "dirty_rooms": conn.execute("SELECT COUNT(*) FROM rooms WHERE cleaning_status = 'dirty'").fetchone()[0],
    }


def lobby(conn: sqlite3.Connection) -> list[dict]:
    """Guests waiting at the front desk – with whether their room is ready."""
    rows = conn.execute("""
        SELECT b.id AS booking_id, b.room_number, b.arrived_at, b.check_in, b.check_out, b.adults, b.children,
               g.first_name || ' ' || g.last_name AS guest, g.id AS guest_id, r.cleaning_status
        FROM bookings b JOIN guests g ON g.id = b.guest_id JOIN rooms r ON r.number = b.room_number
        WHERE b.status = 'confirmed' AND b.arrived_at IS NOT NULL ORDER BY b.arrived_at, b.id""")
    out = []
    for r in rows:
        d = dict(r)
        d["room_ready"] = d["cleaning_status"] in ("clean", "inspected")
        d["nights"] = (date.fromisoformat(d["check_out"]) - date.fromisoformat(d["check_in"])).days
        out.append(d)
    return out
