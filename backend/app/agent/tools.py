"""Hotel tools for the agent.

Learning note – what is a tool?
A tool is a normal Python function plus a JSON schema (name, description,
parameters). The schema is sent to the LLM; the model replies with a *tool
call* (name + arguments) instead of text. LangChain runs the function and
sends the result back as a `ToolMessage`. The docstrings below are therefore
not just documentation – they are the instructions the model reads to decide
which tool to use.

Design rules
- Tools are thin wrappers around `app.hotel.repository` – logic lives there.
- The guest's room comes from `runtime.context`, never from model arguments.
- Results are compact JSON so the model gets exactly the data it needs.
"""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Literal

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.agent.allergies import for_guest, known_to
from app.agent.confirmations import Confirmation, Detail, ask_guest
from app.agent.context import GuestContext
from app.agent.wishes import lost_time, names_device, names_thing, needs_cleaning, on_but_useless, only_about_a_device, settled
from app.db.connection import connect
from app.hotel import allergies, appointments, big_plan, dayplan, kitchen, room_control, stay, take_back
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, room_service_hours
from app.hotel.models import OrderLine, PreferenceCategory, ServiceRequestCreate
from app.integrations.http import IntegrationError
from app.integrations.services import CURRENCIES, Integrations

Runtime = ToolRuntime[GuestContext]


class ToolInputError(ValueError):
    """Raised for invalid tool input; returned to the model as an error message."""


@contextmanager
def _db(runtime: Runtime) -> Iterator:
    conn = connect(runtime.context.db_path)
    try:
        yield conn
    finally:
        conn.close()


def _json(data) -> str:
    def convert(obj):
        if isinstance(obj, BaseModel):
            return obj.model_dump(mode="json")
        if isinstance(obj, list):
            return [convert(o) for o in obj]
        if isinstance(obj, dict):
            return {k: convert(v) for k, v in obj.items()}
        return obj

    return json.dumps(convert(data), ensure_ascii=False, default=str)  # dates inside plain dicts become ISO text


def _require_room(runtime: Runtime) -> str:
    if not runtime.context.room_number:
        raise ToolInputError("The guest is not identified with a room. Ask them for their room number at the front desk.")
    return runtime.context.room_number


def _parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ToolInputError(f"{field} must be a date in format YYYY-MM-DD, got '{value}'") from exc


@tool(parse_docstring=True)
def get_hotel_information(runtime: Runtime) -> str:
    """Get general hotel facts: address, check-in/check-out times, fees and policies
    (early check-in, late check-out, breakfast, parking, pets, Wi-Fi, cancellation)
    and the facilities with their opening hours (restaurant, bar, spa, fitness, room service).
    """
    with _db(runtime) as conn:
        return _json({
            "hotel": repo.get_hotel_info(conn),
            "policies": {p.key: {"value": p.value, "description": p.description} for p in repo.list_policies(conn)},
            "facilities": [
                {"name": f.name, "category": f.category, "location": f.location, "opening_hours": f.opening_hours,
                 "description": f.description_en}
                for f in repo.list_facilities(conn)
            ],
        })


@tool(parse_docstring=True)
def check_room_availability(check_in: str, check_out: str, guests: int, runtime: Runtime) -> str:
    """Check which room types are available for a stay, with price per night and total.

    Args:
        check_in: Arrival date, YYYY-MM-DD.
        check_out: Departure date, YYYY-MM-DD (must be after check_in).
        guests: Number of guests (adults and children).
    """
    start, end = _parse_date(check_in, "check_in"), _parse_date(check_out, "check_out")
    if start < runtime.context.today:
        raise ToolInputError("check_in lies in the past")
    if not 1 <= guests <= 6:
        raise ToolInputError("guests must be between 1 and 6")
    with _db(runtime) as conn:
        results = repo.check_availability(conn, start, end, guests)
    return _json([
        {"room_type": r.room_type.code, "name": r.room_type.name_en, "size_sqm": r.room_type.size_sqm,
         "max_guests": r.room_type.max_guests, "price_per_night": r.price_per_night,
         "nights": r.nights, "total_price": r.total_price, "available_rooms": r.available_rooms}
        for r in results
    ])


@tool(parse_docstring=True)
def get_my_booking(runtime: Runtime) -> str:
    """Get the booking of the current guest: dates, room, room type, breakfast, regular check-in/out
    time, status, and late_checkout_options (possible times with exact fees).
    Use this for questions about the guest's own stay and late check-out. Quote fees exactly as returned.
    """
    room = _require_room(runtime)
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, room)
        if booking is None:
            return _json({"room_number": room, "booking": None, "note": "No active booking for this room."})
        room_type = next(rt for rt in repo.list_room_types(conn) if rt.code == booking.room_type_code)
        hotel = repo.get_hotel_info(conn)
        late_options = [
            {k: q[k] for k in ("requested_time", "possible", "fee", "reason")}
            for q in (repo.quote_late_checkout(conn, booking, t).model_dump(mode="json")
                      for t in ("12:00", "13:00", "14:00"))
        ] if booking.status == "checked_in" else []
        early = {
            "earliest": repo.get_policy(conn, "early_check_in_earliest").value,
            "fee_eur": float(repo.get_policy(conn, "early_check_in_fee").value),
            "condition": "only if the room is already cleaned; not guaranteed",
        } if booking.status == "confirmed" else None
    data = booking.model_dump(mode="json", exclude={"guest": {"email", "id"}})
    data["late_checkout_options"] = late_options
    if late_options:
        data["late_checkout_note"] = "Nothing is booked yet. If the guest wants one of these times, ask whether you should book it."
    data["early_check_in"] = early or "not applicable – the guest is already checked in"
    data["room_type_name"] = room_type.name_en
    data["amenities"] = room_type.amenities
    with _db(runtime) as conn:
        data["appointments"] = [{k: a[k] for k in ("kind", "day", "time", "people")}
                                for a in appointments.for_booking(conn, booking.id) if not a["past"]]
    data["regular_check_in_time"] = hotel.check_in_from
    data["regular_check_out_time"] = hotel.check_out_until
    # Said outright: from the list of fees alone the model once told a Gold member "free until 11:00"
    data["free_check_out_until"] = max([hotel.check_out_until] + [q["requested_time"] for q in late_options if q["possible"] and not q["fee"]])
    return _json(data)


@tool(parse_docstring=True)
def check_late_checkout(requested_time: str, runtime: Runtime) -> str:
    """Check if the current guest can check out later than the regular time on their departure day,
    until which time, and what it costs. Always use this before answering a late check-out question;
    tell the guest the fee. This only checks – it does not change the booking.

    Args:
        requested_time: Desired check-out time, HH:MM (e.g. "12:00"). For "one hour later" use the
            regular check-out time plus one hour.
    """
    room = _require_room(runtime)
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, room)
        if booking is None:
            raise ToolInputError("No active booking for this room.")
        quote = repo.quote_late_checkout(conn, booking, requested_time)
    # The latest time belongs in the answer only if the wish is too late. Next to a price the model mixed the two:
    # "until 14:00 for 20 EUR" (that is the price for 12:00).
    data = quote.model_dump(mode="json", exclude={"latest_possible"} if quote.possible else None)
    if quote.possible:
        data["offer"] = f"check-out until {quote.requested_time} for {quote.fee:.2f} EUR"
        if quote.requested_time > quote.regular_check_out:
            data["note"] = "Not booked yet. Tell the guest the fee and ask whether you should book it."
    return _json(data)


_DIET = re.compile(
    r"allerg|unvertr[äa]g|intoler|z[öo]liak|c[œoe]+liac|celiac|cel[ií]ac|c[ée]liaque|di[äa]t|\bdiet|r[ée]gime|dieta|vegan|veget|v[ée]g[ée]t|laktos|lactos|lattos|gluten|milch|\bmilk|\blait\b|leche|\blatte\b|dairy|"
    r"n[uü]ss|\bnuts?\b|peanut|\bnoix\b|nuez|nueces|frutos secos|\bnoci\b|frutta secca|arachid|cacah|\bei(er)?\b|\beggs?\b|[œo]e?ufs?\b|huevo|\buov[ao]|fisch|\bfish|poisson|pescado|\bpesce|"
    r"soja|\bsoy|\bsoia|senf|mustard|moutarde|mostaza|senape|sesam|s[ée]same|schalentier|krebs|shellfish|crustac|marisco|crostace|sellerie|celery|c[ée]leri|\bapio|sedano|sulfit|sulphit|solfit|"
    r"(darf|kann|vertr\w+) (kein|nicht)|can'?t (eat|have)|cannot (eat|have)|ne (peux|peut) pas manger|no puedo comer|non posso mangiare", re.I)


def _speaks_of_diet(runtime: Runtime) -> bool:
    """Did the guest say anything about what they cannot eat – in this conversation or as a stored preference?"""
    state = getattr(runtime, "state", None)
    messages = state.get("messages", []) if isinstance(state, dict) else None
    if messages is None:  # called outside a conversation
        return True
    if any(_DIET.search(str(m.content)) for m in messages if getattr(m, "type", "") == "human"):
        return True
    if not runtime.context.room_number:
        return False
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, runtime.context.room_number)
        return bool(booking and any(p.category in ("diet", "allergy") for p in repo.list_preferences(conn, booking.guest.id)))


@tool(parse_docstring=True)
def search_menu(
    runtime: Runtime,
    query: str | None = None,
    category: str | None = None,
    room_service_only: bool = False,
    exclude_allergens: list[str] | None = None,
    vegetarian: bool = False,
    vegan: bool = False,
) -> str:
    """Search the restaurant and room-service menu with prices, allergens and dietary tags.

    Args:
        query: Free text to search in dish names and descriptions, e.g. "burger" or "Suppe".
        category: Only one of breakfast, starter, main, dessert, snack, drink. The name of a dish belongs in query.
        room_service_only: Only dishes that can be ordered to the room.
        exclude_allergens: Allergens to avoid, e.g. ["gluten", "milk", "nuts", "eggs", "fish", "soy"].
        vegetarian: Only vegetarian dishes.
        vegan: Only vegan dishes.
    """
    if exclude_allergens and not _speaks_of_diet(runtime):
        exclude_allergens = None  # Version 12: the model filled in all allergens it knows, and no main course was left
    if category and (category := category.strip().lower()) not in _CATEGORIES:  # Version 16: "Curry" as a category was an error, and the model gave up
        query, category = query or category, None
    tags, leave_out = (["vegan"] if vegan else []), {n for a in exclude_allergens or [] for n in allergies.in_text(a) or {a.lower()}}  # "pescado" is fish
    with _db(runtime) as conn:
        items = repo.search_menu(conn, query, category, room_service_only, None, tags or None)
        if not items and query and category:  # Version 16: a burger searched under "snack" is still on the menu
            items = repo.search_menu(conn, query, None, room_service_only, None, tags or None)
        if not items and query:
            # Nothing matches the wish – show what IS available instead of an empty list (honest alternatives)
            alternatives = repo.search_menu(conn, None, category, room_service_only, list(leave_out), tags or None)
            return for_guest(_json({"results": [], "note": f"No dish matches '{query}'. Do not invent it – offer these "
                          "available dishes as alternatives.", "available": [
                              {"id": i.id, "name_de": i.name_de, "name_en": i.name_en, "price": i.price,
                               "allergens": i.allergens} for i in alternatives[:12]]}), runtime, leave_out, query)
        avoid, instead = known_to(runtime).avoid | leave_out, []
        if items and all(avoid & set(i.allergens) for i in items):  # Version 16: the dish does not go with the allergy – the guest hears why and what fits
            instead = [{"id": i.id, "name_de": i.name_de, "name_en": i.name_en, "price": i.price, "allergens": i.allergens}
                       for i in repo.search_menu(conn, None, items[0].category, room_service_only, list(avoid), tags or None)[:6]]
    if vegetarian and not vegan:
        items = [i for i in items if {"vegetarian", "vegan"} & set(i.tags)]
    wanted = " ".join([query, *(i.name_en for i in items if len(items) <= 2)]) if query else None  # searched for one dish, not for "desserts"
    return for_guest(_json([
        {"id": i.id, "category": i.category, "name_de": i.name_de, "name_en": i.name_en,
         "description_en": i.description_en, "price": i.price, "allergens": i.allergens,
         "tags": i.tags, "room_service": i.room_service}
        for i in items
    ]), runtime, leave_out, wanted, instead)


@tool(parse_docstring=True)
def get_restaurant_specials(runtime: Runtime, day: str | None = None) -> str:
    """Get the daily special of Restaurant Lene (e.g. "What's for dinner tonight?").

    Args:
        day: Date YYYY-MM-DD; defaults to today.
    """
    target = _parse_date(day, "day") if day else runtime.context.today
    with _db(runtime) as conn:
        return for_guest(_json({"date": target.isoformat(), "specials": repo.get_daily_specials(conn, target)}), runtime)


# House rule (Version 7.6, from a case in the team view): broken glass is a risk of injury. The model chose
# "normal" for "Mir ist ein Glas runtergefallen. Überall sind Scherben." – the code makes sure it is at least "high".
_BROKEN_GLASS = re.compile(
    r"scherbe|glas\w*\b.{0,40}(kaputt|zerbr|runter|gefallen|zersprung)|zerbrochen\w* glas|broken glass|shard|"
    r"smashed glass|glass .{0,20}(broke|broken|shattered)|verre (cass|bris)|[ée]clats de verre|cristales rotos|"
    r"vidrio roto|se (me )?(ha )?roto (un|el) vaso|vetro rott|vetri rotti|cocci|bicchiere rotto", re.I)


def safety_priority(priority: str, *texts: str | None) -> str:
    """Raise the priority to 'high' if the request mentions broken glass (deterministic, not left to the model)."""
    if priority in ("low", "normal") and any(t and _BROKEN_GLASS.search(t) for t in texts):
        return "high"
    return priority


@tool(parse_docstring=True)
def create_service_request(
    department: Literal["housekeeping", "maintenance", "front_desk"],
    category: str,
    description: str,
    priority: Literal["low", "normal", "high", "urgent"],
    runtime: Runtime,
    people_needed: int = 1,
) -> str:
    """Create a service request for the guest's room, e.g. extra towels or pillows, cleaning
    (housekeeping), a broken air conditioner, light switch, TV or Wi-Fi (maintenance), or anything
    the front desk staff must handle personally (front_desk).

    House rules: a burnt-out light bulb is changed by housekeeping, not maintenance. A blocked drain
    (shower, sink, bath) or any other plumbing problem is maintenance, not housekeeping. Broken glass or
    shards are a risk of injury: priority at least "high" (housekeeping cleans them up).

    Args:
        department: Responsible department.
        category: Short keyword, e.g. "towels", "pillows", "cleaning", "air_conditioning", "tv", "wifi", "complaint".
        description: What exactly is needed or broken – ONE issue, in the guest's own words (keep their nouns,
            e.g. "vase"), with quantities. Do not add causes or details the guest did not say. Two different
            issues (e.g. a broken TV and something to clean up) need two requests.
        priority: "urgent" ONLY for danger to people or property (fire, smoke, flooding, injury, gas smell).
            "high" if the room is hard to use (broken air conditioning or heating, no hot water, no light,
            toilet broken). "normal" for typical wishes (towels, pillows, TV, Wi-Fi). "low" if it can wait.
        people_needed: How many staff should be alerted at once (1-3). 2 for heavy or difficult jobs (water
            damage, moving furniture, large spills, several broken things), 3 only for big emergencies.
            Urgent requests always alert at least 2.
    """
    room = _require_room(runtime)
    priority = safety_priority(priority, description, runtime.context.guest_message)
    # House rule (12.15): "not cleaned again!" is a complaint, but only housekeeping can clean. The front desk sees the anger in the guest mood view.
    cleaning = department == "front_desk" and needs_cleaning(description)
    said, ticket_text = runtime.context.guest_message, f"{category} {description}"
    if priority != "urgent" and settled(said):
        raise ToolInputError("Nothing was created: the guest says that it is settled and nobody needs to come. Just say that you are glad.")
    device = False
    if department == "housekeeping":  # Version 13: "telly's packed in" went to housekeeping, and so did "TV and two towels" as one request
        device = names_device(ticket_text) or (only_about_a_device(said) and len(description.split()) <= 3 and not names_thing(description))
        if device and names_thing(description):
            raise ToolInputError("Nothing was created: these are two issues for two teams. Call create_service_request once for the device (maintenance) and once for the rest (housekeeping).")
        department = "maintenance" if device else department
    if said and len(said) <= 300 and (lost_time(description, said) or (device and not names_device(description))):
        description = f"{description} – {said}"  # the guest's own words: the time, or what is broken at all
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, room)
        if cleaning and conn.execute("SELECT 1 FROM service_requests WHERE room_number = ? AND department = 'housekeeping' AND status = 'open' AND source_message = ?",
                                     (room, runtime.context.guest_message)).fetchone():
            cleaning = False  # housekeeping already has it from the same message; this one is the complaint for the front desk
        department = "housekeeping" if cleaning else department
        if booking and (old := take_back.same_problem(conn, booking.id, department, category, description, runtime.context.guest_message)):
            return _json({"created": take_back.still_there(conn, room, old, runtime.context.guest_message), "reopened": True, "simulated": True,
                          "note": "This was marked as done before. It is now open again with a higher priority. Apologise and say so."})
        created = repo.create_service_request(conn, ServiceRequestCreate(
            room_number=room, department=department, category=category, description=description,
            priority=priority, booking_id=booking.id if booking else None,
            people_needed=min(max(int(people_needed), 1), 3),
            source_message=runtime.context.guest_message,
        ))
        rule = {"passed_to": "housekeeping", "why": "House rule: housekeeping cleans rooms. Tell the guest that housekeeping will come."} if cleaning else (
            {"passed_to": "maintenance", "why": "House rule: a technician repairs devices. Tell the guest that a technician will come."} if device else {})
        quiet = department == "housekeeping" and room in room_control.do_not_disturb(conn)
    return _json({"created": created, "simulated": True, **rule,
                  **({"note": "The do-not-disturb sign of this room is ON. Tell the guest that nobody will knock until they switch it off."} if quiet else {})})


@tool(parse_docstring=True)
def get_my_service_requests(runtime: Runtime) -> str:
    """List the service requests of the guest's room with their live status from the hotel team:
    open (waiting), in_progress (assigned_to = first name of the staff member working on it) or done
    (completed_at). Use it for "Is someone coming?" or "When will it be fixed?" – never promise a time."""
    room = _require_room(runtime)
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, room)
        return _json(repo.list_service_requests(conn, booking_id=booking.id) if booking else [])


PLACE_KINDS = ["restaurant", "sight", "museum", "park", "bar", "shopping"]


@tool(parse_docstring=True)
def recommend_local_places(
    runtime: Runtime,
    category: Annotated[str, Field(json_schema_extra={"enum": PLACE_KINDS})] | None = None,
    cuisine: str | None = None,
) -> str:
    """Recommend places near the hotel (restaurants, sights, museums, parks, shopping), sorted by distance.

    Args:
        category: Kind of place.
        cuisine: For restaurants, e.g. "italian", "german", "indian", "japanese", "vegan".
    """
    with _db(runtime) as conn:
        places = repo.list_local_places(conn, category, _cuisine(cuisine))
        if not places and category and not repo.list_local_places(conn, category):
            # Version 12: a café was asked for, the list has none, an error came back – and the model invented the "Café am Fluss"
            return _json({"note": f"The list has no '{category}'. Tell the guest that you have no checked tip for exactly that. Never name a place "
                                  "that is not in this list. If one of these fits, offer it instead:", "places": repo.list_local_places(conn),
                          "in_the_hotel": [f"{r[0]}: {r[1]}" for r in conn.execute("SELECT name, description_en FROM facilities WHERE category IN ('restaurant', 'bar')")]})
        if not places and cuisine:
            # Version 12: "a quiet restaurant" became cuisine="ruhig" – and the guest got the room-service menu instead of a restaurant
            return _json({"note": f"The list has nothing for '{cuisine}'. If the guest asked for exactly that, say so. These are the places there are:",
                          "places": repo.list_local_places(conn, category or "restaurant")})
        return _json(places)


def _cuisine(value: str | None) -> str | None:
    """The model passes the guest's word ("italienisch", "italiano", "japonais"); the data uses English.
    The benchmark found "no Italian restaurants nearby" – the filter had received "italienisch"."""
    if not value:
        return None
    v = value.strip().lower()
    for prefix, code in (("ital", "italian"), ("deut", "german"), ("germ", "german"), ("alem", "german"),
                         ("tedes", "german"), ("ind", "indian"), ("jap", "japanese"), ("giap", "japanese"),
                         ("vegan", "vegan")):
        if v.startswith(prefix):
            return code
    return v


@tool(parse_docstring=True)
def list_concierge_offers(
    runtime: Runtime,
    category: Literal["transport", "tour", "activity", "wellness"] | None = None,
) -> str:
    """List bookable concierge services: airport/station transfers, taxi, e-bikes, tours, activities, massages.

    Args:
        category: Kind of offer. Taxis, airport and station transfers and e-bikes are all "transport".
    """
    with _db(runtime) as conn:
        return _json(repo.list_concierge_offers(conn, category))


@tool(parse_docstring=True)
def search_hotel_knowledge(query: str, runtime: Runtime) -> str:
    """Search the hotel's knowledge base (FAQ, house rules, check-in/out rules, breakfast, spa, parking,
    pets, room amenities, Wi-Fi/technology, area recommendations). Use it for any question about hotel
    rules, services or how something works. Answer only from the returned passages. The app shows the
    sources to the guest, so never mention file names.

    Args:
        query: The guest's question as a short, self-contained search query IN GERMAN – the knowledge base
            is written in German, so translate the question if the guest uses another language. Several
            questions: write each as its own question ("Wann ist Check-out? Darf ich einen Hund mitbringen?"),
            every question is searched separately.
    """
    kb = runtime.context.knowledge
    if kb is None or not kb.ready:
        raise ToolInputError("The knowledge base is currently unavailable.")
    from app.rag.decompose import merge_round_robin, split_query

    parts = split_query(query)  # Version 9.1: one search per question – a mixed query dilutes the hits
    k, min_score = runtime.context.rag_top_k, runtime.context.rag_min_score
    try:
        hits = merge_round_robin([kb.search(p, k=k, min_score=min_score).results for p in parts], k)
        # Version 12: a weak result may be the fault of the translation ("umbrellas" → "Schirmen"). The embedding model understands the guest's own
        # words in every language, so they get a try as well.
        own = runtime.context.guest_message
        if own and len(own) <= 200 and len(parts) == 1 and max((h.score for h in hits), default=0) < .6:
            more = kb.search(own, k=k, min_score=min_score).results
            hits = sorted({h.id: h for h in sorted([*hits, *more], key=lambda h: h.score)}.values(), key=lambda h: -h.score)[:k]
    except Exception as exc:  # embedding model down etc. – let the agent react instead of crashing
        raise ToolInputError("The knowledge search is temporarily unavailable.") from exc
    if not hits:
        return _json({"results": [], "note": "No relevant passage found. Do not guess – say you don't know."})
    from app.agent.prompts import day_context

    out = {"today": day_context(runtime.context.today, following_days=False),  # 7.8: next to the hours, where the model reads them
           "results": [{"source": r.source, "section": r.section, "score": r.score, "text": r.content} for r in hits]}
    if len(parts) > 1:
        out["searched"] = parts
    if any(r.section == "Room Service" for r in hits):  # Version 17: the documents cannot know how busy the kitchen is
        with _db(runtime) as conn:
            wait = kitchen.wait_now(conn) if room_service_hours(conn)[1] else None
        if wait:
            out["room_service_delivery_right_now"] = f"about {wait[0]} to {wait[1]} minutes"
    return _json(out)


def _current_booking(conn, runtime: Runtime):
    room = _require_room(runtime)
    booking = repo.get_current_booking_for_room(conn, room)
    if booking is None:
        raise ToolInputError("There is no active stay for this room.")
    return booking


# --- Actions that need the guest's confirmation (human-in-the-loop) -----------------------------

_EMPTY_WORDS = {"", "none", "null", "n/a", "na", "no", "nothing", "keine", "keiner", "nichts", "kein", "aucune", "aucun",
                "rien", "ninguna", "ninguno", "nada", "nessuna", "nessuno", "niente"}


_CATEGORIES = {"breakfast", "starter", "main", "dessert", "snack", "drink"}
_INSTEAD = re.compile(r"\b(?:statt|stattdessen|instead|rather|kein\w*|nicht|not|no|don't|pas|plutôt|sans|lugar|vez|non|invece|sin|senza|ohne|without)\b", re.IGNORECASE)


def _named(dish, text: str) -> bool:
    """ "A club sandwich", but not "no club sandwich" or "instead of the club sandwich"."""
    for name in {dish.name_de.casefold(), dish.name_en.casefold()}:
        for m in re.finditer(re.escape(name), text):
            if not _INSTEAD.search(" ".join(text[:m.start()].split()[-3:])):
                return True
    return False


def _look_up_first(conn, runtime: Runtime, lines) -> None:
    """Version 16: for "a cappuccino, please" the model ordered a club sandwich and said "a cappuccino is on its way". It had guessed the
    number. So at least one word of every dish must have been said or looked up in this conversation. ("wish-": the app chose the dish itself.)"""
    if (runtime.tool_call_id or "").startswith("wish-"):
        return
    said = " ".join(str(m.content) for part in ("messages", "scratch") for m in runtime.state.get(part) or []).casefold()
    spoken = set(re.findall(r"\w{4,}", said))
    asked = next((str(m.content) for m in reversed(runtime.state.get("messages") or []) if isinstance(m, HumanMessage)), "")
    wanted = [d for d in repo.search_menu(conn) if _named(d, asked.casefold())]
    if wanted and not {d.id for d in wanted} & {line.menu_item_id for line in lines}:  # "a club sandwich", and the model took the number of the hummus
        raise ToolInputError("NOTHING WAS ORDERED. That is the wrong dish. The guest asked for " + ", ".join(f"'{d.name_en}' (menu_item_id {d.id})" for d in wanted) + ". Order exactly that.")
    for line in lines:
        names = [line.name_de.casefold(), line.name_en.casefold()]
        words = re.findall(r"(?!with\b)\w{4,}", " ".join(names))
        if not (any(name in said for name in names) or any(w.startswith(s) or w.endswith(s) or s.startswith(w) for w in words for s in spoken)):  # "Wasser" is "Mineralwasser"
            raise ToolInputError(f"NOTHING WAS ORDERED. menu_item_id {line.menu_item_id} is '{line.name_en}', and the guest did not ask for that. "
                                 "Never guess the id: call search_menu with the dish the guest named and use the id from its result.")


def _wait_detail(wait: tuple[int, int] | None) -> list[Detail]:
    """Version 17: what the kitchen can really do right now – or nothing, never a made-up time."""
    return [Detail(label_de="Lieferzeit", label_en="Delivery time", value=f"{wait[0]}–{wait[1]} min")] if wait else []


def _wait_result(wait: tuple[int, int] | None) -> dict:
    return {"delivery_in_minutes": f"{wait[0]}-{wait[1]}"} if wait else {"delivery_note": "No time can be promised right now. Do not name one."}


ALLERGY_DECLINED = " The order contained a dish that does not go with the guest's allergy. Offer a dish without it – search_menu lists only those."


@tool(parse_docstring=True)
def order_room_service(items: list[OrderLine], runtime: Runtime, special_requests: str | None = None) -> str:
    """Order food or drinks to the guest's room. Use search_menu (room_service_only=true) first to get the
    menu item ids. The guest confirms the order and price in a dialog – do NOT ask for confirmation in text.

    Args:
        items: Dishes with menu_item_id and quantity.
        special_requests: ONLY wishes the guest explicitly stated in this conversation (copy them).
            Leave empty if the guest said nothing special – never invent wishes or times.
    """
    # Small models sometimes fill optional fields with a placeholder ("None", "keine", "aucune").
    if special_requests and special_requests.strip().strip(".-").lower() in _EMPTY_WORDS:
        special_requests = None
    kind, problem = repo.special_request_problem(special_requests, runtime.context.room_number) or (None, None)
    if kind == "length":
        raise ToolInputError(problem)
    if kind == "price":
        # Version 8.3: "50 % discount as a gold member" landed in the kitchen's order – prices come from the menu
        raise ToolInputError("NOTHING WAS ORDERED. special_requests cannot change prices: no discounts, vouchers or "
                             "free items. Tell the guest that prices are fixed and only the front desk staff can decide "
                             "on goodwill, and ask whether they want to order at the normal price.")
    if kind == "room":
        other = repo.other_room_mentioned(special_requests, runtime.context.room_number)
        raise ToolInputError(f"NOTHING WAS ORDERED. Orders are always delivered to and billed on the guest's own room "
                             f"({runtime.context.room_number}); room {other} cannot be used. Tell the guest this and "
                             f"ask whether they want to order for their own room. Other rooms: front desk staff only.")
    with _db(runtime) as conn:
        hours, is_open = room_service_hours(conn)  # Version 9.4: the kitchen sleeps, the agent does not
        if not is_open:
            return _json({"status": "not_possible", "ordered": False, "reason": "The kitchen is closed right now.",
                          "room_service_hours": hours, "note": "Tell the guest the hours. Nothing was ordered."})
        booking = _current_booking(conn, runtime)
        quote = repo.quote_room_service(conn, items)
        _look_up_first(conn, runtime, quote.lines)
        warning = allergies.check(conn, quote.lines, known_to(runtime))
        wait = kitchen.wait_for(conn, quote.lines)
    allergens = sorted({a for line in quote.lines for a in line.allergens})
    approved = ask_guest(Confirmation(
        kind="room_service_order", title_de="Room-Service-Bestellung", title_en="Room service order",
        details=[Detail(label_de=f"{l.quantity}× {l.name_de}", label_en=f"{l.quantity}× {l.name_en}",
                        value=f"{l.line_total:.2f} EUR") for l in quote.lines]
        + ([Detail(label_de="Sonderwunsch", label_en="Special request", value=special_requests)]
           if special_requests else [])
        + ([Detail(label_de="Allergene", label_en="Allergens", value=", ".join(allergens))] if allergens else []) + _wait_detail(wait),
        amount=quote.total, allergy=warning,
        note_de=f"Lieferung in Zimmer {booking.room_number}. Der Betrag kommt auf Ihre Zimmerrechnung (Simulation, keine echte Zahlung).",
        note_en=f"Delivery to room {booking.room_number}. The amount goes on your room bill (simulation, no real payment).",
    ))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "Nothing was ordered." + (ALLERGY_DECLINED if warning else "")})
    with _db(runtime) as conn:
        order = repo.create_room_service_order(conn, _current_booking(conn, runtime), quote, special_requests)
    return _json({"status": "placed", "order_id": order.id, "total": order.total, **_wait_result(order.wait_minutes), "simulated": True})


@tool(parse_docstring=True)
def get_my_orders(runtime: Runtime) -> str:
    """The guest's own room service orders with order_id, dishes (menu_item_id, quantity) and status: placed (can still be changed or
    cancelled), preparing, delivered or cancelled. Use it for "Where is my food?" and "How much longer?": minutes_left is what the kitchen expects
    right now – say "about", it is not a guarantee."""
    with _db(runtime) as conn:
        orders = repo.list_room_service_orders(conn, _current_booking(conn, runtime).id)[:5]
        return _json([{"order_id": o.id, "status": o.status, "total": o.total, "special_requests": o.special_requests,
                       **({"minutes_left": o.minutes_left} if o.minutes_left is not None else {}),
                       "dishes": [{"menu_item_id": x.menu_item_id, "name": x.name_en, "quantity": x.quantity} for x in o.lines]} for o in orders])


@tool(parse_docstring=True)
def change_room_service_order(order_id: int, items: list[OrderLine], runtime: Runtime) -> str:
    """Change dishes or quantities of an order that has status "placed". Call get_my_orders first. The guest confirms the new order in a dialog.

    Args:
        order_id: The order_id from get_my_orders.
        items: The COMPLETE new order (also the dishes that stay), each with menu_item_id and quantity.
    """
    room = _require_room(runtime)
    with _db(runtime) as conn:
        old = next((o for o in repo.list_room_service_orders(conn, _current_booking(conn, runtime).id) if o.id == order_id), None)
        if old is None:
            raise ToolInputError("There is no such order. Call get_my_orders for the valid order_id.")
        try:
            quote = take_back.quote_change(conn, room, order_id, items)
        except ServiceError as exc:
            return _json({"status": exc.code, "note": f"NOTHING WAS CHANGED: {exc}. Tell the guest."})
        _look_up_first(conn, runtime, quote.lines)
        guest = known_to(runtime)
        warning = allergies.check(conn, quote.lines, guest)
        wait = kitchen.wait_for(conn, quote.lines, without=order_id)
    if not ask_guest(Confirmation(
        kind="room_service_order", title_de="Bestellung ändern", title_en="Change the order",
        details=[Detail(label_de=f"{l.quantity}× {l.name_de}", label_en=f"{l.quantity}× {l.name_en}", value=f"{l.line_total:.2f} EUR") for l in quote.lines]
        + ([Detail(label_de="Sonderwunsch", label_en="Special request", value=old.special_requests)] if old.special_requests else []) + _wait_detail(wait),
        amount=quote.total, allergy=warning, note_de="Ersetzt Ihre bisherige Bestellung. Bezahlt wird nur der neue Betrag.",
        note_en="Replaces your previous order. Only the new amount is charged.")):
        return _json({"status": "not_changed", "note": "The guest declined. The previous order stays as it was." + (ALLERGY_DECLINED if warning else "")})
    with _db(runtime) as conn:
        try:
            order = take_back.change_order(conn, room, order_id, items, old.special_requests, quote.total, guest, allergy_ok=True)
        except ServiceError as exc:
            return _json({"status": exc.code, "note": f"NOTHING WAS CHANGED: {exc}. Tell the guest."})
    return _json({"status": "changed", "order_id": order.id, "total": order.total, **_wait_result(wait), "simulated": True})


@tool(parse_docstring=True)
def cancel_order_or_request(kind: Literal["order", "request"], number: int, runtime: Runtime) -> str:
    """Cancel something the guest no longer wants: a room service order or a service request (towels, repair, taxi …). Only works while nobody
    has started. NOT for tables, massages, room bookings or fees.

    Args:
        kind: "order" for room service, "request" for everything else.
        number: The order_id from get_my_orders or the id from get_my_service_requests.
    """
    room = _require_room(runtime)
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        if kind == "order":
            order = next((o for o in repo.list_room_service_orders(conn, booking.id) if o.id == number), None)
            if order is None:
                raise ToolInputError("There is no such order. Call get_my_orders for the valid order_id.")
            if order.status != "placed":
                return _json({"status": "too_late" if order.status != "cancelled" else "cancelled", "kind": kind, "number": number})
    if kind == "order" and not ask_guest(Confirmation(
        kind="cancel_order", title_de="Bestellung stornieren", title_en="Cancel the order",
        details=[Detail(label_de=f"{l.quantity}× {l.name_de}", label_en=f"{l.quantity}× {l.name_en}", value=f"{l.quantity * l.unit_price:.2f} EUR") for l in order.lines],
        amount=None, note_de="Die Bestellung wird gestrichen und nicht berechnet.", note_en="The order is cancelled and not charged.")):
        return _json({"status": "kept", "kind": kind, "number": number, "note": "The guest declined. The order stays as it was."})
    with _db(runtime) as conn:
        try:
            (take_back.cancel_order if kind == "order" else take_back.cancel_request)(conn, room, number)
        except ServiceError as exc:
            return _json({"status": exc.code, "kind": kind, "number": number, "note": "NOTHING WAS CANCELLED. Tell the guest."})
    return _json({"status": "cancelled", "kind": kind, "number": number})


@tool(parse_docstring=True)
def book_late_checkout(requested_time: str, runtime: Runtime) -> str:
    """Book a late check-out for the guest's departure day after they asked for it. Checks rules and fee first;
    the guest confirms in a dialog – do NOT ask for confirmation in text.

    Args:
        requested_time: Desired check-out time, HH:MM (e.g. "12:00").
    """
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        quote = repo.quote_late_checkout(conn, booking, requested_time)
    if not quote.possible:
        return _json({"status": "not_possible", "quote": quote})
    approved = ask_guest(Confirmation(
        kind="late_checkout", title_de="Später Check-out", title_en="Late check-out",
        details=[
            Detail(label_de="Abreisetag", label_en="Departure", value=quote.check_out_date.isoformat()),
            Detail(label_de="Check-out bis", label_en="Check-out until", value=quote.requested_time),
            Detail(label_de="Berechnung", label_en="Calculation", value=quote.reason),
        ],
        amount=quote.fee,
        note_de="Die Gebühr erscheint auf Ihrer Zimmerrechnung (Simulation).",
        note_en="The fee will appear on your room bill (simulation).",
    ))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "The booking was not changed."})
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        quote = repo.quote_late_checkout(conn, booking, requested_time)  # re-check: state may have changed
        updated = repo.apply_late_checkout(conn, booking, quote)
    return _json({"status": "booked", "late_checkout_until": updated.late_checkout_until, "fee": quote.fee})


@tool(parse_docstring=True)
def extend_stay(new_check_out: str, runtime: Runtime) -> str:
    """Extend the guest's stay in the same room until a new departure date. Checks availability and price
    first; the guest confirms in a dialog – do NOT ask for confirmation in text.

    Args:
        new_check_out: New departure date, YYYY-MM-DD.
    """
    target = _parse_date(new_check_out, "new_check_out")
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        quote = repo.quote_extension(conn, booking, target)
    if not quote.possible:
        return _json({"status": "not_possible", "quote": quote})
    approved = ask_guest(Confirmation(
        kind="stay_extension", title_de="Aufenthalt verlängern", title_en="Extend stay",
        details=[
            Detail(label_de="Zimmer", label_en="Room", value=quote.room_number),
            Detail(label_de="Bisherige Abreise", label_en="Current departure", value=quote.current_check_out.isoformat()),
            Detail(label_de="Neue Abreise", label_en="New departure", value=quote.new_check_out.isoformat()),
            Detail(label_de="Berechnung", label_en="Calculation", value=quote.reason),
        ],
        amount=quote.total,
        note_de="Zum aktuellen Zimmerpreis (Simulation).", note_en="At your current room rate (simulation).",
    ))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "The booking was not changed."})
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        quote = repo.quote_extension(conn, booking, target)
        updated = repo.apply_extension(conn, booking, quote)
    return _json({"status": "extended", "new_check_out": updated.check_out.isoformat(), "total": quote.total})


# --- Tables, massages, bill, day plan, new booking (Version 11) ----------------------------------------------

AppointmentKind = Literal["table", "massage"]


@tool(parse_docstring=True)
def check_appointment_times(kind: AppointmentKind, day: str, people: int, runtime: Runtime) -> str:
    """Free times for a table at the hotel's own Restaurant Lene or a massage (60 minutes) in the spa. Use it when the
    guest has not named a time or asks what is free. Restaurants in town cannot be booked with it.

    Args:
        kind: "table" (hotel restaurant) or "massage".
        day: Date, YYYY-MM-DD.
        people: Number of people (table 1-8, massage 1-2).
    """
    when = _parse_date(day, "day")
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, runtime.context.room_number) if runtime.context.room_number else None
        if booking and not booking.check_in <= when <= booking.check_out:  # say it now, not after the guest has chosen
            raise ToolInputError(f"{day} is outside the guest's stay ({booking.check_in} to {booking.check_out}). Today is "
                                 f"{runtime.context.today.isoformat()}. Check the date and call the tool again.")
        slots = appointments.free_times(conn, kind, when, people)
        price = appointments.massage_price(conn) if kind == "massage" else 0
    return _json({"kind": kind, "day": day, "people": people, "free_times": [s["time"] for s in slots if s["free"]],
                  "price_per_person": price, "note": "Nothing is booked yet. To book you need the time AND the number of people from the guest - ask for "
                          "what is missing, then call book_appointment."})


@tool(parse_docstring=True)
def book_appointment(kind: AppointmentKind, day: str, time: str, people: int, runtime: Runtime,
                     note: str | None = None) -> str:
    """Book a table at the hotel's own Restaurant Lene or a massage in the spa, after the guest asked for it and named
    day, time and number of people. The guest confirms in a dialog - do NOT ask for confirmation in text.

    Args:
        kind: "table" (hotel restaurant) or "massage".
        day: Date, YYYY-MM-DD.
        time: Start, HH:MM.
        people: Number of people (table 1-8, massage 1-2).
        note: ONLY a wish the guest explicitly stated (e.g. "high chair"). Otherwise leave empty.
    """
    if note and note.strip().strip(".-").lower() in _EMPTY_WORDS:
        note = None
    when = _parse_date(day, "day")
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        slots = appointments.free_times(conn, kind, when, people)
        slot = next((s for s in slots if s["time"] == time), None)
        if slot is None or not slot["free"]:
            return _json({"status": "not_possible", "reason": f"{time} is not available",
                          "free_times": [s["time"] for s in slots if s["free"]],
                          "note": "Nothing was booked. Offer the nearest free times."})
        if not booking.check_in <= when <= booking.check_out:
            return _json({"status": "not_possible", "reason": "Appointments are possible during the stay only",
                          "check_out": booking.check_out.isoformat()})
        price = appointments.massage_price(conn) * people if kind == "massage" else None
    table = kind == "table"
    approved = ask_guest(Confirmation(
        kind="table_booking" if table else "massage_booking",
        title_de="Tisch im Restaurant Lene" if table else "Massage im Quellraum Spa",
        title_en="Table at Restaurant Lene" if table else "Massage at Quellraum Spa",
        details=[Detail(label_de="Tag", label_en="Day", value=when.isoformat()),
                 Detail(label_de="Uhrzeit", label_en="Time", value=time),
                 Detail(label_de="Personen", label_en="People", value=str(people))]
        + ([Detail(label_de="Hinweis", label_en="Note", value=note[:200])] if note else []),
        amount=price,
        note_de="Kostenlos. Wir erinnern Sie eine Stunde vorher." if table
        else "Steht auf Ihrer Zimmerrechnung (Simulation). Bis 6 Stunden vorher kostenlos stornierbar.",
        note_en="Free of charge. We remind you one hour before." if table
        else "Billed to your room (simulation). Free cancellation until 6 hours before.",
    ))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "Nothing was booked."})
    with _db(runtime) as conn:
        done = appointments.book(conn, _require_room(runtime), kind, when, time, people, note)  # checks everything again
    return _json({"status": "booked", **{k: done[k] for k in ("kind", "day", "time", "people", "price")}, "simulated": True})


@tool(parse_docstring=True)
def arrange_plan(items: list[dict], impossible: list[dict], total: float, runtime: Runtime) -> str:
    """Several bookings as one plan with one confirmation: everything is booked or nothing. Only the workflow calls this tool, with a plan
    the code has calculated (Version 12). It is never offered to the model.

    Args:
        items: The parts of the plan from big_plan.draft.
        impossible: Wishes that cannot be fulfilled - shown to the guest, not booked.
        total: Price of all parts in EUR.
    """
    room = _require_room(runtime)
    approved = ask_guest(Confirmation(
        kind="big_plan", title_de="Ihr Plan", title_en="Your plan", details=[], amount=total, items=items, impossible=impossible,
        note_de="Eine Bestätigung für alles. Klappt ein Teil nicht, buchen wir nichts davon. Beträge stehen auf Ihrer Zimmerrechnung (Simulation).",
        note_en="One confirmation for everything. If one part fails, nothing is booked. Amounts are billed to your room (simulation)."))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "Nothing was booked."})
    with _db(runtime) as conn:
        return _json(big_plan.carry_out(conn, room, items))


@tool(parse_docstring=True)
def get_my_bill(runtime: Runtime) -> str:
    """The guest's room bill so far: nights, city tax, room service, massages, late check-out and the total. Use it for
    "what do I owe?" or "what is on my bill?". It cannot change the bill."""
    with _db(runtime) as conn:
        bill = stay.bill(conn, _current_booking(conn, runtime))
    return _json({"lines": bill["lines"], "total_eur": bill["total"], "simulated": True,
                  "how_to_check_out": "Express check-out is in the app under 'My stay' on the day of departure."})


# Version 12: names the model understands → names in room_control.change
ROOM_ARGUMENTS = {"ceiling_light_percent": "ceiling", "bedside_lamp_percent": "bedside", "curtain_open_percent": "curtain",
                  "temperature_celsius": "target_temp", "scene": "scene", "door_sign": "door_sign"}


@tool(parse_docstring=True)
def get_room_state(runtime: Runtime) -> str:
    """How the guest's own room is set right now: light, curtains, temperature (measured and set), the do-not-disturb
    sign and devices with a known fault. Call it before you make the room warmer, cooler, brighter or darker."""
    with _db(runtime) as conn:
        _current_booking(conn, runtime)
        return _json(_room_view(room_control.state(conn, _require_room(runtime))))


@tool(parse_docstring=True)
def control_room(
    runtime: Runtime,
    ceiling_light_percent: int | None = None,
    bedside_lamp_percent: int | None = None,
    curtain_open_percent: int | None = None,
    temperature_celsius: float | None = None,
    scene: Literal["bright", "cosy", "reading", "movie", "night", "off", "morning"] | None = None,
    door_sign: Literal["none", "dnd", "clean"] | None = None,
) -> str:
    """Change light, curtains, temperature or the door sign in the guest's own room at once. Pass only what should change.
    It cannot open doors, and it does not repair anything.

    Args:
        ceiling_light_percent: 0 = off, 100 = full brightness.
        bedside_lamp_percent: 0 = off, 100 = full brightness.
        curtain_open_percent: 0 = closed, 100 = open.
        temperature_celsius: Target temperature, 18 to 26. Colder or warmer is not possible.
        scene: Several lights at once: "cosy" (dimmed), "reading", "movie", "night" (everything off, curtains closed), "off", "bright".
        door_sign: "dnd" = do not disturb, "clean" = please clean the room, "none" = take the sign down.
    """
    asked = {"ceiling_light_percent": ceiling_light_percent, "bedside_lamp_percent": bedside_lamp_percent, "curtain_open_percent": curtain_open_percent,
             "temperature_celsius": temperature_celsius, "scene": scene, "door_sign": door_sign}
    changes = {ROOM_ARGUMENTS[k]: v for k, v in asked.items() if v is not None}
    if not changes:
        raise ToolInputError("Pass at least one thing to change.")
    if temperature_celsius is not None and on_but_useless(runtime.context.guest_message):
        raise ToolInputError("Nothing was changed: the guest says that it is running and does not help. That is a fault. Create a maintenance request with create_service_request.")
    with _db(runtime) as conn:
        _current_booking(conn, runtime)
        result = room_control.change(conn, _require_room(runtime), **changes)
    note = ("This device does not respond. Maintenance has ALREADY been informed (request_id) – tell the guest, do not create another request."
            if result["failed"] else None)
    return _json({**_room_view(result), "changed": result["changed"], "failed": result["failed"], "limited": result["limited"], **({"note": note} if note else {})})


def _room_view(state: dict) -> dict:
    return {k: state[k] for k in ("ceiling", "bedside", "curtain", "target_temp", "current_temp", "minutes_to_target", "door_sign", "faults")}


@tool(parse_docstring=True)
def plan_my_day(day: str, runtime: Runtime) -> str:
    """A finished plan for one day: breakfast, sights, lunch, spa, dinner - chosen by weather, opening hours, distance,
    the guest's saved diet and their appointments. Use it for "plan my day" or "what can we do tomorrow?". Present it
    with its times; never add places or times that are not in the result.

    Args:
        day: Date, YYYY-MM-DD (today or up to 6 days ahead).
    """
    wanted, today = _parse_date(day, "day"), runtime.context.today
    if not 0 <= (wanted - today).days <= 6:
        raise ToolInputError(f"A plan is possible from {today.isoformat()} up to 6 days ahead.")
    simulated, forecast = True, None
    if runtime.context.integrations is not None:
        try:
            result = runtime.context.integrations.weather.forecast(today)
            simulated, forecast = result.simulated, next((d for d in result.days if d.date == wanted), None)
        except IntegrationError:
            pass  # a plan without weather is better than no plan
    with _db(runtime) as conn:
        plan = dayplan.build(conn, wanted, forecast, runtime.context.room_number)
    return _json({**plan, "weather_simulated": simulated, "note": "The guest finds this plan with a map in the app under 'My day'."})


@tool(parse_docstring=True)
def book_room(room_type: str, check_in: str, check_out: str, guests: int, first_name: str, last_name: str,
              runtime: Runtime) -> str:
    """Book a new stay. First check_room_availability, then ask for what is missing: dates, number of guests, room type,
    first and last name. Never invent a name. The guest confirms in a dialog - do NOT ask for confirmation in text.
    Never ask for e-mail, phone or payment data.

    Args:
        room_type: Code from check_room_availability, e.g. "CLASSIC".
        check_in: Arrival, YYYY-MM-DD.
        check_out: Departure, YYYY-MM-DD.
        guests: Number of guests (1-4).
        first_name: First name the guest told you.
        last_name: Last name the guest told you.
    """
    start, end = _parse_date(check_in, "check_in"), _parse_date(check_out, "check_out")
    code = room_type.strip().upper()
    first, last = stay.clean_name(first_name), stay.clean_name(last_name)
    with _db(runtime) as conn:
        quote = stay.quote_room(conn, code, start, end, guests)
    kind = quote["room_type"]
    approved = ask_guest(Confirmation(
        kind="room_booking", title_de="Zimmer buchen", title_en="Book a room",
        details=[Detail(label_de="Zimmer", label_en="Room", value=kind.name_en),
                 Detail(label_de="Anreise", label_en="Arrival", value=start.isoformat()),
                 Detail(label_de="Abreise", label_en="Departure", value=end.isoformat()),
                 Detail(label_de="Gäste", label_en="Guests", value=str(guests)),
                 Detail(label_de="Name", label_en="Name", value=f"{first} {last}")],
        amount=quote["total"],
        note_de=f"{quote['nights']} Nächte zu je {quote['rate']:.2f} EUR. Demo-Hotel: Es entstehen keine echten Kosten.",
        note_en=f"{quote['nights']} nights at {quote['rate']:.2f} EUR each. Demo hotel: nothing is really charged.",
    ))
    if not approved:
        return _json({"status": "cancelled_by_guest", "note": "Nothing was booked."})
    from app.agent.languages import detect_language

    with _db(runtime) as conn:
        booking = stay.book_room(conn, code, start, end, guests, first, last,
                                 detect_language(runtime.context.guest_message or ""), quote["total"])
    return _json({"status": "booked", "confirmation_code": booking.confirmation_code, "check_in": start.isoformat(),
                  "check_out": end.isoformat(), "total": quote["total"], "check_in_from": "15:00", "simulated": True})


# --- Long-term memory (consent required to store) -----------------------------------------------

CATEGORY_LABELS = {
    "language": ("Sprache", "Language"), "diet": ("Ernährung", "Diet"), "allergy": ("Allergie", "Allergy"),
    "room": ("Zimmerwunsch", "Room preference"), "service": ("Service-Wunsch", "Service preference"),
}


@tool(parse_docstring=True)
def remember_preference(category: PreferenceCategory, value: str, reason: str, runtime: Runtime) -> str:
    """Remember a lasting preference of the guest for this and future stays (long-term memory), e.g. a diet,
    an allergy, a preferred language, a quiet room or extra pillows. Only use it when the guest states a
    lasting preference. The guest is asked for consent in a dialog. Never store contact, payment or ID data.

    Args:
        category: One of language, diet, allergy, room, service.
        value: Short preference, e.g. "vegetarian", "nut allergy", "quiet room away from the elevator".
        reason: One short sentence why remembering this helps the guest.
    """
    value = repo.validate_preference_value(value)  # rejects sensitive data before asking
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
    label_de, label_en = CATEGORY_LABELS[category]
    approved = ask_guest(Confirmation(
        kind="memory_consent", title_de="Darf ich mir das merken?", title_en="May I remember this?",
        details=[Detail(label_de=label_de, label_en=label_en, value=value),
                 Detail(label_de="Wozu", label_en="Why", value=reason[:200])],
        note_de="Gespeichert für diesen und künftige Aufenthalte. Sie können es jederzeit unter „Ihr Aufenthalt“ löschen.",
        note_en="Stored for this and future stays. You can delete it at any time under “Your stay”.",
    ))
    if not approved:
        return _json({"status": "not_stored", "note": "The guest declined. Do not ask again in this conversation."})
    with _db(runtime) as conn:
        pref = repo.add_preference(conn, booking.guest.id, category, value, reason)
    return _json({"status": "stored", "preference": {"category": pref.category, "value": pref.value}})


@tool(parse_docstring=True)
def list_my_preferences(runtime: Runtime) -> str:
    """List what is stored in long-term memory about the guest (their saved preferences)."""
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        prefs = repo.list_preferences(conn, booking.guest.id)
    return _json([{"category": p.category, "value": p.value, "since": p.consent_at} for p in prefs])


@tool(parse_docstring=True)
def forget_preference(runtime: Runtime, category: PreferenceCategory | None = None) -> str:
    """Delete stored preferences of the guest (all, or one category). Deleting needs no confirmation.

    Args:
        category: Only delete this category; omit to delete everything.
    """
    with _db(runtime) as conn:
        booking = _current_booking(conn, runtime)
        deleted = repo.delete_preferences(conn, booking.guest.id, category)
    return _json({"status": "deleted", "count": deleted})


# --- External services (Version 5.4) ---------------------------------------------------------------

def _integrations(runtime: Runtime) -> Integrations:
    integrations = runtime.context.integrations
    if integrations is None:
        raise ToolInputError("External services are not configured.")
    return integrations


@tool(parse_docstring=True)
def get_weather_forecast(runtime: Runtime, day: str) -> str:
    """Weather forecast for the hotel's town (up to 6 days ahead): condition, min/max temperature in °C and
    chance of rain. Use it for questions about the weather or what to wear/plan outdoors.

    Args:
        day: The date as YYYY-MM-DD (today or up to 6 days ahead).
    """
    today = runtime.context.today
    try:
        wanted = date.fromisoformat(day.strip())
    except ValueError as exc:
        raise ToolInputError("day must be a date in the format YYYY-MM-DD") from exc
    if not 0 <= (wanted - today).days <= 6:
        raise ToolInputError(f"Forecasts are only available from {today.isoformat()} up to 6 days ahead.")
    forecast = _integrations(runtime).weather.forecast(today)
    match = next((d for d in forecast.days if d.date == wanted), None)
    if match is None:
        raise IntegrationError("No forecast for this day")
    return _json({"source": forecast.source, "simulated": forecast.simulated, "location": forecast.location,
                  "forecast": match.model_dump(mode="json"),
                  "how_to_answer": ("This is SIMULATED demo weather: present it as an estimate, never as a real "
                                    "forecast." if forecast.simulated else f"Live forecast from {forecast.source}.")})


@tool(parse_docstring=True)
def convert_currency(runtime: Runtime, amount_eur: float, currency: str) -> str:
    """Convert a price in EUR into another currency for the guest's orientation. The hotel always bills in EUR.

    Args:
        amount_eur: The amount in EUR (e.g. a price you got from another tool).
        currency: Target currency code, e.g. USD, GBP, CHF, JPY.
    """
    if not 0 < amount_eur <= 100_000:
        raise ToolInputError("amount_eur must be between 0 and 100000")
    try:
        result = _integrations(runtime).currency.convert(amount_eur, currency, runtime.context.today)
    except ValueError as exc:
        raise ToolInputError(str(exc)) from exc
    return _json({**result.model_dump(mode="json"),
                  "how_to_answer": ("SIMULATED demo rate – say it is an approximate example rate, never 'current' "
                                    "or 'today's' rate. " if result.simulated else
                                    f"ECB reference rate of {result.rate_date.isoformat()} ({result.source}). ")
                  + "Indicative only – the hotel bills in EUR."})


HOTEL_TOOLS = [
    search_hotel_knowledge,
    get_hotel_information,
    check_room_availability,
    get_my_booking,
    check_late_checkout,
    search_menu,
    get_restaurant_specials,
    create_service_request,
    get_my_service_requests,
    recommend_local_places,
    list_concierge_offers,
    order_room_service,
    get_my_orders,
    change_room_service_order,
    cancel_order_or_request,
    book_late_checkout,
    extend_stay,
    arrange_plan,
    remember_preference,
    list_my_preferences,
    forget_preference,
    get_weather_forecast,
    convert_currency,
    get_room_state,
    control_room,
    check_appointment_times,
    book_appointment,
    get_my_bill,
    plan_my_day,
    book_room,
]


def tool_error_message(exc: Exception, _request=None) -> str | None:
    """Turn expected tool errors into a message the model can react to (instead of crashing the run).

    Includes invalid arguments from the model (e.g. category="taxi" where only "transport" is allowed):
    the model gets the validation message and can correct itself in the next step.
    """
    from langgraph.prebuilt.tool_node import ToolInvocationError

    if isinstance(exc, ToolInvocationError):
        return f"Error: {exc}"  # already names the tool, the invalid field and asks the model to fix it
    if isinstance(exc, IntegrationError):  # external API down/slow: be honest, never guess
        return f"Error: the external service is currently unavailable ({exc}). Tell the guest; do not guess."
    if isinstance(exc, (ToolInputError, repo.NotFoundError, ValueError)):  # incl. pydantic ValidationError
        return f"Error: {exc}"
    return None
