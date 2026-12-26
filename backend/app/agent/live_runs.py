"""Answers that go on when nobody is listening (Version 12).

Learning note: an answer used to live inside the HTTP request that asked for it. Close the page, lose the Wi-Fi for a second or
let the phone sleep – and the run was cancelled in the middle, sometimes after the towels had been ordered. Now a run has its own
task and writes its events into a list; the HTTP response only reads from that list. A client that lost the connection asks for
the same run again and gets everything from the beginning, which is simpler and safer than counting what arrived.
"""

import asyncio
import time
from collections.abc import AsyncIterator

KEEP_SECONDS = 600
MAX_RUNNING = 8  # a run no longer ends with its connection – so there is a limit on how many may run at once


class LiveRun:
    def __init__(self, run_id: str | None = None) -> None:
        self.id = run_id  # chosen by the client: the same message sent twice (connection lost) is one run
        self.events: list[dict] = []
        self.done = False
        self.touched = time.monotonic()
        self.task: asyncio.Task | None = None
        self._news = asyncio.Event()

    def add(self, event: dict) -> None:
        self.events.append(event)
        self._wake()

    def _wake(self) -> None:
        self.touched = time.monotonic()
        news, self._news = self._news, asyncio.Event()
        news.set()

    async def follow(self) -> AsyncIterator[dict]:
        i = 0
        while True:
            news = self._news
            while i < len(self.events):
                yield self.events[i]
                i += 1
            if self.done and i >= len(self.events):
                return
            if news is self._news:
                await news.wait()


class RunHub:
    """The latest run of every session."""

    def __init__(self) -> None:
        self._runs: dict[str, LiveRun] = {}

    def get(self, session_id: str, run_id: str | None = None) -> LiveRun | None:
        """The latest run of the session – with `run_id` only if it is this very run."""
        run = self._runs.get(session_id)
        return run if run is not None and (run_id is None or run.id == run_id) else None

    def busy(self, session_id: str) -> bool:
        run = self._runs.get(session_id)
        return run is not None and not run.done

    def start(self, session_id: str, stream: AsyncIterator[dict], run_id: str | None = None) -> LiveRun:
        self._purge()
        run = self._runs[session_id] = LiveRun(run_id)

        async def consume() -> None:
            try:
                async for event in stream:
                    run.add(event)
            except asyncio.CancelledError:
                run.add({"type": "stopped"})
                raise
            except Exception:  # noqa: BLE001 – the runner reports its own errors; this is the last net
                run.add({"type": "error", "trace_id": None, "message": "Something went wrong while processing your request."})
            finally:
                run.done = True
                run._wake()

        run.task = asyncio.create_task(consume())
        return run

    async def stop(self, session_id: str) -> bool:
        """The guest pressed "stop" or started a new conversation."""
        run = self._runs.get(session_id)
        if run is None or run.done or run.task is None:
            return False
        run.task.cancel()
        await asyncio.wait([run.task], timeout=5)
        return True

    @property
    def full(self) -> bool:
        return sum(not r.done for r in self._runs.values()) >= MAX_RUNNING

    async def close(self) -> None:
        tasks = [r.task for r in self._runs.values() if r.task is not None and not r.done]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=5)

    def forget(self, session_id: str) -> None:
        self._runs.pop(session_id, None)

    def _purge(self) -> None:
        old = time.monotonic() - KEEP_SECONDS
        for key in [k for k, r in self._runs.items() if r.done and r.touched < old]:
            del self._runs[key]
