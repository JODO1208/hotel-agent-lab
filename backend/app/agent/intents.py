"""Intents: what the guest wants, which tools that needs, and how to handle it.

Learning note – why route by intent?
In MVP 2 one agent saw all tools at once. A small model then sometimes picked
none or the wrong one. Routing first ("this is about the guest's stay") and
then offering only 3–5 matching tools makes the choice much easier – and the
allow-list is enforced in code, so a confused model cannot call an unrelated tool.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal[
    "hotel_info", "my_stay", "availability", "dining", "housekeeping",
    "maintenance", "concierge", "complaint", "emergency", "smalltalk",
]


class IntentResult(BaseModel):
    """Structured output of the intent classifier (no free-form reasoning)."""

    intent: Intent = Field(description="The single best matching intent")
    language: Literal["de", "en"] = Field(description="Language of the guest's latest message")
    summary: str = Field(description="One short sentence: what the guest wants")


INTENT_DESCRIPTIONS: dict[str, str] = {
    "hotel_info": "questions about hotel rules, services, times, fees, facilities, Wi-Fi, parking, pets, spa, breakfast",
    "my_stay": "the guest's own booking: check-out date, late check-out, early check-in, extending the stay",
    "availability": "free rooms or prices for new dates (a new or additional booking)",
    "dining": "restaurant, tonight's dinner, menu, dishes, allergens, room service food",
    "housekeeping": "towels, pillows, blankets, cleaning, baby cot, amenities brought to the room",
    "maintenance": "something in the room is broken: air conditioning, heating, light, TV, Wi-Fi, water, toilet",
    "concierge": "restaurants or sights nearby, taxi, airport transfer, tours, activities, day planning",
    "complaint": "dissatisfaction: dirty room, noise, long wait, bad service, wrong order",
    "emergency": "danger to people or property: fire, smoke, injury, medical problem, flooding, gas smell",
    "smalltalk": "greetings, thanks, chit-chat, anything not about the hotel",
}

TOOLSETS: dict[str, list[str]] = {
    "hotel_info": ["search_hotel_knowledge", "get_hotel_information"],
    "my_stay": ["get_my_booking", "check_late_checkout", "check_room_availability", "search_hotel_knowledge"],
    "availability": ["check_room_availability", "search_hotel_knowledge"],
    "dining": ["get_restaurant_specials", "search_menu", "search_hotel_knowledge"],
    "housekeeping": ["create_service_request", "get_my_service_requests", "search_hotel_knowledge"],
    "maintenance": ["create_service_request", "get_my_service_requests", "search_hotel_knowledge"],
    "concierge": ["recommend_local_places", "list_concierge_offers", "search_hotel_knowledge", "create_service_request"],
    "complaint": ["create_service_request", "get_my_booking", "get_my_service_requests", "search_hotel_knowledge"],
    "emergency": [],
    "smalltalk": [],
}

# Intents whose answers must be grounded in a tool result (validated after the agent answers).
GROUNDED_INTENTS = {k for k, v in TOOLSETS.items() if v}

INTENT_GUIDES: dict[str, str] = {
    "hotel_info": "Search the knowledge base first. Answer only from the passages and name the source document.",
    "my_stay": (
        "Look up the guest's booking first. For a late check-out, pick the option in late_checkout_options whose "
        "requested_time matches the wish (e.g. 'one hour later' than 11:00 = 12:00) and quote exactly its fee. "
        "For other times use check_late_checkout. For early check-in use the booking's early_check_in field; "
        "if the guest asks in general (not about their booking), search the knowledge base. "
        "For extending the stay, check availability for the extra nights "
        "and explain that the front desk confirms the extension. Never confirm changes yourself."
    ),
    "availability": "If dates or the number of guests are missing, ask for them. Then check availability and list prices.",
    "dining": (
        "For 'today/tonight' use the daily special; for dishes use the menu. Respect allergies strictly: "
        "never recommend a dish containing an allergen the guest mentioned."
    ),
    "housekeeping": "Create a housekeeping request with exact items and quantities, then confirm briefly what was requested.",
    "maintenance": (
        "If the problem is clear, create a maintenance request right away with the right priority and tell the guest "
        "it is open; if helpful, add a quick self-help tip from the knowledge base. Ask only if the problem is unclear."
    ),
    "concierge": (
        "Recommend places or offers from the tools. For a taxi or transfer, ask for the pickup time if missing, "
        "then create a front_desk request with time and destination. Nothing is booked for real."
    ),
    "complaint": (
        "Respond with empathy and apologise. Only if you cannot tell WHAT the problem is, ask one short question. "
        "As soon as the problem is known (noise, dirty room, waiting time, wrong order …), IMMEDIATELY create a "
        "front_desk request (category 'complaint', priority 'high' if sleep or use of the room is affected) – "
        "do not ask for permission first. Then offer a concrete remedy (noise: check for another room; dirty: "
        "re-cleaning) and say that the duty manager will follow up."
    ),
    "smalltalk": "Answer briefly and warmly. Offer help with the stay. Do not make up hotel facts.",
}

# --- Deterministic safety rules -------------------------------------------------
# Emergencies must never depend on an LLM's judgement. Patterns are deliberately
# specific so that "Can I smoke?" or "Where is the fireplace?" do not match.
_EMERGENCY_PATTERNS = [
    r"\bfeuer\b", r"\bes brennt\b", r"\bbrand im\b", r"\brauch\b", r"riecht nach (rauch|gas)", r"\bqualm",
    r"\bverletzt", r"\bblutet", r"\bbewusstlos", r"\bnotfall", r"\bnotarzt", r"\bgasgeruch",
    r"überschwemm", r"wasserrohrbruch", r"\beinbrecher", r"herzinfarkt", r"\batemnot",
    r"\bfire\b(?!\s?(place|exit|escape|door|alarm test))", r"\bthere is smoke\b", r"smell(s|ing)? (smoke|gas)",
    r"\bsmoke (in|from|coming)\b", r"\binjured\b", r"\bbleeding\b", r"\bunconscious\b", r"\bemergency\b",
    r"\bgas leak\b", r"\bflood(ing|ed)?\b", r"water (is )?(leaking|pouring|everywhere)", r"\bbreak-?in\b",
    r"heart attack", r"can'?t breathe",
]
_EMERGENCY_RE = re.compile("|".join(_EMERGENCY_PATTERNS), re.IGNORECASE)


def detect_emergency(text: str) -> bool:
    return bool(_EMERGENCY_RE.search(text))


# Fallback if the LLM classifier fails (timeout, invalid JSON): simple keyword rules.
_KEYWORDS: list[tuple[str, str]] = [
    ("complaint", r"beschwer|unzufrieden|schmutzig|dreckig|laut|complain|dirty|noisy|unhappy|wartezeit|waiting"),
    ("maintenance", r"kaputt|defekt|funktioniert nicht|geht nicht|broken|not working|doesn'?t work|klimaanlage|heizung|air ?con"),
    ("housekeeping", r"handt[uü]ch|kissen|decke|reinigung|towel|pillow|blanket|cleaning|babybett"),
    ("dining", r"essen|restaurant|speise|men[uü]|gericht|frühstück|allerg|dinner|food|dish|breakfast|room service"),
    ("my_stay", r"auscheck|check-?out|einchecken|check-?in|verlänger|meine buchung|my booking|extend"),
    ("availability", r"verfügbar|frei.*zimmer|available|availability|zimmer buchen|book a room"),
    ("concierge", r"taxi|flughafen|airport|sehensw|ausflug|empfehl|recommend|tour|transfer"),
]


def classify_by_rules(text: str) -> IntentResult:
    lowered = text.lower()
    german = r"[äöüß]|\b(ich|mein|meine|der|die|das|und|ist|nicht|bitte|kann|was|wie|wo|wann|gibt|heute|zum|im|es|haben|sie)\b"
    language = "de" if re.search(german, lowered) else "en"
    if detect_emergency(text):
        return IntentResult(intent="emergency", language=language, summary="Possible emergency (safety rule)")
    for intent, pattern in _KEYWORDS:
        if re.search(pattern, lowered):
            return IntentResult(intent=intent, language=language, summary="Classified by keyword rules")
    return IntentResult(intent="hotel_info", language=language, summary="Default: general hotel question")


def classifier_prompt() -> str:
    lines = "\n".join(f"- {k}: {v}" for k, v in INTENT_DESCRIPTIONS.items())
    return (
        "You classify messages sent to a hotel's digital front desk.\n"
        f"Intents:\n{lines}\n"
        "Use the conversation for context: a short follow-up like 'and tomorrow?' keeps the previous topic.\n"
        "Return the intent of the LATEST guest message, its language, and a one-sentence summary."
    )
