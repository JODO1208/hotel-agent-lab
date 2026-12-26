"""Room control (Version 12): light, temperature, curtains, the sign on the door and the digital key.

Learning notes
- Every way in – the buttons, a sentence in the chat, a tool call by the model – ends in `change()`. The limits live there, not in the
  prompt: whatever a model asks for, the heating stays between 18 and 26 °C.
- A device that is told to do something should CONFIRM it. `change()` compares what was asked with what happened. If the curtain does not
  move, the guest is not told "done" but the truth, and maintenance already has a request. The heating has a sensor: if a room does not get
  warm, the house notices it itself, before the guest does.
- The key is deliberately NOT a tool of the agent. Light is harmless and reversible, an open door is neither: it needs a finger on a button,
  not a sentence that somebody may have typed, said through the door or hidden in a document.
- Settings belong to the stay. When the guest has left, the next one starts with the defaults and learns nothing about the one before.
"""

import math
import random
import sqlite3
from datetime import datetime, timedelta

from app.hotel import changes, clock
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, current_booking
from app.hotel.models import ServiceRequestCreate

MIN_TEMP, MAX_TEMP, STEP = 18.0, 26.0, 0.5
DEFAULTS = {"ceiling": 60, "bedside": 30, "curtain": 100, "target_temp": 21.0}
SCENES: dict[str, dict[str, int]] = {
    "bright": {"ceiling": 100, "bedside": 60}, "cosy": {"ceiling": 25, "bedside": 45}, "reading": {"ceiling": 10, "bedside": 100},
    "movie": {"ceiling": 0, "bedside": 15, "curtain": 0}, "night": {"ceiling": 0, "bedside": 0, "curtain": 0}, "off": {"ceiling": 0, "bedside": 0},
    "morning": {"ceiling": 40, "bedside": 20, "curtain": 100},
}
DEVICE = {"ceiling": "light", "bedside": "light", "curtain": "curtain", "target_temp": "heating"}
DEVICE_DE = {"light": "Licht", "curtain": "Vorhang", "heating": "Heizung/Klima", "lock": "Türschloss"}
WARM_UP_MINUTES = 25  # time constant: after 25 minutes two thirds of the way are done
COLD_MINUTES = 90
OUTSIDE_PULL = 16.5  # where a room without heating drifts to
SENSOR_AFTER = 30  # minutes until the house notices a heating that does not heat
DOOR_OPEN_SECONDS = 6


def _row(conn: sqlite3.Connection, room: str) -> sqlite3.Row:
    """The room's settings; a new stay starts from the defaults."""
    booking = repo.get_current_booking_for_room(conn, room)
    stay = booking.id if booking else None
    row = conn.execute("SELECT * FROM room_controls WHERE room_number = ?", (room,)).fetchone()
    if row is None or row["booking_id"] != stay:
        conn.execute("INSERT OR REPLACE INTO room_controls (room_number, booking_id, temp_since) VALUES (?, ?, ?)", (room, stay, clock.iso(conn)))
        conn.commit()
        row = conn.execute("SELECT * FROM room_controls WHERE room_number = ?", (room,)).fetchone()
    return row


def faults(conn: sqlite3.Connection, room: str) -> dict[str, sqlite3.Row]:
    """Devices of the room that do not work. A completed maintenance request means: repaired."""
    done = conn.execute("""SELECT f.id FROM device_faults f JOIN service_requests r ON r.id = f.request_id
                           WHERE f.room_number = ? AND f.fixed_at IS NULL AND r.status NOT IN ('open', 'in_progress')""", (room,)).fetchall()
    for (fault_id,) in done:
        _fixed(conn, fault_id, room)
    return {r["device"]: r for r in conn.execute("SELECT * FROM device_faults WHERE room_number = ? AND fixed_at IS NULL", (room,))}


def _fixed(conn: sqlite3.Connection, fault_id: int, room: str) -> None:
    row = conn.execute("SELECT * FROM room_controls WHERE room_number = ?", (room,)).fetchone()
    heating = conn.execute("SELECT 1 FROM device_faults WHERE id = ? AND device = 'heating'", (fault_id,)).fetchone()
    if row is not None and heating:  # from here on it gets warm again
        conn.execute("UPDATE room_controls SET start_temp = ?, temp_since = ? WHERE room_number = ?", (_temperature(row, clock.now(conn), broken=True), clock.iso(conn), room))
    conn.execute("UPDATE device_faults SET fixed_at = ? WHERE id = ?", (clock.iso(conn), fault_id))
    conn.commit()


def _temperature(row: sqlite3.Row, now: datetime, broken: bool) -> float:
    minutes = max(0.0, (now - datetime.fromisoformat(row["temp_since"])).total_seconds() / 60)
    goal, speed = (OUTSIDE_PULL, COLD_MINUTES) if broken else (row["target_temp"], WARM_UP_MINUTES)
    return round(goal + (row["start_temp"] - goal) * math.exp(-minutes / speed), 2)


def state(conn: sqlite3.Connection, room: str) -> dict:
    """What the room looks like right now – for the guest's page, the plan and the agent."""
    row, broken = _row(conn, room), faults(conn, room)
    now = clock.now(conn)
    measured = _temperature(row, now, "heating" in broken)
    distance = abs(row["target_temp"] - measured)
    return {
        "room": room, "ceiling": row["ceiling"], "bedside": row["bedside"], "curtain": row["curtain"], "target_temp": row["target_temp"],
        "current_temp": round(measured * 2) / 2,
        "minutes_to_target": 0 if distance < 0.5 or "heating" in broken else max(5, round(WARM_UP_MINUTES * math.log(distance / 0.4) / 5) * 5),
        "door_sign": _sign(conn, row), "limits": {"min": MIN_TEMP, "max": MAX_TEMP, "step": STEP},
        "scenes": {name: {**{k: row[k] for k in ("ceiling", "bedside", "curtain")}, **want} for name, want in SCENES.items()},
        "scene": next((name for name, want in SCENES.items() if all(row[k] == v for k, v in want.items())), None),
        "faults": [{"device": d, "request_id": f["request_id"], "since": f["since"]} for d, f in broken.items() if f["request_id"]],
    }


def _sign(conn: sqlite3.Connection, row: sqlite3.Row) -> str:
    """"Please clean" is taken off the door when the room has been cleaned."""
    if row["door_sign"] == "clean" and row["clean_request_id"]:
        r = conn.execute("SELECT status FROM service_requests WHERE id = ?", (row["clean_request_id"],)).fetchone()
        if r and r["status"] not in ("open", "in_progress"):
            conn.execute("UPDATE room_controls SET door_sign = 'none', clean_request_id = NULL WHERE room_number = ?", (row["room_number"],))
            conn.commit()
            return "none"
    return row["door_sign"]


def _report(conn: sqlite3.Connection, fault: sqlite3.Row, booking_id: int | None, text: str, high: bool) -> int:
    """The house calls maintenance by itself – once per fault."""
    request = repo.create_service_request(conn, ServiceRequestCreate(
        room_number=fault["room_number"], department="maintenance", category="device_fault", booking_id=booking_id,
        priority="high" if high else "normal", description=f"{text} (automatisch gemeldet)"))
    conn.execute("UPDATE device_faults SET request_id = ? WHERE id = ?", (request.id, fault["id"]))
    conn.commit()
    return request.id


def change(conn: sqlite3.Connection, room: str, *, scene: str | None = None, ceiling: int | None = None, bedside: int | None = None,
           curtain: int | None = None, target_temp: float | None = None, door_sign: str | None = None) -> dict:
    """Change something and check whether it happened. Returns the new state plus `changed` and `failed` devices."""
    booking = current_booking(conn, room)
    wanted: dict[str, float | int] = {}
    if scene is not None:
        if scene not in SCENES:
            raise ValueError(f"Unknown scene, choose one of {', '.join(SCENES)}")
        wanted.update(SCENES[scene])
    for key, value in (("ceiling", ceiling), ("bedside", bedside), ("curtain", curtain)):
        if value is not None:
            wanted[key] = min(100, max(0, int(value)))
    limited = False
    if target_temp is not None:
        value = round(min(MAX_TEMP, max(MIN_TEMP, float(target_temp))) / STEP) * STEP
        limited = abs(value - float(target_temp)) > STEP / 2 + 1e-6
        wanted["target_temp"] = value

    row, broken = _row(conn, room), faults(conn, room)
    failed: dict[str, int] = {}
    done: dict[str, float | int] = {}
    for key, value in wanted.items():
        device = DEVICE[key]
        if device in broken and device != "heating":  # the device does not confirm the command
            fault = broken[device]
            if device not in failed:
                failed[device] = fault["request_id"] or _report(
                    conn, fault, booking.id, f"{DEVICE_DE[device]} in Zimmer {room} reagiert nicht auf die Zimmersteuerung", device == "light")
        else:
            done[key] = value
    if done:
        if "target_temp" in done:
            measured = _temperature(row, clock.now(conn), "heating" in broken)
            conn.execute("UPDATE room_controls SET start_temp = ?, temp_since = ? WHERE room_number = ?", (measured, clock.iso(conn), room))
        conn.execute(f"UPDATE room_controls SET {', '.join(f'{k} = ?' for k in done)} WHERE room_number = ?", (*done.values(), room))  # keys are ours, not the guest's
    if door_sign is not None:
        _set_sign(conn, room, row, door_sign, booking.id)
        done["door_sign"] = door_sign
    conn.commit()
    changes.bump()
    return {**state(conn, room), "changed": done, "failed": [{"device": d, "request_id": r} for d, r in failed.items()], "limited": limited}


def _set_sign(conn: sqlite3.Connection, room: str, row: sqlite3.Row, sign: str, booking_id: int) -> None:
    if sign not in ("none", "dnd", "clean"):
        raise ValueError("door_sign must be none, dnd or clean")
    if sign == _sign(conn, row):
        return
    if row["clean_request_id"]:  # changed their mind: nobody has started yet, so the request is withdrawn
        now = clock.iso(conn)
        if conn.execute("UPDATE service_requests SET status = 'cancelled', resolution_note = 'Vom Gast zurückgenommen', updated_at = ? WHERE id = ? AND status = 'open'", (now, row["clean_request_id"])).rowcount:
            conn.execute("UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE request_id = ? AND status = 'pending'", (now, row["clean_request_id"]))
    request_id = None
    if sign == "clean":
        request_id = repo.create_service_request(conn, ServiceRequestCreate(
            room_number=room, department="housekeeping", category="cleaning", booking_id=booking_id,
            description=f"Zimmer {room} bitte reinigen (Schild an der Tür)")).id
    conn.execute("UPDATE room_controls SET door_sign = ?, clean_request_id = ? WHERE room_number = ?", (sign, request_id, room))


def signs(conn: sqlite3.Connection) -> dict[str, str]:
    """room → sign on the door (only of guests who are in the house now)."""
    rows = conn.execute("""SELECT c.* FROM room_controls c JOIN bookings b ON b.id = c.booking_id
                           WHERE c.door_sign != 'none' AND b.status = 'checked_in'""").fetchall()
    return {r["room_number"]: sign for r in rows if (sign := _sign(conn, r)) != "none"}


def do_not_disturb(conn: sqlite3.Connection) -> set[str]:
    """Rooms nobody should knock at."""
    return {room for room, sign in signs(conn).items() if sign == "dnd"}


def reported_faults(conn: sqlite3.Connection) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in conn.execute("""SELECT f.room_number, f.device FROM device_faults f JOIN service_requests s ON s.id = f.request_id
                             WHERE f.fixed_at IS NULL AND s.status IN ('open', 'in_progress')"""):
        out.setdefault(r[0], []).append(r[1])
    return out


# --- Digital key ------------------------------------------------------------------------------------------------

def key(conn: sqlite3.Connection, room: str) -> dict:
    """The key is valid as long as the stay, including a booked late check-out."""
    booking = current_booking(conn, room)
    until = booking.late_checkout_until or repo.get_hotel_info(conn).check_out_until
    last = [dict(r) for r in conn.execute("SELECT at, result FROM door_events WHERE room_number = ? AND booking_id = ? ORDER BY id DESC LIMIT 3", (room, booking.id))]
    return {"valid_until": f"{booking.check_out.isoformat()}T{until}", "guest": f"{booking.guest.first_name} {booking.guest.last_name}", "last": last}


def open_door(conn: sqlite3.Connection, room: str) -> dict:
    booking = current_booking(conn, room)
    if clock.now(conn) > datetime.fromisoformat(key(conn, room)["valid_until"]):
        raise ServiceError("key_expired", "The key has expired")
    fault = faults(conn, room).get("lock")
    conn.execute("INSERT INTO door_events (room_number, booking_id, at, result) VALUES (?, ?, ?, ?)", (room, booking.id, clock.iso(conn), "failed" if fault else "opened"))
    conn.commit()
    if fault:  # somebody stands in front of a locked door: this is urgent
        request = fault["request_id"] or _report(conn, fault, booking.id, f"Türschloss von Zimmer {room} öffnet nicht, der Gast steht vor der Tür", True)
        return {"opened": False, "request_id": request, "seconds": 0}
    return {"opened": True, "request_id": None, "seconds": DOOR_OPEN_SECONDS}


# --- The house watches its devices ------------------------------------------------------------------------------

def break_device(conn: sqlite3.Connection, room: str, device: str) -> None:
    """For the simulation: from now on this device does not do what it is told."""
    if device not in DEVICE_DE:
        raise ValueError("Unknown device")
    repo.get_room(conn, room)
    if device in faults(conn, room):
        return
    row = _row(conn, room)
    if device == "heating":
        conn.execute("UPDATE room_controls SET start_temp = ?, temp_since = ? WHERE room_number = ?", (_temperature(row, clock.now(conn), broken=False), clock.iso(conn), room))
    conn.execute("INSERT INTO device_faults (room_number, device, since) VALUES (?, ?, ?)", (room, device, clock.iso(conn)))
    conn.commit()


def tick(conn: sqlite3.Connection, now: datetime) -> list[int]:
    """Sensors: a heating that does not heat is noticed after half an hour; everything else at the latest in the nightly self-test."""
    created = []
    for f in conn.execute("SELECT * FROM device_faults WHERE fixed_at IS NULL AND request_id IS NULL").fetchall():
        since = datetime.fromisoformat(f["since"])
        self_test = datetime.combine(since.date() + timedelta(days=since.hour >= 4), datetime.min.time()).replace(hour=4)
        if now < (since + timedelta(minutes=SENSOR_AFTER) if f["device"] == "heating" else self_test):
            continue
        booking = repo.get_current_booking_for_room(conn, f["room_number"])
        text = f"{DEVICE_DE[f['device']]} in Zimmer {f['room_number']} besteht den Selbsttest nicht"
        if f["device"] == "heating":
            s = state(conn, f["room_number"])
            text = f"Zimmer {f['room_number']} wird nicht warm: {s['current_temp']:.1f} °C gemessen, {s['target_temp']:.1f} °C eingestellt".replace(".", ",")
        created.append(_report(conn, f, booking.id if booking else None, text, high=booking is not None and f["device"] == "heating"))
    return created


def random_fault(conn: sqlite3.Connection, now: datetime) -> str | None:
    """Simulation: on two of three days one device in an occupied room gives up, at a time that depends only on the date."""
    rng = random.Random(f"fault:{now.date()}")
    if rng.random() > 0.65 or now < datetime.combine(now.date(), datetime.min.time()).replace(hour=rng.randint(9, 20), minute=rng.randint(0, 59)):
        return None
    if conn.execute("SELECT 1 FROM device_faults WHERE since >= ?", (now.date().isoformat(),)).fetchone():
        return None
    rooms = [r[0] for r in conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in' ORDER BY room_number")]
    if not rooms:
        return None
    room, device = rng.choice(rooms), rng.choice(["heating", "heating", "curtain", "light", "lock"])
    break_device(conn, room, device)
    return f"{DEVICE_DE[device]} in Zimmer {room} fällt aus (simuliert)"
