"""Hybrid architecture (AGENT_MODE=hybrid): workflow by default, multi-agent only for multi-part messages.

Learning note – why a hybrid?
The evaluation of Version 5.1 showed a trade-off: the multi-agent system answers composite messages
("towels – and what's for dinner?") completely (5/5 vs 3/5), but is slower (p50 15 s vs 9 s), uses ~55 % more
tokens and embellished more. Most guest messages contain ONE request. So the hybrid routes per message:

    START → safety_check ─(emergency)──────────────────────────────▶ escalate → END
                 │
                 ▼
           classify_intent   (the workflow's classifier, now also returns `multiple_requests`)
             │         │
     one request    several different requests
             ▼         ▼
     lookup → agent ⇄ tools   supervisor → specialist ⇄ specialist_tools → specialist_check → … → synthesize → END
             ▼
          validate → END

Single requests cost exactly as much as in the workflow; only multi-part messages pay for the supervisor.
Both paths share one state, one conversation history and the same safety rules, confirmations and memory.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app.agent.context import GuestContext
from app.agent.multi_agent import MultiState, build_multi_agent
from app.agent.workflow import HotelState, build_workflow
from app.config import Settings

HYBRID_NODE_NAMES = ("safety_check", "classify_intent", "lookup", "agent", "tools", "validate", "supervisor", "specialist",
                     "specialist_tools", "specialist_check", "synthesize", "escalate")


class HybridState(HotelState, MultiState):
    """Union of both states – each path only touches its own keys (plus messages, intent, language)."""


def build_hybrid(model: BaseChatModel, settings: Settings, checkpointer: BaseCheckpointSaver | None = None, answers=None):
    wf = build_workflow(model, settings, parts_only=True, answers=answers)
    ma = build_multi_agent(model, settings, parts_only=True)

    def safety_check(state: HybridState) -> dict:
        out = wf["safety_check"](state)
        return {**out, "multi_part": False, "plan": [], "task_index": 0, "results": [], "smalltalk": False,
                "scratch": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]}

    def after_safety(state: HybridState) -> str:
        return "escalate" if state.get("intent") == "emergency" else "classify_intent"

    def after_classify(state: HybridState) -> str:
        if state.get("intent") == "emergency":
            return "escalate"
        return "supervisor" if state.get("multi_part") else "lookup"

    graph = StateGraph(HybridState, context_schema=GuestContext)
    graph.add_node("safety_check", safety_check)
    graph.add_node("classify_intent", wf["classify_intent"])
    for name in ("lookup", "agent", "tools", "validate", "escalate"):
        graph.add_node(name, wf[name])
    for name in ("supervisor", "specialist", "specialist_tools", "specialist_check", "synthesize"):
        graph.add_node(name, ma[name])

    graph.add_edge(START, "safety_check")
    graph.add_conditional_edges("safety_check", after_safety, ["escalate", "classify_intent"])
    graph.add_conditional_edges("classify_intent", after_classify, ["escalate", "lookup", "supervisor"])
    # workflow path
    graph.add_conditional_edges("lookup", wf["after_lookup"], ["tools", "agent", END])
    graph.add_conditional_edges("agent", wf["after_agent"], ["tools", "validate"])
    graph.add_edge("tools", "agent")
    graph.add_conditional_edges("validate", wf["after_validate"], ["agent", "tools", END])
    # multi-agent path
    graph.add_edge("supervisor", "specialist")
    graph.add_conditional_edges("specialist", ma["after_specialist"], ["specialist_tools", "specialist_check"])
    graph.add_edge("specialist_tools", "specialist")
    graph.add_conditional_edges("specialist_check", ma["after_check"], ["specialist", "synthesize"])
    graph.add_edge("synthesize", END)
    graph.add_edge("escalate", END)
    return graph.compile(checkpointer=checkpointer, name="hotel_hybrid")


def hybrid_recursion_limit(settings: Settings) -> int:
    from app.agent.multi_agent import multi_recursion_limit
    from app.agent.workflow import recursion_limit

    return max(multi_recursion_limit(settings), recursion_limit(settings))
