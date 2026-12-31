"""Execution traces: what happened during one agent run.

A trace is a list of steps (model calls and tool calls) with timings, inputs,
outputs and token usage. It records *observable* behaviour only – the model's
requested tool calls and its answers – never hidden reasoning.

Traces are kept in memory (last N runs) and, in the live app, on disk (Version 11, app/observability.py).
"""

import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class TraceStep(BaseModel):
    id: str
    type: Literal["node", "model_call", "tool_call"]
    name: str
    status: Literal["running", "ok", "error", "waiting"] = "running"
    started_at: str = Field(default_factory=_now)
    duration_ms: float | None = None
    input: Any = None
    output: Any = None
    tokens: TokenUsage | None = None
    error: str | None = None
    node: str | None = None  # workflow node this step ran in


class Source(BaseModel):
    source: str
    section: str
    score: float


class Trace(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    session_id: str
    user_input: str
    room_number: str | None
    model: str
    status: Literal["running", "ok", "error", "timeout", "waiting"] = "running"
    started_at: str = Field(default_factory=_now)
    ended_at: str | None = None
    duration_ms: float | None = None
    iterations: int = 0  # number of model calls
    tokens: TokenUsage = Field(default_factory=TokenUsage)
    steps: list[TraceStep] = Field(default_factory=list)
    final_answer: str | None = None
    error: str | None = None
    # Workflow (Version 2)
    intent: str | None = None
    intent_source: str | None = None
    language: str | None = None
    intent_summary: str | None = None
    route: list[str] = Field(default_factory=list)  # executed nodes in order
    validation: str | None = None
    sources: list[Source] = Field(default_factory=list)
    architecture: str | None = None  # compiled graph name: hotel_workflow | hotel_multi_agent | hotel_hybrid | …
    plan: list[dict] | None = None  # multi-agent: [{agent, request}] from the supervisor (Version 5)
    # Human-in-the-loop (Version 3)
    confirmation: dict | None = None  # payload shown to the guest while the run is paused
    resumed_from: str | None = None  # trace id of the paused run this one continues
    # Voice (Version 5.2)
    channel: Literal["text", "voice"] = "text"
    voice: dict | None = None  # speech-to-text result: model, language, confidence, timings
    # External services (Version 5.4): [{tool, source, simulated}]
    external_sources: list[dict] = Field(default_factory=list)
    # Fast and fail-safe (Version 12)
    served_from: Literal["model", "lookup", "checked", "command", "take_back", "wish", "plan", "small", "not_known", "fallback"] | None = None  # who gave the answer
    topic: str | None = None  # of a checked answer
    first_token_ms: float | None = None  # when the guest saw the first word
    retries: int = 0  # the model failed and the run went on from the last saved step
    waited: bool = False  # nothing moved for a while (model busy with another program)


class TraceRecorder:
    """Builds one Trace from agent events; keeps monotonic timers per step."""

    def __init__(self, trace: Trace):
        self.trace = trace
        self._t0 = time.perf_counter()
        self._step_t0: dict[str, float] = {}

    def start_step(self, step_id: str, type_: str, name: str, input_: Any = None, node: str | None = None) -> TraceStep:
        step = TraceStep(id=step_id, type=type_, name=name, input=input_, node=node)
        self._step_t0[step_id] = time.perf_counter()
        self.trace.steps.append(step)
        if type_ == "model_call":
            self.trace.iterations += 1
        return step

    def end_step(self, step_id: str, output: Any = None, tokens: TokenUsage | None = None, error: str | None = None,
                 status: str | None = None):
        step = next((s for s in self.trace.steps if s.id == step_id), None)
        if step is None:
            return None
        step.duration_ms = round((time.perf_counter() - self._step_t0.pop(step_id, time.perf_counter())) * 1000, 1)
        step.output = output
        step.status = status or ("error" if error else "ok")
        step.error = error
        if tokens:
            step.tokens = tokens
            self.trace.tokens.input_tokens += tokens.input_tokens
            self.trace.tokens.output_tokens += tokens.output_tokens
            self.trace.tokens.total_tokens += tokens.total_tokens
        return step

    def interrupt(self, error: str) -> None:
        """The model failed in the middle: open steps end here, the run goes on (Version 12)."""
        for step in self.trace.steps:
            if step.status == "running":
                self.end_step(step.id, error=f"interrupted, tried again: {error}")

    def finish(self, status: str, final_answer: str | None = None, error: str | None = None) -> Trace:
        self.trace.status = status
        self.trace.final_answer = final_answer
        self.trace.error = error
        self.trace.ended_at = _now()
        self.trace.duration_ms = round((time.perf_counter() - self._t0) * 1000, 1)
        for step in self.trace.steps:  # close steps that never ended (timeout/error/pause)
            if step.status == "running" and status == "waiting":
                step.status = "waiting"
            elif step.status == "running":
                step.status = "error"
                step.error = step.error or "not completed"
        return self.trace


class TraceStore:
    """In-memory ring buffer of the most recent traces."""

    def __init__(self, max_traces: int = 200):
        self._traces: OrderedDict[str, Trace] = OrderedDict()
        self._max = max_traces

    def add(self, trace: Trace) -> None:
        self._traces[trace.id] = trace
        while len(self._traces) > self._max:
            self._traces.popitem(last=False)

    def save(self, trace: Trace) -> None:
        """Called when a run has ended. The in-memory store has nothing to do; see observability.py."""

    def get(self, trace_id: str) -> Trace | None:
        return self._traces.get(trace_id)

    def list(self, session_id: str | None = None, limit: int = 50) -> list[Trace]:
        traces = [t for t in reversed(self._traces.values()) if session_id is None or t.session_id == session_id]
        return traces[:limit]
