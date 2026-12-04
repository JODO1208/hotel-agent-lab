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
    "service_requests": [
        ("assigned_staff_id", "INTEGER REFERENCES staff(id)"),
        ("parent_id", "INTEGER REFERENCES service_requests(id)"),
        ("created_by", "TEXT NOT NULL DEFAULT 'agent'"),
        ("resolution_note", "TEXT"),
        ("completed_at", "TEXT"),
        ("people_needed", "INTEGER NOT NULL DEFAULT 1"),
        ("source_message", "TEXT"),
    ],
    "staff": [
        ("presence", "TEXT NOT NULL DEFAULT 'on_duty'"),
    ],
    "bookings": [
        ("arrived_at", "TEXT"),
        ("checked_in_by", "INTEGER REFERENCES staff(id)"),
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
    _rebuild_if_check_outdated(conn, "request_events", "'escalated'")
    if conn.execute("SELECT COUNT(*) FROM simulation").fetchone()[0] == 0:
        from datetime import date

        conn.execute("INSERT INTO simulation (id, current_date_value) VALUES (1, ?)", (date.today().isoformat(),))
    if conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == 0:
        conn.executemany("INSERT INTO staff (first_name, last_name, department, role) VALUES (?, ?, ?, ?)", STAFF)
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
