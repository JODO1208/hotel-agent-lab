"""Simulate a whole hotel day step by step (Version 7.3) – for the command line and tests.

    python -m app.evals.cli day --modes workflow,hybrid          # one fresh demo hotel per architecture

Learning notes
- In the live app the clock runs on its own and a slow model simply makes guests wait (or skips them). For a
  fair COMPARISON of architectures that would be wrong: a slower architecture would see fewer guests. Here the
  clock is paused while the agent answers and moved forward in fixed steps afterwards – every architecture gets
  exactly the same day: same guests, same messages, same staff rules (all seeded).
- The answer time is still measured and reported – it just does not change what happens in the hotel.
"""

import sqlite3
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta

from app.hotel import clock, guest_sim, staff_sim

# ask(message) -> (answer, status, trace_id, error, latency_ms) – the real agent, or a stand-in in tests
Ask = Callable[[dict], Awaitable[tuple[str, str, str | None, str | None, float]]]


async def run_day(conn: sqlite3.Connection, ask: Ask, day: date, start: time = time(6, 0), end: time = time(23, 30),
                  step_minutes: int = 5, escalation_minutes: float = 2.0, hard: bool = False,
                  on_message: Callable[[dict, dict], None] | None = None) -> None:
    clock.set_speed(conn, 0)  # nothing moves unless we move it
    clock.set_time(conn, datetime.combine(day, start))
    staff_sim.set_enabled(conn, True)
    guest_sim.set_enabled(conn, True)
    guest_sim.set_hard(conn, hard)  # Version 13: off, so that a day stays comparable with the earlier measurements
    now, stop = datetime.combine(day, start), datetime.combine(day, end)
    while now <= stop:
        clock.set_time(conn, now)
        staff_sim.advance(conn, escalation_minutes, staff=True)
        guest_sim.generate_due(conn)
        while (message := guest_sim.take_next(conn)) is not None:
            answer, status, trace_id, error, latency = await ask(message)
            graded = guest_sim.finish(conn, message, answer, status, trace_id, latency, error)
            if on_message:
                on_message(message, graded)
        now += timedelta(minutes=step_minutes)
