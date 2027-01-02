"""Staff autopilot (Version 7.1): simulated hotel staff work through the day – rule-based, no language model.

Learning notes
- What we want to test is the AI front desk and the team workflow around it. The staff are part of the TEST
  SETUP, so they follow plain rules instead of an LLM: early and late shifts, a 30-minute break, a reaction time
  to alerts, a work duration per kind of task. Fast, free, explainable – and reproducible: every random choice
  is seeded with the id of the alert or request, so the same situation always plays out the same way.
- Simulated staff use exactly the same functions as people in the team view (claim, complete, respond to an
  alert, check a guest in). The autopilot cannot do anything a human could not do – it only clicks for them,
  so every rule of the workflow (only the own department, check-in only into a clean room …) still applies.
- A person can take over: staff with `autopilot = 0` are left alone (e.g. the one you are logged in as).
- All waiting is measured on the hotel clock (`clock.py`), so a whole day can run in a few minutes.
"""

import random
import sqlite3
from collections import deque
from datetime import date, datetime, time

from app.hotel import (
    appointments,
    clock,
    downtime,
    effect,
    emergency,
    guest_sim,
    journey,
    kitchen,
    proactive,
    room_control,
    shift_plan,
    shifts,
    simulation,
    stock,
    team,
)
from app.hotel.guest_service import room_service_hours
from app.hotel.repository import NotFoundError

# Shifts are stored per person since Version 7.4 (staff table, from app/db/staff_data.py) – including the night
# porter who stands in for housekeeping and maintenance. See shifts.py for the night-shift arithmetic.
BREAK_MINUTES = 30
# Typical work time in hotel minutes (varies ±30 % per request)
WORK_MINUTES = {"departure_cleaning": 35, "cleaning": 25, "towels": 8, "baby_cot": 12, "light": 10, "follow_up": 15}
DEPARTMENT_MINUTES = {"housekeeping": 15, "maintenance": 30, "front_desk": 6}
REACTION_MINUTES = (0.3, 1.8)  # until someone looks at an alert (escalation comes after 2 min)
ACCEPT_IF_FREE = 0.9  # busy people decline – one task at a time, the next colleague is alerted
PICKUP_AFTER_MINUTES = 3  # an open request nobody (on duty) is alerted for: a free colleague takes it from the board
ANSWER_AFTER_MINUTES = 4  # front desk answers questions from colleagues
LOOK_MINUTES = 2  # a misrouted ticket is noticed this long after taking it
DEPARTMENT_LABEL = {"housekeeping": "Housekeeping", "maintenance": "Technik", "front_desk": "Rezeption"}

# What happened recently (hotel time, text) – shown in the team view. In memory only: a demo log, not an audit
# trail (the audit trail is request_events).
recent: deque[tuple[str, str]] = deque(maxlen=60)


def shift_of(staff: team.Staff) -> shifts.Shift | None:
    return shifts.of(staff.shift_start, staff.shift_end, staff.break_at)


def _break_due(s: team.Staff, shift: shifts.Shift, now: datetime, taken_on: str | None) -> bool:
    """Break once per shift, after the planned time – a night shift's break after midnight counts for the
    evening the shift started."""
    elapsed = shift.minutes_in(now)
    return (elapsed is not None and shift.break_after is not None and elapsed >= shift.break_after
            and taken_on != shift.day(now).isoformat())


def _rng(kind: str, key: object) -> random.Random:
    return random.Random(f"{kind}:{key}")  # string seeds are stable across runs


def _minutes_since(ts: str | None, now: datetime) -> float:
    if not ts:
        return float("inf")  # no timestamp (e.g. a break set by hand): treat it as long ago
    return (now - datetime.fromisoformat(ts)).total_seconds() / 60


def work_minutes(request_id: int, category: str, department: str) -> float:
    base = WORK_MINUTES.get(category, DEPARTMENT_MINUTES.get(department, 15))
    return base * (0.7 + 0.6 * _rng("work", request_id).random())


def _note(category: str, department: str) -> str:
    if category == "departure_cleaning":
        text = "Zimmer gereinigt, bereit für den nächsten Gast."
    else:
        text = {"housekeeping": "Erledigt und aufs Zimmer gebracht.",
                "maintenance": "Geprüft und repariert – funktioniert wieder.",
                "front_desk": "Erledigt, Gast ist informiert."}.get(department, "Erledigt.")
    return f"{text} (simuliert)"


def enabled(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT autopilot FROM simulation WHERE id = 1").fetchone()
    return bool(row and row["autopilot"])


def set_enabled(conn: sqlite3.Connection, on: bool) -> None:
    conn.execute("UPDATE simulation SET autopilot = ? WHERE id = 1", (1 if on else 0,))
    conn.commit()
    _say(conn, "Mitarbeiter-Simulation " + ("gestartet" if on else "angehalten"))


def set_staff_autopilot(conn: sqlite3.Connection, staff_id: int, on: bool) -> team.Staff:
    team.get_staff(conn, staff_id)
    conn.execute("UPDATE staff SET autopilot = ? WHERE id = ?", (1 if on else 0, staff_id))
    conn.commit()
    from app.hotel import changes

    changes.bump()
    return team.get_staff(conn, staff_id)


def autopilot_ids(conn: sqlite3.Connection) -> set[int]:
    return {r[0] for r in conn.execute("SELECT id FROM staff WHERE autopilot = 1")}


def _say(conn: sqlite3.Connection, text: str) -> None:
    recent.appendleft((clock.now(conn).strftime("%H:%M"), text))


def _safe(action, *args):
    """A human may have been faster (claimed, completed …) – then the simulated colleague simply moves on."""
    try:
        return action(*args)
    except (team.TeamError, NotFoundError):
        return None


def tick(conn: sqlite3.Connection) -> int:
    """One step of the simulated staff at the current hotel time. Returns how many actions were taken."""
    now = clock.now(conn)
    actions = 0
    pilots = autopilot_ids(conn)
    staff = [s for s in team.list_staff(conn) if s.id in pilots]
    by_id = {s.id: s for s in staff}
    work = team._current_work(conn)

    # Version 17: the cook finishes the dish first, and the last one on duty stays until the kitchen closes and every order is out
    cooks = [s.id for s in staff if s.department == "room_service" and s.presence == "on_duty"]
    at_the_stove = set(cooks[:kitchen.cooking(conn, now)]) if cooks else set()
    waiting = conn.execute("SELECT COUNT(*) FROM room_service_orders WHERE status IN ('placed', 'preparing')").fetchone()[0]
    last_cook = cooks[0] if len(cooks) == 1 and (waiting or room_service_hours(conn)[1]) else None

    # 1) Shifts and breaks – nobody leaves in the middle of a task (they finish it first)
    for s in staff:
        shift = shift_of(s)
        if shift is None:  # no shift plan: leave this person alone – unless today is their day off (Version 11)
            if s.presence != "off" and s.id not in work and shift_plan.day_off(conn, s.id):
                for a in conn.execute("SELECT id FROM alerts WHERE staff_id = ? AND status = 'pending'", (s.id,)).fetchall():
                    _safe(team.respond_alert, conn, a["id"], s.id, False)
                team.set_presence(conn, s.id, "off")
                _say(conn, f"{s.first_name} hat heute frei")
                actions += 1
            continue
        on_shift = shift.minutes_in(now) is not None
        busy = s.id in work
        row = conn.execute("SELECT break_started_at, break_taken_on FROM staff WHERE id = ?", (s.id,)).fetchone()
        busy = busy or s.id in at_the_stove
        if not on_shift and s.presence != "off" and not busy and s.id != last_cook:
            for a in conn.execute("SELECT id FROM alerts WHERE staff_id = ? AND status = 'pending'", (s.id,)).fetchall():
                _safe(team.respond_alert, conn, a["id"], s.id, False)  # hand over: the next colleague is alerted
            team.set_presence(conn, s.id, "off")
            _say(conn, f"{s.first_name} hat Feierabend")
        elif on_shift and s.presence == "off":
            team.set_presence(conn, s.id, "on_duty")
            _say(conn, f"{s.first_name} beginnt die Schicht ({shift.label})"
                       + (" – vertritt nachts " + " und ".join(DEPARTMENT_LABEL[d] for d in s.covers) if len(s.covers) > 1 and shift.start.hour >= 20 else ""))
        elif on_shift and s.presence == "on_duty" and not busy and _break_due(s, shift, now, row["break_taken_on"]):
            conn.execute("UPDATE staff SET break_started_at = ? WHERE id = ?", (clock.iso(conn), s.id))
            team.set_presence(conn, s.id, "break")
            _say(conn, f"{s.first_name} macht Pause")
        elif s.presence == "break" and _minutes_since(row["break_started_at"], now) >= BREAK_MINUTES:
            conn.execute("UPDATE staff SET break_taken_on = ? WHERE id = ?", (shift.day(now).isoformat(), s.id))
            team.set_presence(conn, s.id, "on_duty")
            _say(conn, f"{s.first_name} ist zurück aus der Pause")
        else:
            continue
        actions += 1
    staff = [s for s in team.list_staff(conn) if s.id in pilots]
    by_id = {s.id: s for s in staff}

    # 2) Alerts: look at the phone after a reaction time, then accept (usually) or decline (more likely when busy)
    for a in conn.execute("""SELECT a.id, a.staff_id, a.created_at, r.id AS rid, r.department, r.room_number FROM alerts a
                             JOIN service_requests r ON r.id = a.request_id
                             WHERE a.status = 'pending' ORDER BY a.id""").fetchall():
        s = by_id.get(a["staff_id"])
        if s is None or s.presence != "on_duty":
            continue
        low, high = REACTION_MINUTES
        if _minutes_since(a["created_at"], now) < low + (high - low) * _rng("react", a["id"]).random():
            continue
        busy = s.id in team._current_work(conn)
        # the only one on duty for this work always accepts (Version 7.6) – declining would reach nobody
        alone = s.handles(a["department"]) and team.only_one_on_duty(conn, s.id, a["department"])
        accept = not s.handles(a["department"]) or alone or (
            not busy and _rng("accept", a["id"]).random() < ACCEPT_IF_FREE)
        if _safe(team.respond_alert, conn, a["id"], s.id, accept) is not None:
            _say(conn, f"{s.first_name} {'nimmt' if accept else 'lehnt'} den Alarm für Zimmer {a['room_number']} "
                       f"(#{a['rid']}) {'an' if accept else 'ab' + (' – beschäftigt' if busy else '')}")
            actions += 1

    # 3) Work: a task is done once its work time has passed since it was claimed. A ticket the AI sent to the
    #    wrong department (ground truth of a simulated guest, Version 7.2) is noticed on the spot and reassigned.
    for r in conn.execute("""SELECT r.id, r.category, r.department, r.room_number, r.assigned_staff_id,
                                    (SELECT MAX(e.created_at) FROM request_events e
                                     WHERE e.request_id = r.id AND e.kind = 'claimed') AS claimed_at
                             FROM service_requests r WHERE r.status = 'in_progress'""").fetchall():
        s = by_id.get(r["assigned_staff_id"])
        if s is None or s.presence == "break":
            continue
        right = guest_sim.expected_department(conn, r["id"])
        if right in team.TICKET_DEPARTMENTS and right != r["department"]:
            if _minutes_since(r["claimed_at"], now) >= LOOK_MINUTES and _safe(
                    team.reassign, conn, r["id"], s.id, right,
                    f"Gehört zu {DEPARTMENT_LABEL[right]} (simuliert)") is not None:
                _say(conn, f"{s.first_name}: Zimmer {r['room_number']} (#{r['id']}) falsch zugeordnet – "
                           f"weitergeleitet an {DEPARTMENT_LABEL[right]}")
                actions += 1
            continue
        if _minutes_since(r["claimed_at"], now) < work_minutes(r["id"], r["category"], r["department"]):
            continue
        cleanup = team.get_request(conn, r["id"]).cleanup_suggested
        if _safe(team.complete, conn, r["id"], s.id, _note(r["category"], r["department"]), cleanup) is not None:
            _say(conn, f"{s.first_name} hat Zimmer {r['room_number']} (#{r['id']}) erledigt"
                       + (" – Housekeeping zur Nachreinigung gerufen" if cleanup else ""))
            actions += 1

    # 4) The board: a free colleague takes an open request that nobody on duty has been alerted for
    #    (not right before their break – then the break comes first)
    work = team._current_work(conn)
    quiet = room_control.do_not_disturb(conn)  # Version 12: nobody cleans where the sign says "do not disturb"
    on_duty = {s.id for s in team.list_staff(conn) if s.presence == "on_duty"}
    for s in staff:
        departments = [d for d in (s.department, *s.covers) if d in team.TICKET_DEPARTMENTS]
        if s.presence != "on_duty" or s.id in work or not departments:
            continue
        taken = conn.execute("SELECT break_taken_on FROM staff WHERE id = ?", (s.id,)).fetchone()[0]
        shift = shift_of(s)
        if shift and _break_due(s, shift, now, taken):
            continue
        marks = ",".join("?" * len(departments))
        for r in conn.execute(f"""SELECT r.id, r.room_number, r.created_at, r.category FROM service_requests r
                                  WHERE r.status = 'open' AND r.department IN ({marks})
                                  ORDER BY CASE r.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, r.id""",
                              departments).fetchall():
            pending = {x[0] for x in conn.execute("SELECT staff_id FROM alerts WHERE request_id = ? AND status = 'pending'",
                                                  (r["id"],))}
            if pending & on_duty or _minutes_since(r["created_at"], now) < PICKUP_AFTER_MINUTES or (r["category"] == "cleaning" and r["room_number"] in quiet):
                continue
            if _safe(team.claim, conn, r["id"], s.id) is not None:
                _say(conn, f"{s.first_name} übernimmt Zimmer {r['room_number']} (#{r['id']}) vom Board")
                actions += 1
                work = team._current_work(conn)
                break

    # 4b) A guest waits in the lobby (Version 7.9): an urgent cleaning nobody free can take interrupts a less
    #     important cleaning – that one goes back to the board and is started again later
    work = team._current_work(conn)
    for r in conn.execute("""SELECT id, room_number, department FROM service_requests WHERE status = 'open'
                             AND priority = 'urgent' AND category IN ('departure_cleaning', 'cleaning')
                             ORDER BY id""").fetchall():
        hands = [s for s in staff if s.presence == "on_duty" and s.handles(r["department"])]
        if any(s.id not in work for s in hands):
            continue  # someone is free: alert or board will reach them
        for s in hands:
            current = team.get_request(conn, work[s.id][0])
            if (current.assigned_staff_id != s.id or current.priority == "urgent"
                    or current.category not in ("departure_cleaning", "cleaning")):
                continue
            if _safe(team.release, conn, current.id, s.id, f"Unterbrochen: Gast wartet auf Zimmer {r['room_number']}") \
                    and _safe(team.claim, conn, r["id"], s.id) is not None:
                _say(conn, f"{s.first_name} unterbricht Zimmer {current.room_number} – Gast wartet in der Lobby "
                           f"auf Zimmer {r['room_number']}")
                actions += 1
                work = team._current_work(conn)
                break

    # 5) Front desk: check in guests whose room is ready, answer colleagues' questions
    desk = next((s for s in staff if s.department == "front_desk" and s.presence == "on_duty"), None)
    if desk:
        for g in simulation.lobby(conn):
            if g["room_ready"] and _safe(team.check_in_guest, conn, g["booking_id"], desk.id) is not None:
                _say(conn, f"{desk.first_name} checkt {g['guest']} in Zimmer {g['room_number']} ein")
                actions += 1
        for q in team.list_open_questions(conn):
            if _minutes_since(q.updated_at, now) >= ANSWER_AFTER_MINUTES and _safe(
                    team.answer_question, conn, q.id, desk.id, "Geklärt – Gast ist informiert. (simuliert)") is not None:
                _say(conn, f"{desk.first_name} beantwortet die Rückfrage zu Zimmer {q.room_number}")
                actions += 1

    # 6) Kitchen: room-service orders are prepared and delivered
    cooks = [s for s in staff if s.department == "room_service" and s.presence != "off"]  # a finished dish is also carried up during the break
    if cooks:
        for order_id, status in kitchen.work(conn, now, sum(s.presence == "on_duty" for s in cooks)):
            if (o := _safe(team.advance_order, conn, order_id, cooks[0].id)) is not None:
                _say(conn, f"{cooks[0].first_name}: Room Service für Zimmer {o['room_number']} " + ("wird zubereitet" if status == "preparing" else "geliefert"))
                actions += 1

    # 7) The store (Version 13)
    stock.restaurant(conn)
    if (text := stock.order_what_is_tight(conn, staff)) is not None:
        _say(conn, text)
        actions += 1
    return actions


def hotel_tick(conn: sqlite3.Connection, escalation_minutes: float, detect_pause: bool = False) -> float:
    """One pass of the hotel loop: due day events, escalation, simulated staff.
    `detect_pause` (live app, Version 7.9): a gap since the last pass – computer off or asleep – is closed as an
    operating pause instead of being replayed. Returns how many real seconds to wait until the next pass."""
    speed = clock.speed(conn)
    if speed == 0:
        return 1.0  # paused: time stands still, nothing is due
    if detect_pause and (pause := downtime.check(conn)) is not None:
        _say(conn, downtime.describe(pause))
    if emergency.active(conn):  # Version 8.1: fire alarm – the hotel is paused, only the evacuation runs
        before = emergency.current(conn)["status"]
        emergency.tick(conn)
        after = emergency.current(conn)
        if after is None:
            _say(conn, "Entwarnung (Übung): alle zurück auf die Zimmer, die Arbeit geht weiter")
        elif after["status"] != before:
            _say(conn, "Feuerwehr: Feuer gelöscht (Übung) – Entwarnung durch die Rezeption möglich")
        return 2.0
    autopilot = advance(conn, escalation_minutes)
    appointments.remind_due(conn)  # Version 11
    room_control.tick(conn, clock.now(conn))  # Version 12: devices that do not do what they are told
    if autopilot and (fault := room_control.random_fault(conn, clock.now(conn))):
        _say(conn, fault)
    proactive.tick(conn)  # Version 8.2: occasions for a message on the hotel's own initiative
    if speed >= 300:
        return 0.5
    return 1.0 if speed > 1 or autopilot else 15.0


def advance(conn: sqlite3.Connection, escalation_minutes: float, staff: bool | None = None) -> bool:
    """Everything due at the current hotel time: day events, simulated staff (if on), escalation.
    Also used step by step by the day simulation (Version 7.3). Returns whether the staff autopilot ran."""
    shift_plan.apply(conn)  # Version 11: today's shifts from the plan
    done = simulation.run_due(conn)
    for day in done["days"]:
        _say(conn, f"Neuer Hoteltag: {date.fromisoformat(day):%d.%m.%Y}")
    if done["departures"]:
        _say(conn, f"Check-out: {len(done['departures'])} Abreise(n) – Zimmer "
                   f"{', '.join(d['room'] for d in done['departures'])} müssen gereinigt werden")
    if done["arrivals"]:
        waiting, direct = [a for a in done["arrivals"] if not a["direct"]], [a for a in done["arrivals"] if a["direct"]]
        if waiting:
            _say(conn, f"Anreise: {', '.join(a['guest'] for a in waiting)} {'wartet' if len(waiting) == 1 else 'warten'} in der Lobby")
        for a in direct:
            _say(conn, f"{a['guest']} geht mit dem digitalen Schlüssel direkt in Zimmer {a['room']}")
    for text in journey.tick(conn):
        _say(conn, text)
    if arrived := stock.deliver_due(conn):
        _say(conn, f"Lieferung: {', '.join(arrived)}")
    autopilot = enabled(conn) if staff is None else staff
    if autopilot:
        tick(conn)  # staff first: whoever answers in time prevents the escalation
    for text in effect.tick(conn, autopilot):  # Version 13: does an apology work?
        _say(conn, text)
    for rid in team.escalate_overdue(conn, escalation_minutes):
        _say(conn, f"Eskalation: Aufgabe #{rid} – niemand hat rechtzeitig angenommen")
    return autopilot
