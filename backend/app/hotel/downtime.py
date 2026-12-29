"""Operating pauses (Version 7.9): the computer was off or asleep – the hotel does not replay the gap.

Learning notes
- The live hotel clock is the real time. If the app did not run for a while (computer off, asleep, app
  stopped), the hotel loop would otherwise catch up on everything at once: a week of departures, arrivals
  and cleanings in the same second, with a team that declines alert after alert. That is not a hotel day,
  it is an artefact of the pause – and it would distort every statistic.
- So the hotel loop writes a heartbeat (`simulation.last_seen_at`). If the next pass finds a gap of more
  than PAUSE_MINUTES, the gap is closed as an operating pause: what fell due in it counts as "handled
  offline" – departed guests left, arriving guests were checked in, rooms are clean, open tasks are closed –
  and the pause is recorded in the `pauses` table.
- Statistics leave pause work out: requests closed by a pause carry PAUSE_NOTE, their alerts and events are
  not counted (no week-long "reaction time", no wave of declines and escalations).
- The day itself continues normally from the moment the app runs again: a start after 15:00 still sees the
  arrivals that are due today only if they were not already due during the pause.
"""

import sqlite3
from datetime import datetime, timedelta

from app.hotel import clock, stock

PAUSE_MINUTES = 30  # a gap longer than this is an operating pause, not a slow loop pass
PAUSE_NOTE = "Betriebspause – offline erledigt"


def last_seen(conn: sqlite3.Connection) -> datetime | None:
    row = conn.execute("SELECT last_seen_at FROM simulation WHERE id = 1").fetchone()
    return datetime.fromisoformat(row[0]) if row and row[0] else None


def heartbeat(conn: sqlite3.Connection, at: datetime | None = None) -> None:
    conn.execute("UPDATE simulation SET last_seen_at = ? WHERE id = 1",
                 ((at or clock.now(conn)).isoformat(timespec="seconds"),))
    conn.commit()


def check(conn: sqlite3.Connection) -> dict | None:
    """Called by the live hotel loop before anything else: closes a gap since the last pass as a pause.
    Returns the pause summary, or None if there was none. Always writes the heartbeat."""
    now, seen = clock.now(conn), last_seen(conn)
    result = None
    if seen is not None and now - seen > timedelta(minutes=PAUSE_MINUTES):
        result = close(conn, seen, now)
    heartbeat(conn, now)
    return result


def _due(day: str, at: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{at}")


def close(conn: sqlite3.Connection, start: datetime, end: datetime) -> dict:
    """Treat everything that fell due between `start` and `end` as handled offline."""
    from app.hotel import changes, simulation

    end_iso = end.isoformat(timespec="seconds")
    checkout, checkin = simulation.CHECK_OUT.isoformat(), simulation.CHECK_IN.isoformat()
    days = []
    while simulation.current_date(conn) < end.date():  # new days: future bookings and specials as usual
        day = simulation.current_date(conn) + timedelta(days=1)
        simulation.start_day(conn, day)
        days.append(day.isoformat())

    # Open work from before the end of the pause: closed, not counted
    requests = [r[0] for r in conn.execute(
        "SELECT id FROM service_requests WHERE status IN ('open', 'in_progress') AND created_at <= ?", (end_iso,))]
    for rid in requests:
        row = conn.execute("SELECT room_number, category, department FROM service_requests WHERE id = ?", (rid,)).fetchone()
        conn.execute("UPDATE service_requests SET status = 'cancelled', resolution_note = ?, updated_at = ? WHERE id = ?",
                     (PAUSE_NOTE, end_iso, rid))
        if row["department"] == "housekeeping" and row["category"] in ("departure_cleaning", "cleaning"):
            conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (row["room_number"],))
    if requests:
        marks = ",".join("?" * len(requests))
        conn.execute(f"UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE status = 'pending' "
                     f"AND request_id IN ({marks})", (end_iso, *requests))
    # rooms left dirty before the pause were cleaned offline as well
    conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE cleaning_status IN ('dirty', 'in_progress')")
    for o in conn.execute("SELECT id FROM room_service_orders WHERE status IN ('placed', 'preparing') AND created_at <= ?", (end_iso,)).fetchall():
        stock.give_back(conn, f"order:{o['id']}")
    orders = conn.execute("UPDATE room_service_orders SET status = 'cancelled' WHERE status IN ('placed', 'preparing') "
                          "AND created_at <= ?", (end_iso,)).rowcount

    # Departures that fell due: the guests left, the room was cleaned offline
    departed = 0
    for b in conn.execute("SELECT id, room_number, check_out FROM bookings WHERE status = 'checked_in'").fetchall():
        if _due(b["check_out"], checkout) <= end:
            conn.execute("UPDATE bookings SET status = 'checked_out' WHERE id = ?", (b["id"],))
            conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (b["room_number"],))
            departed += 1

    # Arrivals that fell due (or guests who were already waiting in the lobby): checked in offline.
    # A stay that also ended during the pause happened completely offline.
    arrived = 0
    for b in conn.execute("SELECT id, room_number, check_in, check_out, arrived_at FROM bookings "
                          "WHERE status = 'confirmed'").fetchall():
        if b["arrived_at"] is None and _due(b["check_in"], checkin) > end:
            continue  # still to come
        if _due(b["check_out"], checkout) <= end:
            conn.execute("UPDATE bookings SET status = 'checked_out', arrived_at = NULL WHERE id = ?", (b["id"],))
        else:
            # no arrival time: the lobby statistics only measure guests who really waited
            conn.execute("UPDATE bookings SET status = 'checked_in', arrived_at = NULL, checked_in_at = ? WHERE id = ?",
                         (end_iso, b["id"]))
            conn.execute("UPDATE rooms SET cleaning_status = 'clean' WHERE number = ?", (b["room_number"],))
        arrived += 1

    today = end.date().isoformat()
    if end.time() >= simulation.CHECK_OUT:
        conn.execute("UPDATE simulation SET departures_done_on = ? WHERE id = 1", (today,))
    if end.time() >= simulation.CHECK_IN:
        conn.execute("UPDATE simulation SET arrivals_done_on = ? WHERE id = 1", (today,))
    conn.execute("UPDATE simulation SET guests_until = ? WHERE id = 1 AND guests_until < ?", (end_iso, end_iso))
    summary = {"started_at": start.isoformat(timespec="seconds"), "ended_at": end_iso,
               "minutes": round((end - start).total_seconds() / 60), "days": len(days),
               "closed_requests": len(requests), "cancelled_orders": orders, "departures": departed, "arrivals": arrived}
    conn.execute("INSERT INTO pauses (started_at, ended_at, closed_requests, departures, arrivals) VALUES (?, ?, ?, ?, ?)",
                 (summary["started_at"], end_iso, len(requests), departed, arrived))
    conn.commit()
    changes.bump()
    return summary


def describe(p: dict) -> str:
    start, end = datetime.fromisoformat(p["started_at"]), datetime.fromisoformat(p["ended_at"])
    return (f"Betriebspause {start:%d.%m. %H:%M} – {end:%d.%m. %H:%M}: {p['closed_requests']} Aufgabe(n) geschlossen, "
            f"{p['departures']} Abreise(n), {p['arrivals']} Anreise(n) offline erledigt")


def pauses(conn: sqlite3.Connection, since: str | None = None, until: str | None = None) -> list[dict]:
    """Pauses that overlap [since, until)."""
    rows = conn.execute("SELECT started_at, ended_at, closed_requests, departures, arrivals FROM pauses "
                        "WHERE (? IS NULL OR ended_at >= ?) AND (? IS NULL OR started_at < ?) ORDER BY started_at",
                        (since, since, until, until))
    return [{**dict(r), "minutes": round((datetime.fromisoformat(r["ended_at"])
                                          - datetime.fromisoformat(r["started_at"])).total_seconds() / 60)} for r in rows]


def paused_requests(conn: sqlite3.Connection) -> set[int]:
    """Requests closed by a pause – left out of every statistic."""
    return {r[0] for r in conn.execute("SELECT id FROM service_requests WHERE resolution_note = ?", (PAUSE_NOTE,))}

