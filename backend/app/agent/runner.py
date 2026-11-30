"""Runs the agent for one guest message and turns LangGraph events into
(a) a stream of UI events and (b) an execution trace.

Learning note – streaming:
`astream_events` emits an event whenever a part of the graph starts, streams
or ends: chat model tokens, tool starts/ends, node boundaries. We pick the
events relevant for the guest (tokens) and for the AI Lab (model/tool steps).
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from app.agent.context import GuestContext
from app.agent.trace import TokenUsage, Trace, TraceRecorder, TraceStore

log = logging.getLogger("hotel_agent_lab.agent")


def _maybe_json(value: Any) -> Any:
    if isinstance(value, BaseMessage):
        value = value.content
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _tokens(message: Any) -> TokenUsage | None:
    usage = getattr(message, "usage_metadata", None)
    if not usage:
        return None
    return TokenUsage(
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        total_tokens=usage.get("total_tokens", 0),
    )


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


class AgentRunner:
    def __init__(self, agent, trace_store: TraceStore, model_name: str, timeout_seconds: float):
        self.agent = agent
        self.traces = trace_store
        self.model_name = model_name
        self.timeout = timeout_seconds

    async def stream(self, message: str, session_id: str, context: GuestContext) -> AsyncIterator[dict]:
        trace = Trace(session_id=session_id, user_input=message, room_number=context.room_number, model=self.model_name)
        self.traces.add(trace)
        rec = TraceRecorder(trace)
        config = {"configurable": {"thread_id": session_id}}
        yield {"type": "run_started", "trace_id": trace.id, "session_id": session_id, "model": self.model_name}

        try:
            async with asyncio.timeout(self.timeout):
                async for ev in self.agent.astream_events(
                    {"messages": [{"role": "user", "content": message}]},
                    config=config, context=context, version="v2",
                ):
                    for out in self._handle_event(ev, rec):
                        yield out
            final = await self._final_answer(config)
            rec.finish("ok", final_answer=final)
            yield {"type": "final", "trace_id": trace.id, "answer": final, "duration_ms": trace.duration_ms,
                   "iterations": trace.iterations, "tokens": trace.tokens.model_dump()}
        except TimeoutError:
            rec.finish("timeout", error=f"Agent run exceeded {self.timeout:.0f}s")
            yield {"type": "error", "trace_id": trace.id, "message": "The agent took too long to respond."}
        except Exception as exc:  # noqa: BLE001 – surface any failure to the UI and the trace
            log.exception("Agent run failed")
            rec.finish("error", error=f"{type(exc).__name__}: {exc}")
            yield {"type": "error", "trace_id": trace.id, "message": _user_error(exc)}

    def _handle_event(self, ev: dict, rec: TraceRecorder) -> list[dict]:
        kind, run_id, name = ev["event"], ev["run_id"], ev.get("name", "")
        data = ev.get("data", {})

        if kind == "on_chat_model_start":
            messages = data.get("input", {}).get("messages", [[]])
            count = len(messages[0]) if messages and isinstance(messages[0], list) else None
            rec.start_step(run_id, "model_call", self.model_name, {"messages_in_context": count})
            return [{"type": "model_start", "step_id": run_id, "iteration": rec.trace.iterations}]

        if kind == "on_chat_model_stream":
            text = _text(getattr(data.get("chunk"), "content", ""))
            return [{"type": "token", "step_id": run_id, "text": text}] if text else []

        if kind == "on_chat_model_end":
            msg = data.get("output")
            tool_calls = [{"name": tc["name"], "args": tc["args"]} for tc in getattr(msg, "tool_calls", []) or []]
            tokens = _tokens(msg)
            rec.end_step(run_id, output={"content": _text(getattr(msg, "content", "")), "tool_calls": tool_calls},
                         tokens=tokens)
            return [{"type": "model_end", "step_id": run_id, "tool_calls": tool_calls,
                     "tokens": tokens.model_dump() if tokens else None}]

        if kind == "on_tool_start":
            args = {k: v for k, v in (data.get("input") or {}).items() if k != "runtime"}
            rec.start_step(run_id, "tool_call", name, args)
            return [{"type": "tool_start", "step_id": run_id, "name": name, "input": args}]

        if kind == "on_tool_end":
            output = _maybe_json(data.get("output"))
            failed = isinstance(output, str) and output.startswith("Error:")
            rec.end_step(run_id, output=output, error=output if failed else None)
            return [{"type": "tool_end", "step_id": run_id, "name": name, "output": output,
                     "status": "error" if failed else "ok"}]

        if kind == "on_tool_error":
            err = str(data.get("error"))
            rec.end_step(run_id, error=err)
            return [{"type": "tool_end", "step_id": run_id, "name": name, "output": err, "status": "error"}]

        return []

    async def _final_answer(self, config: dict) -> str:
        state = await self.agent.aget_state(config)
        for msg in reversed(state.values.get("messages", [])):
            if isinstance(msg, AIMessage) and not msg.tool_calls:
                return _text(msg.content)
        return ""


def _user_error(exc: Exception) -> str:
    text = str(exc).lower()
    if "connect" in text or "connection" in text:
        return "The language model is not reachable. Is Ollama running?"
    return "Something went wrong while processing your request."
