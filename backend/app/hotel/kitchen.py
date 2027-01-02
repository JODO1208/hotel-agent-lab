"""How long will the food take? (Version 17)

Learning notes
- Until now every guest heard "25 to 35 minutes", and the simulated kitchen delivered after exactly 25 minutes – whatever was going on. A promise
  nobody checks is not a promise. So both sides became real: the kitchen has cooks with breaks, a queue and a restaurant to feed, and the
  promise is calculated from that.
- **Estimate and truth are kept apart.** `estimate` knows what a head chef could know: who is on duty, what is in the queue, how long a dish usually
  takes. How long it REALLY takes is rolled in `actual_*`, and only the simulated cook (staff_sim.py) may look there. Otherwise the promise
  would only check itself.
- **The range is the honest part.** One number is always wrong; a range says how sure we are. It leans to the late side: a meal that comes early
  disturbs nobody.
- **The kitchen corrects its own clock.** `pace` compares the last deliveries with what was expected of them. If everything takes a third longer than
  the table says, the next promises do too.
"""

import math
import random
import sqlite3
from datetime import datetime, timedelta
from statistics import median

from app.hotel import clock, emergency, shifts

COOK_MINUTES = {"drink": 4, "dessert": 6, "starter": 8, "snack": 9, "breakfast": 11, "main": 18}
EXTRA_PORTION = 2  # every further portion of an order
MAX_COOK = 40
CARRY_MINUTES = 6  # to the room
BREAK_MINUTES = 30
# Minutes of work for the restaurant that go first, by hour
RESTAURANT = {7: 5, 8: 7, 9: 5, 12: 8, 13: 8, 18: 10, 19: 14, 20: 12, 21: 6}
LATE_AFTER = 5  # minutes past the promise that are worth a message
PACE_ORDERS = 30
_OPEN = ("placed", "preparing")


def _rng(kind: str, key: object) -> random.Random:
    return random.Random(f"kitchen:{kind}:{key}")


def _from(conn: sqlite3.Connection, stamp: str, now: datetime) -> datetime:
    """A moment of an order, moved by the minutes a fire alarm has stopped the kitchen since."""
    return now - timedelta(minutes=emergency.net_minutes(stamp, now.isoformat(timespec="seconds"), emergency.intervals(conn)) or 0)


# --- What a head chef knows ---------------------------------------------------------------------------------------------

def cook_minutes(dishes: list[tuple[str, int]]) -> float:
    """[(category, portions)] – dishes of one order are cooked side by side, so the slowest counts."""
    if not dishes:
        return COOK_MINUTES["snack"]
    portions = sum(n for _, n in dishes)
    return min(MAX_COOK, max(COOK_MINUTES.get(c, 10) for c, _ in dishes) + EXTRA_PORTION * (portions - 1))


def restaurant_minutes(at: datetime) -> float:
    """Tickets hanging on the rail for the restaurant right now – anybody in the kitchen can see them."""
    usual = RESTAURANT.get(at.hour, 0)
    return usual * (.5 + _rng("rail", f"{at:%Y-%m-%dT%H}:{at.minute // 10}").random())


def _dishes(conn: sqlite3.Connection, order_id: int) -> list[tuple[str, int]]:
    return [(r[0], r[1]) for r in conn.execute("SELECT m.category, i.quantity FROM room_service_order_items i JOIN menu_items m ON m.id = i.menu_item_id WHERE i.order_id = ?", (order_id,))]


def _cooks(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """When each cook can take the next order, and when a break is still to come."""
    autopilot = bool((conn.execute("SELECT autopilot FROM simulation WHERE id = 1").fetchone() or [0])[0])
    out = []
    for s in conn.execute("SELECT * FROM staff WHERE department = 'room_service' ORDER BY id"):
        shift = shifts.of(s["shift_start"], s["shift_end"], s["break_at"])
        brk = None
        if s["presence"] == "off":
            if shift is None or not autopilot:
                continue
            free = now if shift.minutes_in(now) is not None else shift.started(now) + timedelta(days=1)
        elif s["presence"] == "break":
            began = datetime.fromisoformat(s["break_started_at"]) if s["break_started_at"] else now
            free = max(now, began + timedelta(minutes=BREAK_MINUTES))
        else:
            free = now
            if autopilot and s["autopilot"] and shift and shift.break_after is not None and shift.minutes_in(now) is not None and s["break_taken_on"] != shift.day(now).isoformat():
                brk = shift.started(now) + timedelta(minutes=shift.break_after)
        out.append({"free": free, "break": brk})
    return out


def _schedule(conn: sqlite3.Connection, now: datetime, without: int | None = None, extra: list[tuple[str, int]] | None = None) -> dict[int | None, datetime]:
    """Expected delivery of every open order, and of the new one under the key None. Nobody on duty soon: the order is missing."""
    cooks, done = _cooks(conn, now), {}
    if not cooks:
        return done
    orders = [o for o in conn.execute("SELECT id, status, created_at, started_at FROM room_service_orders WHERE status IN (?, ?) ORDER BY id", _OPEN) if o["id"] != without]
    for o in (o for o in orders if o["status"] == "preparing"):
        cooked = _from(conn, o["started_at"] or o["created_at"], now) + timedelta(minutes=cook_minutes(_dishes(conn, o["id"])))
        done[o["id"]] = max(now + timedelta(minutes=2), cooked + timedelta(minutes=CARRY_MINUTES))
        if cooked > now or (o["started_at"] and now < cooked + timedelta(minutes=CARRY_MINUTES / 2)):
            busy = min(cooks, key=lambda c: c["free"])
            busy["free"] = max(busy["free"], cooked, now + timedelta(minutes=1))
    queue = [(o["id"], _from(conn, o["created_at"], now), _dishes(conn, o["id"])) for o in orders if o["status"] == "placed"]
    for key, since, dishes in [*queue, *([(None, now, extra)] if extra is not None else [])]:
        for c in cooks:  # a break comes before the next order
            if c["break"] and max(c["free"], now) >= c["break"]:
                c["free"], c["break"] = max(c["free"], now) + timedelta(minutes=BREAK_MINUTES), None
        cook = min(cooks, key=lambda c: c["free"])
        start = max(cook["free"], now, since + timedelta(minutes=restaurant_minutes(since)))
        cook["free"] = start + timedelta(minutes=cook_minutes(dishes))
        done[key] = cook["free"] + timedelta(minutes=CARRY_MINUTES)
    return done


def pace(conn: sqlite3.Connection) -> float:
    """1.2 = the last orders took 20 % longer than expected."""
    rows = conn.execute("SELECT created_at, delivered_at, expected_minutes FROM room_service_orders WHERE status = 'delivered' AND delivered_at IS NOT NULL "
                        "AND expected_minutes > 0 ORDER BY id DESC LIMIT ?", (PACE_ORDERS,)).fetchall()
    if len(rows) < 5:
        return 1.0
    took = [(datetime.fromisoformat(r[1]) - datetime.fromisoformat(r[0])).total_seconds() / 60 / r[2] for r in rows]
    return min(2.0, max(.7, median(took)))


def as_range(minutes: float) -> tuple[int, int]:
    """In steps of five, at least ten wide, more room upwards."""
    low = max(5, math.floor(minutes * .9 / 5) * 5)
    return low, max(low + 10, math.ceil(minutes * 1.25 / 5) * 5)


MAX_PROMISE = 180  # beyond that nobody is in the kitchen: no promise at all


def estimate(conn: sqlite3.Connection, dishes: list[tuple[str, int]], without: int | None = None) -> float | None:
    """Expected minutes for a new order without the correction by `pace`."""
    now = clock.now(conn)
    due = _schedule(conn, now, without, dishes).get(None)
    minutes = (due - now).total_seconds() / 60 if due else None
    return minutes if minutes is not None and minutes <= MAX_PROMISE else None


def categories(conn: sqlite3.Connection, lines) -> list[tuple[str, int]]:
    return [(conn.execute("SELECT category FROM menu_items WHERE id = ?", (line.menu_item_id,)).fetchone()[0], line.quantity) for line in lines]


def wait_for(conn: sqlite3.Connection, lines, without: int | None = None) -> tuple[int, int] | None:
    minutes = estimate(conn, categories(conn, lines), without)
    return as_range(minutes * pace(conn)) if minutes is not None else None


def wait_now(conn: sqlite3.Connection) -> tuple[int, int] | None:
    """For a main course, if somebody only asks."""
    minutes = estimate(conn, [("main", 1)])
    return as_range(minutes * pace(conn)) if minutes is not None else None


TEXT = {
    "de": ("Im Moment dauert die Lieferung etwa {} bis {} Minuten", "Wie lange die Lieferung dauert, hängt davon ab, was in der Küche los ist – die Zeit steht vor dem Bestellen dabei"),
    "en": ("Right now delivery takes about {} to {} minutes", "How long delivery takes depends on how busy the kitchen is – you see the time before you order"),
    "fr": ("En ce moment, la livraison prend environ {} à {} minutes", "Le délai de livraison dépend de l'activité en cuisine ; il est indiqué avant la commande"),
    "es": ("En este momento, la entrega tarda entre {} y {} minutos", "El tiempo de entrega depende del trabajo en la cocina; lo verá antes de pedir"),
    "it": ("In questo momento la consegna richiede da {} a {} minuti", "I tempi di consegna dipendono dal lavoro in cucina; li vede prima di ordinare"),
}


def fill(conn: sqlite3.Connection, text: str, language: str, now: bool = True) -> str:
    """Put the current waiting time where a checked answer has {wait}. `now`: False if the guest asks about another day."""
    if "{wait}" not in text:
        return text
    from app.hotel.guest_service import room_service_hours

    wait = wait_now(conn) if now and room_service_hours(conn)[1] else None
    return text.replace("{wait}", TEXT[language][0].format(*wait) if wait else TEXT[language][1])


def promise(conn: sqlite3.Connection, order_id: int, lines, now: datetime) -> tuple[str | None, str | None]:
    """Write down what the guest is told. Part of the caller's transaction."""
    minutes = estimate(conn, categories(conn, lines), without=order_id)
    told = as_range(minutes * pace(conn)) if minutes is not None else None
    stamps = tuple((now + timedelta(minutes=m)).isoformat(timespec="seconds") for m in told) if told else (None, None)
    # a changed order keeps its created_at, so the expectation is counted from there
    begun = datetime.fromisoformat(conn.execute("SELECT created_at FROM room_service_orders WHERE id = ?", (order_id,)).fetchone()[0])
    expected = minutes + (now - begun).total_seconds() / 60 if minutes is not None else None
    conn.execute("UPDATE room_service_orders SET promised_from = ?, promised_until = ?, expected_minutes = ? WHERE id = ?", (*stamps, expected, order_id))
    return stamps


def remaining(conn: sqlite3.Connection) -> dict[int, int]:
    """Expected minutes from now for every open order."""
    now, speed = clock.now(conn), pace(conn)
    return {key: max(1, round((due - now).total_seconds() / 60 * speed)) for key, due in _schedule(conn, now).items() if key is not None}


def late(conn: sqlite3.Connection, now: datetime) -> dict[int, int]:
    """Open orders that will miss their promise, with the minutes still to go (rounded up to five). Noticed before the time is up, if possible."""
    out = {}
    for order_id, left in remaining(conn).items():
        until = conn.execute("SELECT promised_until FROM room_service_orders WHERE id = ?", (order_id,)).fetchone()[0]
        if until and now + timedelta(minutes=left) > datetime.fromisoformat(until) + timedelta(minutes=LATE_AFTER):
            out[order_id] = rounded(left)
    return out


def rounded(left: int) -> int:
    """A new time must not be too short a second time."""
    return max(5, math.ceil(left * 1.1 / 5) * 5)


# --- What really happens: only for the simulated cook -----------------------------------------------------------------

def actual_start(order, at: datetime) -> datetime:
    """When the restaurant leaves room for this order."""
    return at + timedelta(minutes=restaurant_minutes(at) * (.7 + .8 * _rng("rush", order).random()))


def actual_cook(conn: sqlite3.Connection, order_id: int) -> float:
    return cook_minutes(_dishes(conn, order_id)) * (.8 + .6 * _rng("cook", order_id).random())


def actual_carry(order_id: int) -> float:
    return CARRY_MINUTES * (.7 + .8 * _rng("carry", order_id).random())


def work(conn: sqlite3.Connection, now: datetime, cooks: int) -> list[tuple[int, str]]:
    """Which orders move on right now: (order, next status). One order at a time per cook, first come first served."""
    out, busy = [], 0
    for o in conn.execute("SELECT id, created_at, started_at FROM room_service_orders WHERE status = 'preparing' ORDER BY id").fetchall():
        cooked = _from(conn, o["started_at"] or o["created_at"], now) + timedelta(minutes=actual_cook(conn, o["id"]))
        busy += cooked > now
        if now >= cooked + timedelta(minutes=actual_carry(o["id"])):
            out.append((o["id"], "delivered"))
    for o in conn.execute("SELECT id, created_at FROM room_service_orders WHERE status = 'placed' ORDER BY id").fetchall():
        if busy >= cooks or now < actual_start(o["id"], _from(conn, o["created_at"], now)):
            break
        out.append((o["id"], "preparing"))
        busy += 1
    return out


def cooking(conn: sqlite3.Connection, now: datetime) -> int:
    return sum(_from(conn, o["started_at"] or o["created_at"], now) + timedelta(minutes=actual_cook(conn, o["id"])) > now
               for o in conn.execute("SELECT id, created_at, started_at FROM room_service_orders WHERE status = 'preparing'").fetchall())


# --- Was the promise kept? ------------------------------------------------------------------------------------------------

def record(conn: sqlite3.Connection, limit: int = 50) -> dict:
    """The last deliveries against what the guests were told."""
    rows = conn.execute("SELECT created_at, delivered_at, promised_from, promised_until FROM room_service_orders WHERE status = 'delivered' AND delivered_at IS NOT NULL "
                        "AND promised_until IS NOT NULL ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    if not rows:
        return {"orders": 0, "on_time": None, "minutes": None}
    minutes = [(datetime.fromisoformat(r["delivered_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds() / 60 for r in rows]
    return {"orders": len(rows), "on_time": sum(r["delivered_at"] <= r["promised_until"] for r in rows), "minutes": round(median(minutes))}
