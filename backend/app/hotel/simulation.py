"""Guest simulation (Version 6.4): the hotel has its own date, guests arrive and leave.

Learning notes
- The hotel date lives in the database (`simulation.current_date`), not in the system clock. Since Version 7.1
  the hotel clock (`clock.py`) drives the day: at midnight a new day starts (a few new reservations, the next
  daily special), at 11:00 guests check out (rooms become dirty, housekeeping is alerted for the departure
  cleaning), at 15:00 arrivals wait in the lobby. "Next day" by hand runs all of it at once.
- Randomness is seeded with the date, so the same day always produces the same new guests – reproducible
  for tests and demos.
- All guests are fictional (names from fixed lists, e-mail addresses @example.com).
"""

import random
import sqlite3
from datetime import date, datetime, time, timedelta

from app.hotel import clock, demand, journey, prices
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
    rate = prices.average(prices.nightly(conn, rate, check_in, nights))
    code = f"SIM-{rng.randint(10000, 99999)}"
    while conn.execute("SELECT 1 FROM bookings WHERE confirmation_code = ?", (code,)).fetchone():
        code = f"SIM-{rng.randint(10000, 99999)}"
    conn.execute(
        "INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, children, "
        "status, rate_per_night, breakfast_included, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (code, guest_id, room, check_in.isoformat(), (check_in + timedelta(days=nights)).isoformat(),
         rng.choice([1, 2, 2, 2]), rng.choice([0, 0, 0, 1, 2]), status, rate, rng.choice([0, 1]), rng.choice(NOTES)))
    return {"guest": name, "room": room, "check_in": check_in.isoformat(), "nights": nights}


CHECK_OUT = time(11, 0)  # departures leave (Version 7.1: driven by the hotel clock)
CHECK_IN = time(15, 0)  # arrivals reach the lobby


def _state(conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM simulation WHERE id = 1").fetchone()


def start_day(conn: sqlite3.Connection, day: date) -> list[dict]:
    """Midnight: the hotel date moves on, guests book future stays (app/hotel/demand.py), the next daily special is planned."""
    rng = random.Random(day.toordinal())
    new_bookings = []
    for room, start, nights in demand.bookings_of_the_day(conn, day):  # Version 12: a market instead of one to three guests a day
        new_bookings.append(_book(conn, rng, room, start, nights, "confirmed"))
    _ensure_special(conn, day + timedelta(days=6))
    set_current_date(conn, day)
    conn.commit()
    journey.simulate_online(conn, day)  # Version 12: some have checked in online and say when they arrive
    journey.prepare_day(conn, day)
    return new_bookings


def order_departure_cleaning(conn: sqlite3.Connection, room: str, guest: str) -> int:
    from app.hotel import repository as repo  # local: repository imports team, team imports repository

    return repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department="housekeeping", category="departure_cleaning",
        description=f"Abreise-Reinigung Zimmer {room} (Gast {guest} ist abgereist)")).id


def process_departures(conn: sqlite3.Connection, day: date, at: time | None = None) -> tuple[list[dict], list[int]]:
    """Check-out time: everyone whose stay ends today leaves; each room gets a departure cleaning.
    With `at`, guests who booked a late check-out stay until their time (Version 11 – before, the guest had paid for
    12:00 and was checked out at 11:00 all the same)."""
    from app.hotel import stay  # local: stay imports repository, repository imports team

    departures = []
    for b in conn.execute("""SELECT b.id, b.room_number, b.check_out, b.late_checkout_until,
                             g.first_name || ' ' || g.last_name AS name FROM bookings b
                             JOIN guests g ON g.id = b.guest_id
                             WHERE b.status = 'checked_in' AND b.check_out <= ?""", (day.isoformat(),)).fetchall():
        if (at is not None and b["check_out"] == day.isoformat() and b["late_checkout_until"]
                and time.fromisoformat(b["late_checkout_until"]) > at):
            continue
        stay.leave(conn, b["id"], b["room_number"])
        departures.append({"guest": b["name"], "room": b["room_number"]})
    conn.execute("UPDATE simulation SET departures_done_on = ? WHERE id = 1", (day.isoformat(),))
    conn.commit()
    # every departed room must be cleaned before the next guest
    cleanings = [order_departure_cleaning(conn, d["room"], d["guest"]) for d in departures]
    if cleanings:
        prioritise_lobby(conn)
    return departures, cleanings


def prioritise_lobby(conn: sqlite3.Connection) -> list[int]:
    """Version 7.9: a cleaning for a room whose guest is already waiting in the lobby is URGENT – housekeeping
    does it before any other cleaning (and the simulated staff interrupt a less important one for it).
    Before, these cleanings were only 'high' – like every escalated task – and queued behind older ones."""
    now = clock.iso(conn)
    ids = [r[0] for r in conn.execute("""
        SELECT r.id FROM service_requests r WHERE r.department = 'housekeeping'
        AND r.category IN ('departure_cleaning', 'cleaning') AND r.status IN ('open', 'in_progress')
        AND r.priority != 'urgent' AND r.room_number IN (
            SELECT b.room_number FROM bookings b WHERE b.status = 'confirmed' AND b.arrived_at IS NOT NULL)""")]
    for rid in ids:
        conn.execute("UPDATE service_requests SET priority = 'urgent', updated_at = ?, "
                     "description = description || ' – Gast wartet in der Lobby!' WHERE id = ?", (now, rid))
    conn.commit()
    return ids


def process_arrivals(conn: sqlite3.Connection, day: date, at: time | None = None) -> list[dict]:
    """Check-in time: guests with a booking for today arrive in the LOBBY. Checking in is a front-desk task –
    and only possible once their room is clean (see team.check_in_guest). If the room is still dirty, its
    cleaning becomes urgent. With `at`, guests who said they come later are still on the way (Version 12), and who has
    checked in online goes straight up to a room that is ready."""
    now = clock.iso(conn)
    arrivals = []
    for b in conn.execute("""SELECT b.id, b.room_number, b.check_in, b.arrival_time, g.first_name || ' ' || g.last_name AS name
                             FROM bookings b JOIN guests g ON g.id = b.guest_id
                             WHERE b.status = 'confirmed' AND b.arrived_at IS NULL
                             AND b.check_in <= ? AND b.check_out > ?""",
                          (day.isoformat(), day.isoformat())).fetchall():
        if at is not None and b["check_in"] == day.isoformat() and b["arrival_time"] and time.fromisoformat(b["arrival_time"]) > at:
            continue
        conn.execute("UPDATE bookings SET arrived_at = ? WHERE id = ?", (now, b["id"]))
        arrivals.append({"guest": b["name"], "room": b["room_number"], "direct": journey.go_up(conn, b["id"])})
    prioritise_lobby(conn)
    conn.execute("UPDATE simulation SET arrivals_done_on = ? WHERE id = 1", (day.isoformat(),))
    conn.commit()
    return arrivals


def advance_day(conn: sqlite3.Connection) -> dict:
    """'Next day' by hand: start the next day and run its check-out and check-in at once. The clock jumps to
    08:00 of the new day (the hotel clock then keeps running from there)."""
    new = current_date(conn) + timedelta(days=1)
    new_bookings = start_day(conn, new)
    clock.set_time(conn, datetime.combine(new, clock.DAY_START))
    departures, cleanings = process_departures(conn, new)
    arrivals = process_arrivals(conn, new)
    from app.hotel import changes

    changes.bump()
    return {"date": new.isoformat(), "departures": departures, "arrivals": arrivals, "new_bookings": new_bookings,
            "cleaning_requests": cleanings}


def run_due(conn: sqlite3.Connection) -> dict:
    """Called by the hotel loop (Version 7.1): runs what the hotel clock says is due – a new day at midnight,
    check-out at 11:00, check-in at 15:00. Each step at most once per day."""
    now = clock.now(conn)
    done: dict[str, list] = {"days": [], "departures": [], "arrivals": []}
    while current_date(conn) < now.date():
        day = current_date(conn) + timedelta(days=1)
        start_day(conn, day)
        done["days"].append(day.isoformat())
    day, state = current_date(conn), _state(conn)
    late_due = conn.execute("SELECT 1 FROM bookings WHERE status = 'checked_in' AND check_out = ? "
                            "AND late_checkout_until <= ? LIMIT 1", (day.isoformat(), f"{now:%H:%M}")).fetchone()
    if now.time() >= CHECK_OUT and (state["departures_done_on"] != day.isoformat() or late_due):
        done["departures"] = process_departures(conn, day, now.time())[0]
    here = conn.execute("SELECT 1 FROM bookings WHERE status = 'confirmed' AND arrived_at IS NULL AND check_in = ? AND arrival_time <= ? LIMIT 1",
                        (day.isoformat(), f"{now:%H:%M}")).fetchone()
    if now.time() >= CHECK_IN and (state["arrivals_done_on"] != day.isoformat() or here):
        done["arrivals"] = process_arrivals(conn, day, now.time())
    if any(done.values()):
        from app.hotel import changes

        changes.bump()
    return done


def walk_in(conn: sqlite3.Connection) -> dict:
    """A guest without reservation arrives today and waits in the lobby (a free, clean room is reserved)."""
    today = current_date(conn)
    rng = random.Random(datetime.now().timestamp())  # walk-ins are meant to vary
    nights = rng.randint(1, 4)
    free = [r for r in _free_rooms(conn, today, today + timedelta(days=nights))
            if conn.execute("SELECT cleaning_status FROM rooms WHERE number = ?", (r,)).fetchone()[0]
            in ("clean", "inspected")]  # same rule as check-in: a room being cleaned is not ready either
    if not free:
        raise ValueError("No clean room is free for a walk-in guest.")
    booking = _book(conn, rng, rng.choice(free), today, nights, "confirmed")
    conn.execute("UPDATE bookings SET arrived_at = ? WHERE room_number = ? AND check_in = ? AND status = 'confirmed'",
                 (clock.iso(conn), booking["room"], booking["check_in"]))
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
