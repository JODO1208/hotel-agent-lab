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
import time
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from app.agent.context import GuestContext
from app.agent.evidence import TAG as EVIDENCE_TAG
from app.agent.guard import MeaningGuard, StreamGate, refusal
from app.agent.fallback import answer_without_model
from app.agent.languages import allergy_text, confirmation_text, partial_text
from app.agent.patience import awake_timeout, is_transient
from app.agent.wording import natural_dates
from app.agent.trace import Source, TokenUsage, Trace, TraceRecorder, TraceStore
from app.agent.workflow import NODE_NAMES

# Node names of both architectures (workflow + multi-agent); the multi-agent module imports the
# workflow, so the names are listed here instead of importing it (no import cycle).
ALL_NODE_NAMES = set(NODE_NAMES) | {"supervisor", "specialist", "specialist_tools", "specialist_check", "synthesize"}

log = logging.getLogger("hotel_agent_lab.agent")
KNOWLEDGE_TOOL = "search_hotel_knowledge"
SMALL = "small_model"  # the fine-tuned model was asked first (Version 12)
CHECKED = "checked_answer"  # step name of an answer that was written and reviewed by people (Version 12)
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
    if node == "lookup":
        msgs = output.get("messages") or []
        calls = [tc["name"] for tc in getattr(msgs[-1], "tool_calls", []) or []] if msgs else []
        return {"decision": f"checked answer: {output['checked']['topic']}" if output.get("checked")
                else f"look up first: {', '.join(calls)}" if calls else "the model decides"}
    if node == "agent":
        msgs = output.get("messages") or []
        last = msgs[-1] if msgs else None
        calls = [tc["name"] for tc in getattr(last, "tool_calls", []) or []]
        return {"decision": f"call tools: {', '.join(calls)}" if calls else "answer"}
    if node == "tools":
        return {"tool_results": len(output.get("messages") or [])}
    return None


BUSY_AFTER = 8.0  # seconds without any sign of life before the guest is told that it takes a moment
RETRY_PAUSES = (1.0, 4.0)  # the model failed in the middle of an answer: go on from the last saved step


class AgentRunner:
    def __init__(self, workflow, trace_store: TraceStore, model_name: str, timeout_seconds: float,
                 recursion_limit: int = 40, meaning_guard: MeaningGuard | None = None, idle_seconds: float | None = None,
                 answers=None, listener=None):
        self.workflow = workflow
        self.traces = trace_store
        self.model_name = model_name
        self.timeout = timeout_seconds
        self.recursion_limit = recursion_limit
        self.meaning_guard = meaning_guard  # Version 9.2
        self.idle = idle_seconds  # Version 12: longest silence of the model
        self.listener = listener  # Version 12: hears every finished run of the live app (tone of the message)
        self._listening: set[asyncio.Task] = set()
        self.answers = answers  # Version 12: checked answers, also the first choice when the model is down

    async def pending_confirmation(self, session_id: str) -> dict | None:
        """The payload of an interrupt the session is waiting on, if any."""
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return state.interrupts[0].value if state.interrupts else None

    async def guest_messages(self, session_id: str) -> list[str]:
        """Version 16: an allergy named in the chat counts when the same guest orders from the menu in the app."""
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return [str(m.content) for m in (state.values or {}).get("messages", []) if m.type == "human"]

    async def has_history(self, session_id: str) -> bool:
        """Does the checkpointer (short-term memory) still hold messages for this session?"""
        state = await self.workflow.aget_state({"configurable": {"thread_id": session_id}})
        return bool((state.values or {}).get("messages"))

    async def close_stopped(self, session_id: str) -> None:
        """The guest pressed "stop": the question must not be left open in the conversation – otherwise the next answer replies to both."""
        config = {"configurable": {"thread_id": session_id}}
        state = await self.workflow.aget_state(config)
        messages = (state.values or {}).get("messages", [])
        if not messages or state.interrupts or (isinstance(messages[-1], AIMessage) and not messages[-1].tool_calls):
            return
        answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        calls = [c for m in messages if isinstance(m, AIMessage) for c in m.tool_calls if c["id"] not in answered]
        closing = [ToolMessage("Stopped by the guest – it is not known whether this was carried out.", tool_call_id=c["id"], name=c["name"], status="error") for c in calls]
        await self.workflow.aupdate_state(config, {"messages": [*closing, AIMessage("All right, I have stopped.")]}, as_node="escalate")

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

    async def _graph_events(self, graph_input: Any, config: dict, context: GuestContext) -> AsyncIterator[dict | None]:
        """The graph's events, produced by a task of its own (Version 12). None = nothing has happened for a while.

        A failed model call does not end the run: every finished step is saved, so the graph goes on with the step that
        failed – a request that was already created is not created twice."""
        queue: asyncio.Queue = asyncio.Queue()
        end = object()

        async def produce() -> None:
            data, pauses = graph_input, list(RETRY_PAUSES)
            async with awake_timeout(self.timeout, self.idle) as limit:
                while True:
                    try:
                        async for ev in self.workflow.astream_events(data, config=config, context=context, version="v2"):
                            limit.progress()
                            queue.put_nowait(ev)
                        return
                    except Exception as exc:  # noqa: BLE001 – everything else is raised again
                        if not pauses or not is_transient(exc):
                            raise
                        log.warning("Agent run interrupted (%s) – going on from the last saved step", type(exc).__name__)
                        queue.put_nowait({"event": "retry", "error": f"{type(exc).__name__}: {exc}"})
                        await asyncio.sleep(pauses.pop(0))
                        limit.progress()
                        data = None

        task = asyncio.create_task(produce())
        task.add_done_callback(lambda _: queue.put_nowait(end))
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), BUSY_AFTER)
                except TimeoutError:
                    yield None
                    continue
                if item is end:
                    break
                yield item
            await task  # raises what ended the run
        finally:
            if not task.done():
                task.cancel()
                await asyncio.wait([task])

    async def _without_model(self, config: dict, context: GuestContext, trace: Trace, gate: StreamGate) -> str:
        """The model is down or stuck: answer from what the app knows by itself and keep it in the conversation."""
        state = await self.workflow.aget_state(config)
        messages = (state.values or {}).get("messages", [])
        answer, origin = await answer_without_model(context, messages, self.answers)
        trace.served_from, trace.validation = "fallback", f"without the model: {origin}"
        try:
            await self.workflow.aupdate_state(config, {"messages": [AIMessage(content=answer)]}, as_node="escalate")
        except Exception as exc:  # noqa: BLE001 – the answer matters more than the memory of it
            log.warning("Answer could not be added to the conversation: %s", exc)
        return answer

    async def stream(
        self, message: str | None, session_id: str, context: GuestContext, resume: dict | None = None,
        resumed_from: str | None = None, voice: dict | None = None, from_here: bool = False,
    ) -> AsyncIterator[dict]:
        """Run one guest message – or, with `resume`, continue a run paused for confirmation. `from_here` goes on from the saved state (time travel)."""
        if resume is not None:
            label = "✓ confirmed" if resume.get("approved") else "✗ cancelled"
            # Address the decision to one specific interrupt: if the model started several confirmation-gated
            # tools in parallel, the guest decides them one after another.
            interrupt_id = await self._pending_interrupt_id(session_id)
            graph_input: Any = Command(resume={interrupt_id: resume} if interrupt_id else resume)
        else:
            label, graph_input = message or "", None if from_here else {"messages": [{"role": "user", "content": message}]}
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
        gate = StreamGate(self.meaning_guard, await self._recent_requests(session_id, None if from_here else message))
        config = {"configurable": {"thread_id": session_id}, "recursion_limit": self.recursion_limit}
        yield {"type": "run_started", "trace_id": trace.id, "session_id": session_id, "model": self.model_name,
               "resumed": resume is not None}

        finished: list[dict] = []  # Version 11: parts the specialists have completed in this run
        started = time.perf_counter()

        def polish(text: str) -> str:  # Version 12: "27. Dezember" instead of "2026-12-27", and the right day for "tomorrow"
            return natural_dates(text, trace.language, context.today)

        def first_word() -> None:
            trace.first_token_ms = trace.first_token_ms or round((time.perf_counter() - started) * 1000, 1)

        try:
            async for ev in self._graph_events(graph_input, config, context):
                if ev is None:  # Version 12: tell the guest instead of leaving them in front of three dots
                    trace.waited = True
                    yield {"type": "waiting", "trace_id": trace.id, "seconds": round(time.perf_counter() - started)}
                    continue
                if ev["event"] == "retry":
                    trace.retries += 1
                    rec.interrupt(ev["error"])
                    gate.start()
                    yield {"type": "retrying", "trace_id": trace.id, "attempt": trace.retries}
                    continue
                if ev["event"] == "on_chain_end" and ev["name"] == "specialist_check":
                    finished = (ev["data"].get("output") or {}).get("results") or finished
                for out in self._handle_event(ev, rec):
                    # Version 9.2: only checked sentences are streamed, not raw tokens
                    if out["type"] == "token":
                        if not (text := await gate.push(out["text"])):
                            continue
                        out = {**out, "text": polish(text)}
                        first_word()
                    elif out["type"] == "model_start" and out["node"] in ANSWER_NODES:
                        gate.start()
                    elif out["type"] == "model_end" and out["node"] in ANSWER_NODES and not out["tool_calls"]:
                        if text := await gate.flush():
                            first_word()
                            yield {"type": "token", "step_id": out["step_id"], "text": polish(text)}
                    yield out
            state = await self.workflow.aget_state(config)
            trace.intent = trace.intent or state.values.get("intent")  # a resumed run skips classification
            pending = state.interrupts[0].value if state.interrupts else None
            if state.values.get("served_from") in ("plan", "take_back", "wish", "not_known"):  # also in the resumed run, which skips the lookup
                trace.served_from = state.values["served_from"]
            if pending is not None:
                # The graph is paused inside a tool and waits for the guest (human-in-the-loop).
                trace.confirmation = pending
                trace.served_from = trace.served_from or "model"
                rec.finish("waiting")
                yield {"type": "confirmation_required", "trace_id": trace.id, "confirmation": pending,
                       "intent": trace.intent, "text": allergy_text(trace.language, pending["allergy"]) if pending.get("allergy") else confirmation_text(trace.language, pending.get("kind", ""))}
                return
            final = await self._final_answer(config)
            # Version 8.3: last check in code – never show the system prompt or internal tool names. Texts the app wrote itself
            # (emergency, checked answers) are no leak and must reach the guest whatever the check thinks of them (Version 12).
            own_text = trace.served_from in ("checked", "command", "plan", "take_back", "wish", "not_known") or trace.route[-1:] == ["escalate"]
            if not own_text and (leak := await gate.verdict(final)) is not None:
                trace.validation = f"output guard: {leak} → answer replaced"
                final = refusal(trace.language)
            final = polish(final)
            trace.served_from = trace.served_from or "model"
            first_word()
            rec.finish("ok", final_answer=final)
            yield self._final(trace, final)
        except TimeoutError as exc:
            # Several specialists can together need longer than one run may take. What is done must not be lost – above
            # all when a request was already created: the guest would order the towels a second time.
            if parts := "\n\n".join(r["answer"].strip() for r in finished if r["answer"].strip()):
                answer = f"{parts}\n\n{partial_text(trace.language)}"
                if (leak := await gate.verdict(answer)) is not None:
                    trace.validation, answer = f"output guard: {leak} → answer replaced", refusal(trace.language)
                else:
                    trace.validation = f"{trace.validation or ''}time limit: {len(finished)} finished part(s) delivered"
                rec.finish("timeout", final_answer=answer, error=f"Agent run exceeded {self.timeout:.0f}s – partial answer")
                yield self._final(trace, answer)
                return
            error = f"No sign of life from the model for {self.idle:.0f}s" if str(exc) == "idle" else f"Agent run exceeded {self.timeout:.0f}s"
            answer = await self._without_model(config, context, trace, gate)
            rec.finish("timeout", final_answer=answer, error=error)
            yield self._final(trace, answer)
        except Exception as exc:  # noqa: BLE001 – the guest gets an answer, the trace the reason
            log.exception("Agent run failed")
            answer = await self._without_model(config, context, trace, gate)
            rec.finish("error", final_answer=answer, error=f"{type(exc).__name__}: {exc}")
            yield self._final(trace, answer)
        finally:
            if trace.status == "running":  # the guest closed the page in the middle of the answer
                rec.finish("error", error="cancelled by the client")
            self._save(trace)
            self._tell(trace)

    @staticmethod
    def _final(trace: Trace, answer: str) -> dict:
        return {"type": "final", "trace_id": trace.id, "answer": answer, "duration_ms": trace.duration_ms,
                "iterations": trace.iterations, "tokens": trace.tokens.model_dump(), "intent": trace.intent,
                "sources": [s.model_dump() for s in trace.sources], "external_sources": trace.external_sources,
                "served_from": trace.served_from}

    def _save(self, trace: Trace) -> None:
        try:
            self.traces.save(trace)
        except Exception as exc:  # noqa: BLE001 – monitoring must never break the answer
            log.warning("Run %s could not be stored: %s", trace.id, exc)

    def _tell(self, trace: Trace) -> None:
        if self.listener is not None:
            task = asyncio.create_task(self.listener(trace))
            self._listening.add(task)  # the event loop only keeps weak references
            task.add_done_callback(self._listening.discard)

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
            if name == "agent" and isinstance(data.get("output"), dict) and (tried := data["output"].get("small")):
                step = rec.end_step(run_id)
                rec.start_step(f"small-{run_id}", "tool_call", SMALL, None, node=name)
                rec.end_step(f"small-{run_id}", output={"result": tried})
                if data["output"].get("served_from") == "small":
                    rec.trace.served_from, summary = "small", {"decision": "answer (small model)"}
                    step.output = summary
            events: list[dict] = [{"type": "node_end", "step_id": run_id, "node": name, "output": summary}]
            if name in ("safety_check", "classify_intent", "supervisor") and isinstance(summary, dict) and summary.get("intent"):
                rec.trace.intent = summary["intent"]
                rec.trace.language = summary.get("language")
                rec.trace.intent_summary = summary.get("intent_summary")
                rec.trace.intent_source = summary.get("intent_source")
                events.append({"type": "intent", "intent": summary["intent"], "language": summary.get("language"),
                               "summary": summary.get("intent_summary"), "source": summary.get("intent_source")})
            if name == "lookup" and isinstance(data.get("output"), dict):
                events += self._looked_up(data["output"], rec)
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
            if node not in ANSWER_NODES or EVIDENCE_TAG in (ev.get("tags") or []):  # classifier output and the evidence check are internal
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
    def _looked_up(output: dict, rec: TraceRecorder) -> list[dict]:
        """Version 12: a checked answer is shown like a tool call – with topic, similarity and the sections it comes from."""
        rec.trace.served_from = output.get("served_from") or rec.trace.served_from
        if not (checked := output.get("checked")):
            return []
        rec.trace.topic, rec.trace.validation = checked["topic"], output.get("validation")
        rec.trace.language = output.get("language") or rec.trace.language
        for s in checked["sources"]:
            rec.trace.sources.append(Source(source=s["source"], section=s["section"], score=checked["similarity"]))
        step, result = "checked-answer", {k: checked[k] for k in ("topic", "similarity", "sources")}
        rec.start_step(step, "tool_call", CHECKED, {"topic": checked["topic"]}, node="lookup")
        rec.end_step(step, output={**result, "answer": _text(output["messages"][-1].content)})
        return [{"type": "tool_start", "step_id": step, "name": CHECKED, "input": {"topic": checked["topic"]}},
                {"type": "tool_end", "step_id": step, "name": CHECKED, "output": result, "status": "ok"}]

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
