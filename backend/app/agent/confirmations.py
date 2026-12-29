"""Human-in-the-loop: ask the guest before anything is changed.

Learning note – how `interrupt()` works
A tool calls `interrupt(payload)`. LangGraph stops the graph right there, saves
the state in the checkpointer and returns. The app shows `payload` to the guest.
When the guest clicks "confirm" or "cancel", the app resumes the graph with
`Command(resume={"approved": True|False})`; `interrupt()` then *returns* that
value and the tool continues.

Two consequences:
- The model cannot approve anything itself – only the resume call from the
  guest's UI can. The decision lives outside the LLM.
- On resume the tool runs again from the top. So everything before
  `interrupt()` must be side-effect free (only read and calculate); writes
  happen after the approval.
"""

from typing import Literal

from langgraph.types import interrupt
from pydantic import BaseModel

ConfirmationKind = Literal["room_service_order", "late_checkout", "stay_extension", "memory_consent",
                           "table_booking", "massage_booking", "room_booking", "big_plan", "cancel_order"]


class Detail(BaseModel):
    label_de: str
    label_en: str
    value: str


class Confirmation(BaseModel):
    kind: ConfirmationKind
    title_de: str
    title_en: str
    details: list[Detail]
    amount: float | None = None  # EUR, shown prominently
    note_de: str | None = None
    note_en: str | None = None
    items: list[dict] | None = None  # Version 12: the parts of a big order (app/hotel/big_plan.py), drawn as a timeline
    impossible: list[dict] | None = None  # … and the wishes that cannot be fulfilled, so nothing disappears silently


def ask_guest(confirmation: Confirmation) -> bool:
    """Pause the workflow until the guest decides. Returns True only on an explicit approval."""
    decision = interrupt(confirmation.model_dump(mode="json"))
    return isinstance(decision, dict) and decision.get("approved") is True
