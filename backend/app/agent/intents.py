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

from app.agent.languages import LanguageCode, detect_language

Intent = Literal[
    "hotel_info", "my_stay", "availability", "dining", "housekeeping",
    "maintenance", "room_control", "concierge", "complaint", "preferences", "emergency", "smalltalk",
]


class IntentResult(BaseModel):
    """Structured output of the intent classifier (no free-form reasoning)."""

    intent: Intent = Field(description="The single best matching intent")
    language: LanguageCode = Field(description="Language of the guest's latest message: de, en, fr, es or it")
    summary: str = Field(description="One short sentence: what the guest wants")
    # Hybrid mode: route only real multi-part messages to the multi-agent system. REQUIRED on purpose – as an
    # optional field (default False) qwen3:8B never set it: 0 of 8 multi-part messages were detected.
    multiple_requests: bool = Field(
        description="true only if the latest message contains two or more DIFFERENT requests that belong to "
                    "different hotel areas (e.g. towels AND a restaurant tip). One request with details is false.",
    )
    # Version 9.1: with only ONE intent, the workflow gave a two-part message the tools of one area – "When is
    # check-out, and may I bring my dog?" got the booking tool only and the model invented "no pets allowed".
    # Required for the same reason as multiple_requests ("none" instead of an optional field).
    second_intent: Intent | Literal["none"] = Field(
        description="If multiple_requests is true: the intent of the OTHER request (different from intent). "
                    "Otherwise 'none'.",
    )


INTENT_DESCRIPTIONS: dict[str, str] = {
    "hotel_info": "questions about hotel rules, services, times, fees, facilities, Wi-Fi, parking, pets, spa, breakfast, "
                  "converting a price into another currency",
    "my_stay": "the guest's own booking and room bill: check-out date, late check-out (asking or booking it), early check-in, extending the stay, "
               "a room change or upgrade wish",
    "availability": "free rooms or prices for new dates, booking a room (a new or additional booking)",
    "dining": "restaurant, tonight's dinner, menu, dishes, allergens, ordering room service food or drinks, "
              "reserving a table at the hotel restaurant",
    "housekeeping": "towels, pillows, blankets, cleaning, baby cot, amenities brought to the room, "
                    "replacing a burnt-out light bulb (house rule: housekeeping changes bulbs) – never a blocked drain",
    "maintenance": "something in the room is broken: air conditioning, heating, light switches or wiring "
                   "(not a single bulb), TV, Wi-Fi, water, toilet, a blocked or clogged drain in shower, sink or bath "
                   "(house rule: drains and plumbing are maintenance)",
    "room_control": "the guest wants to change or know a setting of their own room, nothing is broken: light on, off or dimmed, curtains, "
                    "room temperature warmer or cooler ('I am cold', 'it is too warm in here'), do-not-disturb sign, the digital room key. "
                    "NOT food or drinks to the room or their price (dining), NOT towels or pillows to the room (housekeeping)",
    "concierge": "restaurants or sights nearby, taxi, airport transfer, tours, activities, booking a massage, "
                 "day planning, the weather",
    "complaint": "dissatisfaction: dirty room, noise, long wait, bad service, wrong order",
    "preferences": "the guest states a lasting preference to remember (diet, allergy, language, room wish), "
                   "asks what you remember about them, or asks you to forget it",
    "emergency": "danger to people or property: fire, smoke, injury, medical problem, flooding, gas smell",
    "smalltalk": "greetings, thanks, chit-chat, anything not about the hotel",
}

TOOLSETS: dict[str, list[str]] = {
    "hotel_info": ["search_hotel_knowledge", "get_hotel_information", "convert_currency", "get_weather_forecast",
                   "check_appointment_times", "book_appointment"],
    "my_stay": ["get_my_booking", "check_late_checkout", "book_late_checkout", "extend_stay",
                "check_room_availability", "search_hotel_knowledge", "convert_currency", "get_my_bill"],
    "availability": ["check_room_availability", "book_room", "search_hotel_knowledge"],
    "dining": ["get_restaurant_specials", "search_menu", "order_room_service", "get_my_orders", "remember_preference",
               "search_hotel_knowledge", "convert_currency", "get_hotel_information",
               "check_appointment_times", "book_appointment"],
    "housekeeping": ["create_service_request", "get_my_service_requests", "search_hotel_knowledge"],
    "maintenance": ["create_service_request", "get_my_service_requests", "search_hotel_knowledge"],
    "room_control": ["control_room", "get_room_state", "create_service_request", "search_hotel_knowledge"],
    "concierge": ["recommend_local_places", "list_concierge_offers", "search_hotel_knowledge", "create_service_request",
                  "get_weather_forecast", "plan_my_day", "check_appointment_times", "book_appointment"],
    "complaint": ["create_service_request", "get_my_bill", "get_my_booking", "get_my_service_requests", "search_hotel_knowledge"],
    "preferences": ["remember_preference", "list_my_preferences", "forget_preference"],
    "emergency": [],
    "smalltalk": [],
}

# Intents whose answers must be grounded in a tool result (validated after the agent answers).
GROUNDED_INTENTS = {k for k, v in TOOLSETS.items() if v} - {"preferences"}

INTENT_GUIDES: dict[str, str] = {
    "hotel_info": ("Search the knowledge base first and answer only from the passages. For prices in another currency "
                   "use convert_currency with the EUR price from a tool; for the weather use get_weather_forecast."),
    "my_stay": (
        "Look up the guest's booking first. For a late check-out, pick the option in late_checkout_options whose "
        "requested_time matches the wish (e.g. 'one hour later' than 11:00 = 12:00) and quote exactly its fee. "
        "For other times use check_late_checkout. For early check-in use the booking's early_check_in field; "
        "if the guest asks in general (not about their booking), search the knowledge base. "
        "If the guest wants to BOOK a late check-out, call book_late_checkout with the matching time. "
        "For questions about the bill or total use get_my_bill. "
        "To extend the stay, call extend_stay with the new departure date (ask for it if missing). "
        "These tools show the guest a confirmation dialog with the price – never ask for confirmation in text "
        "and never claim a change before the tool result says it was booked."
    ),
    "availability": (
        "If dates or the number of guests are missing, ask for them. Then check availability and list prices. "
        "To BOOK, you also need the room type and the guest's first and last name - ask for what is missing, then call "
        "book_room. Never ask for e-mail, phone or payment data."
    ),
    "dining": (
        "For 'today/tonight' use the daily special; for dishes use the menu. Respect allergies strictly "
        "(also those in the guest's saved preferences): never recommend a dish containing such an allergen. "
        "A table at the hotel restaurant: with day, time and number of people call book_appointment(kind='table'); if one is "
        "missing, ask for it. "
        "Restaurant opening hours come from get_hotel_information or search_hotel_knowledge – never guess times. "
        "Order room service ONLY if the guest explicitly wants food or drinks brought to the room; wanting to eat "
        "in the restaurant is not an order. "
        "To order room service: find the items with search_menu(room_service_only=true), then call "
        "order_room_service with their ids – the guest confirms price and items in a dialog. Pass "
        "special_requests only if the guest stated some. "
        "If the guest mentions a lasting allergy or diet, you may offer to remember it via remember_preference."
    ),
    "housekeeping": (
        "Create a housekeeping request with exact items and quantities, then confirm briefly what was requested. "
        "If something broke (e.g. glass), ask the guest not to touch the shards – housekeeping will clean up."
    ),
    "maintenance": (
        "If the problem is clear, create a maintenance request right away with the right priority and tell the guest "
        "it is open; if helpful, add a quick self-help tip from the knowledge base. Ask only if the problem is unclear. "
        "If the guest also needs something else (e.g. cleaning up), create a separate housekeeping request too."
    ),
    "room_control": (
        "Change the room right away with control_room – no confirmation needed – and say briefly what is set now. "
        "If the guest is cold or warm, call get_room_state first and set the temperature 2 degrees higher or lower. "
        "If something does not work although it was set (the heating stays cold), create a maintenance request instead. "
        "You can NOT open a door or give out a key: the guest opens it with the key on the page 'Mein Zimmer'; somebody who is "
        "locked out gets help at the front desk (dial 0)."
    ),
    "concierge": (
        "Recommend places or offers from the tools. For a taxi or transfer, ask for the pickup time if missing, "
        "then create a front_desk request with time and destination. "
        "A massage in the hotel spa: with day, time and number of people call book_appointment(kind='massage'); without a "
        "time call check_appointment_times and offer free times. A table at a restaurant in town: front_desk request. "
        "To plan a whole day call plan_my_day and present its items with their times. "
        "For the weather use get_weather_forecast with the exact date; if it is simulated, say it is an estimate."
    ),
    "complaint": (
        "Respond with empathy and apologise. Only if you cannot tell WHAT the problem is, ask one short question. "
        "As soon as the problem is known (noise, dirty room, waiting time, wrong order …), IMMEDIATELY create a "
        "front_desk request (category 'complaint', priority 'high' if sleep or use of the room is affected) – "
        "do not ask for permission first. Then offer a concrete remedy (noise: check for another room; dirty: "
        "re-cleaning) and say that the duty manager will follow up."
    ),
    "preferences": (
        "To remember something, call remember_preference with a short value and reason – the guest gives "
        "consent in a dialog. Only lasting preferences of these categories: language, diet, allergy, room, "
        "service. Never store contact, payment or identity data. To show what you remember use "
        "list_my_preferences; to forget use forget_preference."
    ),
    "smalltalk": "Answer briefly and warmly. Offer help with the stay. Do not make up hotel facts. Asked what you can do: say in two "
                 "or three sentences that you answer questions about the hotel, book tables, massages and rooms, order room service and pass "
                 "requests to housekeeping or maintenance.",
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
    # Version 5.3 – French, Spanish, Italian. Without these, a guest writing "Il y a le feu !" would miss the
    # deterministic emergency path entirely and depend on the LLM.
    r"\b(il y a le |au )feu\b", r"\bincendie", r"\bfumée", r"odeur de (gaz|fumée|brûlé)", r"\bblessée?s?\b",
    r"\bsaigne", r"\binconscient", r"\burgence\b", r"fuite de gaz", r"\binondation", r"crise cardiaque",
    r"(ne peux|n'arrive) pas (à )?respirer", r"\bau secours\b",
    r"\bfuego\b(?! artificial)", r"\bincendio\b", r"\bhumo\b", r"huele a (gas|humo|quemado)", r"\bherid[oa]s?\b",
    r"\bsangra", r"\binconsciente\b", r"\bemergencia\b", r"fuga de gas", r"\binundaci", r"\binfarto\b",
    r"no puedo respirar", r"\bsocorro\b",
    r"\bfuoco\b(?! d'artificio)", r"\bfumo\b", r"odore di (gas|fumo|bruciato)", r"\bferit[oaie]\b",
    r"\bsanguin", r"\bsvenut", r"\bemergenza\b", r"fuga di gas", r"\ballagat", r"non riesco a respirare",
    r"\baiuto\b",
]
_EMERGENCY_RE = re.compile("|".join(_EMERGENCY_PATTERNS), re.IGNORECASE)


def detect_emergency(text: str) -> bool:
    return bool(_EMERGENCY_RE.search(text))


# Fallback if the LLM classifier fails (timeout, invalid JSON): simple keyword rules.
_KEYWORDS: list[tuple[str, str]] = [
    ("preferences", r"merk dir|merken sie sich|remember (that|this|me)|was weißt du über mich|what do you know about me|vergiss|forget (it|that|my)"),
    ("complaint", r"plainte|sale\b|bruyant|sucio|ruido|quej|sporc|rumor|lament|unzufrieden|schmutzig|dreckig|laut|complain|dirty|noisy|unhappy|wartezeit|waiting"),
    # House rule (from team feedback, Version 6.2): a burnt-out bulb is a housekeeping job
    ("housekeeping", r"glühbirne|leuchtmittel|light ?bulb|ampoule|bombilla|lampadina"),
    # House rule (from the daily report, Version 7.3): a blocked drain is a maintenance job
    ("maintenance", r"abfluss|verstopf|\bdrain|clogged|blocked|évacuation|bouch[ée]|desagüe|atascad|scarico|intasat"),
    ("maintenance", r"en panne|ne marche pas|ne fonctionne pas|climatisation|no funciona|roto|aire acondicionado|non funziona|guast|rott|aria condizionata|kaputt|defekt|funktioniert nicht|geht nicht|broken|not working|doesn'?t work|klimaanlage|heizung|air ?con"),
    ("room_control", r"vorh[aä]ng|gardine|rollo|\blicht\b|heller|dunkler|wärmer|kälter|mir ist (zu )?(kalt|warm|heiß)|nicht stören|curtain|blinds?\b|\blights?\b|warmer|cooler|(i'?m|too) (cold|hot|warm)|do not disturb|"
                     r"rideau|lumière|plus chaud|plus froid|déranger|cortina|\bluz\b|\bluces\b|más (calor|frío)|molestar|\btend[ae]\b|\bluc[ei]\b|più (caldo|freddo)|disturbare"),
    ("housekeeping", r"serviette|oreiller|couverture|toalla|almohada|manta|asciugaman|cuscin|coperta|handt[uü]ch|kissen|decke|reinigung|towel|pillow|blanket|cleaning|babybett"),
    ("dining", r"petit[- ]d[ée]jeuner|plat|repas|desayuno|comida|plato|cena|colazione|piatto|pranzo|essen|restaurant|speise|men[uü]|gericht|frühstück|allerg|dinner|food|dish|breakfast|room service"),
    ("my_stay", r"d[ée]part tardif|prolonger|salida tard|prolongar|check-?out posticipato|prolungare|auscheck|check-?out|einchecken|check-?in|verlänger|meine buchung|my booking|extend"),
    ("availability", r"disponib|verfügbar|frei.*zimmer|available|availability|zimmer buchen|book a room"),
    ("concierge", r"wetter|regen|weather|rain|météo|pluie|tiempo|lluvia|meteo|pioggia|a[ée]roport|recommand|aeropuerto|recomienda|aeroporto|consigli|taxi|flughafen|airport|sehensw|ausflug|empfehl|recommend|tour|transfer"),
]


def classify_by_rules(text: str) -> IntentResult:
    lowered = text.lower()
    language = detect_language(text)
    if detect_emergency(text):
        return IntentResult(intent="emergency", language=language, summary="Possible emergency (safety rule)",
                            multiple_requests=False, second_intent="none")
    for intent, pattern in _KEYWORDS:
        if re.search(pattern, lowered):
            return IntentResult(intent=intent, language=language, summary="Classified by keyword rules",
                                multiple_requests=False, second_intent="none")
    return IntentResult(intent="hotel_info", language=language, summary="Default: general hotel question",
                        multiple_requests=False, second_intent="none")


def classifier_prompt() -> str:
    lines = "\n".join(f"- {k}: {v}" for k, v in INTENT_DESCRIPTIONS.items())
    return (
        "You classify messages sent to a hotel's digital front desk.\n"
        f"Intents:\n{lines}\n"
        "Use the conversation for context: a short follow-up like 'and tomorrow?' keeps the previous topic.\n"
        "Return the intent of the LATEST guest message, its language, and a one-sentence summary. If the message "
        "contains two different requests, set multiple_requests and give the other request's intent as "
        "second_intent (else 'none')."
    )


# Version 9.1 – second request in one message: which tool results count as evidence for its answer
SECOND_EVIDENCE: dict[str, set[str]] = {
    "hotel_info": {"search_hotel_knowledge", "get_hotel_information", "get_weather_forecast", "convert_currency"},
    "dining": {"get_restaurant_specials", "search_menu", "order_room_service", "check_appointment_times",
               "book_appointment"},
    "my_stay": {"get_my_booking", "get_my_bill", "check_late_checkout", "book_late_checkout", "extend_stay"},
    "availability": {"check_room_availability", "book_room"},
    "room_control": {"control_room", "get_room_state"},
    "concierge": {"recommend_local_places", "list_concierge_offers", "search_hotel_knowledge", "plan_my_day",
                  "check_appointment_times", "book_appointment"},
}


def tools_for(*intents: str | None) -> list[str]:
    """Union of the tool allow-lists of the given intents (order kept, no duplicates)."""
    names: list[str] = []
    for intent in intents:
        for name in TOOLSETS.get(intent or "", []):
            if name not in names:
                names.append(name)
    return names

