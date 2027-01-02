"""SQLite connection helpers.

We deliberately use the stdlib `sqlite3` module with a hand-written schema
instead of an ORM: the data model stays visible in one SQL file, and the
queries the agent's tools run later are plain and easy to trace.
"""

import sqlite3
from collections.abc import Iterator
from importlib import resources
from pathlib import Path


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    schema = resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")
    conn.executescript(schema)
    migrate(conn)


# Columns added after a table was first created. CREATE TABLE IF NOT EXISTS does not touch existing tables,
# so an older demo database gets them via ALTER TABLE – the app keeps working without a reseed.
_ADDED_COLUMNS = {
    "room_service_orders": [("started_at", "TEXT"), ("delivered_at", "TEXT"), ("promised_from", "TEXT"), ("promised_until", "TEXT"), ("expected_minutes", "REAL")],
    "guest_signals": [("level", "TEXT NOT NULL DEFAULT 'upset'"), ("dismissed_by", "INTEGER REFERENCES staff(id)")],
    "service_requests": [
        ("assigned_staff_id", "INTEGER REFERENCES staff(id)"),
        ("parent_id", "INTEGER REFERENCES service_requests(id)"),
        ("created_by", "TEXT NOT NULL DEFAULT 'agent'"),
        ("resolution_note", "TEXT"),
        ("completed_at", "TEXT"),
        ("people_needed", "INTEGER NOT NULL DEFAULT 1"),
        ("source_message", "TEXT"),
        ("reopened", "INTEGER NOT NULL DEFAULT 0"),
        ("reopened_at", "TEXT"),
    ],
    "staff": [
        ("presence", "TEXT NOT NULL DEFAULT 'on_duty'"),
        ("autopilot", "INTEGER NOT NULL DEFAULT 1"),
        ("break_started_at", "TEXT"),
        ("break_taken_on", "TEXT"),
        ("shift_start", "TEXT"),
        ("shift_end", "TEXT"),
        ("break_at", "TEXT"),
        ("covers", "TEXT NOT NULL DEFAULT ''"),
    ],
    "simulation": [
        ("clock_anchor_sim", "TEXT"),
        ("clock_anchor_real", "REAL"),
        ("clock_speed", "REAL NOT NULL DEFAULT 1"),
        ("autopilot", "INTEGER NOT NULL DEFAULT 0"),
        ("departures_done_on", "TEXT"),
        ("arrivals_done_on", "TEXT"),
        ("guests", "INTEGER NOT NULL DEFAULT 0"),
        ("guests_until", "TEXT"),
        ("last_seen_at", "TEXT"),
        ("guests_hard", "INTEGER NOT NULL DEFAULT 1"),
        ("goodwill_trial", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "bookings": [
        ("arrived_at", "TEXT"),
        ("checked_in_by", "INTEGER REFERENCES staff(id)"),
        ("checked_in_at", "TEXT"),
        ("online_checkin_at", "TEXT"),
        ("arrival_time", "TEXT"),
        ("wishes", "TEXT"),
        ("early_fee", "REAL"),
        ("guest_language", "TEXT"),
    ],
}


def _rebuild_if_check_outdated(conn: sqlite3.Connection, table: str, marker: str) -> None:
    """SQLite cannot change a CHECK constraint in place. If the table was created by an older schema
    (the new value `marker` is missing), copy it into a table with the current definition."""
    import re

    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    if row is None or marker in row["sql"]:
        return
    schema = resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")
    create = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \(.*?\n\);", schema, re.S).group(0)
    conn.executescript(
        f"ALTER TABLE {table} RENAME TO {table}_old;\n{create}\n"
        f"INSERT INTO {table} SELECT * FROM {table}_old;\nDROP TABLE {table}_old;\n"
        f"CREATE INDEX IF NOT EXISTS idx_request_events_request ON request_events(request_id);"
    )


def migrate(conn: sqlite3.Connection) -> None:
    from app.db.staff_data import STAFF

    for table, columns in _ADDED_COLUMNS.items():
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, ddl in columns:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    _rebuild_if_check_outdated(conn, "request_events", "'reopened'")
    if conn.execute("SELECT COUNT(*) FROM simulation").fetchone()[0] == 0:
        from datetime import date

        conn.execute("INSERT INTO simulation (id, current_date_value) VALUES (1, ?)", (date.today().isoformat(),))
    # Hotel clock (Version 7.1): an older database starts on its hotel date at the real time of day, in real time
    row = conn.execute("SELECT current_date_value, clock_anchor_sim FROM simulation WHERE id = 1").fetchone()
    if row["clock_anchor_sim"] is None:
        import time as _time
        from datetime import date, datetime

        start = datetime.combine(date.fromisoformat(row["current_date_value"]), datetime.now().time())
        conn.execute("UPDATE simulation SET clock_anchor_sim = ?, clock_anchor_real = ?, clock_speed = 1 WHERE id = 1",
                     (start.replace(microsecond=0).isoformat(), _time.time()))
    # Staff and their shifts (Version 7.4): add people that are missing, keep everyone's shift up to date
    for first, last, dept, role, start, end, brk, covers in STAFF:
        row = conn.execute("SELECT id FROM staff WHERE first_name = ? AND last_name = ?", (first, last)).fetchone()
        if row is None:
            conn.execute("INSERT INTO staff (first_name, last_name, department, role, shift_start, shift_end, break_at, "
                         "covers, presence) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (first, last, dept, role, start, end, brk, covers, "on_duty" if start else "off"))
        else:
            conn.execute("UPDATE staff SET shift_start = ?, shift_end = ?, break_at = ?, covers = ? WHERE id = ?",
                         (start, end, brk, covers, row["id"]))
    # Until Version 11 requests the workflow opened itself began with a technical note that staff had to read (Version 12)
    conn.execute("UPDATE service_requests SET description = substr(description, 23) WHERE description LIKE '(created by workflow) %'")
    from app.hotel.stock import ensure  # Version 13

    ensure(conn)
    conn.commit()


def is_initialized(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'hotel'"
    ).fetchone()
    if row is None:
        return False
    return conn.execute("SELECT COUNT(*) FROM hotel").fetchone()[0] == 1


def connection_scope(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Yield one connection per request (used as a FastAPI dependency)."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()
