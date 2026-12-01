"""The MVP hotel agent.

Learning note – what does `create_agent` build?
A small LangGraph graph with two nodes in a loop:

    model  ──(tool calls?)──▶  tools
      ▲                          │
      └──────────────────────────┘
      └──(no tool calls)──▶ END

The model decides whether to call tools; the tools node runs them and feeds
the results back. Middleware hooks into this loop: we use it for a dynamic
system prompt, call limits (max iterations) and tool error handling.
In Version 2 we replace this generic loop with our own LangGraph workflow
(intent → router → specialised steps → validation).
"""

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelRequest,
    ToolCallLimitMiddleware,
    ToolErrorMiddleware,
    dynamic_prompt,
)
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agent.context import GuestContext
from app.agent.prompts import render_system_prompt
from app.agent.tools import HOTEL_TOOLS, tool_error_message
from app.config import Settings
from app.db.connection import connect
from app.hotel import repository as repo


def _hotel_system_prompt(variant: str):
    @dynamic_prompt
    def hotel_system_prompt(request: ModelRequest) -> str:
        ctx: GuestContext = request.runtime.context
        guest_name = None
        if ctx.room_number:
            conn = connect(ctx.db_path)
            try:
                booking = repo.get_current_booking_for_room(conn, ctx.room_number)
            finally:
                conn.close()
            if booking:
                guest_name = f"{booking.guest.first_name} {booking.guest.last_name}"
        return render_system_prompt(ctx.today.isoformat(), ctx.today.strftime("%A"), ctx.room_number, guest_name,
                                    variant, ctx.channel)

    return hotel_system_prompt


def build_agent(model: BaseChatModel, settings: Settings, checkpointer: BaseCheckpointSaver | None = None):
    return create_agent(
        model,
        tools=HOTEL_TOOLS,
        context_schema=GuestContext,
        checkpointer=checkpointer,
        middleware=[
            _hotel_system_prompt(settings.prompt_variant),
            ModelCallLimitMiddleware(run_limit=settings.agent_max_model_calls, exit_behavior="end"),
            ToolCallLimitMiddleware(run_limit=settings.agent_max_tool_calls),
            ToolErrorMiddleware(on_error=tool_error_message),
        ],
        name="hotel_receptionist",
    )
