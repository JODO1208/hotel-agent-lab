import sqlite3
from collections.abc import Iterator

from fastapi import Depends

from app.config import Settings, get_settings
from app.db.connection import connection_scope


def get_db(settings: Settings = Depends(get_settings)) -> Iterator[sqlite3.Connection]:
    yield from connection_scope(settings.database_path)
