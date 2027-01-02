"""Guest self-service (Version 10): order from the menu without the chat, rate requests, orders and answers.

Learning notes
- Not every task needs a language model. Reading a menu and adding things up is faster and safer with a plain list;
  the agent stays for advice ("something vegan and light?"). Both ways share the SAME rules (`check_special_request`,
  `quote_room_service`) – otherwise the second entrance would bypass the protection of the first.
- The browser never decides about money: it sends item ids, the server prices them. The total the guest saw is sent
  along only to be compared – if it differs, nothing is ordered.
- Version 16: the same goes for allergies. The menu in the app shows the warning, but the server decides that there is one.
- A rating belongs to something that really happened to this guest: the server looks the request, order or answer
  up itself instead of believing the text the browser sends.
"""

import sqlite3
from datetime import time

from app.hotel import allergies, changes, clock
from app.hotel import repository as repo
from app.hotel.models import Booking, OrderLine, RoomServiceOrder, RoomServiceQuote

MAX_COMMENT = 300


class ServiceError(ValueError):
    """The guest can do something about it (shown in the guest UI via its code)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class AllergyError(ServiceError):
    """Nothing was ordered: the guest has to confirm the warning first."""

    def __init__(self, warning: allergies.AllergyWarning):
        super().__init__("allergy", "This order contains a dish that does not go with an allergy the guest named")
        self.warning = warning


def respect_allergies(conn: sqlite3.Connection, quote: RoomServiceQuote, guest: allergies.Known, allergy_ok: bool) -> None:
    if not allergy_ok and (warning := allergies.check(conn, quote.lines, guest)) is not None:
        raise AllergyError(warning)


def current_booking(conn: sqlite3.Connection, room_number: str) -> Booking:
    booking = repo.get_current_booking_for_room(conn, room_number)
    if booking is None:
        raise repo.NotFoundError("No in-house guest in this room")
    return booking


# --- Menu and orders -------------------------------------------------------------------------------------------

def room_service_hours(conn: sqlite3.Connection) -> tuple[str, bool]:
    """('06:30-23:00', open right now on the hotel clock?)"""
    facility = next(f for f in repo.list_facilities(conn) if f.code == "ROOM_SERVICE")
    hours = facility.opening_hours["daily"]
    start, end = (time.fromisoformat(t.strip()) for t in hours.replace("–", "-").split("-"))
    return hours, start <= clock.now(conn).time() < end


def menu(conn: sqlite3.Connection) -> dict:
    hours, is_open = room_service_hours(conn)
    return {"open": is_open, "hours": hours, "items": repo.search_menu(conn, room_service_only=True)}


def place_order(conn: sqlite3.Connection, room_number: str, lines: list[OrderLine], special_requests: str | None,
                expected_total: float, guest: allergies.Known = allergies.Known(), allergy_ok: bool = False) -> RoomServiceOrder:
    booking = current_booking(conn, room_number)
    if not room_service_hours(conn)[1]:
        raise ServiceError("closed", "Room service is closed right now")
    wish = " ".join((special_requests or "").split()) or None
    if (problem := repo.special_request_problem(wish, room_number)) is not None:
        raise ServiceError("special_request", problem[1])
    try:
        quote = repo.quote_room_service(conn, lines)
    except repo.SoldOutError as exc:
        raise ServiceError("sold_out", str(exc)) from None
    if abs(quote.total - expected_total) > 0.005:
        raise ServiceError("price_changed", "Prices have changed – please check the order again")
    respect_allergies(conn, quote, guest, allergy_ok)
    try:
        return repo.create_room_service_order(conn, booking, quote, wish)
    except repo.SoldOutError as exc:
        raise ServiceError("sold_out", str(exc)) from None


# --- Ratings ---------------------------------------------------------------------------------------------------

def _store(conn: sqlite3.Connection, kind: str, ref: str, room: str | None, booking_id: int | None, score: int,
           comment: str | None, question: str | None = None, answer: str | None = None) -> dict:
    comment = " ".join((comment or "").split())[:MAX_COMMENT] or None
    if comment and repo.looks_sensitive(comment):
        comment = None  # card numbers, codes … do not belong in a rating – the score still counts
    conn.execute(
        "INSERT INTO guest_ratings (created_at, kind, ref, room_number, booking_id, score, comment, question, answer) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (kind, ref) DO UPDATE SET score = excluded.score, "
        "comment = excluded.comment, created_at = excluded.created_at",
        (clock.iso(conn), kind, ref, room, booking_id, score, comment, question, answer))
    conn.commit()
    changes.bump()
    return {"kind": kind, "ref": ref, "score": score, "comment": comment}


def rate_service(conn: sqlite3.Connection, room_number: str, kind: str, ref: int, score: int,
                 comment: str | None) -> dict:
    """1–5 stars for a finished request or a delivered order of the guest's own stay."""
    booking = current_booking(conn, room_number)
    table, finished = {"request": ("service_requests", "done"), "order": ("room_service_orders", "delivered")}[kind]
    row = conn.execute(f"SELECT status FROM {table} WHERE id = ? AND booking_id = ?", (ref, booking.id)).fetchone()
    if row is None:
        raise repo.NotFoundError("Nothing to rate here")  # does not reveal whether it exists for someone else
    if row["status"] != finished:
        raise ServiceError("not_finished", "This is not finished yet")
    return _store(conn, kind, str(ref), room_number, booking.id, score, comment)


def rate_answer(conn: sqlite3.Connection, trace, room_number: str | None, helpful: bool, comment: str | None) -> dict:
    """Thumbs up/down on an answer of the agent. Question and answer come from the server's own trace."""
    if trace is None or trace.room_number != room_number or not trace.final_answer:
        raise repo.NotFoundError("This answer is no longer known")
    booking = repo.get_current_booking_for_room(conn, room_number) if room_number else None
    question = None if repo.looks_sensitive(trace.user_input) else trace.user_input[:2000]
    return _store(conn, "answer", trace.id, room_number, booking.id if booking else None, int(helpful), comment,
                  question, trace.final_answer[:4000])


def ratings_for_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, int]:
    """{'request:12': 5, 'order:3': 4} – what the guest already rated."""
    return {f"{r['kind']}:{r['ref']}": r["score"] for r in conn.execute(
        "SELECT kind, ref, score FROM guest_ratings WHERE booking_id = ? AND kind != 'answer'", (booking_id,))}


def service_summary(conn: sqlite3.Connection, limit: int = 8) -> dict:
    """For the team: average, distribution and the newest ratings with what they are about."""
    dist = {n: 0 for n in range(1, 6)}
    for r in conn.execute("SELECT score, COUNT(*) AS n FROM guest_ratings WHERE kind != 'answer' GROUP BY score"):
        dist[r["score"]] = r["n"]
    count = sum(dist.values())
    rows = conn.execute(
        "SELECT g.kind, g.ref, g.room_number, g.score, g.comment, g.created_at, r.description, r.department, "
        "s.first_name AS staff FROM guest_ratings g "
        "LEFT JOIN service_requests r ON g.kind = 'request' AND r.id = CAST(g.ref AS INTEGER) "
        "LEFT JOIN staff s ON s.id = r.assigned_staff_id "
        "WHERE g.kind != 'answer' ORDER BY g.created_at DESC, g.id DESC LIMIT ?", (limit,))
    return {"count": count, "average": round(sum(k * v for k, v in dist.items()) / count, 2) if count else None,
            "distribution": dist, "latest": [dict(r) for r in rows]}


def answer_summary(conn: sqlite3.Connection, limit: int = 50) -> dict:
    """For the AI Lab: how often answers helped, and the ones that did not (newest first)."""
    row = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(score), 0) AS up FROM guest_ratings "
                       "WHERE kind = 'answer'").fetchone()
    latest = conn.execute("SELECT ref AS trace_id, created_at, room_number, score, comment, question, answer "
                          "FROM guest_ratings WHERE kind = 'answer' ORDER BY score, created_at DESC LIMIT ?", (limit,))
    return {"count": row["n"], "helpful": row["up"], "latest": [dict(r) for r in latest]}
