"""Team view (Version 6.1): staff work through the requests the AI front desk created.

Learning notes
- A ticket has a **life cycle** – a small state machine:

      open ──claim──▶ in_progress ──complete──▶ done
       ▲                │   │
       └────release─────┘   └─reassign (wrong department) ──▶ open in the other department

  Every transition is checked here (who may do what, in which state) – not in the UI and not by an LLM.
- Every action is written to `request_events`: an **audit trail** (who did what, when). The same log is the
  raw material for the AI: "reassigned from housekeeping to maintenance" is a human label saying the
  agent routed the request wrongly (used for routing feedback in Version 6.2).
- Internal notes (resolution notes, questions to the front desk) never reach the guest or the agent.
"""

import re
import sqlite3
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.hotel import changes, clock
from app.hotel.models import Department, Priority
from app.hotel.repository import NotFoundError, get_room

StaffDepartment = Literal["housekeeping", "maintenance", "front_desk", "room_service"]
TICKET_DEPARTMENTS = ("housekeeping", "maintenance", "front_desk")  # departments that work on service requests
DEPARTMENT_LABEL = {"housekeeping": "Housekeeping", "maintenance": "Technik", "front_desk": "Rezeption",
                    "room_service": "Küche"}


class TeamError(ValueError):
    """An action that is not allowed in the current state (shown to the staff member)."""


Presence = Literal["on_duty", "break", "off"]


class Staff(BaseModel):
    id: int
    first_name: str
    last_name: str
    department: StaffDepartment
    role: Literal["staff", "lead"]
    presence: Presence = "on_duty"
    autopilot: bool = True  # Version 7.1: simulated by the staff autopilot (when it runs) or played by a person
    shift: str | None = None  # "07:00–15:30" (label)
    shift_start: str | None = None  # Version 7.4: own shift per person, night shifts end the next morning
    shift_end: str | None = None
    break_at: str | None = None
    covers: list[str] = Field(default_factory=list)  # departments this person stands in for (night porter)

    def handles(self, department: str) -> bool:
        return department == self.department or department in self.covers


class AlertInfo(BaseModel):
    id: int
    staff_id: int
    staff_name: str
    status: Literal["pending", "accepted", "declined", "cancelled"]
    reason: str


class RequestEvent(BaseModel):
    id: int
    kind: str
    staff_id: int | None
    staff_name: str | None
    text: str | None
    from_department: str | None
    to_department: str | None
    related_request_id: int | None
    created_at: str


class TeamRequest(BaseModel):
    """A service request as the team sees it – including internal fields."""

    id: int
    room_number: str
    guest_name: str | None
    department: Department
    category: str
    description: str
    priority: Priority
    status: Literal["open", "in_progress", "done", "cancelled"]
    created_at: str
    updated_at: str
    created_by: str
    assigned_staff_id: int | None
    assigned_to: str | None
    parent_id: int | None
    resolution_note: str | None
    completed_at: str | None
    source_message: str | None = None  # the guest's own words (Version 6.2) – helps staff and routing feedback
    open_question: bool = False  # a question to the front desk is waiting for an answer
    people_needed: int = 1
    team: list[str] = Field(default_factory=list)  # assignee + staff who accepted an alert
    alerts: list[AlertInfo] = Field(default_factory=list)
    cleanup_suggested: bool = False  # repair that probably leaves dirt -> pre-tick "request cleaning"
    reopened: int = 0  # Version 13: the guest said "the problem is still there"
    escalated: bool = False  # Version 6.3: nobody accepted in time – lead / shift lead was alerted
    events: list[RequestEvent] = Field(default_factory=list)


def _now(conn: sqlite3.Connection) -> str:
    """Hotel time (Version 7.1) – not the system clock, so simulated days stay consistent."""
    return clock.iso(conn)


def _staff(row) -> Staff:
    data = dict(row)
    data["covers"] = [d for d in (data.get("covers") or "").split(",") if d]
    start, end = data.get("shift_start"), data.get("shift_end")
    return Staff(**data, shift=f"{start}–{end}" if start and end else None)


def list_staff(conn: sqlite3.Connection) -> list[Staff]:
    return [_staff(r) for r in conn.execute("SELECT * FROM staff ORDER BY department, CASE role WHEN 'lead' THEN 0 ELSE 1 END, first_name")]


def get_staff(conn: sqlite3.Connection, staff_id: int) -> Staff:
    row = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Unknown staff member {staff_id}")
    return _staff(row)


_SELECT = """
SELECT r.*, s.first_name || ' ' || substr(s.last_name, 1, 1) || '.' AS assigned_to,
       g.last_name AS guest_name
FROM service_requests r
LEFT JOIN staff s ON s.id = r.assigned_staff_id
LEFT JOIN bookings b ON b.id = r.booking_id
LEFT JOIN guests g ON g.id = b.guest_id
"""


def _open_questions(conn: sqlite3.Connection) -> set[int]:
    """Requests whose latest question has no later answer."""
    rows = conn.execute("""
        SELECT q.request_id FROM request_events q
        WHERE q.kind = 'question' AND NOT EXISTS (
            SELECT 1 FROM request_events a WHERE a.request_id = q.request_id AND a.kind = 'answer' AND a.id > q.id)
    """)
    return {r[0] for r in rows}


def _alerts(conn: sqlite3.Connection, request_id: int) -> list[AlertInfo]:
    return [AlertInfo(**dict(r)) for r in conn.execute("""
        SELECT a.id, a.staff_id, s.first_name || ' ' || substr(s.last_name, 1, 1) || '.' AS staff_name, a.status, a.reason
        FROM alerts a JOIN staff s ON s.id = a.staff_id WHERE a.request_id = ? ORDER BY a.id""", (request_id,))]


def _enrich(conn: sqlite3.Connection, row, questions: set[int], events: bool = False) -> TeamRequest:
    data = dict(row)
    alerts = _alerts(conn, data["id"])
    team = ([data["assigned_to"]] if data.get("assigned_to") else []) + [
        a.staff_name for a in alerts if a.status == "accepted" and a.staff_id != data.get("assigned_staff_id")]
    escalated = conn.execute("SELECT 1 FROM request_events WHERE request_id = ? AND kind = 'escalated' LIMIT 1",
                             (data["id"],)).fetchone() is not None
    extra = {"open_question": data["id"] in questions, "alerts": alerts, "team": team, "escalated": escalated,
             "cleanup_suggested": data["department"] == "maintenance" and bool(
                 _DIRTY.search(f"{data['category']} {data['description']} {data.get('resolution_note') or ''}"))}
    if events:
        extra["events"] = [RequestEvent(**dict(e)) for e in conn.execute("""
            SELECT e.*, s.first_name || ' ' || substr(s.last_name, 1, 1) || '.' AS staff_name
            FROM request_events e LEFT JOIN staff s ON s.id = e.staff_id
            WHERE e.request_id = ? ORDER BY e.id""", (data["id"],))]
    return TeamRequest(**data, **extra)


def list_requests(conn: sqlite3.Connection, department: str | None = None, include_done: bool = True,
                  limit: int = 200) -> list[TeamRequest]:
    clauses, params = [], []
    if department:
        clauses.append("r.department = ?")
        params.append(department)
    if not include_done:
        clauses.append("r.status IN ('open', 'in_progress')")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    order = (" ORDER BY CASE r.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,"
             " r.created_at DESC LIMIT ?")
    rows = conn.execute(_SELECT + where + order, [*params, limit]).fetchall()
    questions = _open_questions(conn)
    return [_enrich(conn, r, questions) for r in rows]


def list_open_questions(conn: sqlite3.Connection) -> list[TeamRequest]:
    """For the front desk: requests of other departments with an unanswered question."""
    ids = _open_questions(conn)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(_SELECT + f" WHERE r.id IN ({marks}) ORDER BY r.updated_at DESC", list(ids)).fetchall()
    return [_enrich(conn, r, ids) for r in rows]


def get_request(conn: sqlite3.Connection, request_id: int) -> TeamRequest:
    row = conn.execute(_SELECT + " WHERE r.id = ?", (request_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Unknown request {request_id}")
    return _enrich(conn, row, _open_questions(conn), events=True)


def log_event(conn: sqlite3.Connection, request_id: int, kind: str, staff_id: int | None = None,
              text: str | None = None, from_department: str | None = None, to_department: str | None = None,
              related_request_id: int | None = None) -> None:
    conn.execute(
        "INSERT INTO request_events (request_id, staff_id, kind, text, from_department, to_department, "
        "related_request_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (request_id, staff_id, kind, text, from_department, to_department, related_request_id, _now(conn)),
    )
    changes.bump()  # live updates (Version 6.3): every logged action is a visible change


def _clean(text: str | None, limit: int = 500) -> str | None:
    text = (text or "").strip()
    if len(text) > limit:
        raise TeamError(f"Text is too long (max {limit} characters).")
    return text or None


# Repairs that usually leave dirt behind (water, drilling, glass, dust …) -> suggest cleaning afterwards
_DIRTY = re.compile(r"wasser|leck|rohr|toilette|abfluss|dusche|decke|wand|bohr|staub|schmutz|dreck|scherben|glas|"
                     r"silikon|leak|water|pipe|toilet|drain|ceiling|drill|dust|dirt|glass|plumbing", re.I)


def _own_department(staff: Staff, req: TeamRequest) -> None:
    if not staff.handles(req.department):  # own department, or one the person stands in for (night porter)
        raise TeamError(f"This request belongs to {req.department}, not to {staff.department}.")


def claim(conn: sqlite3.Connection, request_id: int, staff_id: int) -> TeamRequest:
    staff, req = get_staff(conn, staff_id), get_request(conn, request_id)
    _own_department(staff, req)
    if req.status != "open":
        raise TeamError(f"Already {req.status.replace('_', ' ')}" + (f" ({req.assigned_to})" if req.assigned_to else ""))
    conn.execute("UPDATE service_requests SET status = 'in_progress', assigned_staff_id = ?, updated_at = ? "
                 "WHERE id = ?", (staff.id, _now(conn), request_id))
    log_event(conn, request_id, "claimed", staff.id)
    conn.commit()
    return get_request(conn, request_id)


def release(conn: sqlite3.Connection, request_id: int, staff_id: int, reason: str | None = None) -> TeamRequest:
    staff, req = get_staff(conn, staff_id), get_request(conn, request_id)
    _own_department(staff, req)
    if req.status != "in_progress":
        raise TeamError("Only requests in progress can be handed back.")
    conn.execute("UPDATE service_requests SET status = 'open', assigned_staff_id = NULL, updated_at = ? WHERE id = ?",
                 (_now(conn), request_id))
    log_event(conn, request_id, "released", staff.id, _clean(reason))
    conn.commit()
    return get_request(conn, request_id)


def complete(conn: sqlite3.Connection, request_id: int, staff_id: int, note: str | None = None,
             request_cleanup: bool = False) -> TeamRequest:
    """Finish a request. Open follow-ups do NOT block it – the follow-up is its own request.
    `request_cleanup`: a repair left dirt -> housekeeping gets a linked follow-up automatically."""
    staff, req = get_staff(conn, staff_id), get_request(conn, request_id)
    _own_department(staff, req)
    if req.status != "in_progress":
        raise TeamError("Claim the request first, then complete it.")
    note = _clean(note)
    now = _now(conn)
    conn.execute("UPDATE service_requests SET status = 'done', resolution_note = ?, completed_at = ?, updated_at = ?, "
                 "assigned_staff_id = COALESCE(assigned_staff_id, ?) WHERE id = ?",
                 (note, now, now, staff.id, request_id))
    conn.execute("UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE request_id = ? AND status = 'pending'",
                 (now, request_id))
    if req.department == "housekeeping" and req.category in ("departure_cleaning", "cleaning"):
        # Version 6.4: the room is ready for the next guest
        conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (req.room_number,))
    from app.hotel import stock

    stock.request_done(conn, request_id, req.category, req.department, req.description)
    log_event(conn, request_id, "completed", staff.id, note)
    conn.commit()
    if req.category == "fire_damage":  # Version 8.1: repaired after the fire drill – the room needs a cleaning first
        conn.execute("UPDATE rooms SET status = 'in_service', cleaning_status = 'dirty' WHERE number = ?", (req.room_number,))
        conn.commit()
        request_cleanup = True
    if request_cleanup and req.department != "housekeeping":
        follow_up(conn, request_id, staff_id, "housekeeping",
                  f"Nachreinigung nach Reparatur: {req.description}"[:500])
    return get_request(conn, request_id)


def reassign(conn: sqlite3.Connection, request_id: int, staff_id: int, to_department: str,
             reason: str | None = None) -> TeamRequest:
    """'Wrong department' – the request moves on, and the correction is logged as feedback on the AI routing."""
    staff, req = get_staff(conn, staff_id), get_request(conn, request_id)
    _own_department(staff, req)
    if to_department not in TICKET_DEPARTMENTS or to_department == req.department:
        raise TeamError("Choose a different department.")
    if req.status not in ("open", "in_progress"):
        raise TeamError("Completed requests cannot be reassigned.")
    conn.execute("UPDATE service_requests SET department = ?, status = 'open', assigned_staff_id = NULL, "
                 "updated_at = ? WHERE id = ?", (to_department, _now(conn), request_id))
    log_event(conn, request_id, "reassigned", staff.id, _clean(reason), req.department, to_department)
    conn.commit()
    return get_request(conn, request_id)


def follow_up(conn: sqlite3.Connection, request_id: int, staff_id: int, department: str, description: str,
              priority: Priority = "normal") -> TeamRequest:
    """E.g. maintenance repaired the TV and asks housekeeping to clean up afterwards."""
    staff, parent = get_staff(conn, staff_id), get_request(conn, request_id)
    if department not in TICKET_DEPARTMENTS:
        raise TeamError("Unknown department.")
    description = _clean(description)
    if not description:
        raise TeamError("Describe what needs to be done.")
    get_room(conn, parent.room_number)
    booking = conn.execute("SELECT booking_id FROM service_requests WHERE id = ?", (request_id,)).fetchone()[0]
    now = _now(conn)
    cur = conn.execute(
        "INSERT INTO service_requests (booking_id, room_number, department, category, description, priority, status, "
        "created_at, updated_at, parent_id, created_by) VALUES (?, ?, ?, 'follow_up', ?, ?, 'open', ?, ?, ?, 'staff')",
        (booking, parent.room_number, department, description, priority, now, now, request_id),
    )
    child = cur.lastrowid
    log_event(conn, child, "created", staff.id, description, staff.department, department, related_request_id=request_id)
    log_event(conn, request_id, "follow_up", staff.id, description, staff.department, department,
              related_request_id=child)
    conn.commit()
    dispatch(conn, child)  # alert the right person in the other department
    return get_request(conn, child)


def ask_front_desk(conn: sqlite3.Connection, request_id: int, staff_id: int, text: str) -> TeamRequest:
    staff = get_staff(conn, staff_id)
    get_request(conn, request_id)
    text = _clean(text)
    if not text:
        raise TeamError("Write your question.")
    log_event(conn, request_id, "question", staff.id, text, staff.department, "front_desk")
    conn.execute("UPDATE service_requests SET updated_at = ? WHERE id = ?", (_now(conn), request_id))
    conn.commit()
    return get_request(conn, request_id)


def answer_question(conn: sqlite3.Connection, request_id: int, staff_id: int, text: str) -> TeamRequest:
    staff = get_staff(conn, staff_id)
    if staff.department != "front_desk":
        raise TeamError("Only the front desk answers questions.")
    req = get_request(conn, request_id)
    if not req.open_question:
        raise TeamError("There is no open question on this request.")
    text = _clean(text)
    if not text:
        raise TeamError("Write your answer.")
    log_event(conn, request_id, "answer", staff.id, text, "front_desk")
    conn.execute("UPDATE service_requests SET updated_at = ? WHERE id = ?", (_now(conn), request_id))
    conn.commit()
    return get_request(conn, request_id)


# --- Kitchen: room-service orders ------------------------------------------------------------------

ORDER_FLOW = {"placed": "preparing", "preparing": "delivered"}


def list_kitchen_orders(conn: sqlite3.Connection) -> list[dict]:
    from app.hotel import kitchen

    orders, left = [], kitchen.remaining(conn)
    for o in conn.execute("SELECT * FROM room_service_orders ORDER BY created_at DESC LIMIT 50"):
        items = conn.execute(
            "SELECT oi.quantity, m.name_de, m.name_en FROM room_service_order_items oi "
            "JOIN menu_items m ON m.id = oi.menu_item_id WHERE oi.order_id = ?", (o["id"],)).fetchall()
        orders.append({**dict(o), "items": [dict(i) for i in items], "minutes_left": left.get(o["id"])})
    return orders


def advance_order(conn: sqlite3.Connection, order_id: int, staff_id: int) -> dict:
    staff = get_staff(conn, staff_id)
    if staff.department != "room_service":
        raise TeamError("Only the kitchen / room service team updates orders.")
    row = conn.execute("SELECT status FROM room_service_orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Unknown order {order_id}")
    nxt = ORDER_FLOW.get(row["status"])
    if nxt is None:
        raise TeamError(f"Order is already {row['status']}.")
    stamp = "started_at" if nxt == "preparing" else "delivered_at"
    if conn.execute(f"UPDATE room_service_orders SET status = ?, {stamp} = ? WHERE id = ? AND status = ?", (nxt, clock.iso(conn), order_id, row["status"])).rowcount == 0:
        raise TeamError("Somebody else has just changed this order.")  # Version 13: e.g. the guest cancelled it in the same second
    conn.commit()
    changes.bump()
    return next(o for o in list_kitchen_orders(conn) if o["id"] == order_id)


# --- Presence, locations and the hotel plan ----------------------------------------------------------
# Where is someone? Derived from their work – NOT tracked: the room of the request they are working on,
# otherwise the home base of their department. Tracking employees' positions would be personal data with
# strict rules (GDPR, works council); the task-based view gives the shift lead what they need.

HOME_BASE = {
    "housekeeping": ("Wäscherei", 0),
    "maintenance": ("Werkstatt", -1),
    "front_desk": ("Rezeption", 0),
    "room_service": ("Küche", 0),
}


def set_presence(conn: sqlite3.Connection, staff_id: int, presence: str) -> Staff:
    get_staff(conn, staff_id)
    if presence not in ("on_duty", "break", "off"):
        raise TeamError("Unknown presence.")
    conn.execute("UPDATE staff SET presence = ? WHERE id = ?", (presence, staff_id))
    conn.commit()
    changes.bump()
    return get_staff(conn, staff_id)


def _current_work(conn: sqlite3.Connection) -> dict[int, tuple[int, str, int]]:
    """staff_id -> (request_id, room, floor) for everyone working on an in-progress request (assignee or helper)."""
    work: dict[int, tuple[int, str, int]] = {}
    rows = conn.execute("""
        SELECT r.id, r.room_number, rm.floor, r.assigned_staff_id AS sid, r.updated_at FROM service_requests r
        JOIN rooms rm ON rm.number = r.room_number WHERE r.status = 'in_progress' AND r.assigned_staff_id IS NOT NULL
        UNION ALL
        SELECT r.id, r.room_number, rm.floor, a.staff_id AS sid, a.answered_at FROM alerts a
        JOIN service_requests r ON r.id = a.request_id JOIN rooms rm ON rm.number = r.room_number
        WHERE a.status = 'accepted' AND r.status = 'in_progress'
        ORDER BY 5""")
    for r in rows:
        work[r["sid"]] = (r["id"], r["room_number"], r["floor"])  # latest wins
    return work


class StaffLocation(BaseModel):
    staff: Staff
    busy: bool
    request_id: int | None
    room: str | None
    floor: int | None
    place: str  # human-readable: "Zimmer 304 (3. OG)", "Werkstatt (UG)", "Pause", "nicht im Dienst"


def _floor_name(floor: int) -> str:
    return {-1: "UG", 0: "EG"}.get(floor, f"{floor}. OG")


def staff_locations(conn: sqlite3.Connection) -> list[StaffLocation]:
    work = _current_work(conn)
    out = []
    for s in list_staff(conn):
        if s.presence == "off":
            out.append(StaffLocation(staff=s, busy=False, request_id=None, room=None, floor=None, place="nicht im Dienst"))
        elif s.presence == "break":
            out.append(StaffLocation(staff=s, busy=False, request_id=None, room=None, floor=0, place="Pause"))
        elif s.id in work:
            rid, room, floor = work[s.id]
            out.append(StaffLocation(staff=s, busy=True, request_id=rid, room=room, floor=floor,
                                     place=f"Zimmer {room} ({_floor_name(floor)})"))
        else:
            name, floor = HOME_BASE[s.department]
            out.append(StaffLocation(staff=s, busy=False, request_id=None, room=None, floor=floor,
                                     place=f"{name} ({_floor_name(floor)})"))
    return out


PRIORITY_RANK = {"urgent": 3, "high": 2, "normal": 1, "low": 0}


def _age(created_at: str, now: datetime) -> int:
    return max(0, int((now - datetime.fromisoformat(created_at)).total_seconds() // 60))


def _worst(requests: list, now: datetime) -> dict | None:
    """The one task the plan shows on the room: the most urgent, then the oldest."""
    if not requests:
        return None
    q = min(requests, key=lambda r: (-PRIORITY_RANK[r["priority"]], r["created_at"]))
    return {"id": q["id"], "department": q["department"], "category": q["category"], "status": q["status"],
            "priority": q["priority"], "minutes": _age(q["created_at"], now)}


def _guests_in_house(conn: sqlite3.Connection, now: datetime, requests: list) -> dict[str, dict]:
    """Room number → who stays there, where they are right now and how they feel (Version 12)."""
    from app.hotel import satisfaction, whereabouts

    where, levels = whereabouts.places(conn, now), satisfaction.levels(conn)
    out = {}
    for b in conn.execute("SELECT b.id, b.room_number, b.check_out, b.adults, b.children, g.id AS guest_id, g.first_name, g.last_name "
                          "FROM bookings b JOIN guests g ON g.id = b.guest_id WHERE b.status = 'checked_in'"):
        mine = [q for q in requests if q["room_number"] == b["room_number"] and q["category"] not in ("departure_cleaning", "cleaning")]
        # the same judgement as in the guest mood view: long waits are part of the points there (12.13)
        mood = "upset" if levels.get(b["id"]) == "unhappy" else "waiting" if mine or levels.get(b["id"]) == "watch" else "happy"
        out[b["room_number"]] = {"booking_id": b["id"], "guest_id": b["guest_id"], "first_name": b["first_name"], "last_name": b["last_name"],
                                 "adults": b["adults"], "children": b["children"], "until": b["check_out"], "mood": mood,
                                 **where[b["room_number"]]}
    return out


def hotel_plan(conn: sqlite3.Connection) -> dict:
    """Floors with rooms, open/in-progress requests per room, and where the staff are."""
    from app.hotel import room_control

    locations = staff_locations(conn)
    reqs = conn.execute("SELECT id, room_number, status, priority, department, category, description, created_at FROM service_requests "
                        "WHERE status IN ('open', 'in_progress') ORDER BY id").fetchall()

    def person(loc: StaffLocation) -> dict:
        return {"id": loc.staff.id, "first_name": loc.staff.first_name, "department": loc.staff.department,
                "presence": loc.staff.presence, "busy": loc.busy, "place": loc.place}

    now = datetime.fromisoformat(_now(conn))
    floors: dict[int, list[dict]] = {}
    guests = _guests_in_house(conn, now, reqs)
    signs, faulty = room_control.signs(conn), room_control.reported_faults(conn)  # not light or temperature: they would show who is asleep
    for r in conn.execute("SELECT number, floor, status, cleaning_status, room_type_code FROM rooms ORDER BY floor, number"):
        mine = [q for q in reqs if q["room_number"] == r["number"]]
        guest = guests.get(r["number"])
        floors.setdefault(r["floor"], []).append({
            "number": r["number"], "type": r["room_type_code"], "out_of_service": r["status"] == "out_of_service",
            "occupied": guest is not None, "guest": guest["last_name"] if guest else None, "party": guest,
            "cleaning": r["cleaning_status"],
            "open": sum(q["status"] == "open" for q in mine),
            "in_progress": sum(q["status"] == "in_progress" for q in mine),
            "urgent": any(q["priority"] in ("urgent", "high") for q in mine),
            "problem": _worst(mine, now), "door_sign": signs.get(r["number"], "none"), "faults": faulty.get(r["number"], []),
            "staff": [person(loc) for loc in locations if loc.room == r["number"]],
            "requests": [{"id": q["id"], "status": q["status"], "priority": q["priority"], "category": q["category"],
                          "department": q["department"], "description": q["description"][:120],
                          "minutes": _age(q["created_at"], now)} for q in mine],
        })
    zones = [{"name": name, "floor": floor, "label": f"{name} ({_floor_name(floor)})",
              "staff": [person(loc) for loc in locations
                        if loc.room is None and loc.staff.presence == "on_duty" and HOME_BASE[loc.staff.department][0] == name]}
             for name, floor in dict.fromkeys(HOME_BASE.values())]
    zones.append({"name": "Pause", "floor": 0, "label": "Pause",
                  "staff": [person(loc) for loc in locations if loc.staff.presence == "break"]})
    # Version 12: guests who are not in their room – in the restaurant, bar, spa or in town
    away = [{"room": number, **g} for number, g in guests.items() if g["place"] != "room"]
    zones += [{"name": name, "floor": floor, "label": name, "staff": [], "guests": [g for g in away if g["place"] == place]}
              for place, name, floor in (("restaurant", "Restaurant Lene", 0), ("bar", "Kupferbar", 0), ("spa", "Quellraum Spa", -1),
                                         ("town", "Altenbrück", 0))]
    from app.hotel import emergency
    from app.hotel.simulation import lobby

    alarm = emergency.current(conn)  # Version 8.1: the plan shows the fire and who is already outside
    outside = {r[0] for r in conn.execute("SELECT ref_id FROM emergency_people WHERE emergency_id = ? AND kind = 'staff' "
                                          "AND status = 'assembled'", (alarm["id"],))} if alarm else set()
    if alarm:
        zones.append({"name": "Sammelplatz", "floor": 0, "label": "Sammelplatz (Parkplatz)",
                      "staff": [person(loc) for loc in locations if loc.staff.id in outside]})
        for z in zones[:-1]:
            z["staff"] = [p for p in z["staff"] if p["id"] not in outside]
    return {"floors": [{"floor": f, "label": _floor_name(f), "rooms": rooms} for f, rooms in sorted(floors.items(), reverse=True)],
            "zones": zones, "staff": [loc.model_dump() for loc in locations], "lobby": lobby(conn),
            "emergency": {"location": alarm["location"], "status": alarm["status"]} if alarm else None}


# --- Targeted alerts ----------------------------------------------------------------------------------
# Deterministic and explainable: the agent decides HOW MANY people a request needs (people_needed, urgent
# means at least 2); the code decides WHO – free before busy, nearest floor first, never someone on break.

def _candidates(conn: sqlite3.Connection, request_id: int, department: str, room_floor: int) -> list[tuple[Staff, str]]:
    work = _current_work(conn)
    asked = {r[0] for r in conn.execute("SELECT staff_id FROM alerts WHERE request_id = ?", (request_id,))}
    ranked = []
    for s in list_staff(conn):
        if not s.handles(department) or s.presence != "on_duty" or s.id in asked:
            continue
        stand_in = s.department != department  # Version 7.4: the night porter comes after the department's own staff
        busy = s.id in work
        floor = work[s.id][2] if busy else HOME_BASE[s.department][1]
        distance = abs(floor - room_floor)
        where = f"Zimmer {work[s.id][1]}" if busy else HOME_BASE[s.department][0]
        reason = (f"{'beschäftigt' if busy else 'frei'} · {where} · {distance} Etage(n) entfernt"
                  + (" · vertritt im Nachtdienst" if stand_in else ""))
        ranked.append((stand_in, busy, distance, s.role == "lead", s.id, s, reason))
    ranked.sort(key=lambda t: t[:5])
    return [(t[5], t[6]) for t in ranked]


def dispatch(conn: sqlite3.Connection, request_id: int, count: int | None = None) -> list[AlertInfo]:
    """Alert the best `count` staff members (default: people_needed minus those already on it)."""
    req = conn.execute("SELECT r.*, rm.floor FROM service_requests r JOIN rooms rm ON rm.number = r.room_number "
                       "WHERE r.id = ?", (request_id,)).fetchone()
    if req is None or req["status"] not in ("open", "in_progress"):
        return []
    if req["department"] not in ("housekeeping", "maintenance", "front_desk"):
        return []
    if count is None:
        active = conn.execute("SELECT COUNT(*) FROM alerts WHERE request_id = ? AND status IN ('pending', 'accepted')",
                              (request_id,)).fetchone()[0]
        count = max(0, req["people_needed"] - active - (1 if req["assigned_staff_id"] and active == 0 else 0))
    now = _now(conn)
    for staff, reason in _candidates(conn, request_id, req["department"], req["floor"])[:count]:
        conn.execute("INSERT INTO alerts (request_id, staff_id, status, reason, created_at) VALUES (?, ?, 'pending', ?, ?)",
                     (request_id, staff.id, reason, now))
        log_event(conn, request_id, "alerted", staff.id, reason)
    conn.commit()
    return _alerts(conn, request_id)


class MyAlert(BaseModel):
    alert: AlertInfo
    request: TeamRequest
    only_one: bool = False  # Version 7.6: the person is the only one on duty for this work – declining is not possible


def my_alerts(conn: sqlite3.Connection, staff_id: int) -> list[MyAlert]:
    rows = conn.execute("SELECT id, request_id FROM alerts WHERE staff_id = ? AND status = 'pending' ORDER BY id DESC",
                        (staff_id,)).fetchall()
    out = []
    for r in rows:
        req = get_request(conn, r["request_id"])
        staff = get_staff(conn, staff_id)
        out.append(MyAlert(alert=next(a for a in req.alerts if a.id == r["id"]), request=req,
                           only_one=staff.handles(req.department) and only_one_on_duty(conn, staff_id, req.department)))
    return out


def only_one_on_duty(conn: sqlite3.Connection, staff_id: int, department: str) -> bool:
    """Is this person the only one on duty who can do this department's work (own staff or stand-in)?"""
    return not any(s.id != staff_id and s.presence == "on_duty" and s.handles(department) for s in list_staff(conn))


def respond_alert(conn: sqlite3.Connection, alert_id: int, staff_id: int, accept: bool) -> TeamRequest:
    row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
    if row is None or row["staff_id"] != staff_id:
        raise NotFoundError("Unknown alert")
    if row["status"] != "pending":
        raise TeamError(f"Alert already {row['status']}.")
    rid, now = row["request_id"], _now(conn)
    req = get_request(conn, rid)
    staff = get_staff(conn, staff_id)
    if not accept and staff.handles(req.department) and only_one_on_duty(conn, staff_id, req.department):
        # Version 7.6: declining would reach nobody – the task would just lie on the board
        raise TeamError(f"Du bist gerade die/der Einzige im Dienst für {DEPARTMENT_LABEL.get(req.department, req.department)}"
                        " – Ablehnen würde niemanden mehr erreichen. Bitte annehmen (oder die Leitung anrufen).")
    if accept and not staff.handles(req.department):
        # Escalated to the shift lead (other department): they coordinate, but cannot do the job themselves –
        # the request stays open for its department.
        conn.execute("UPDATE alerts SET status = 'accepted', answered_at = ? WHERE id = ?", (now, alert_id))
        log_event(conn, rid, "joined", staff_id, "koordiniert (Schichtleitung)")
        conn.commit()
    elif accept:
        conn.execute("UPDATE alerts SET status = 'accepted', answered_at = ? WHERE id = ?", (now, alert_id))
        if req.status == "open":  # the first to accept takes the lead on the request
            conn.execute("UPDATE service_requests SET status = 'in_progress', assigned_staff_id = ?, updated_at = ? "
                         "WHERE id = ?", (staff_id, now, rid))
            log_event(conn, rid, "claimed", staff_id, "über Alarm angenommen")
        else:
            log_event(conn, rid, "joined", staff_id)
        accepted = conn.execute("SELECT COUNT(*) FROM alerts WHERE request_id = ? AND status = 'accepted'",
                                (rid,)).fetchone()[0]
        if accepted >= req.people_needed:  # enough people – stop asking the others
            conn.execute("UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE request_id = ? "
                         "AND status = 'pending'", (now, rid))
        conn.commit()
    else:
        conn.execute("UPDATE alerts SET status = 'declined', answered_at = ? WHERE id = ?", (now, alert_id))
        log_event(conn, rid, "declined", staff_id)
        conn.commit()
        alerts = dispatch(conn, rid, 1)  # ask the next best person
        if not any(a.status in ("pending", "accepted") for a in alerts):
            escalate_now(conn, rid, "Abgelehnt, niemand sonst verfügbar")  # Version 7.6: never silently stuck
    return get_request(conn, rid)


# --- Lobby: check-in by the front desk (Version 6.4) --------------------------------------------------

def check_in_guest(conn: sqlite3.Connection, booking_id: int, staff_id: int) -> dict:
    staff = get_staff(conn, staff_id)
    if staff.department != "front_desk":
        raise TeamError("Only the front desk checks guests in.")
    row = conn.execute("SELECT b.status, b.arrived_at, b.room_number, r.cleaning_status FROM bookings b "
                       "JOIN rooms r ON r.number = b.room_number WHERE b.id = ?", (booking_id,)).fetchone()
    if row is None:
        raise NotFoundError("Unknown booking")
    if row["status"] != "confirmed" or row["arrived_at"] is None:
        raise TeamError("This guest is not waiting in the lobby.")
    if row["cleaning_status"] not in ("clean", "inspected"):
        raise TeamError(f"Room {row['room_number']} is still being cleaned – please wait for housekeeping.")
    conn.execute("UPDATE bookings SET status = 'checked_in', checked_in_by = ?, checked_in_at = ? WHERE id = ?",
                 (staff.id, _now(conn), booking_id))
    conn.commit()
    changes.bump()
    return {"booking_id": booking_id, "room": row["room_number"], "checked_in_by": f"{staff.first_name}"}


# --- Escalation (Version 6.3) ---------------------------------------------------------------------------
# Alerts can go unanswered (everyone busy, phone in the locker …). After `minutes` without anyone accepting,
# the department lead is alerted; after twice the time, the shift lead (lead of the front desk). Each step
# happens once per request and is visible in the activity log – nothing escalates silently.

def _lead(conn: sqlite3.Connection, department: str) -> Staff | None:
    return next((s for s in list_staff(conn) if s.department == department and s.role == "lead"
                 and s.presence != "off"), None)


def escalate_now(conn: sqlite3.Connection, request_id: int, reason: str) -> None:
    """Version 7.6: nobody else can be alerted (everyone declined or off duty) – alert the department lead at
    once, or the shift lead if the lead was already asked or is not here. Priority goes up; logged like any
    escalation, so the task never lies silently on the board."""
    req = get_request(conn, request_id)
    asked = {a.staff_id for a in req.alerts}
    target, who = _lead(conn, req.department), "Abteilungsleitung"
    if target is None or target.id in asked:
        target, who = _lead(conn, "front_desk"), "Schichtleitung"
    if target is not None and target.id in asked:
        target = None
    text = f"{reason} – {who} informiert" if target else f"{reason} (niemand erreichbar)"
    if target:
        conn.execute("INSERT INTO alerts (request_id, staff_id, status, reason, created_at) VALUES (?, ?, 'pending', ?, ?)",
                     (request_id, target.id, f"Eskalation: {text}", _now(conn)))
    conn.execute("UPDATE service_requests SET priority = CASE priority WHEN 'low' THEN 'normal' WHEN 'normal' THEN 'high' "
                 "ELSE priority END, updated_at = ? WHERE id = ?", (_now(conn), request_id))
    log_event(conn, request_id, "escalated", target.id if target else None, text)
    conn.commit()


def escalate_overdue(conn: sqlite3.Connection, minutes: float, now: datetime | None = None) -> list[int]:
    """Escalate requests whose alerts have been pending too long. Returns the escalated request ids."""
    now = now or clock.now(conn)
    escalated: list[int] = []
    rows = conn.execute("""
        SELECT r.id, r.department, r.people_needed, MIN(a.created_at) AS first_alert,
               (SELECT COUNT(*) FROM request_events e WHERE e.request_id = r.id AND e.kind = 'escalated'
                AND e.id > COALESCE((SELECT MAX(o.id) FROM request_events o WHERE o.request_id = r.id AND o.kind = 'reopened'), 0)) AS level,
               (SELECT COUNT(*) FROM alerts x WHERE x.request_id = r.id AND x.status = 'accepted') AS accepted
        FROM service_requests r JOIN alerts a ON a.request_id = r.id
        WHERE r.status IN ('open', 'in_progress') AND a.status = 'pending'
        GROUP BY r.id""").fetchall()
    for r in rows:
        if r["accepted"] >= r["people_needed"]:
            continue
        waited = (now - datetime.fromisoformat(r["first_alert"])).total_seconds() / 60
        if r["level"] == 0 and waited >= minutes:
            target, who = _lead(conn, r["department"]), "Abteilungsleitung"
        elif r["level"] == 1 and waited >= 2 * minutes:
            target, who = _lead(conn, "front_desk"), "Schichtleitung"
        else:
            continue
        text = f"Niemand hat seit {int(waited)} min angenommen – {who} informiert"
        if target and not conn.execute("SELECT 1 FROM alerts WHERE request_id = ? AND staff_id = ?",
                                       (r["id"], target.id)).fetchone():
            conn.execute("INSERT INTO alerts (request_id, staff_id, status, reason, created_at) "
                         "VALUES (?, ?, 'pending', ?, ?)", (r["id"], target.id, f"Eskalation: {text}", _now(conn)))
        elif target is None:
            text += " (niemand erreichbar)"
        if r["level"] == 0:
            conn.execute("UPDATE service_requests SET priority = CASE priority WHEN 'low' THEN 'normal' "
                         "WHEN 'normal' THEN 'high' ELSE priority END, updated_at = ? WHERE id = ?", (_now(conn), r["id"]))
        log_event(conn, r["id"], "escalated", target.id if target else None, text)
        escalated.append(r["id"])
    conn.commit()
    return escalated
