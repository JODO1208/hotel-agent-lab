"""Conversation memory on disk (Version 12).

Learning notes
- LangGraph's checkpointer IS the agent's short-term memory: after every step the whole state is saved under the session id.
  Until now it lived in RAM – a restart of the server made the front desk forget what was said a minute ago, and a guest who
  had an open question ("Shall I book the table?") clicked on "Yes" for nothing.
- `DiskSaver` keeps LangGraph's own in-memory saver as the working copy and writes every change through to SQLite. A thread is
  read back from disk the first time somebody asks for it.
- A conversation is personal and, unlike the stored runs, cannot be masked – the agent needs the text. So it is kept for a few
  days only, in its own file, and "new conversation" deletes it at once.
"""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (id TEXT PRIMARY KEY, room TEXT, bound INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS checkpoints (thread TEXT, ns TEXT, id TEXT, parent TEXT, type TEXT, data BLOB, meta_type TEXT, meta BLOB,
    PRIMARY KEY (thread, ns, id));
CREATE TABLE IF NOT EXISTS channel_values (thread TEXT, ns TEXT, channel TEXT, version TEXT, version_type TEXT, type TEXT, data BLOB,
    PRIMARY KEY (thread, ns, channel, version));
CREATE TABLE IF NOT EXISTS writes (thread TEXT, ns TEXT, checkpoint TEXT, task TEXT, idx INTEGER, channel TEXT, type TEXT, data BLOB,
    path TEXT, PRIMARY KEY (thread, ns, checkpoint, task, idx));
"""
TABLES = ("checkpoints", "channel_values", "writes")


class DiskSaver(InMemorySaver):
    def __init__(self, path: Path, keep_days: int = 3):
        super().__init__()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")  # the last second may get lost with the power, never the file
        self._db.executescript(SCHEMA)
        self._read: set[str] = set()
        self.purge(keep_days)

    def purge(self, keep_days: int) -> int:
        limit = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
        with self._lock:
            old = [r[0] for r in self._db.execute("SELECT id FROM threads WHERE updated_at < ?", (limit,))]
            for thread in old:
                self._forget(thread)
            self._db.commit()
        return len(old)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # --- session → room (a session belongs to one room, see api/chat.py) ---

    def rooms(self) -> dict[str, str | None]:
        with self._lock:
            return {r[0]: r[1] for r in self._db.execute("SELECT id, room FROM threads WHERE bound = 1")}

    def bind(self, thread: str, room: str | None) -> None:
        with self._lock:
            self._touch(thread)
            self._db.execute("UPDATE threads SET room = ?, bound = 1 WHERE id = ?", (room, thread))
            self._db.commit()

    # --- write through ---

    def _touch(self, thread: str) -> None:
        self._db.execute("INSERT INTO threads (id, updated_at) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET updated_at = excluded.updated_at",
                         (thread, datetime.now(timezone.utc).isoformat()))

    def _load(self, thread: str) -> None:
        with self._lock:
            if thread in self._read:
                return
            self._read.add(thread)
            for ns, id_, parent, t, d, mt, m in self._db.execute(
                    "SELECT ns, id, parent, type, data, meta_type, meta FROM checkpoints WHERE thread = ?", (thread,)):
                self.storage[thread][ns][id_] = ((t, d), (mt, m), parent)
            for ns, channel, version, vt, t, d in self._db.execute(
                    "SELECT ns, channel, version, version_type, type, data FROM channel_values WHERE thread = ?", (thread,)):
                self.blobs[(thread, ns, channel, int(version) if vt == "int" else float(version) if vt == "float" else version)] = (t, d)
            for ns, cp, task, idx, channel, t, d, path in self._db.execute(
                    "SELECT ns, checkpoint, task, idx, channel, type, data, path FROM writes WHERE thread = ?", (thread,)):
                self.writes[(thread, ns, cp)][(task, idx)] = (task, channel, (t, d), path)

    def get_tuple(self, config):
        self._load(config["configurable"]["thread_id"])
        return super().get_tuple(config)

    def list(self, config, **kwargs):
        if config:
            self._load(config["configurable"]["thread_id"])
        return super().list(config, **kwargs)

    def put(self, config, checkpoint, metadata, new_versions):
        thread, ns = config["configurable"]["thread_id"], config["configurable"].get("checkpoint_ns", "")
        self._load(thread)
        out = super().put(config, checkpoint, metadata, new_versions)
        (t, d), (mt, m), parent = self.storage[thread][ns][checkpoint["id"]]
        with self._lock:
            self._touch(thread)
            self._db.execute("INSERT OR REPLACE INTO checkpoints VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (thread, ns, checkpoint["id"], parent, t, d, mt, m))
            self._db.executemany(
                "INSERT OR REPLACE INTO channel_values VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(thread, ns, k, str(v), type(v).__name__, *self.blobs[(thread, ns, k, v)]) for k, v in new_versions.items()])
            self._db.commit()
        return out

    def put_writes(self, config, writes, task_id, task_path=""):
        c = config["configurable"]
        thread, ns, cp = c["thread_id"], c.get("checkpoint_ns", ""), c["checkpoint_id"]
        self._load(thread)
        super().put_writes(config, writes, task_id, task_path)
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO writes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(thread, ns, cp, task, idx, channel, t, d, path)
                 for (task, idx), (_, channel, (t, d), path) in self.writes[(thread, ns, cp)].items() if task == task_id])
            self._db.commit()

    def _forget(self, thread: str) -> None:
        for table in TABLES:
            self._db.execute(f"DELETE FROM {table} WHERE thread = ?", (thread,))
        self._db.execute("DELETE FROM threads WHERE id = ?", (thread,))

    def delete_thread(self, thread_id: str) -> None:
        super().delete_thread(thread_id)
        with self._lock:
            self._forget(thread_id)
            self._db.commit()
            self._read.discard(thread_id)

    def clear(self) -> None:
        """Another agent architecture keeps another state – all conversations start afresh."""
        with self._lock:
            for thread in [r[0] for r in self._db.execute("SELECT id FROM threads")]:
                super().delete_thread(thread)
                self._forget(thread)
            self._db.commit()
            self._read.clear()
