"""Hotel clock (Version 7.1): the hotel's own time – real time, time-lapse or paused.

Learning notes
- Every timestamp the hotel writes (requests, alerts, events, orders, arrivals) and every rule that waits
  (escalation after 2 minutes, "waiting since", how long simulated staff work on a task) reads THIS clock, not
  the system clock. Only then can a whole hotel day run in a few minutes and still be consistent.
- The clock is stored as an anchor: "at real time R the hotel time was S, and it runs at speed v".

      hotel_now = S + (real_now − R) · v

  Reading the time is pure arithmetic – no thread has to tick it forward. Changing the speed sets a new
  anchor at the current hotel time, so time never jumps. Speed 0 = paused, 1 = real time, 300 = five hotel
  minutes per real second.
- Hotel times are naive local timestamps (like everything else in the database); the hotel lives in one
  time zone.
"""

import sqlite3
import time
from datetime import date, datetime, time as dtime, timedelta

SPEEDS = (0, 1, 60, 300, 900)  # allowed speeds: pause, real time, 1 min/s, 5 min/s, 15 min/s
DAY_START = dtime(8, 0)  # where the clock starts on a new hotel day set by hand ("Nächster Tag", reset)

_real = time.time  # replaced in tests


def _row(conn: sqlite3.Connection):
    return conn.execute("SELECT current_date_value, clock_anchor_sim, clock_anchor_real, clock_speed "
                        "FROM simulation WHERE id = 1").fetchone()


def now(conn: sqlite3.Connection) -> datetime:
    """The current hotel time (seconds precision)."""
    row = _row(conn)
    if row is None:
        return datetime.now().replace(microsecond=0)
    if row["clock_anchor_sim"] is None:  # not anchored yet: hotel date + real time of day, as before 7.1
        return datetime.combine(date.fromisoformat(row["current_date_value"]), datetime.now().time()).replace(microsecond=0)
    elapsed = (_real() - row["clock_anchor_real"]) * row["clock_speed"]
    return (datetime.fromisoformat(row["clock_anchor_sim"]) + timedelta(seconds=elapsed)).replace(microsecond=0)


def iso(conn: sqlite3.Connection) -> str:
    return now(conn).isoformat(timespec="seconds")


def speed(conn: sqlite3.Connection) -> float:
    row = _row(conn)
    return 1.0 if row is None or row["clock_speed"] is None else float(row["clock_speed"])


def _anchor(conn: sqlite3.Connection, at: datetime, new_speed: float) -> None:
    conn.execute("UPDATE simulation SET clock_anchor_sim = ?, clock_anchor_real = ?, clock_speed = ? WHERE id = 1",
                 (at.replace(microsecond=0).isoformat(), _real(), new_speed))
    conn.commit()


def set_speed(conn: sqlite3.Connection, new_speed: float) -> None:
    if new_speed not in SPEEDS:
        raise ValueError(f"Speed must be one of {SPEEDS}.")
    _anchor(conn, now(conn), new_speed)


def set_time(conn: sqlite3.Connection, at: datetime) -> None:
    """Jump to a hotel time (keeps the speed). Used by 'next day', reset and tests."""
    _anchor(conn, at, speed(conn))


def state(conn: sqlite3.Connection) -> dict:
    current = now(conn)
    return {"now": current.isoformat(timespec="seconds"), "speed": speed(conn), "speeds": list(SPEEDS),
            "running": speed(conn) > 0}
