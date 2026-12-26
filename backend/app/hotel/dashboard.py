"""Overview for the management and preventive maintenance (Version 11). Plain SQL over what the hotel stores anyway.

Learning note – a dashboard answers questions, it does not list data. Each number here belongs to one: Are we full?
Is somebody waiting? Does the team keep up? Are the guests happy? Everything else stays in the detail views.
"""

import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta

from app.hotel import appointments, changes, clock, day_report, guest_service, satisfaction, simulation, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate


def _occupancy(conn: sqlite3.Connection, day: date) -> int:
    return conn.execute("SELECT COUNT(DISTINCT room_number) FROM bookings WHERE status IN ('confirmed', 'checked_in', "
                        "'checked_out') AND check_in <= ? AND check_out > ? AND NOT (status = 'checked_out' AND check_out > ?)",
                        (day.isoformat(), day.isoformat(), day.isoformat())).fetchone()[0]


def _revenue(conn: sqlite3.Connection, day: date) -> dict:
    d = day.isoformat()
    rooms = conn.execute("SELECT COALESCE(SUM(rate_per_night), 0), COUNT(*) FROM bookings WHERE status IN "
                         "('confirmed', 'checked_in') AND check_in <= ? AND check_out > ?", (d, d)).fetchone()
    orders = conn.execute("SELECT COALESCE(SUM(total), 0) FROM room_service_orders WHERE status != 'cancelled' "
                          "AND substr(created_at, 1, 10) = ?", (d,)).fetchone()[0]
    spa = conn.execute("SELECT COALESCE(SUM(price), 0) FROM appointments WHERE status = 'booked' AND day = ?", (d,)).fetchone()[0]
    return {"rooms": round(rooms[0], 2), "room_service": round(orders, 2), "spa": round(spa, 2),
            "total": round(rooms[0] + orders + spa, 2), "average_rate": round(rooms[0] / rooms[1], 2) if rooms[1] else None}


def build(conn: sqlite3.Connection) -> dict:
    now = clock.now(conn)
    today = now.date()
    total = conn.execute("SELECT COUNT(*) FROM rooms WHERE status = 'in_service'").fetchone()[0]
    open_rows = conn.execute("SELECT department, priority, status, created_at FROM service_requests "
                             "WHERE status IN ('open', 'in_progress')").fetchall()
    departments = []
    staff = team.list_staff(conn)
    for dept, label in day_report.DEPARTMENTS.items():
        mine = [r for r in open_rows if r["department"] == dept]
        waiting = [(now - datetime.fromisoformat(r["created_at"])).total_seconds() / 60 for r in mine if r["status"] == "open"]
        departments.append({
            "department": dept, "label": label, "open": sum(r["status"] == "open" for r in mine),
            "in_progress": sum(r["status"] == "in_progress" for r in mine), "urgent": sum(r["priority"] == "urgent" for r in mine),
            "longest_wait": max(0, round(max(waiting))) if waiting else None,
            "on_duty": [s.first_name for s in staff if s.handles(dept) and s.presence == "on_duty"]})
    reports = [day_report.build(conn, today - timedelta(days=i)) for i in range(6, -1, -1)]
    report = reports[-1]
    return {
        "now": now.isoformat(timespec="minutes"), "date": today, "guests": simulation.summary(conn),
        "occupancy": {"today": _occupancy(conn, today), "rooms": total,
                      "next": [{"day": today + timedelta(days=i), "rooms": _occupancy(conn, today + timedelta(days=i))} for i in range(14)]},
        "unhappy": [g["name"] + f" (Zimmer {g['room']})" for g in satisfaction.overview(conn)["guests"] if g["level"] == "unhappy"],
        "revenue": _revenue(conn, today), "departments": departments,
        "requests": {"today": report["totals"]["requests"], "reaction": report["reaction"], "completion": report["completion"],
                     "days": [{"day": r["date"], "requests": r["totals"]["requests"], "reaction": r["reaction"]["median"]} for r in reports]},
        "ai": {"messages": report["ai"]["messages"], "accuracy": report["ai"]["accuracy"], "failed": report["ai"]["failed"], "latency_s": report["ai"]["latency_s"]["median"]},
        "ratings": {k: v for k, v in guest_service.service_summary(conn, 3).items()},
        "lobby": simulation.lobby(conn), "appointments": appointments.for_day(conn, today),
        "findings": report["findings"], "maintenance": maintenance_hints(conn), "simulated": True,
    }


# --- Preventive maintenance -------------------------------------------------------------------------------------

# The model writes free-text categories ("ac", "Klimaanlage", "air_conditioning") – these words bring them together.
DEVICES = {
    "Klimaanlage/Heizung": r"klima|air.?con|\bac\b|heiz|heat|climatis|aire acond|riscald|aria condiz",
    "Abfluss/Sanitär": r"abfluss|drain|verstopf|toilet|wc|dusch|shower|wasser|water|waschbecken|sink|bouch|desag|scaric",
    "Fernseher": r"fernseh|\btv\b|télé|televis",
    "WLAN": r"wlan|wi-?fi|internet",
    "Licht/Elektrik": r"licht|light|lampe|steckdose|strom|electric|lumière|luz|luce",
    "Tür/Schloss": r"schloss|tür|door|lock|safe|tresor",
}
LOOK_BACK_DAYS = 45
MIN_DEFECTS = 2  # the same device in the same room


def _device(text: str) -> str | None:
    return next((name for name, pattern in DEVICES.items() if re.search(pattern, text, re.IGNORECASE)), None)


def maintenance_hints(conn: sqlite3.Connection) -> list[dict]:
    """Rooms where the same thing broke repeatedly and nobody has ordered an inspection since."""
    since = (clock.now(conn) - timedelta(days=LOOK_BACK_DAYS)).isoformat()
    defects: dict[tuple[str, str], list] = defaultdict(list)
    for r in conn.execute("SELECT * FROM service_requests WHERE department = 'maintenance' AND created_at >= ? "
                          "AND category != 'preventive' ORDER BY created_at", (since,)):
        if device := _device(f"{r['category']} {r['description']}"):
            defects[(r["room_number"], device)].append(r)
    planned = {(r["room_number"], _device(r["description"])): r["created_at"] for r in conn.execute(
        "SELECT room_number, description, created_at FROM service_requests WHERE category = 'preventive' "
        "AND created_at >= ? ORDER BY created_at", (since,))}
    out = []
    for (room, device), rows in defects.items():
        after = [r for r in rows if r["created_at"] > planned.get((room, device), "")]
        if len(after) >= MIN_DEFECTS:
            out.append({"room": room, "device": device, "count": len(after), "last": after[-1]["created_at"],
                        "text": f"Zimmer {room}: {device} war in {LOOK_BACK_DAYS} Tagen {len(after)}-mal defekt."})
    return sorted(out, key=lambda h: (-h["count"], h["room"]))


def order_maintenance(conn: sqlite3.Connection, room: str, device: str) -> int:
    hint = next((h for h in maintenance_hints(conn) if h["room"] == room and h["device"] == device), None)
    if hint is None:
        raise repo.NotFoundError("Für dieses Zimmer gibt es keinen offenen Wartungsvorschlag.")
    request = repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department="maintenance", category="preventive", priority="low",
        description=f"Vorbeugende Wartung: {device} prüfen ({hint['count']}-mal defekt in {LOOK_BACK_DAYS} Tagen)"))
    conn.execute("UPDATE service_requests SET created_by = 'staff' WHERE id = ?", (request.id,))
    conn.commit()
    changes.bump()
    return request.id
