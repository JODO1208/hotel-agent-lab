"""Change notifications for live updates (Version 6.3).

Every state change that the team view shows (requests, alerts, presence, orders, simulation) bumps a version
number. The SSE endpoint `/api/team/events` watches it and tells connected browsers "something changed" – they
reload only then, instead of polling every few seconds.

Learning note: the version lives in memory and is shared by all threads of this one server process. With
several server processes you would need a shared channel (e.g. Redis pub/sub or Postgres LISTEN/NOTIFY).
"""

import threading

_lock = threading.Lock()
_version = 0


def bump() -> int:
    global _version
    with _lock:
        _version += 1
        return _version


def current() -> int:
    return _version
