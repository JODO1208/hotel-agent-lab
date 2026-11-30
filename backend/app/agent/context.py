"""Run context: facts about the current guest that the *application* knows.

Learning note: the room number does not come from the LLM. The guest is
"logged in" to their room (simulated), and tools read the room from this
context. That way the model cannot be talked into reading another guest's
booking – a simple but important agent security pattern.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class GuestContext:
    db_path: str
    today: date
    room_number: str | None = None
