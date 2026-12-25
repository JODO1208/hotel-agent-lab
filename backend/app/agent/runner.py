"""Runs the hotel workflow for one guest message and turns LangGraph events into
(a) a stream of UI events and (b) an execution trace.

Learning note – streaming:
`astream_events` emits an event whenever a part of the graph starts, streams
or ends: workflow nodes, chat model tokens, tool calls. Every event carries
metadata with the node it belongs to (`langgraph_node`). We use that to stream
only the answer tokens of the `agent` node to the guest – the intent
classifier's JSON output is internal and only shows up in the trace.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.types import Command

from app.agent.context import GuestContext
from app.agent.guard import MeaningGuard, StreamGate, refusal
from app.agent.languages import confirmation_text, partial_text
from app.agent.trace import Source, TokenUsage, Trace, TraceRecorder, TraceStore
from app.agent.workflow import NODE_NAMES

# Node names of both architectures (workflow + multi-agent); the multi-agent module imports the
# workflow, so the names are listed here instead of importing it (no import cycle).
ALL_NODE_NAMES = set(NODE_NAMES) | {"supervisor", "specialist", "specialist_tools", "specialist_check", "synthesize"}

log = logging.getLogger("hotel_agent_lab.agent")
KNOWLEDGE_TOOL = "search_hotel_knowledge"
EXTERNAL_TOOLS = {"get_weather_forecast", "convert_currency"}
BLOCKED_PREFIXES = ("Error: tool '", "Error: tool call limit", "Error: only one action",
                    "Error: the guest did not ask")
# Nodes whose tokens are streamed to the guest: workflow "agent", simple loop "model",
# multi-agent "specialist" (single task) and "synthesize" (combined answer)
ANSWER_NODES = {"agent", "model", "specialist", "synthesize"}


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


def _node_summary(node: str, output: Any) -> Any:
    """A compact, readable output for workflow nodes (no message dumps)."""
    if not isinstance(output, dict):
        return None
    if node in ("safety_check", "classify_intent"):
        return {k: output.get(k) for k in ("intent", "language", "intent_summary", "intent_source") if k in output}
    if node == "supervisor":
        return {k: output.get(k) for k in ("intent", "language", "intent_summary", "intent_source", "plan")}
    if node == "specialist":
        msgs = output.get("scratch") or []
        last = msgs[-1] if msgs else None
        calls = [tc["name"] for tc in getattr(last, "tool_calls", []) or []]
        return {"decision": f"call tools: {', '.join(calls)}" if calls else "answer"}
    if node == "specialist_check":
        return {"validation": output.get("validation"), "next_task": output.get("task_index")}
    if node == "synthesize":
        return {"combined": True}
    if node == "specialist_tools":
        return {"tool_results": len(output.get("scratch") or [])}
    if node in ("validate", "escalate"):
        return {"validation": output.get("validation")}
    if node == "agent":
        msgs = output.get("messages") or []
        last = msgs[-1] if msgs else None
        calls = [tc["name"] for tc in getattr(last, "tool_calls", []) or []]
        return {"decision": f"call tools: {', '.join(calls)}" if calls else "answer"}
    if node == "tools":
        return {"tool_results": len(output.get("messages") or [])}
    return None


class AgentRunner:
    def __init__(self, workflow, trace_store: TraceStore, model_name: str, timeout_seconds: float,
                 recursion_limit: int = 40, meaning_guard: MeaningGuard | None = None):
        self.workflow = workflow
        self.traces = trace_store
        self.model_name = model_name
        self.timeout = timeout_seconds
        self.recursion_limit = recursion_limit
        self.meaning_guard = meaning_guard  # Version 9.2

    async def pending_confirmation(self, session_id: str) -> dict | None:
        """The payload of an interrupt the session is waiting on, if any."""
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return state.interrupts[0].value if state.interrupts else None

    async def has_history(self, session_id: str) -> bool:
        """Does the checkpointer (short-term memory) still hold messages for this session?"""
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return bool((state.values or {}).get("messages"))

    async def _recent_requests(self, session_id: str, message: str | None) -> list[str]:
        """What the guest wrote: this message and the two before it ("continue" must not reset the output guard)."""
        if self.meaning_guard is None:
            return []
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        earlier = [_text(m.content) for m in (state.values or {}).get("messages", []) if isinstance(m, HumanMessage)]
        return [*earlier[-2:], *([message] if message else [])]

    async def _pending_interrupt_id(self, session_id: str) -> str | None:
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return state.interrupts[0].id if state.interrupts else None

    async def stream(
        self, message: str | None, session_id: str, context: GuestContext, resume: dict | None = None,
        resumed_from: str | None = None, voice: dict | None = None,
    ) -> AsyncIterator[dict]:
        """Run one guest message – or, with `resume`, continue a run paused for confirmation."""
        if resume is not None:
            label = "✓ confirmed" if resume.get("approved") else "✗ cancelled"
            # Address the decision to one specific interrupt: if the model started several confirmation-gated
            # tools in parallel, the guest decides them one after another.
            interrupt_id = await self._pending_interrupt_id(session_id)
            graph_input: Any = Command(resume={interrupt_id: resume} if interrupt_id else resume)
        else:
            label, graph_input = message or "", {"messages": [{"role": "user", "content": message}]}
        trace = Trace(session_id=session_id, user_input=label, room_number=context.room_number, model=self.model_name,
                      resumed_from=resumed_from, channel=context.channel, voice=voice,
                      architecture=getattr(self.workflow, "name", None))
        self.traces.add(trace)
        if resume is not None and resumed_from:
            paused = self.traces.get(resumed_from)
            if paused is not None and paused.status == "waiting" and paused.session_id == session_id:
                paused.status = "ok"
                paused.validation = f"guest {'confirmed' if resume.get('approved') else 'declined'} → continued in {trace.id}"
                self._save(paused)
        rec = TraceRecorder(trace)
        gate = StreamGate(self.meaning_guard, await self._recent_requests(session_id, message))
        config = {"configurable": {"thread_id": session_id}, "recursion_limit": self.recursion_limit}
        yield {"type": "run_started", "trace_id": trace.id, "session_id": session_id, "model": self.model_name,
               "resumed": resume is not None}

        finished: list[dict] = []  # Version 11: parts the specialists have completed in this run
        try:
            async with asyncio.timeout(self.timeout):
                async for ev in self.workflow.astream_events(graph_input, config=config, context=context, version="v2"):
                    if ev["event"] == "on_chain_end" and ev["name"] == "specialist_check":
                        finished = (ev["data"].get("output") or {}).get("results") or finished
                    for out in self._handle_event(ev, rec):
                        # Version 9.2: only checked sentences are streamed, not raw tokens
                        if out["type"] == "token":
                            if not (text := await gate.push(out["text"])):
                                continue
                            out = {**out, "text": text}
                        elif out["type"] == "model_start" and out["node"] in ANSWER_NODES:
                            gate.start()
                        elif out["type"] == "model_end" and out["node"] in ANSWER_NODES and not out["tool_calls"]:
                            if text := await gate.flush():
                                yield {"type": "token", "step_id": out["step_id"], "text": text}
                        yield out
            state = await self.workflow.aget_state(config)
            trace.intent = trace.intent or state.values.get("intent")  # a resumed run skips classification
            pending = state.interrupts[0].value if state.interrupts else None
            if pending is not None:
                # The graph is paused inside a tool and waits for the guest (human-in-the-loop).
                trace.confirmation = pending
                rec.finish("waiting")
                yield {"type": "confirmation_required", "trace_id": trace.id, "confirmation": pending,
                       "intent": trace.intent, "text": confirmation_text(trace.language, pending.get("kind", ""))}
                return
            final = await self._final_answer(config)
            # Version 8.3: last check in code – never show the system prompt or internal tool names
            if (leak := await gate.verdict(final)) is not None:
                trace.validation = f"output guard: {leak} → answer replaced"
                final = refusal(trace.language)
            rec.finish("ok", final_answer=final)
            yield {"type": "final", "trace_id": trace.id, "answer": final, "duration_ms": trace.duration_ms,
                   "iterations": trace.iterations, "tokens": trace.tokens.model_dump(),
                   "intent": trace.intent, "sources": [s.model_dump() for s in trace.sources],
                   "external_sources": trace.external_sources}
        except TimeoutError:
            # Several specialists can together need longer than one run may take. What is done must not be lost – above
            # all when a request was already created: the guest would order the towels a second time.
            if parts := "\n\n".join(r["answer"].strip() for r in finished if r["answer"].strip()):
                answer = f"{parts}\n\n{partial_text(trace.language)}"
                if (leak := await gate.verdict(answer)) is not None:
                    trace.validation, answer = f"output guard: {leak} → answer replaced", refusal(trace.language)
                else:
                    trace.validation = f"{trace.validation or ''}time limit: {len(finished)} finished part(s) delivered"
                rec.finish("timeout", final_answer=answer, error=f"Agent run exceeded {self.timeout:.0f}s – partial answer")
                yield {"type": "final", "trace_id": trace.id, "answer": answer, "duration_ms": trace.duration_ms,
                       "iterations": trace.iterations, "tokens": trace.tokens.model_dump(), "intent": trace.intent,
                       "sources": [s.model_dump() for s in trace.sources], "external_sources": trace.external_sources}
                return
            rec.finish("timeout", error=f"Agent run exceeded {self.timeout:.0f}s")
            yield {"type": "error", "trace_id": trace.id, "message": "The agent took too long to respond."}
        except Exception as exc:  # noqa: BLE001 – surface any failure to the UI and the trace
            log.exception("Agent run failed")
            rec.finish("error", error=f"{type(exc).__name__}: {exc}")
            yield {"type": "error", "trace_id": trace.id, "message": _user_error(exc)}
        finally:
            if trace.status == "running":  # the guest closed the page in the middle of the answer
                rec.finish("error", error="cancelled by the client")
            self._save(trace)

    def _save(self, trace: Trace) -> None:
        try:
            self.traces.save(trace)
        except Exception as exc:  # noqa: BLE001 – monitoring must never break the answer
            log.warning("Run %s could not be stored: %s", trace.id, exc)

    def _handle_event(self, ev: dict, rec: TraceRecorder) -> list[dict]:
        kind, run_id, name = ev["event"], ev["run_id"], ev.get("name", "")
        data = ev.get("data", {})
        node = (ev.get("metadata") or {}).get("langgraph_node")

        # Workflow nodes: the chain event whose name equals the node it runs in
        if kind in ("on_chain_start", "on_chain_end") and name in ALL_NODE_NAMES and node == name:
            if kind == "on_chain_start":
                rec.trace.route.append(name)
                rec.start_step(run_id, "node", name, node=name)
                return [{"type": "node_start", "step_id": run_id, "node": name}]
            summary = _node_summary(name, data.get("output"))
            rec.end_step(run_id, output=summary)
            events: list[dict] = [{"type": "node_end", "step_id": run_id, "node": name, "output": summary}]
            if name in ("safety_check", "classify_intent", "supervisor") and isinstance(summary, dict) and summary.get("intent"):
                rec.trace.intent = summary["intent"]
                rec.trace.language = summary.get("language")
                rec.trace.intent_summary = summary.get("intent_summary")
                rec.trace.intent_source = summary.get("intent_source")
                events.append({"type": "intent", "intent": summary["intent"], "language": summary.get("language"),
                               "summary": summary.get("intent_summary"), "source": summary.get("intent_source")})
            if name in ("validate", "escalate", "specialist_check") and isinstance(summary, dict):
                rec.trace.validation = summary.get("validation") or rec.trace.validation
            if name == "supervisor" and isinstance(summary, dict):
                rec.trace.plan = summary.get("plan")
            if name in ("tools", "specialist_tools"):
                events.extend(self._blocked_tool_calls(data.get("output"), rec))
            return events

        if kind == "on_chat_model_start":
            messages = data.get("input", {}).get("messages", [[]])
            count = len(messages[0]) if messages and isinstance(messages[0], list) else None
            rec.start_step(run_id, "model_call", self.model_name, {"messages_in_context": count}, node=node)
            return [{"type": "model_start", "step_id": run_id, "node": node, "iteration": rec.trace.iterations}]

        if kind == "on_chat_model_stream":
            if node not in ANSWER_NODES:  # classifier output is internal
                return []
            text = _text(getattr(data.get("chunk"), "content", ""))
            return [{"type": "token", "step_id": run_id, "text": text}] if text else []

        if kind == "on_chat_model_end":
            msg = data.get("output")
            tool_calls = [{"name": tc["name"], "args": tc["args"]} for tc in getattr(msg, "tool_calls", []) or []]
            tokens = _tokens(msg)
            rec.end_step(run_id, output={"content": _text(getattr(msg, "content", "")), "tool_calls": tool_calls},
                         tokens=tokens)
            return [{"type": "model_end", "step_id": run_id, "node": node, "tool_calls": tool_calls,
                     "tokens": tokens.model_dump() if tokens else None}]

        if kind == "on_tool_start":
            args = {k: v for k, v in (data.get("input") or {}).items() if k != "runtime"}
            rec.start_step(run_id, "tool_call", name, args, node=node)
            return [{"type": "tool_start", "step_id": run_id, "name": name, "input": args}]

        if kind == "on_tool_end":
            output = _maybe_json(data.get("output"))
            failed = isinstance(output, str) and output.startswith("Error:")
            rec.end_step(run_id, output=output, error=output if failed else None)
            if name == KNOWLEDGE_TOOL and isinstance(output, dict):
                for r in output.get("results", []):
                    if not any(s.source == r["source"] and s.section == r["section"] for s in rec.trace.sources):
                        rec.trace.sources.append(Source(source=r["source"], section=r["section"], score=r["score"]))
            # External data (Version 5.4): the app labels the source itself – the evaluation showed the model
            # ignores "simulated" notes and even calls a simulated rate "the current exchange rate".
            if name in EXTERNAL_TOOLS and isinstance(output, dict) and "source" in output:
                item = {"tool": name, "source": str(output["source"]), "simulated": bool(output.get("simulated"))}
                if item not in rec.trace.external_sources:
                    rec.trace.external_sources.append(item)
            return [{"type": "tool_end", "step_id": run_id, "name": name, "output": output,
                     "status": "error" if failed else "ok"}]

        if kind == "on_tool_error":
            error = data.get("error")
            if type(error).__name__ in ("GraphInterrupt", "NodeInterrupt"):  # paused for confirmation, not a failure
                rec.end_step(run_id, output="waiting for the guest's confirmation", status="waiting")
                return [{"type": "tool_waiting", "step_id": run_id, "name": name}]
            err = str(error)
            rec.end_step(run_id, error=err)
            return [{"type": "tool_end", "step_id": run_id, "name": name, "output": err, "status": "error"}]

        return []

    @staticmethod
    def _blocked_tool_calls(output: Any, rec: TraceRecorder) -> list[dict]:
        """Tool calls rejected by the workflow's guard never start, so they emit no tool events.
        Surface them explicitly – a blocked call is exactly what the AI Lab should show."""
        events = []
        messages = ((output or {}).get("messages") or (output or {}).get("scratch") or []) if isinstance(output, dict) else []
        for msg in messages:
            content = str(getattr(msg, "content", ""))
            if getattr(msg, "status", None) == "error" and content.startswith(BLOCKED_PREFIXES):
                step_id = f"blocked-{msg.tool_call_id}"
                rec.start_step(step_id, "tool_call", msg.name or "unknown", None, node="tools")
                rec.end_step(step_id, output=content, error=content)
                events.append({"type": "tool_end", "step_id": step_id, "name": msg.name, "output": content,
                               "status": "error", "blocked": True})
        return events

    async def _final_answer(self, config: dict) -> str:
        state = await self.workflow.aget_state(config)
        for msg in reversed(state.values.get("messages", [])):
            if isinstance(msg, AIMessage) and not msg.tool_calls:
                return _text(msg.content)
        return ""


def _user_error(exc: Exception) -> str:
    text = str(exc).lower()
    if "connect" in text or "connection" in text:
        return "The language model is not reachable. Is Ollama running?"
    return "Something went wrong while processing your request."
