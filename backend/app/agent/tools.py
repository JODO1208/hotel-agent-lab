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
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Literal

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel

from app.agent.context import GuestContext
from app.db.connection import connect
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate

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

    return json.dumps(convert(data), ensure_ascii=False)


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
         "max_guests": r.room_type.max_guests, "price_per_night": r.room_type.base_price,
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
    data["early_check_in"] = early or "not applicable – the guest is already checked in"
    data["room_type_name"] = room_type.name_en
    data["amenities"] = room_type.amenities
    data["regular_check_in_time"] = hotel.check_in_from
    data["regular_check_out_time"] = hotel.check_out_until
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
        return _json(repo.quote_late_checkout(conn, booking, requested_time))


@tool(parse_docstring=True)
def search_menu(
    runtime: Runtime,
    query: str | None = None,
    category: Literal["breakfast", "starter", "main", "dessert", "snack", "drink"] | None = None,
    room_service_only: bool = False,
    exclude_allergens: list[str] | None = None,
    vegetarian: bool = False,
    vegan: bool = False,
) -> str:
    """Search the restaurant and room-service menu with prices, allergens and dietary tags.

    Args:
        query: Free text to search in dish names and descriptions, e.g. "burger" or "Suppe".
        category: Menu category.
        room_service_only: Only dishes that can be ordered to the room.
        exclude_allergens: Allergens to avoid, e.g. ["gluten", "milk", "nuts", "eggs", "fish", "soy"].
        vegetarian: Only vegetarian dishes.
        vegan: Only vegan dishes.
    """
    tags = (["vegan"] if vegan else [])
    with _db(runtime) as conn:
        items = repo.search_menu(conn, query, category, room_service_only, exclude_allergens, tags or None)
    if vegetarian and not vegan:
        items = [i for i in items if {"vegetarian", "vegan"} & set(i.tags)]
    return _json([
        {"id": i.id, "category": i.category, "name_de": i.name_de, "name_en": i.name_en,
         "description_en": i.description_en, "price": i.price, "allergens": i.allergens,
         "tags": i.tags, "room_service": i.room_service}
        for i in items
    ])


@tool(parse_docstring=True)
def get_restaurant_specials(runtime: Runtime, day: str | None = None) -> str:
    """Get the daily special of Restaurant Lene (e.g. "What's for dinner tonight?").

    Args:
        day: Date YYYY-MM-DD; defaults to today.
    """
    target = _parse_date(day, "day") if day else runtime.context.today
    with _db(runtime) as conn:
        return _json({"date": target.isoformat(), "specials": repo.get_daily_specials(conn, target)})


@tool(parse_docstring=True)
def create_service_request(
    department: Literal["housekeeping", "maintenance", "front_desk"],
    category: str,
    description: str,
    priority: Literal["low", "normal", "high", "urgent"],
    runtime: Runtime,
) -> str:
    """Create a service request for the guest's room, e.g. extra towels or pillows, cleaning
    (housekeeping), a broken air conditioner, light, TV or Wi-Fi (maintenance), or anything
    the front desk staff must handle personally (front_desk).

    Args:
        department: Responsible department.
        category: Short keyword, e.g. "towels", "pillows", "cleaning", "air_conditioning", "tv", "wifi", "complaint".
        description: What exactly is needed or broken, including quantities and details from the guest.
        priority: "urgent" ONLY for danger to people or property (fire, smoke, flooding, injury, gas smell).
            "high" if the room is hard to use (broken air conditioning or heating, no hot water, no light,
            toilet broken). "normal" for typical wishes (towels, pillows, TV, Wi-Fi). "low" if it can wait.
    """
    room = _require_room(runtime)
    with _db(runtime) as conn:
        booking = repo.get_current_booking_for_room(conn, room)
        created = repo.create_service_request(conn, ServiceRequestCreate(
            room_number=room, department=department, category=category, description=description,
            priority=priority, booking_id=booking.id if booking else None,
        ))
    return _json({"created": created, "simulated": True})


@tool(parse_docstring=True)
def get_my_service_requests(runtime: Runtime) -> str:
    """List the service requests of the guest's room with their current status."""
    room = _require_room(runtime)
    with _db(runtime) as conn:
        return _json(repo.list_service_requests(conn, room_number=room))


@tool(parse_docstring=True)
def recommend_local_places(
    runtime: Runtime,
    category: Literal["restaurant", "sight", "museum", "park", "bar", "shopping"] | None = None,
    cuisine: str | None = None,
) -> str:
    """Recommend places near the hotel (restaurants, sights, museums, parks, shopping), sorted by distance.

    Args:
        category: Kind of place.
        cuisine: For restaurants, e.g. "italian", "german", "indian", "japanese", "vegan".
    """
    with _db(runtime) as conn:
        return _json(repo.list_local_places(conn, category, cuisine.lower() if cuisine else None))


@tool(parse_docstring=True)
def list_concierge_offers(
    runtime: Runtime,
    category: Literal["transport", "tour", "activity", "wellness"] | None = None,
) -> str:
    """List bookable concierge services: airport/station transfers, taxi, e-bikes, tours, activities, massages.

    Args:
        category: Kind of offer.
    """
    with _db(runtime) as conn:
        return _json(repo.list_concierge_offers(conn, category))


@tool(parse_docstring=True)
def search_hotel_knowledge(query: str, runtime: Runtime) -> str:
    """Search the hotel's knowledge base (FAQ, house rules, check-in/out rules, breakfast, spa, parking,
    pets, room amenities, Wi-Fi/technology, area recommendations). Use it for any question about hotel
    rules, services or how something works. Answer only from the returned passages and mention the source.

    Args:
        query: The guest's question as a short, self-contained search query (any language).
    """
    kb = runtime.context.knowledge
    if kb is None or not kb.ready:
        raise ToolInputError("The knowledge base is currently unavailable.")
    try:
        result = kb.search(query, k=runtime.context.rag_top_k, min_score=runtime.context.rag_min_score)
    except Exception as exc:  # embedding model down etc. – let the agent react instead of crashing
        raise ToolInputError("The knowledge search is temporarily unavailable.") from exc
    if not result.results:
        return _json({"results": [], "note": "No relevant passage found. Do not guess – say you don't know."})
    return _json({"results": [
        {"source": r.source, "section": r.section, "score": r.score, "text": r.content} for r in result.results
    ]})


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
]


def tool_error_message(exc: Exception, _request=None) -> str | None:
    """Turn expected tool errors into a message the model can react to (instead of crashing the run).

    Includes invalid arguments from the model (e.g. category="taxi" where only "transport" is allowed):
    the model gets the validation message and can correct itself in the next step.
    """
    from langgraph.prebuilt.tool_node import ToolInvocationError

    if isinstance(exc, ToolInvocationError):
        return f"Error: {exc}"  # already names the tool, the invalid field and asks the model to fix it
    if isinstance(exc, (ToolInputError, repo.NotFoundError, ValueError)):  # incl. pydantic ValidationError
        return f"Error: {exc}"
    return None
