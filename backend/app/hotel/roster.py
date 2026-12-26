"""A duty roster at the push of a button (Version 12).

Learning note – searching instead of asking a model
Who works when is a puzzle with hard rules: 15 people, 7 days, 11 hours of rest, days off, somebody at every desk at every hour. A language model
writes something that LOOKS like a roster and breaks a rule in every second line. Here a search does the work – **simulated annealing**:

1. Give every plan a number for how bad it is (`_cost`). An empty desk costs 1000, a sixth working day 900, a broken rest period 800, an unloved shift 8.
2. Change one cell at random. Better? Keep it. Worse? Keep it now and then – often at the beginning, hardly ever at the end. That "now and then"
   is the trick: a search that only accepts improvements gets stuck on the first small hill.
3. After some ten thousand attempts, take the best plan seen.

The result is only a proposal. `check` tests it with the same rules as every plan made by hand, and nothing is saved until the team says so.
"""

import math
import random
import sqlite3
from datetime import date, timedelta

from app.hotel import changes, clock, demand, forecast, shift_plan
from app.hotel.guest_service import ServiceError

OFF = None
# department → name → (start, end, break)
KINDS = {
    "front_desk": {"early": ("06:30", "15:00", "11:00"), "late": ("14:30", "23:00", "18:30"), "night": ("22:30", "07:00", "02:30")},
    "housekeeping": {"early": ("07:00", "15:30", "12:00"), "middle": ("10:30", "19:00", "14:30"), "late": ("15:00", "23:30", "19:00")},
    "maintenance": {"early": ("07:00", "15:30", "11:30"), "late": ("14:30", "23:00", "18:30")},
    "room_service": {"early": ("06:00", "14:30", "10:30"), "late": ("14:30", "23:00", "18:30")},
}
MAX_SHIFTS, MAX_IN_A_ROW = 5, 5
CLEAN_LEAVING, CLEAN_STAYING, CLEAN_PER_SHIFT = 40, 15, 400  # minutes
STEPS = 60_000


def needs(conn: sqlite3.Connection, days: list[date]) -> dict[date, dict[tuple[str, str], int]]:
    """How many people are needed. Housekeeping follows the forecast: more departures, more hands."""
    today, out = clock.now(conn).date(), {}
    expected = {d["day"]: d["expected"] for d in forecast.outlook(conn, 90)["days"]}
    booked = demand.on_books(conn, days[0] - timedelta(days=1), 9)
    for day in days:
        rooms = expected.get(day - timedelta(days=1), booked.get(day - timedelta(days=1), 0)) if day > today else booked[day - timedelta(days=1)]
        leaving = conn.execute("SELECT COUNT(*) FROM bookings WHERE check_out = ? AND status IN ('confirmed', 'checked_in')", (day.isoformat(),)).fetchone()[0]
        leaving = max(leaving, rooms * .38)  # a usual share, as long as the bookings are not all in yet
        cleaners = max(1, min(3, math.ceil((leaving * CLEAN_LEAVING + max(0, rooms - leaving) * CLEAN_STAYING) / CLEAN_PER_SHIFT)))
        out[day] = {("front_desk", "early"): 1, ("front_desk", "late"): 1, ("front_desk", "night"): 1,
                    ("housekeeping", "early"): (cleaners + 1) // 2, ("housekeeping", "middle"): cleaners // 2, ("housekeeping", "late"): 1,
                    ("maintenance", "early"): 1, ("maintenance", "late"): 1, ("room_service", "early"): 1, ("room_service", "late"): 1}
    return out


def _options(p: dict) -> list[tuple[str, str]]:
    """Shifts a person can work. Nights only for those who can stand in for the other departments – at night one person runs the house."""
    night = {"housekeeping", "maintenance"} <= set(p["covers"])
    return [(dept, kind) for dept in (p["department"], *p["covers"]) for kind in KINDS[dept]
            if (kind != "night" or night) and not (night and dept != "front_desk")]


def _minutes(shift: tuple) -> tuple[int, int]:
    start = shift_plan._m(shift[0])
    return start, start + ((shift_plan._m(shift[1]) - start) % 1440 or 1440)


def _rest_ok(one: tuple | None, two: tuple | None) -> bool:
    return one is None or two is None or 1440 + _minutes(two)[0] - _minutes(one)[1] >= shift_plan.MIN_REST_HOURS * 60


class _Puzzle:
    def __init__(self, conn: sqlite3.Connection, days: list[date], fixed: int):
        self.days, self.fixed = days, fixed
        self.people = shift_plan._people(conn)
        self.need = needs(conn, days)
        week_before = [days[0] - timedelta(days=i) for i in range(MAX_IN_A_ROW + 1, 0, -1)]
        old = shift_plan._overrides(conn, week_before[0], days[-1])
        self.before = {p["id"]: [shift_plan._shift(p, d, old) for d in week_before] for p in self.people}
        self.given = {p["id"]: [shift_plan._shift(p, d, old) for d in days] for p in self.people}  # days that are over stay as they were
        self.options = {p["id"]: _options(p) for p in self.people}
        self.usual = {p["id"]: self._kind_of(p) for p in self.people}

    @staticmethod
    def _kind_of(p: dict) -> tuple[str, str] | None:
        if not p["usual"][0]:
            return None
        start = shift_plan._m(p["usual"][0])
        return p["department"], min(KINDS[p["department"]], key=lambda k: abs(shift_plan._m(KINDS[p["department"]][k][0]) - start))

    def times(self, p: dict, i: int, cell) -> tuple | None:
        return self.given[p["id"]][i] if i < self.fixed else KINDS[cell[0]][cell[1]] if cell else None

    def person_cost(self, p: dict, row: list) -> float:
        shifts = [self.times(p, i, c) for i, c in enumerate(row)]
        cost, work = 0.0, [s is not None for s in shifts]
        last = self.before[p["id"]][-1]
        for i, s in enumerate(shifts):
            if i >= self.fixed and not _rest_ok(last, s):
                cost += 800
            last = s
        cost += 900 * max(0, sum(work) - MAX_SHIFTS) + (30 if self.usual[p["id"]] else 6) * max(0, MAX_SHIFTS - sum(work))
        run = 0
        for w in [s is not None for s in self.before[p["id"]]] + work:
            run = run + 1 if w else 0
            cost += 300 if run > MAX_IN_A_ROW and self.fixed == 0 else 0
        free = [i for i, w in enumerate(work) if not w]
        if len(free) >= 2 and not any(b - a == 1 for a, b in zip(free, free[1:])):
            cost += 15  # two days off in a row are worth more than two single ones
        cost += 10 if work[5] and work[6] else 0
        for cell in row[self.fixed:]:
            if cell and self.usual[p["id"]] and cell != self.usual[p["id"]]:
                cost += 8 if cell[0] == p["department"] else 14
        kinds = {c[1] for c in row[self.fixed:] if c}
        return cost + 8 * max(0, len(kinds) - 1)

    def day_cost(self, i: int, plan: dict) -> float:
        if i < self.fixed:
            return 0
        have: dict[tuple[str, str], int] = {}
        for row in plan.values():
            if row[i]:
                have[row[i]] = have.get(row[i], 0) + 1
        need = self.need[self.days[i]]
        return sum((1000 if k not in have else 250) * max(0, n - have.get(k, 0)) + 12 * max(0, have.get(k, 0) - n) for k, n in need.items()) + sum(12 * n for k, n in have.items() if k not in need)


def solve(puzzle: _Puzzle, seed: int = 1, steps: int = STEPS) -> dict[int, list]:
    rng = random.Random(seed)
    people = {p["id"]: p for p in puzzle.people}
    ids, free_days = list(people), range(puzzle.fixed, 7)
    plan = {i: [puzzle.usual[i] if d >= puzzle.fixed and (d + n) % 7 < MAX_SHIFTS else OFF for d in range(7)] for n, i in enumerate(ids)}
    persons = {i: puzzle.person_cost(people[i], plan[i]) for i in ids}
    per_day = [puzzle.day_cost(d, plan) for d in range(7)]
    cost = sum(persons.values()) + sum(per_day)
    best, best_cost = {i: list(r) for i, r in plan.items()}, cost
    for step in range(steps):
        heat = 150 * (1 - step / steps) ** 3 + .5
        d, a = rng.choice(free_days), rng.choice(ids)
        touched = [a]
        old = {a: list(plan[a])}
        if rng.random() < .35:  # two people swap a day – the desk stays occupied while somebody gets a day off
            b = rng.choice(ids)
            if b == a or (plan[b][d] and plan[b][d] not in puzzle.options[a]) or (plan[a][d] and plan[a][d] not in puzzle.options[b]):
                continue
            old[b] = list(plan[b])
            touched.append(b)
            plan[a][d], plan[b][d] = plan[b][d], plan[a][d]
        else:
            plan[a][d] = rng.choice([OFF, *puzzle.options[a]])
        new_persons = {i: puzzle.person_cost(people[i], plan[i]) for i in touched}
        new_day = puzzle.day_cost(d, plan)
        change = sum(new_persons[i] - persons[i] for i in touched) + new_day - per_day[d]
        if change <= 0 or rng.random() < math.exp(-change / heat):
            persons.update(new_persons)
            per_day[d] = new_day
            cost += change
            if cost < best_cost - 1e-9:
                best, best_cost = {i: list(r) for i, r in plan.items()}, cost
        else:
            plan.update(old)
    return best


def _overrides_of(puzzle: _Puzzle, plan: dict[int, list]) -> list[dict]:
    out = []
    for p in puzzle.people:
        for i in range(puzzle.fixed, 7):
            s = puzzle.times(p, i, plan[p["id"]][i]) or (None, None, None)
            out.append({"staff_id": p["id"], "day": puzzle.days[i], "start": s[0], "end": s[1], "break_at": s[2]})
    return out


def _figures(week: dict) -> dict:
    """The same figures for the plan before and after – so the team sees what the button brings."""
    gap = sum(p.get("minutes", 0) for p in week["problems"] if p["kind"] == "gap")
    hours = [r["hours"] for r in week["staff"]]
    return {"gap_hours": round(gap / 60, 1), "rest": sum(p["kind"] == "rest" for p in week["problems"]),
            "no_day_off": sum(all(c["start"] for c in r["days"]) for r in week["staff"]), "most_hours": max(hours), "over_48": sum(h > 48 for h in hours)}


def propose(conn: sqlite3.Connection, start: date) -> dict:
    days = [start + timedelta(days=i) for i in range(7)]
    today = clock.now(conn).date()
    if days[-1] <= today:
        raise ServiceError("past", "Diese Woche ist vorbei.")
    fixed = max(0, (today - start).days + 1) if start <= today else 0  # today is running already
    puzzle = _Puzzle(conn, days, fixed)
    plan = min((solve(puzzle, seed) for seed in (1, 2)), key=lambda p: sum(puzzle.person_cost(q, p[q["id"]]) for q in puzzle.people)
               + sum(puzzle.day_cost(d, p) for d in range(7)))
    cells = _overrides_of(puzzle, plan)
    trial = {(c["staff_id"], c["day"].isoformat()): (c["start"], c["end"], c["break_at"]) for c in cells}
    after = shift_plan.week(conn, start, trial)
    missing = []
    for i in range(fixed, 7):
        have = [r[i] for r in plan.values() if r[i]]
        for key, n in puzzle.need[days[i]].items():
            if (lack := n - have.count(key)) > 0:
                missing.append({"day": days[i], "department": key[0], "kind": key[1], "people": lack})
    departments = {p["id"]: [r and r[0] for r in plan[p["id"]]] for p in puzzle.people}
    for row in after["staff"]:
        for i, cell in enumerate(row["days"]):
            cell["helps"] = departments[row["id"]][i] if i >= fixed and departments[row["id"]][i] not in (None, row["department"]) else None
    return {"week": after, "cells": cells, "before": _figures(shift_plan.week(conn, start)), "after": _figures(after), "missing": missing,
            "cleaners": [{"day": d, "people": sum(n for (dept, _), n in puzzle.need[d].items() if dept == "housekeeping")} for d in days]}


def adopt(conn: sqlite3.Connection, start: date, cells: list[dict]) -> None:
    """Save the plan the team has seen – all of it or nothing."""
    today, last = clock.now(conn).date(), start + timedelta(days=6)
    people = {p["id"]: p for p in shift_plan._people(conn)}
    known = {s for kinds in KINDS.values() for s in kinds.values()}
    for c in cells:
        shift = (c["start"], c["end"], c["break_at"])
        if c["staff_id"] not in people or not today < c["day"] <= last or c["day"] < start or (shift != (None, None, None) and shift not in known):
            raise ServiceError("cell", "Dieser Plan passt nicht mehr. Bitte neu berechnen.")
    for c in cells:
        shift_plan.store(conn, people[c["staff_id"]], c["day"], (c["start"], c["end"], c["break_at"]))
    conn.commit()
    shift_plan.apply(conn)
    changes.bump()


def usual(conn: sqlite3.Connection, start: date) -> None:
    """Back to everybody's usual shift, from tomorrow on."""
    conn.execute("DELETE FROM shift_overrides WHERE day > ? AND day >= ? AND day <= ?",
                 (clock.now(conn).date().isoformat(), start.isoformat(), (start + timedelta(days=6)).isoformat()))
    conn.commit()
    shift_plan.apply(conn)
    changes.bump()
