"""Multi-agent system (Version 5): a supervisor plans, specialists work, one answer goes out.

    START → safety_check ──(emergency)──────────────────────────────────▶ escalate → END
                 │
                 ▼
             supervisor        plan = [{agent, request}, …]  (1–3 tasks, structured output)
                 │
                 ▼
     ┌──▶ specialist ◀────── specialist_tools ◀──(tool calls)──┐
     │        │  role prompt + only this specialist's tools     │
     │        └──(answer)──▶ specialist_check ─────────────────┘
     │                          │  retry once / fallback ticket / record result
     └──(next task or retry)────┤
                                └──(all tasks done)──▶ synthesize (join) → END

Learning notes
- **Supervisor pattern:** one LLM call decides *who* works on *what*; specialists never
  talk to each other directly. That keeps control flow visible and testable.
- **Sequential, not parallel:** tasks run one after another. Parallel specialists would be
  faster, but two confirmation dialogs at once could be resumed in the wrong order (see V3).
- **Scratchpad:** each specialist works in its own message list (`scratch`) that is cleared
  after the task. Only the final, combined answer enters the conversation memory.
- **No LLM synthesis:** answers are joined deterministically – an LLM rewrite changed facts
  in the evaluation ("telephone game").
"""

import logging
from typing import Annotated

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES, add_messages
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from app.agent.context import GuestContext
from app.agent.intents import classify_by_rules, detect_emergency
from app.agent.allergies import honest_answer
from app.agent.languages import answer_language_rule, forwarded_note, no_tip_text, normalise, unverified_text, without_foreign_script
from app.agent.prompts import render_system_prompt
from app.agent.specialists import INTENT_TO_SPECIALIST, SPECIALISTS, SpecialistName, supervisor_prompt
from app.agent.tools import HOTEL_TOOLS, tool_error_message
from app.agent.workflow import (
    CONFIRMATION_TOOLS,
    TOOLS_BY_NAME,
    _emergency_text,
    _guest_memory,
    _guest_name,
    _handover_text,
    create_emergency_ticket,
    create_ticket,
    TAKE_BACK_GUIDE,
    extra_tools,
    unbacked_cancel_problem,
    is_clarifying_question,
    question_is_no_excuse,
    simulated_claim_problem,
    room_service_requested,
    stay_action_requested,
    STAY_ACTION_BLOCKED,
    unbacked_claim_problem,
    unbacked_order_problem,
    foreign_script_problem,
    invented_place_problem,
    wrong_language_problem,
    unknown_price_problem,
    unsupported_time_problem,
    ROOM_SERVICE_BLOCKED,
)
from app.agent.stated import missing_detail, wrong_day
from app.agent.wishes import reading_hint, settled
from app.config import Settings

log = logging.getLogger("hotel_agent_lab.multi_agent")
MULTI_NODE_NAMES = ("safety_check", "supervisor", "specialist", "specialist_tools", "specialist_check",
                    "synthesize", "escalate")


class Task(BaseModel):
    agent: SpecialistName
    request: str = Field(description="This part of the guest's message, self-contained, in the guest's language")


class Plan(BaseModel):
    """Structured output of the supervisor."""

    language: str = Field(description="language of the latest guest message: de, en, fr, es or it")
    tasks: list[Task] = Field(min_length=1, max_length=3)
    smalltalk: bool = Field(default=False, description="true only if the message contains no request")
    summary: str = Field(description="One short sentence: what the guest wants")


class MultiState(MessagesState):
    plan: list[dict]
    task_index: int
    scratch: Annotated[list, add_messages]  # the current specialist's working messages
    results: list[dict]  # [{agent, request, answer}]
    language: str | None
    intent: str | None  # e.g. "dining+service" (for traces and evaluation)
    intent_summary: str | None
    intent_source: str | None
    smalltalk: bool
    model_calls: int
    retried: bool
    validation_feedback: str | None
    validation: str | None


def _merge_tasks(tasks: list[dict]) -> list[dict]:
    """One task per specialist: two tasks for the same specialist made it answer everything twice
    (and contradict itself) in the evaluation."""
    merged: dict[str, dict] = {}
    for t in tasks:
        if t["agent"] in merged:
            merged[t["agent"]]["request"] += " – " + t["request"]
        else:
            merged[t["agent"]] = dict(t)
    return list(merged.values())


def _scratch_tools(scratch) -> list[ToolMessage]:
    return [m for m in scratch if isinstance(m, ToolMessage)]


def _current(state) -> dict | None:
    plan, i = state.get("plan") or [], state.get("task_index", 0)
    return plan[i] if i < len(plan) else None


def build_multi_agent(model: BaseChatModel, settings: Settings, checkpointer: BaseCheckpointSaver | None = None,
                      parts_only: bool = False):
    planner = model.with_structured_output(Plan, method="json_schema") if hasattr(model, "with_structured_output") else None

    # --- nodes ------------------------------------------------------------------------

    def safety_check(state: MultiState) -> dict:
        text = str(state["messages"][-1].content) if state["messages"] else ""
        reset = {"plan": [], "task_index": 0, "results": [], "scratch": [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
                 "model_calls": 0, "retried": False, "validation_feedback": None, "validation": None,
                 "smalltalk": False}
        if detect_emergency(text):
            return {**reset, "intent": "emergency", "language": classify_by_rules(text).language,
                    "intent_summary": "Emergency keywords detected", "intent_source": "rules"}
        return {**reset, "intent": None}

    async def supervisor(state: MultiState) -> dict:
        recent = [m for m in state["messages"] if isinstance(m, (HumanMessage, AIMessage)) and m.content][-5:]
        text = str(state["messages"][-1].content)
        try:
            if planner is None:
                raise RuntimeError("model has no structured output support")
            plan: Plan = await planner.ainvoke([SystemMessage(supervisor_prompt()), *recent])
            tasks = _merge_tasks([t.model_dump() for t in plan.tasks[:3]])
            language = _message_language(text, plan.language)
            summary, smalltalk, source = plan.summary, plan.smalltalk, "llm"
        except Exception as exc:  # noqa: BLE001 – planning must never break the run
            log.warning("Supervisor failed, using keyword rules: %s", exc)
            rules = classify_by_rules(text)
            tasks = [{"agent": INTENT_TO_SPECIALIST.get(rules.intent, "front_desk"), "request": text}]
            language, summary, smalltalk, source = rules.language, rules.summary, rules.intent == "smalltalk", "fallback"
        return {"plan": tasks, "task_index": 0, "language": language, "intent_summary": summary,
                "intent": "+".join(t["agent"] for t in tasks), "intent_source": source, "smalltalk": smalltalk}

    async def specialist(state: MultiState, runtime: Runtime[GuestContext]) -> dict:
        task = _current(state)
        spec = SPECIALISTS[task["agent"]]
        if state.get("model_calls", 0) >= settings.agent_max_model_calls:
            return {"scratch": [AIMessage(content=_handover_text(state.get("language")))]}
        ctx = runtime.context
        system = render_system_prompt(ctx.today.isoformat(), ctx.today.strftime("%A"), ctx.room_number,
                                      _guest_name(ctx), settings.prompt_variant, ctx.channel)
        system += _guest_memory(ctx)
        system += (f"\nYou are the {spec.title_en} specialist. Handle ONLY this task: {task['request']}\n"
                   f"{spec.guide}\nOther parts of the guest's message are handled by colleagues – do not mention "
                   f"them. {answer_language_rule(state.get('language'))}")
        extra = extra_tools(state["messages"], ctx.room_number)
        system += TAKE_BACK_GUIDE if extra else ""
        system += reading_hint(task["request"])
        if state.get("validation_feedback"):
            system += f"\nImportant correction: {state['validation_feedback']}"
        # Earlier turns for context, but the latest guest message is replaced by THIS task only –
        # otherwise every specialist answers the whole message (evaluation finding).
        history = [m for m in state["messages"][:-1]
                   if isinstance(m, (HumanMessage, AIMessage)) and not getattr(m, "tool_calls", None)]
        history.append(HumanMessage(content=task["request"]))
        tools = [TOOLS_BY_NAME[n] for n in dict.fromkeys((*spec.tools, *extra))]
        response = await model.bind_tools(tools).ainvoke([SystemMessage(system), *history, *state.get("scratch", [])])
        return {"scratch": [response], "model_calls": state.get("model_calls", 0) + 1}

    def specialist_check(state: MultiState, runtime: Runtime[GuestContext]) -> dict:
        """Deterministic gate per task (same rules as the V2 validator), then hand over to the next task."""
        task = _current(state)
        spec = SPECIALISTS[task["agent"]]
        scratch = state.get("scratch", [])
        last = scratch[-1]
        answer = str(last.content).strip()
        tool_msgs = _scratch_tools(scratch)
        is_question = is_clarifying_question(answer)
        created = any(m.name == "create_service_request" and m.status != "error" for m in tool_msgs)
        status_check = any(m.name in ("get_my_service_requests", "cancel_order_or_request", "change_room_service_order") and m.status != "error" for m in tool_msgs) or settled(task["request"])
        room = runtime.context.room_number
        problem = None
        if not answer:
            problem = "Your answer was empty. Answer the guest."
        elif spec.action_department and room and not created and not status_check and (not is_question or question_is_no_excuse(answer, task["request"])):
            problem = ("You did not create the request. Call create_service_request now, then confirm it briefly. "
                       "Never promise an action you did not perform.")
        elif not state.get("smalltalk") and not tool_msgs and not is_question:
            problem = "You answered without using a tool. Call the matching tool first or ask a clarifying question."
        else:
            problem = (simulated_claim_problem(tool_msgs, answer)
                       or wrong_language_problem(answer, state.get("language"))
                       or foreign_script_problem(answer, state.get("messages", []))
                       or unbacked_claim_problem(answer, tool_msgs)
                       or unbacked_order_problem(answer, tool_msgs)
                       or unbacked_cancel_problem(answer, tool_msgs)
                       or invented_place_problem(answer, state.get("messages", []), runtime.context)
                       or unknown_price_problem(answer, tool_msgs, state.get("messages", []), halves=bool(state.get("retried")))
                       or unsupported_time_problem(answer, tool_msgs, state.get("messages", [])))

        log_line = f"{task['agent']}: "
        if problem and not state.get("retried"):
            return {"scratch": [RemoveMessage(id=last.id)], "retried": True, "validation_feedback": problem,
                    "validation": (state.get("validation") or "") + log_line + f"retry ({problem[:60]}…); "}
        if problem and not spec.action_department and not tool_msgs and not is_question and answer:
            # Still no tool result after the retry: do not pass on a possibly invented answer
            # (the evaluation caught a made-up dinner menu here). Hand over honestly instead.
            answer = _unverified_text(state.get("language"), spec.title_de, spec.title_en)
            log_line += "ungrounded after retry → honest handover; "
        elif problem and spec.action_department and answer and not created and not status_check and room:
            department = spec.action_department
            ticket = create_ticket(runtime.context, department, task["request"], complaint=spec.complaint)
            answer += forwarded_note(state.get("language"), ticket.id)
            log_line += f"fallback ticket #{ticket.id}; "
        else:
            log_line += "ok; " if not problem else "accepted after retry; "
            if problem and invented_place_problem(answer, state.get("messages", []), runtime.context):
                answer = no_tip_text(state.get("language"))
            elif foreign_script_problem(answer, state.get("messages", [])):
                answer = without_foreign_script(answer)
        answer = honest_answer(answer, tool_msgs, state.get("language")) or answer
        result = {"agent": task["agent"], "request": task["request"], "answer": answer}
        return {"results": [*state.get("results", []), result], "task_index": state.get("task_index", 0) + 1,
                "scratch": [RemoveMessage(id=REMOVE_ALL_MESSAGES)], "retried": False, "validation_feedback": None,
                "validation": (state.get("validation") or "") + log_line}

    def synthesize(state: MultiState) -> dict:
        """Join the specialists' answers – deterministically, without an LLM.

        A first version let the LLM rewrite the answers into one text. The evaluation showed the
        "telephone game" problem: facts changed on the way (a recommended restaurant got a new,
        invented name). Plain joining keeps every fact exactly as the grounded specialist wrote it,
        and saves one model call.
        """
        answers = [r["answer"].strip() for r in state.get("results", []) if r["answer"].strip()]
        return {"messages": [AIMessage(content="\n\n".join(answers) or _handover_text(state.get("language")))]}

    def escalate(state: MultiState, runtime: Runtime[GuestContext]) -> dict:
        ticket = create_emergency_ticket(runtime.context, str(state["messages"][-1].content))
        return {"messages": [AIMessage(content=_emergency_text(state.get("language"), ticket is not None))],
                "validation": f"escalated (ticket {ticket.id})" if ticket else "escalated (no room)"}

    # --- tool guard: per-specialist allow-list, one confirmation per step, limit -------------------

    async def guard_tool_call(request: ToolCallRequest, execute):
        state = request.state or {}
        task = _current(state)
        name = request.tool_call["name"]
        scratch = state.get("scratch", [])
        allowed = (*SPECIALISTS[task["agent"]].tools, *extra_tools(state.get("messages", []), request.runtime.context.room_number)) if task else ()
        if name not in allowed:
            return ToolMessage(content=f"Error: tool '{name}' is not available for this specialist.",
                               tool_call_id=request.tool_call["id"], name=name, status="error")
        if not stay_action_requested(name, state.get("messages", [])):
            return ToolMessage(content=STAY_ACTION_BLOCKED, tool_call_id=request.tool_call["id"], name=name,
                               status="error")
        if name == "order_room_service" and not room_service_requested(state.get("messages", [])):
            return ToolMessage(content=ROOM_SERVICE_BLOCKED, tool_call_id=request.tool_call["id"], name=name,
                               status="error")
        if (missing := wrong_day(name, request.tool_call["args"], state.get("messages", []), request.runtime.context.today)
                or missing_detail(name, request.tool_call["args"], state.get("messages", []), _guest_name(request.runtime.context))):
            return ToolMessage(content=missing, tool_call_id=request.tool_call["id"], name=name, status="error")
        if name in CONFIRMATION_TOOLS:
            last_ai = next((m for m in reversed(scratch) if isinstance(m, AIMessage)), None)
            gated = [tc["id"] for tc in (last_ai.tool_calls if last_ai else []) if tc["name"] in CONFIRMATION_TOOLS]
            if gated and request.tool_call["id"] != gated[0]:
                return ToolMessage(content="Error: only one action needing the guest's confirmation at a time. "
                                           "Call this tool again after the guest has decided on the first one.",
                                   tool_call_id=request.tool_call["id"], name=name, status="error")
        if len(_scratch_tools(scratch)) >= settings.agent_max_tool_calls:
            return ToolMessage(content="Error: tool call limit reached. Answer with what you have.",
                               tool_call_id=request.tool_call["id"], name=name, status="error")
        return await execute(request)

    def handle_tool_error(exc: Exception) -> str:
        message = tool_error_message(exc)
        if message is None:
            raise exc
        return message

    tool_node = ToolNode(HOTEL_TOOLS, handle_tool_errors=handle_tool_error, awrap_tool_call=guard_tool_call,
                         messages_key="scratch")

    # --- edges --------------------------------------------------------------------------------------

    def after_safety(state: MultiState) -> str:
        return "escalate" if state.get("intent") == "emergency" else "supervisor"

    def after_specialist(state: MultiState) -> str:
        last = state["scratch"][-1]
        return "specialist_tools" if isinstance(last, AIMessage) and last.tool_calls else "specialist_check"

    def after_check(state: MultiState) -> str:
        if state.get("retried") or _current(state) is not None:
            return "specialist"  # retry the same task, or start the next one
        return "synthesize"

    if parts_only:  # building blocks for the hybrid graph (app/agent/hybrid.py)
        return {"safety_check": safety_check, "supervisor": supervisor, "specialist": specialist,
                "specialist_tools": tool_node, "specialist_check": specialist_check, "synthesize": synthesize,
                "after_specialist": after_specialist, "after_check": after_check}

    graph = StateGraph(MultiState, context_schema=GuestContext)
    graph.add_node("safety_check", safety_check)
    graph.add_node("supervisor", supervisor)
    graph.add_node("specialist", specialist)
    graph.add_node("specialist_tools", tool_node)
    graph.add_node("specialist_check", specialist_check)
    graph.add_node("synthesize", synthesize)
    graph.add_node("escalate", escalate)
    graph.add_edge(START, "safety_check")
    graph.add_conditional_edges("safety_check", after_safety, ["escalate", "supervisor"])
    graph.add_edge("supervisor", "specialist")
    graph.add_conditional_edges("specialist", after_specialist, ["specialist_tools", "specialist_check"])
    graph.add_edge("specialist_tools", "specialist")
    graph.add_conditional_edges("specialist_check", after_check, ["specialist", "synthesize"])
    graph.add_edge("synthesize", END)
    graph.add_edge("escalate", END)
    return graph.compile(checkpointer=checkpointer, name="hotel_multi_agent")


def _message_language(text: str, llm_language: str | None) -> str:
    """Rules first when they are clear: the supervisor once labelled a French message as German, and every
    specialist then answered in German (Version 6.4 evaluation). The LLM decides only ambiguous cases."""
    from app.agent.languages import language_scores

    scores = language_scores(text)
    best = max(scores, key=lambda k: scores[k])
    second = sorted(scores.values())[-2]
    if scores[best] >= 2 and scores[best] > second:
        return best
    return normalise(llm_language, classify_by_rules(text).language)


def _unverified_text(language: str | None, title_de: str, title_en: str) -> str:
    code = normalise(language)
    return unverified_text(code, title_de if code == "de" else title_en if code == "en" else None)


def multi_recursion_limit(settings: Settings) -> int:
    # up to 3 tasks, each with several specialist/tool/check steps
    return settings.agent_max_model_calls * 4 + 20
