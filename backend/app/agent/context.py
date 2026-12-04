"""Run context: facts about the current guest that the *application* knows.

Learning note: the room number does not come from the LLM. The guest is
"logged in" to their room (simulated), and tools read the room from this
context. That way the model cannot be talked into reading another guest's
booking – a simple but important agent security pattern.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.integrations.services import Integrations
from app.rag.knowledge_base import KnowledgeBase


@dataclass(frozen=True)
class GuestContext:
    db_path: str
    today: date
    room_number: str | None = None
    knowledge: KnowledgeBase | None = None
    rag_top_k: int = 4
    rag_min_score: float = 0.45
    # Version 5.2: how the guest talks to us. "voice" = spoken input, answer is read aloud.
    channel: Literal["text", "voice"] = "text"
    # Version 5.4: external services (weather, exchange rates) – simulated or live
    integrations: Integrations | None = None
    # Version 6.2: the guest's current message – stored with created requests so team corrections can become eval cases
    guest_message: str | None = None
