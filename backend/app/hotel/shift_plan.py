"""Shift plan (Version 11): a week per person, warnings about gaps, suggestions that close them.

Learning notes
- Everyone keeps their usual shift (staff_data.py); the plan stores only the DIFFERENCES per day. Deleting a
  difference brings the usual shift back.
- The rest of the app (alerts, simulation, report) keeps reading `staff.shift_start/…`. `apply` writes the shift that
  counts right now into those columns – one adapter instead of changing every reader. A running night shift is only
  replaced once it is over.
- A suggestion is a small search: try every allowed move of every colleague and keep the one that removes the most
  gap time without opening another gap. Waiting times from the request log decide which gaps matter most.
"""

import sqlite3
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from app.db.staff_data import STAFF
from app.hotel import changes, clock, shifts
from app.hotel.guest_service import ServiceError

DEPARTMENTS = {"housekeeping": "Housekeeping", "maintenance": "Technik", "front_desk": "Rezeption",
               "room_service": "Room Service"}
# When somebody of the department (or a stand-in) should be there
NEEDED = {"housekeeping": (0, 1440), "maintenance": (0, 1440), "front_desk": (0, 1440), "room_service": (390, 1380)}
MAX_SHIFT_HOURS = 10
MIN_REST_HOURS = 11
SLOT = 30  # minutes


def _defaults() -> dict[tuple[str, str], tuple]:
    return {(s[0], s[1]): s for s in STAFF}


def _m(value: str) -> int:
    t = time.fromisoformat(value)
    return t.hour * 60 + t.minute


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def _people(conn: sqlite3.Connection) -> list[dict]:
    usual = _defaults()
    out = []
    for r in conn.execute("SELECT * FROM staff ORDER BY CASE department WHEN 'front_desk' THEN 0 WHEN 'housekeeping' "
                          "THEN 1 WHEN 'maintenance' THEN 2 ELSE 3 END, shift_start, id"):
        s = usual.get((r["first_name"], r["last_name"]))
        if s:
            out.append({"id": r["id"], "name": f"{r['first_name']} {r['last_name'][0]}.", "department": r["department"],
                        "covers": [c for c in (r["covers"] or "").split(",") if c], "usual": (s[4], s[5], s[6])})
    return out


def _overrides(conn: sqlite3.Connection, start: date, end: date) -> dict[tuple[int, str], tuple]:
    return {(r["staff_id"], r["day"]): (r["shift_start"], r["shift_end"], r["break_at"]) for r in conn.execute(
        "SELECT * FROM shift_overrides WHERE day >= ? AND day <= ?", (start.isoformat(), end.isoformat()))}


def _shift(person: dict, day: date, overrides: dict) -> tuple | None:
    s = overrides.get((person["id"], day.isoformat()), person["usual"])
    return s if s[0] else None


def _covered(people: list[dict], day: date, overrides: dict, department: str) -> list[bool]:
    """Per half hour of `day`: is somebody there? Night shifts of the evening before reach into the morning."""
    slots = [False] * (1440 // SLOT)
    for p in people:
        if p["department"] != department and department not in p["covers"]:
            continue
        for offset, d in ((-1440, day - timedelta(days=1)), (0, day)):
            s = _shift(p, d, overrides)
            if s is None:
                continue
            begin = _m(s[0]) + offset
            end = begin + ((_m(s[1]) - _m(s[0])) % 1440 or 1440)
            for i in range(len(slots)):
                if begin <= i * SLOT < end:
                    slots[i] = True
    return slots


def _gaps(people: list[dict], day: date, overrides: dict) -> dict[str, list[int]]:
    """Uncovered half hours (index) per department."""
    out = {}
    for dept, (start, end) in NEEDED.items():
        covered = _covered(people, day, overrides, dept)
        out[dept] = [i for i in range(len(covered)) if start <= i * SLOT < end and not covered[i]]
    return out


def _ranges(slots: list[int]) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for i in slots:
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [(a * SLOT, b * SLOT) for a, b in out]


def waiting_by_hour(conn: sqlite3.Connection, days: int = 30) -> dict[tuple[str, int], float]:
    """Average minutes until somebody took a request, per department and hour (only with at least two requests)."""
    since = (clock.now(conn) - timedelta(days=days)).isoformat()
    waits: dict[tuple[str, int], list[float]] = defaultdict(list)
    for r in conn.execute("""SELECT r.department, r.created_at, MIN(e.created_at) AS claimed FROM service_requests r
                             JOIN request_events e ON e.request_id = r.id AND e.kind = 'claimed'
                             WHERE r.created_at >= ? GROUP BY r.id""", (since,)):
        created = datetime.fromisoformat(r["created_at"])
        waits[(r["department"], created.hour)].append((datetime.fromisoformat(r["claimed"]) - created).total_seconds() / 60)
    return {k: round(sum(v) / len(v), 1) for k, v in waits.items() if len(v) >= 2}


def _rest_problems(people: list[dict], days: list[date], overrides: dict) -> list[dict]:
    out = []
    for p in people:
        for a, b in zip(days, days[1:]):
            one, two = _shift(p, a, overrides), _shift(p, b, overrides)
            if one and two:
                end = _m(one[0]) + ((_m(one[1]) - _m(one[0])) % 1440 or 1440)
                rest = (1440 + _m(two[0]) - end) / 60
                if rest < MIN_REST_HOURS:
                    out.append({"kind": "rest", "day": b, "staff_id": p["id"],
                                "text": f"{p['name']} hat vor dieser Schicht nur {rest:g} Stunden Ruhe (mindestens {MIN_REST_HOURS})."})
    return out


def _without_day_off(people: list[dict], days: list[date], overrides: dict) -> list[dict]:
    return [p for p in people if all(_shift(p, d, overrides) for d in days)]


def _suggest_days_off(people: list[dict], days: list[date], future: list[date], overrides: dict) -> list[dict]:
    """A free day for everybody who has none – on a day where it opens no gap. Built up step by step, so that all
    suggestions together still work."""
    out, trial, taken = [], dict(overrides), defaultdict(int)
    for p in _without_day_off(people, days, overrides):
        for day in sorted(future, key=lambda d: (taken[d], d)):  # spread over the week
            candidate = {**trial, (p["id"], day.isoformat()): (None, None, None)}
            if all(len(_gaps(people, d, candidate)[x]) <= len(_gaps(people, d, trial)[x])
                   for d in (day, day + timedelta(days=1)) for x in NEEDED):
                trial, taken[day] = candidate, taken[day] + 1
                out.append({"kind": "day_off", "days": [day], "department": p["department"], "staff_id": p["id"],
                            "shift_start": None, "shift_end": None, "break_at": None, "gain_minutes": 0, "wait_minutes": 0,
                            "text": f"{p['name']} hat keinen freien Tag. An diesem Tag ist die Abteilung auch ohne {p['name']} besetzt."})
                break
    return out


def _suggest(people: list[dict], days: list[date], overrides: dict, waits: dict) -> list[dict]:
    out = []
    for day in days:
        before = _gaps(people, day, overrides)
        for dept, slots in before.items():
            if not slots:
                continue
            best = None
            for p in people:
                s = _shift(p, day, overrides)
                if s is None or (p["department"] != dept and dept not in p["covers"]):
                    continue
                for move in (-120, -90, -60, -30, 30, 60, 90, 120):
                    moved = (_hhmm(_m(s[0]) + move + 1440), _hhmm(_m(s[1]) + move + 1440),
                             _hhmm(_m(s[2]) + move + 1440) if s[2] else None)
                    trial = {**overrides, (p["id"], day.isoformat()): moved}
                    after = _gaps(people, day, trial)
                    if any(len(after[d]) > len(before[d]) for d in after):
                        continue
                    if len([x for x in _rest_problems([p], days, trial) if x["kind"] == "rest"]) > \
                            len([x for x in _rest_problems([p], days, overrides) if x["kind"] == "rest"]):
                        continue
                    gain = len(slots) - len(after[dept])
                    if gain > 0 and (best is None or (gain, -abs(move)) > best[0]):
                        best = ((gain, -abs(move)), p, moved)
            if best:
                (gain, _), p, moved = best
                wait = max((waits.get((dept, i * SLOT // 60), 0) for i in slots), default=0)
                out.append({"kind": "shift", "day": day, "department": dept, "staff_id": p["id"], "shift_start": moved[0],
                            "shift_end": moved[1], "break_at": moved[2], "gain_minutes": gain * SLOT, "wait_minutes": wait,
                            "text": f"{p['name']} von {moved[0]} bis {moved[1]} einplanen: schließt {gain * SLOT / 60:g} Std. Lücke bei {DEPARTMENTS[dept]}."
                                    + (f" Um diese Zeit dauerte es zuletzt im Schnitt {wait:.0f} Minuten, bis jemand kam." if wait >= 5 else "")})
    grouped: dict[tuple, dict] = {}  # the same move on several days is one suggestion
    for s in out:
        key = (s["staff_id"], s["department"], s["shift_start"], s["shift_end"])
        grouped.setdefault(key, {**{k: v for k, v in s.items() if k != "day"}, "days": []})["days"].append(s["day"])
    return sorted(grouped.values(), key=lambda s: (-s["wait_minutes"], -s["gain_minutes"] * len(s["days"])))[:6]


def week(conn: sqlite3.Connection, start: date, trial: dict | None = None) -> dict:
    """`trial`: a proposal on top of the stored plan (app/hotel/roster.py) – shown and checked, not saved."""
    days = [start + timedelta(days=i) for i in range(7)]
    people = _people(conn)
    overrides = _overrides(conn, start - timedelta(days=1), days[-1]) | (trial or {})
    waits = waiting_by_hour(conn)
    problems = []
    for day in days:
        for dept, slots in _gaps(people, day, overrides).items():
            for a, b in _ranges(slots):
                problems.append({"kind": "gap", "day": day, "department": dept, "minutes": b - a,
                                 "text": f"{DEPARTMENTS[dept]}: von {_hhmm(a)} bis {_hhmm(b) if b < 1440 else '24:00'} Uhr ist niemand eingeplant."})
    problems += _rest_problems(people, days, overrides)
    if tired := _without_day_off(people, days, overrides):
        problems.append({"kind": "no_day_off", "day": None, "text": "Ohne freien Tag in dieser Woche: " + ", ".join(p["name"].rstrip(".") for p in tired) + "."})
    future = [d for d in days if d >= clock.now(conn).date()]
    rows = []
    for p in people:
        cells = []
        for d in days:
            s = _shift(p, d, overrides)
            cells.append({"day": d, "start": s[0] if s else None, "end": s[1] if s else None, "break_at": s[2] if s else None,
                          "changed": (p["id"], d.isoformat()) in overrides,
                          "hours": round(((_m(s[1]) - _m(s[0])) % 1440 or 1440) / 60, 1) if s else 0})
        rows.append({**{k: p[k] for k in ("id", "name", "department", "covers")}, "usual": list(p["usual"]), "days": cells,
                     "hours": round(sum(c["hours"] for c in cells), 1)})
    return {"start": start, "days": days, "today": clock.now(conn).date(), "staff": rows, "problems": problems,
            "suggestions": [] if trial else _suggest(people, future, overrides, waits) + _suggest_days_off(people, days, future, overrides),
            "waiting": [{"department": d, "hour": h, "minutes": m} for (d, h), m in sorted(waits.items())]}


def set_shift(conn: sqlite3.Connection, staff_id: int, day: date, start: str | None, end: str | None,
              break_at: str | None) -> None:
    person = next((p for p in _people(conn) if p["id"] == staff_id), None)
    if person is None:
        raise ServiceError("staff", "Diese Person gibt es nicht.")
    if day < clock.now(conn).date():
        raise ServiceError("past", "Vergangene Tage lassen sich nicht mehr ändern.")
    if start is None or end is None:
        start = end = break_at = None
    else:
        length = (_m(end) - _m(start)) % 1440
        if not 60 <= length <= MAX_SHIFT_HOURS * 60:
            raise ServiceError("length", f"Eine Schicht dauert 1 bis {MAX_SHIFT_HOURS} Stunden.")
        if break_at and (_m(break_at) - _m(start)) % 1440 >= length:
            break_at = None
        if break_at is None and length > 6 * 60:  # more than six hours need a break
            break_at = _hhmm(_m(start) + length // 2 // SLOT * SLOT)
    store(conn, person, day, (start, end, break_at))
    conn.commit()
    apply(conn)
    changes.bump()


def store(conn: sqlite3.Connection, person: dict, day: date, shift: tuple) -> None:
    """Only differences from the usual shift are kept. The caller commits."""
    if shift == person["usual"]:
        conn.execute("DELETE FROM shift_overrides WHERE staff_id = ? AND day = ?", (person["id"], day.isoformat()))
    else:
        conn.execute("INSERT INTO shift_overrides (staff_id, day, shift_start, shift_end, break_at) VALUES (?, ?, ?, ?, ?) "
                     "ON CONFLICT (staff_id, day) DO UPDATE SET shift_start = excluded.shift_start, "
                     "shift_end = excluded.shift_end, break_at = excluded.break_at", (person["id"], day.isoformat(), *shift))


def reset_shift(conn: sqlite3.Connection, staff_id: int, day: date) -> None:
    conn.execute("DELETE FROM shift_overrides WHERE staff_id = ? AND day = ?", (staff_id, day.isoformat()))
    conn.commit()
    apply(conn)
    changes.bump()


_OFF = (None, None, None)


def day_off(conn: sqlite3.Connection, staff_id: int) -> bool:
    """Free today (different from "has no shift plan at all"): planned as free, or a stand-in nobody has called (Version 12)."""
    row = conn.execute("SELECT shift_start FROM shift_overrides WHERE staff_id = ? AND day = ?", (staff_id, clock.now(conn).date().isoformat())).fetchone()
    if row is not None:
        return row["shift_start"] is None
    person = conn.execute("SELECT first_name, last_name FROM staff WHERE id = ?", (staff_id,)).fetchone()
    return bool(person) and (usual := _defaults().get(tuple(person))) is not None and usual[4] is None


def apply(conn: sqlite3.Connection) -> bool:
    """Write the shift that counts now into the staff table (hotel loop). Returns whether something changed."""
    now = clock.now(conn)
    today, yesterday = now.date(), now.date() - timedelta(days=1)
    overrides = _overrides(conn, yesterday, today)
    current = {r["id"]: (r["shift_start"], r["shift_end"], r["break_at"]) for r in conn.execute(
        "SELECT id, shift_start, shift_end, break_at FROM staff")}
    changed = False
    for p in _people(conn):
        before = _shift(p, yesterday, overrides)
        wanted = _shift(p, today, overrides) or _OFF
        if before and _m(before[1]) <= _m(before[0]):  # last night's shift is still running
            night = shifts.of(*before)
            if now.time() < night.end:
                wanted = before
        if tuple(wanted) != current.get(p["id"]):
            conn.execute("UPDATE staff SET shift_start = ?, shift_end = ?, break_at = ? WHERE id = ?", (*wanted, p["id"]))
            changed = True
    if changed:
        conn.commit()
    return changed
