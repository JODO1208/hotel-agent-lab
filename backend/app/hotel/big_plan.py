"""One big order, one confirmation (Version 12): "Anniversary: massage at 5, then a table for two, check out later tomorrow".

Learning note – the saga pattern
Three bookings in three systems cannot share one database transaction (in a real hotel the spa, the restaurant and the front desk each have
their own software). A **saga** solves that: every step commits on its own, and for every step there is a **compensation** that takes it back.
If step 3 fails, the compensations of steps 2 and 1 run in reverse order. The guest gets everything or nothing – never half a wedding day.

Second half of the pattern: the log. `guest_plans` stores BEFORE every step what is about to happen and after it what has happened. If the
power fails in the middle, `recover` finds the unfinished plan at the next start and takes its steps back – including a step that was done but
not yet noted (`_find`).

Drafting and doing are strictly separate: `draft` only reads and calculates. What the guest confirms is that very draft – `carry_out` does not
look for other times. If a slot was given away in the meantime, the plan fails as a whole and the guest gets a new proposal.
"""

import json
import sqlite3
from datetime import date, datetime, timedelta

from app.hotel import appointments, changes, clock
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, current_booking
from app.hotel.models import Booking, ServiceRequestCreate

MINUTES = {"massage": 60, "table": 90}
PAUSE = 30  # minutes between two parts: changing, walking, breathing
FAVOURITE = {"massage": {"": "16:00", "morning": "10:00", "noon": "12:00", "afternoon": "15:00", "evening": "18:00"},
             "table": {"": "19:00", "morning": "12:00", "noon": "12:30", "afternoon": "18:00", "evening": "19:00"}}
FAR = 180  # a slot more than 3 hours away from the wanted time is no replacement, but another plan
LATE_DEFAULT = "13:00"
BOOKABLE = ("massage", "table")


def _at(day: date, time: str) -> datetime:
    return datetime.fromisoformat(f"{day.isoformat()}T{time.zfill(5)}")


def _overlaps(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]) -> bool:
    return any(start < b_end and end > b_start for b_start, b_end in busy)


def _wanted(kind: str, time: str) -> str:
    """"at 7" for dinner is 19:00: outside the opening hours of the morning, the afternoon is meant."""
    hour, minute = (int(x) for x in time.split(":"))
    first, last = (int(appointments.TIMES[kind][i].split(":")[0]) for i in (0, -1))
    return f"{hour + 12 if hour < first and first <= hour + 12 <= last else hour:02d}:{minute:02d}"


def draft(conn: sqlite3.Connection, room_number: str, wishes: list[dict]) -> dict:
    """Wishes → one plan with concrete times and prices. Reads only.

    A wish: kind (massage | table | late_checkout | request), day ("YYYY-MM-DD" | None), time ("HH:MM" | None), part ("" | morning | noon | …),
    relation ("" | after | before: to the wish named before it), people, people_assumed, text (only for requests).
    """
    booking = current_booking(conn, room_number)
    now = clock.now(conn)
    wishes = [{**w, "day": date.fromisoformat(w["day"]) if w.get("day") else None} for w in wishes]
    busy = []  # what the guest has already booked counts as taken
    for a in appointments.for_booking(conn, booking.id):
        start = _at(date.fromisoformat(a["day"]), a["time"])
        busy.append((start, start + timedelta(minutes=MINUTES[a["kind"]])))
    items: list[dict | None] = [None] * len(wishes)
    # Fixed times first: "a table at 7, and a massage before" can only be solved once the table has its place
    order = sorted(range(len(wishes)), key=lambda i: (wishes[i].get("time") is None, i))
    days = _days(wishes, now.date())
    for i in order:
        w = wishes[i]
        if w["kind"] == "late_checkout":
            items[i] = _late_checkout(conn, booking, w)
        elif w["kind"] == "request":
            items[i] = {"kind": "request", "day": days[i].isoformat(), "time": w.get("time"), "text": w["text"], "price": 0.0, "hints": ["team_checks"]}
        else:
            other = items[i - 1] if i and w.get("relation") else None
            if other is None and i + 1 < len(wishes) and (turned := {"after": "before", "before": "after"}.get(wishes[i + 1].get("relation") or "")):
                other, w = items[i + 1], {**w, "relation": turned}  # "a massage, then a table at 2": the table has its place already, so the massage comes before it
            items[i] = _appointment(conn, booking, w, days[i], other if other and other.get("time") and not other.get("problem") else None, busy, now)
    possible = [i for i in items if not i.get("problem")]
    possible.sort(key=lambda i: (i["day"], i.get("time") or "24:00"))
    return {"items": possible, "impossible": [i for i in items if i.get("problem")], "total": round(sum(i["price"] for i in possible), 2)}


def _days(wishes: list[dict], today: date) -> list[date]:
    """A wish without a day belongs to the day named last ("tomorrow a massage at 11 and dinner at 7"). Check-out has its own day."""
    current, out = today, []
    for w in wishes:
        if w.get("day") and w["kind"] != "late_checkout":
            current = w["day"]
        out.append(w.get("day") or current)
    return out


def _appointment(conn, booking: Booking, w: dict, day: date, before: dict | None, busy: list, now: datetime) -> dict:
    kind, people = w["kind"], max(1, min(w.get("people") or 1, appointments.MAX_PEOPLE[w["kind"]]))
    item = {"kind": kind, "day": day.isoformat(), "time": None, "people": people, "price": 0.0, "hints": []}
    if not booking.check_in <= day <= booking.check_out:
        return {**item, "problem": "stay"}
    wanted = _wanted(kind, w["time"]) if w.get("time") else None
    if wanted and _at(day, wanted) <= now and not w.get("day") and day + timedelta(days=1) <= booking.check_out:
        day += timedelta(days=1)  # "massage at 5 pm", said at 6 pm
        item["day"] = day.isoformat()
        item["hints"].append("tomorrow")
    earliest = latest = None
    if before and before["day"] == day.isoformat() and w.get("relation") in ("after", "before"):
        start = _at(day, before["time"])
        if w["relation"] == "after":
            earliest = start + timedelta(minutes=MINUTES.get(before["kind"], 0) + PAUSE)
        else:
            latest = start - timedelta(minutes=MINUTES[kind] + PAUSE)
    target = _at(day, wanted) if wanted else earliest or latest or _at(day, FAVOURITE[kind][w.get("part") or ""])
    length, choice = timedelta(minutes=MINUTES[kind]), []
    try:
        slots = appointments.free_times(conn, kind, day, people)
    except ServiceError as exc:
        return {**item, "problem": exc.code}
    for s in slots:
        start = _at(day, s["time"])
        if (not s["free"] or _overlaps(start, start + length, busy) or (earliest and start < earliest) or (latest and start > latest)
                or (wanted and abs((start - target).total_seconds()) > FAR * 60)):
            continue
        choice.append((abs((start - target).total_seconds()), start))
    if not choice:
        return {**item, "time": wanted, "problem": "taken"}
    start = min(choice)[1]
    busy.append((start, start + length))
    item["time"] = f"{start:%H:%M}"
    item["price"] = appointments.massage_price(conn) * people if kind == "massage" else 0.0
    if wanted and item["time"] != wanted:
        item["hints"].append("moved")
        item["wanted"] = wanted
    elif not wanted:
        item["hints"].append("suggested")
    if w.get("people_assumed"):
        item["hints"].append("people_assumed")
    return item


def _late_checkout(conn, booking: Booking, w: dict) -> dict:
    wanted = w.get("time") or LATE_DEFAULT
    if int(wanted.split(":")[0]) < 7:  # "check out at 2"
        wanted = f"{int(wanted.split(':')[0]) + 12:02d}:{wanted.split(':')[1]}"
    item = {"kind": "late_checkout", "day": booking.check_out.isoformat(), "time": wanted, "price": 0.0, "hints": []}
    if booking.late_checkout_until and booking.late_checkout_until >= wanted:
        return {**item, "time": booking.late_checkout_until, "problem": "already"}
    quote = repo.quote_late_checkout(conn, booking, wanted)
    if not quote.possible and quote.latest_possible > quote.regular_check_out and wanted > quote.latest_possible:
        item["hints"].append("moved")
        item["wanted"], item["time"] = wanted, quote.latest_possible
        quote = repo.quote_late_checkout(conn, booking, quote.latest_possible)
    if not quote.possible:
        return {**item, "problem": "next_guest" if booking.status == "checked_in" else "stay"}
    if not w.get("time"):
        item["hints"].append("suggested")
    if w.get("day") and w["day"] != booking.check_out:
        item["hints"].append("other_day")  # "tomorrow", but the stay ends the day after
    item["price"] = float(quote.fee)
    return item


# --- The saga ------------------------------------------------------------------------------------------------

def _do(conn: sqlite3.Connection, room_number: str, item: dict) -> dict:
    """One step. Returns what is needed to take it back."""
    if item["kind"] in BOOKABLE:
        done = appointments.book(conn, room_number, item["kind"], date.fromisoformat(item["day"]), item["time"], item["people"])
        if round(done["price"], 2) != round(item["price"], 2):  # the guest agreed to another price
            _undo(conn, {"appointment": done["id"]})
            raise ServiceError("price", "The price has changed")
        return {"appointment": done["id"]}
    booking = current_booking(conn, room_number)
    if item["kind"] == "late_checkout":
        quote = repo.quote_late_checkout(conn, booking, item["time"])
        if not quote.possible or round(quote.fee, 2) != round(item["price"], 2) or booking.check_out.isoformat() != item["day"]:
            raise ServiceError("late_checkout", quote.reason)
        before = booking.late_checkout_until
        repo.apply_late_checkout(conn, booking, quote)
        return {"late_checkout": booking.id, "before": before}
    when = f"{item['day']} {item['time'] or ''}".strip()
    request = repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room_number, department="front_desk", category="special_wish", description=f"{item['text']} ({when})"[:500], booking_id=booking.id))
    return {"request": request.id}


def _undo(conn: sqlite3.Connection, step: dict) -> None:
    """The compensation. It must work whenever it is needed – so it does not ask whether a guest could still cancel."""
    if "appointment" in step:
        conn.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ?", (step["appointment"],))
    elif "late_checkout" in step:
        conn.execute("UPDATE bookings SET late_checkout_until = ? WHERE id = ?", (step["before"], step["late_checkout"]))
        conn.execute("DELETE FROM booking_changes WHERE id = (SELECT MAX(id) FROM booking_changes WHERE booking_id = ? AND change = 'late_checkout')",
                     (step["late_checkout"],))
    elif "request" in step:
        conn.execute("UPDATE service_requests SET status = 'cancelled' WHERE id = ? AND status != 'done'", (step["request"],))
    conn.commit()


def _save(conn: sqlite3.Connection, plan_id: int, status: str, steps: list[dict], reason: str | None = None) -> None:
    conn.execute("UPDATE guest_plans SET status = ?, steps = ?, reason = ? WHERE id = ?", (status, json.dumps(steps), reason, plan_id))
    conn.commit()


def _take_back(conn: sqlite3.Connection, plan_id: int, steps: list[dict], reason: str) -> None:
    left = list(steps)
    while left:  # last in, first out
        _undo(conn, left[-1])
        left.pop()
        _save(conn, plan_id, "running", left, reason)
    _save(conn, plan_id, "rolled_back", [], reason)


def carry_out(conn: sqlite3.Connection, room_number: str, items: list[dict]) -> dict:
    """Everything or nothing."""
    booking = current_booking(conn, room_number)
    plan_id = conn.execute("INSERT INTO guest_plans (booking_id, created_at, items, status, steps) VALUES (?, ?, ?, 'running', '[]')",
                           (booking.id, clock.iso(conn), json.dumps(items, ensure_ascii=False))).lastrowid
    conn.commit()
    steps: list[dict] = []
    for item in items:
        _save(conn, plan_id, "running", [*steps, {"trying": item, "before": booking.late_checkout_until}])
        try:
            steps.append(_do(conn, room_number, item))
        except (ServiceError, repo.NotFoundError, ValueError, sqlite3.Error) as exc:
            conn.rollback()
            reason = getattr(exc, "code", type(exc).__name__)
            _take_back(conn, plan_id, steps, f"{item['kind']}: {reason}")
            changes.bump()
            return {"status": "rolled_back", "plan_id": plan_id, "failed": {"kind": item["kind"], "day": item["day"], "time": item.get("time"), "reason": reason},
                    "undone": len(steps), "items": items}
        _save(conn, plan_id, "running", steps)
    _save(conn, plan_id, "done", steps)
    changes.bump()
    return {"status": "booked", "plan_id": plan_id, "items": items, "total": round(sum(i["price"] for i in items), 2)}


def recover(conn: sqlite3.Connection) -> int:
    """After a crash: a plan that was still running is taken back. Called at the start, before any guest can book."""
    rows = conn.execute("SELECT * FROM guest_plans WHERE status = 'running'").fetchall()
    for r in rows:
        steps = json.loads(r["steps"])
        if steps and "trying" in steps[-1]:
            steps[-1:] = _find(conn, r, steps[-1])
        _take_back(conn, r["id"], steps, "power failure")
    return len(rows)


def _find(conn: sqlite3.Connection, plan, step: dict) -> list[dict]:
    """The power failed during this step: was it done before the light went out?"""
    item, since = step["trying"], (plan["booking_id"], plan["created_at"])
    if item["kind"] in BOOKABLE:
        row = conn.execute("SELECT id FROM appointments WHERE booking_id = ? AND created_at >= ? AND kind = ? AND day = ? AND time = ? AND status = 'booked'",
                           (*since, item["kind"], item["day"], item["time"])).fetchone()
        return [{"appointment": row["id"]}] if row else []
    if item["kind"] == "late_checkout":
        row = conn.execute("SELECT id FROM booking_changes WHERE booking_id = ? AND created_at >= ? AND change = 'late_checkout'", since).fetchone()
        return [{"late_checkout": plan["booking_id"], "before": step["before"]}] if row else []
    row = conn.execute("SELECT id FROM service_requests WHERE booking_id = ? AND created_at >= ? AND category = 'special_wish' AND description LIKE ?",
                       (*since, item["text"].replace("%", "") + "%")).fetchone()
    return [{"request": row["id"]}] if row else []
