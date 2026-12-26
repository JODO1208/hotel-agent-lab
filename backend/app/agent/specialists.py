"""The specialist agents of the multi-agent system (Version 5).

Learning note – what makes an "agent" here?
Technically every specialist uses the same LLM. What differs is its *role*:
a focused system prompt, a small tool set and its own rules. That is the core
idea of multi-agent systems – split a broad job into narrow, well-instructed
roles, and let a supervisor decide who works on what.
"""

from dataclasses import dataclass
from typing import Literal

from app.agent.intents import INTENT_GUIDES

SpecialistName = Literal["front_desk", "dining", "housekeeping", "maintenance", "concierge", "guest_relations"]


@dataclass(frozen=True)
class Specialist:
    name: str
    title_de: str
    title_en: str
    role: str  # for the supervisor: what this specialist is responsible for
    tools: tuple[str, ...]
    guide: str  # instructions for the specialist itself
    action_department: str | None = None  # must end with a ticket (else the workflow creates one)
    complaint: bool = False


SPECIALISTS: dict[str, Specialist] = {
    "front_desk": Specialist(
        name="front_desk", title_de="Rezeption", title_en="Front desk",
        role="hotel facts and rules (check-in/out times, Wi-Fi, parking, pets, spa, breakfast hours), the guest's "
             "own booking, late check-out, early check-in, extending the stay, the room bill, room availability and booking a room, remembering or "
             "forgetting guest preferences, converting a hotel price into another currency, changing light, curtains, temperature or the "
             "do-not-disturb sign in the guest's room (nothing broken)",
        tools=("search_hotel_knowledge", "get_hotel_information", "get_my_booking", "check_late_checkout",
               "book_late_checkout", "extend_stay", "check_room_availability", "remember_preference",
               "list_my_preferences", "forget_preference", "convert_currency", "get_my_bill", "book_room", "control_room", "get_room_state"),
        guide=" ".join([INTENT_GUIDES["hotel_info"], INTENT_GUIDES["my_stay"], INTENT_GUIDES["preferences"],
                        INTENT_GUIDES["room_control"]]),
    ),
    "dining": Specialist(
        name="dining", title_de="Restaurant", title_en="Dining",
        role="restaurant, tonight's special, menu, dishes, allergens, and ALL food or drinks ordered to the "
             "room (room service), reserving a table at the hotel restaurant",
        tools=("get_restaurant_specials", "search_menu", "order_room_service", "remember_preference",
               "search_hotel_knowledge", "convert_currency", "check_appointment_times", "book_appointment"),
        guide=INTENT_GUIDES["dining"],
    ),
    # Housekeeping and maintenance used to be ONE specialist ("service"). A guest with a broken TV and a
    # vase to clean up then got one ticket – with an invented link ("TV broken because the vase fell").
    # Two specialists = two tasks = two tickets.
    "housekeeping": Specialist(
        name="housekeeping", title_de="Housekeeping", title_en="Housekeeping",
        role="items brought to the room (towels, pillows, blankets, toiletries, baby cot), replacing a "
             "burnt-out light bulb (house rule), cleaning and tidying "
             "up (spills, broken glass, a dirty room) – never food or drinks, never repairs, never a blocked drain "
             "(house rule: maintenance)",
        tools=("create_service_request", "get_my_service_requests", "search_hotel_knowledge"),
        guide=INTENT_GUIDES["housekeeping"] + " Use department 'housekeeping'.",
        action_department="housekeeping",
    ),
    "maintenance": Specialist(
        name="maintenance", title_de="Technik", title_en="Maintenance",
        role="anything broken or not working in the room: air conditioning, heating, light switches or wiring "
             "(a single burnt-out bulb is housekeeping), TV, Wi-Fi, water, "
             "toilet, a blocked or clogged drain (house rule), safe, door lock",
        tools=("create_service_request", "get_my_service_requests", "search_hotel_knowledge"),
        guide=INTENT_GUIDES["maintenance"] + " Use department 'maintenance'.",
        action_department="maintenance",
    ),
    "concierge": Specialist(
        name="concierge", title_de="Concierge", title_en="Concierge",
        role="restaurants and sights nearby, taxi, airport transfer, tours, activities, booking a massage, day planning, "
             "weather forecast",
        tools=("recommend_local_places", "list_concierge_offers", "search_hotel_knowledge", "create_service_request",
               "get_weather_forecast", "plan_my_day", "check_appointment_times", "book_appointment"),
        guide=INTENT_GUIDES["concierge"],
    ),
    "guest_relations": Specialist(
        name="guest_relations", title_de="Gästebetreuung", title_en="Guest relations",
        role="complaints and dissatisfaction: noise, dirty room, long waiting time, bad service, wrong order",
        tools=("create_service_request", "get_my_booking", "get_my_service_requests", "search_hotel_knowledge"),
        guide=INTENT_GUIDES["complaint"],
        action_department="front_desk",
        complaint=True,
    ),
}

# Map the single-intent classifier's labels onto specialists (fallback when the supervisor fails)
INTENT_TO_SPECIALIST = {
    "hotel_info": "front_desk", "my_stay": "front_desk", "availability": "front_desk", "preferences": "front_desk",
    "dining": "dining", "housekeeping": "housekeeping", "maintenance": "maintenance", "concierge": "concierge",
    "complaint": "guest_relations", "smalltalk": "front_desk", "room_control": "front_desk",
}


def supervisor_prompt() -> str:
    lines = "\n".join(f"- {s.name}: {s.role}" for s in SPECIALISTS.values())
    return (
        "You are the supervisor of a hotel's digital front desk. Split the guest's LATEST message into "
        "independent tasks and assign each task to exactly one specialist:\n"
        f"{lines}\n"
        "Rules: one task per distinct request (max 3). Usually a message is ONE task – only split when the guest "
        "clearly asks for different things. Each task's 'request' restates that part in the guest's language, "
        "self-contained (include details like times, items, dates). Use the conversation for context. "
        "Greetings or thanks without a request: one task for front_desk. Set 'smalltalk' to true only if the "
        "message contains no request at all."
    )
