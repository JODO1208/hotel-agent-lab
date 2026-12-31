"""Time limits that survive a nap, and which failures deserve a second try (Version 12).

Learning notes
- 80 of 119 failed messages of the simulated guests ended after 3–5 seconds with "took too long". The limit is 120 seconds –
  how? The server runs on uvloop, whose clock is `mach_continuous_time`: it goes on while the Mac sleeps. `asyncio.timeout`
  uses that clock. Close the lid for twenty minutes in the middle of an answer, open it again, and the limit is long over –
  although the model has only worked for four seconds and would simply have gone on. `time.monotonic()` stops while the
  computer sleeps, so the limits here are checked against it.
- Two limits: `total` for the whole answer, and `idle` for silence. A model that writes is fine; a model that says nothing for
  45 seconds is stuck behind another program or gone – then waiting longer does not help the guest.
"""

import asyncio
import time

import httpx


class awake_timeout:  # noqa: N801 – used like asyncio.timeout
    """`async with awake_timeout(120, idle=45) as t:` – raises TimeoutError like asyncio.timeout, but only counts time awake."""

    def __init__(self, total: float, idle: float | None = None):
        self.total, self.idle = total, idle
        self.reason: str | None = None

    async def __aenter__(self) -> "awake_timeout":
        self._task = asyncio.current_task()
        self._cancelling = self._task.cancelling()
        self._loop = asyncio.get_running_loop()
        self._start = self._last = time.monotonic()
        self._plan()
        return self

    def progress(self) -> None:
        """Something happened: the silence starts anew."""
        self._last = time.monotonic()

    def _left(self) -> tuple[float, str]:
        now = time.monotonic()
        left, reason = self._start + self.total - now, "total"
        if self.idle is not None and self._last + self.idle - now < left:
            left, reason = self._last + self.idle - now, "idle"
        return left, reason

    def _plan(self) -> None:
        self._handle = self._loop.call_later(max(self._left()[0], 0.01), self._check)

    def _check(self) -> None:
        left, reason = self._left()
        if left > 0.02:  # the loop's clock has counted the sleep, or there was progress – go on
            self._plan()
        else:
            self.reason = reason
            self._task.cancel()

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._handle.cancel()
        if self.reason is not None and exc_type is asyncio.CancelledError and self._task.uncancel() <= self._cancelling:
            raise TimeoutError(self.reason) from exc


def is_transient(exc: BaseException) -> bool:
    """Would the same request probably work a moment later? Connection lost, model being loaded, server restarting."""
    if isinstance(exc, (httpx.TransportError, ConnectionError)):
        return True
    if isinstance(exc, ValueError) and "No generations found in stream" in str(exc):
        return True  # Version 14: Ollama ended the stream without a word (seen when the graphics memory was full)
    status = getattr(exc, "status_code", None)  # ollama.ResponseError
    if isinstance(status, int) and status in (429, 500, 502, 503, 504):
        return True
    return isinstance(exc, OSError) and not isinstance(exc, (FileNotFoundError, PermissionError, TimeoutError))
