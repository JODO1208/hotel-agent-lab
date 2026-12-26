"""Prices per night (Version 12): the list price times a factor the team has approved for that night.

One place decides what a night costs: calendar, offers, the agent's tool and the booking all ask here. Without an approved factor the list price
applies – so a machine never changes a price on its own.
"""

import sqlite3
from datetime import date, timedelta

LOWEST, HIGHEST = 0.7, 1.5


def factors(conn: sqlite3.Connection, start: date, days: int) -> dict[date, float]:
    out = {start + timedelta(days=i): 1.0 for i in range(days)}
    for r in conn.execute("SELECT day, factor FROM price_days WHERE day >= ? AND day < ?", (start.isoformat(), (start + timedelta(days=days)).isoformat())):
        out[date.fromisoformat(r["day"])] = r["factor"]
    return out


def nightly(conn: sqlite3.Connection, base: float, start: date, nights: int) -> list[float]:
    """Whole euros, except where the list price itself has cents."""
    return [base if f == 1 else float(round(base * f)) for f in factors(conn, start, nights).values()]


def average(prices: list[float]) -> float:
    return round(sum(prices) / len(prices), 2)


def set_factor(conn: sqlite3.Connection, start: date, end: date, factor: float, now: str) -> None:
    """The team's decision for the nights from `start` to `end` (both included)."""
    if not LOWEST <= factor <= HIGHEST:
        raise ValueError(f"The factor must be between {LOWEST} and {HIGHEST}")
    day = start
    while day <= end:
        conn.execute("INSERT INTO price_days (day, factor, changed_at) VALUES (?, ?, ?) ON CONFLICT(day) DO UPDATE SET factor = excluded.factor, "
                     "declined = NULL, changed_at = excluded.changed_at", (day.isoformat(), round(factor, 2), now))
        day += timedelta(days=1)
    conn.commit()


def decline(conn: sqlite3.Connection, start: date, end: date, factor: float, now: str) -> None:
    """Not wanted: the same proposal does not come back tomorrow."""
    day = start
    while day <= end:
        conn.execute("INSERT INTO price_days (day, factor, declined, changed_at) VALUES (?, 1.0, ?, ?) ON CONFLICT(day) DO UPDATE SET declined = excluded.declined, "
                     "changed_at = excluded.changed_at", (day.isoformat(), round(factor, 2), now))
        day += timedelta(days=1)
    conn.commit()


def declined(conn: sqlite3.Connection, start: date) -> dict[date, float]:
    return {date.fromisoformat(r["day"]): r["declined"] for r in conn.execute("SELECT day, declined FROM price_days WHERE day >= ? AND declined IS NOT NULL", (start.isoformat(),))}
