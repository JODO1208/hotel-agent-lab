"""Pydantic models for the simulated hotel.

These models are the contract between the database, the REST API and – from
the next step on – the agent's tools. When an LLM calls a tool, its output is
one of these models serialised to JSON, so the shapes here are exactly what
the model gets to "see".
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Department = Literal["housekeeping", "maintenance", "room_service", "concierge", "front_desk"]
Priority = Literal["low", "normal", "high", "urgent"]


class HotelInfo(BaseModel):
    name: str
    tagline: str
    address: str
    city: str
    phone: str
    email: str
    check_in_from: str
    check_out_until: str
    currency: str


class Policy(BaseModel):
    key: str
    value: str
    description: str


class RoomType(BaseModel):
    code: str
    name_de: str
    name_en: str
    description_de: str
    description_en: str
    size_sqm: int
    max_guests: int
    base_price: float
    amenities: list[str]


class Room(BaseModel):
    number: str
    floor: int
    room_type_code: str
    view: str
    status: Literal["in_service", "out_of_service"]
    cleaning_status: Literal["clean", "dirty", "in_progress", "inspected"]


class AvailabilityResult(BaseModel):
    room_type: RoomType
    available_rooms: int
    nights: int
    total_price: float
    price_per_night: float  # average over the stay (Version 12: prices can differ per night)
    nightly: list[float] = []


class Guest(BaseModel):
    id: int
    first_name: str
    last_name: str
    email: str
    language: Literal["de", "en"]
    loyalty_tier: Literal["none", "silver", "gold"]


class Booking(BaseModel):
    id: int
    confirmation_code: str
    guest: Guest
    room_number: str
    room_type_code: str
    check_in: date
    check_out: date
    nights: int
    adults: int
    children: int
    status: Literal["confirmed", "checked_in", "checked_out", "cancelled"]
    rate_per_night: float
    breakfast_included: bool
    late_checkout_until: str | None
    notes: str | None


class LateCheckoutQuote(BaseModel):
    """Result of checking a late check-out wish. Nothing is changed – this only prepares the decision."""

    confirmation_code: str
    check_out_date: date
    regular_check_out: str
    requested_time: str
    possible: bool
    latest_possible: str
    fee: float
    reason: str


class OrderLine(BaseModel):
    menu_item_id: int = Field(ge=1)
    quantity: int = Field(ge=1, le=10)


class QuotedLine(BaseModel):
    menu_item_id: int
    name_de: str
    name_en: str
    quantity: int
    unit_price: float
    line_total: float
    allergens: list[str]


class RoomServiceQuote(BaseModel):
    lines: list[QuotedLine]
    total: float


class RoomServiceOrder(BaseModel):
    id: int
    room_number: str
    status: str
    special_requests: str | None
    total: float
    created_at: str
    lines: list[QuotedLine]
    wait_minutes: tuple[int, int] | None = None  # Version 17: told when the order was placed or changed
    minutes_left: int | None = None  # still open: expected right now
    late: bool = False  # will miss the promise


class ExtensionQuote(BaseModel):
    confirmation_code: str
    room_number: str
    current_check_out: date
    new_check_out: date
    extra_nights: int
    rate_per_night: float
    total: float
    possible: bool
    reason: str


class BookingChange(BaseModel):
    id: int
    booking_id: int
    change: str
    details: dict
    amount: float
    created_at: str


PreferenceCategory = Literal["language", "diet", "allergy", "room", "service"]


class GuestPreference(BaseModel):
    id: int
    guest_id: int
    category: PreferenceCategory
    value: str
    reason: str
    consent_at: str


class Facility(BaseModel):
    code: str
    name: str
    category: str
    location: str
    opening_hours: dict[str, str]
    description_de: str
    description_en: str


class MenuItem(BaseModel):
    id: int
    category: str
    name_de: str
    name_en: str
    description_de: str
    description_en: str
    price: float
    allergens: list[str]
    tags: list[str]
    restaurant: bool
    room_service: bool


class DailySpecial(BaseModel):
    date: date
    meal: Literal["lunch", "dinner"]
    name_de: str
    name_en: str
    description_de: str
    description_en: str
    price: float
    allergens: list[str]


class ServiceRequest(BaseModel):
    id: int
    booking_id: int | None
    room_number: str
    department: Department
    category: str
    description: str
    priority: Priority
    status: Literal["open", "in_progress", "done", "cancelled"]
    created_at: str
    updated_at: str
    # Version 6.1: guest-safe progress info. Internal notes (resolution_note, questions) are deliberately absent.
    assigned_to: str | None = None  # first name of the staff member working on it
    completed_at: str | None = None
    can_cancel: bool = False  # Version 13: nobody has started yet, and it is the guest's own request
    can_reopen: bool = False  # "the problem is still there", for a day after it was finished
    reopened: int = 0  # how often the guest said "the problem is still there"


class ServiceRequestCreate(BaseModel):
    room_number: str
    department: Department
    category: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1, max_length=500)
    priority: Priority = "normal"
    booking_id: int | None = None
    people_needed: int = Field(default=1, ge=1, le=3)  # decided by the agent; urgent means at least 2
    source_message: str | None = Field(default=None, max_length=2000)  # the guest's message that led to it


class ConciergeOffer(BaseModel):
    id: int
    category: str
    name_de: str
    name_en: str
    description_de: str
    description_en: str
    price: float | None
    duration_minutes: int | None


class LocalPlace(BaseModel):
    id: int
    name: str
    category: str
    cuisine: str | None
    price_level: int | None
    distance_km: float
    description_de: str
    description_en: str
