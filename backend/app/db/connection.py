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
