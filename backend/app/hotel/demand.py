"""How many people want to sleep in this town? The simulated market (Version 12).

Before, one to three bookings came in per day, always for the next four days: the hotel was 19 % full and empty from the week after. Now there is
a market: seasons, weekdays, holidays, town events, guests who book early or late, and guests who react to the price.

Learning note: this file is the WORLD. The forecast (app/hotel/forecast.py) must not import `level`, `curve` or `response` – it only sees what a
real hotel sees: the figures of the last two years (`history`), the bookings so far and the calendar of holidays and events. Otherwise it would look up the
answers instead of learning them, and its quality figure would be worthless. A test watches over that.
"""

import math
import random
import sqlite3
from datetime import date, timedelta
from functools import lru_cache

from app.hotel.holidays import easter, holiday

SEASON = [.47, .55, .62, .72, .84, .88, .80, .80, .90, .82, .60, .78]
WEEKDAY = [.94, 1.05, 1.08, 1.02, 1.12, 1.16, .70]  # by night: Sunday night is the quietest
AHEAD = 90  # nights that are filled in advance
SENSITIVITY = 1.0  # 10 % dearer → about 10 % fewer guests; on quiet nights more, then mostly travellers who compare prices are left
STAYS = [(1, 30), (2, 32), (3, 20), (4, 9), (5, 6), (7, 3)]
LEADS = (1, 3, 7, 14, 30, 60)


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


@lru_cache(maxsize=8)
def _events(year: int) -> dict[date, tuple[str, float]]:
    """Town events of (fictional) Altenbrück: nights → (key, factor)."""
    out = {}

    def add(key: str, start: date, nights: int, factor: float) -> None:
        out.update({start + timedelta(days=i): (key, factor) for i in range(nights)})

    add("winter_jazz", _nth(year, 1, 4, 3), 2, 1.75)
    add("wine_fair", _nth(year, 3, 1, 3), 3, 1.55)
    add("river_lights", _nth(year, 7, 4, 1), 3, 1.45)
    add("old_town_run", _nth(year, 9, 5, 2), 1, 1.3)
    add("christmas_market", _nth(year, 12, 4, 2), 2, 1.25)
    return out


EVENT_NAMES = {"winter_jazz": "Winterjazz", "wine_fair": "Weinmesse", "river_lights": "Lichterfest am Fluss", "old_town_run": "Altstadtlauf",
               "christmas_market": "Weihnachtsmarkt", "new_years_eve": "Silvester", "christmas": "Weihnachten", "bridge": "vor einem Feiertag"}


def calendar_mark(night: date) -> str | None:
    """What everybody can see in the calendar – the forecast may use this."""
    if (night.month, night.day) in ((12, 30), (12, 31)):
        return "new_years_eve"
    if night.month == 12 and night.day in (24, 25):
        return "christmas"
    if event := _events(night.year).get(night):
        return event[0]
    if holiday(night + timedelta(days=1)) or night == easter(night.year) - timedelta(days=1):
        return "bridge"
    return None


def level(night: date) -> float:
    """The truth: how many rooms are wanted for this night, as a share of the house (can be more than 1)."""
    mark = calendar_mark(night)
    special = {"new_years_eve": 1.55, "christmas": .62, "bridge": 1.18}.get(mark) or (_events(night.year)[night][1] if mark else 1.0)
    return SEASON[night.month - 1] * WEEKDAY[night.weekday()] * special * math.exp(random.Random(f"demand:{night}").gauss(0, .09))


def curve(lead: int) -> float:
    """Share of the final bookings that are already there `lead` days before."""
    return math.exp(-((max(lead, 0) / 18) ** .8))


def response(factor: float, share: float) -> float:
    return math.exp(-(SENSITIVITY + max(0.0, .65 - share)) * (factor - 1))


def history(until: date, capacity: int, days: int = 728) -> list[dict]:
    """The nights of the last two years as the hotel's old booking system would show them: requests, rooms sold, bookings by lead time."""
    out = []
    for i in range(days, 0, -1):
        night = until - timedelta(days=i)
        rng = random.Random(f"history:{night}")
        wanted = level(night) * capacity
        pace = math.exp(rng.gauss(0, .12))
        out.append({"night": night, "requests": round(wanted), "sold": min(capacity, round(wanted)),
                    "by_lead": {d: min(capacity, round(wanted * curve(d) ** pace)) for d in LEADS}})
    return out


def rooms_in_service(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM rooms WHERE status = 'in_service'").fetchone()[0]


def on_books(conn: sqlite3.Connection, start: date, days: int) -> dict[date, int]:
    out = {start + timedelta(days=i): 0 for i in range(days)}
    for r in conn.execute("SELECT check_in, check_out FROM bookings WHERE status IN ('confirmed', 'checked_in') AND check_out > ? AND check_in < ?",
                          (start.isoformat(), (start + timedelta(days=days)).isoformat())):
        night, end = max(date.fromisoformat(r["check_in"]), start), date.fromisoformat(r["check_out"])
        while night < end and night in out:
            out[night] += 1
            night += timedelta(days=1)
    return out


def bookings_of_the_day(conn: sqlite3.Connection, today: date) -> list[tuple[str, date, int]]:
    """What the market books today: (room, arrival, nights). Fills every night up to what is usual this long before – so a hotel that was
    switched off for a week simply catches up."""
    from app.hotel import prices

    rng = random.Random(f"bookings:{today}")
    capacity = rooms_in_service(conn)
    tomorrow = today + timedelta(days=1)
    booked = on_books(conn, tomorrow, AHEAD + 8)
    factors = prices.factors(conn, tomorrow, AHEAD + 8)
    target = {n: min(capacity, level(n) * capacity * curve((n - today).days) * response(factors[n], level(n))) for n in booked}
    taken: dict[str, list[tuple[date, date]]] = {r["number"]: [] for r in conn.execute("SELECT number FROM rooms WHERE status = 'in_service' ORDER BY number")}
    for r in conn.execute("SELECT room_number, check_in, check_out FROM bookings WHERE status IN ('confirmed', 'checked_in') AND check_out > ?", (today.isoformat(),)):
        if r["room_number"] in taken:
            taken[r["room_number"]].append((date.fromisoformat(r["check_in"]), date.fromisoformat(r["check_out"])))
    out = []
    for i in range(AHEAD):
        night = tomorrow + timedelta(days=i)
        chance = random.Random(f"{today}:{night}").random()  # fixed per day: asked twice, nobody comes twice
        while booked[night] + chance < target[night]:
            nights = rng.choices([n for n, _ in STAYS], [w for _, w in STAYS])[0]
            while nights > 1 and any(booked[night + timedelta(days=j)] > target[night + timedelta(days=j)] for j in range(1, nights)):
                nights -= 1  # the nights after are popular enough already
            end = night + timedelta(days=nights)
            free = [room for room, stays in taken.items() if all(end <= a or night >= b for a, b in stays)]
            if not free:
                break
            room = rng.choice(free)
            taken[room].append((night, end))
            for j in range(nights):
                booked[night + timedelta(days=j)] += 1
            out.append((room, night, nights))
    return out


def nearly_empty(conn: sqlite3.Connection, today: date) -> bool:
    """Far fewer bookings for the next three weeks than usual – a hotel from the time before the market."""
    booked = on_books(conn, today + timedelta(days=1), 21)
    usual = sum(min(1.0, level(n)) * curve((n - today).days) for n in booked) * rooms_in_service(conn)
    return sum(booked.values()) < usual * .5
