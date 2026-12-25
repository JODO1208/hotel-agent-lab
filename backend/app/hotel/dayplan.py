"""Day planner (Version 11): weather + time + saved preferences + own appointments → a plan for one day.

Learning notes
- Planning is a scheduling problem, and code is good at those: opening hours, walking time and "not in the past" are
  hard rules. A language model that writes the whole plan itself sooner or later sends a guest to a museum on a
  Monday. So code builds the plan, and the agent only presents it (tool `plan_my_day`).
- The same function serves the page in the guest app and the agent. Both show the same plan.
- `variant` rotates through the candidates: "suggest something else" needs no randomness and stays reproducible.
"""

import sqlite3
from datetime import date, datetime, time, timedelta

from app.hotel import appointments, clock
from app.hotel import repository as repo

# Position on the drawn town map (0–100 each), hours, how long people stay. All fictional like the places themselves.
PLACES: dict[str, dict] = {
    "Altenbrücker Dom": {"x": 33, "y": 27, "indoor": True, "minutes": 60, "open": ("09:00", "18:00")},
    "Museum am Fluss": {"x": 66, "y": 36, "indoor": True, "minutes": 90, "open": ("10:00", "18:00"), "closed": [0]},
    "Lenepark": {"x": 81, "y": 63, "indoor": False, "minutes": 75, "open": ("06:00", "22:00")},
    "Markthalle Altenbrück": {"x": 19, "y": 41, "indoor": True, "minutes": 60, "open": ("08:00", "18:00"), "closed": [6]},
    "Trattoria Fiume": {"x": 70, "y": 73, "minutes": 90},
    "Osteria Ponte Vecchio": {"x": 11, "y": 66, "minutes": 105},
    "Zum Goldenen Anker": {"x": 41, "y": 72, "minutes": 90},
    "Saffron Lane": {"x": 17, "y": 21, "minutes": 90},
    "Kaito": {"x": 85, "y": 25, "minutes": 90},
    "Grünkern": {"x": 52, "y": 19, "minutes": 75},
}
HOTEL_POSITION = {"x": 52, "y": 52}
WALK_KMH = 4.5
_MEAT_FREE = ("vegan", "vegetar", "végétar")


def _t(value: str) -> time:
    return time.fromisoformat(value)


def _walk(km: float) -> int:
    return max(3, round(km / WALK_KMH * 60))


def map_places(conn: sqlite3.Connection) -> list[dict]:
    return [{**p.model_dump(), "x": pos["x"], "y": pos["y"], "walk_minutes": _walk(p.distance_km)}
            for p in repo.list_local_places(conn) if (pos := PLACES.get(p.name))]


def build(conn: sqlite3.Connection, day: date, forecast, room_number: str | None = None, variant: int = 0) -> dict:
    """`forecast`: the day's entry of the weather service or None. Every item: start, end, kind, place/facility key."""
    booking = repo.get_current_booking_for_room(conn, room_number) if room_number else None
    prefs = repo.list_preferences(conn, booking.guest.id) if booking else []
    diet = " ".join(p.value.lower() for p in prefs if p.category in ("diet", "allergy"))
    now = clock.now(conn)
    first = datetime.combine(day, time(8))
    if day == now.date():
        first = max(first, now + timedelta(minutes=20))
    rain = bool(forecast and (forecast.precipitation_probability or 0) >= 50)
    places = {p.name: p for p in repo.list_local_places(conn)}
    fixed = [a for a in (appointments.for_booking(conn, booking.id) if booking else []) if a["day"] == day.isoformat()]
    busy = []
    for a in fixed:
        start = datetime.combine(day, _t(a["time"]))
        busy.append((start, start + timedelta(minutes=90 if a["kind"] == "table" else 60), a))

    items: list[dict] = []
    used: set[str] = set()

    def clash(start: datetime, end: datetime) -> bool:
        return any(start < b_end and end > b_start for b_start, b_end, _ in busy)

    def add(start: datetime, minutes: int, **data) -> bool:
        end = start + timedelta(minutes=minutes)
        if start < first or clash(start, end):
            return False
        items.append({"start": f"{start:%H:%M}", "end": f"{end:%H:%M}", **data})
        busy.append((start, end, None))
        return True

    def visit(slot: str) -> None:
        start = datetime.combine(day, _t(slot))
        options = []
        for name, info in PLACES.items():
            if "open" not in info or name in used or name not in places or day.weekday() in info.get("closed", []):
                continue
            end = start + timedelta(minutes=info["minutes"])
            if start.time() < _t(info["open"][0]) or end.time() > _t(info["open"][1]):
                continue
            # rain: indoor first · dry: outdoor first · then the shorter way
            options.append((info["indoor"] is not rain, places[name].distance_km, name))
        options.sort()
        if options:
            name = options[variant % len(options)][2]
            if add(start, PLACES[name]["minutes"], kind="visit", place=name, walk_minutes=_walk(places[name].distance_km)):
                used.add(name)

    leaving = booking if booking and booking.check_out == day else None
    if leaving:  # around check-out nothing else; afterwards one visit and lunch, then the guest travels on
        until = leaving.late_checkout_until or repo.get_hotel_info(conn).check_out_until
        at = datetime.combine(day, _t(until))
        if at >= first:
            busy.append((at - timedelta(minutes=45), at + timedelta(minutes=15), None))
            items.append({"start": until, "end": until, "kind": "check_out", "facility": "FRONT_DESK", "fixed": True})
    weekend = day.weekday() >= 5
    add(datetime.combine(day, _t("08:30" if weekend else "08:00")), 60, kind="breakfast", facility="RESTAURANT")
    visit("11:30" if leaving else "10:00")
    add(datetime.combine(day, time(13 if leaving else 12, 15 if leaving else 30)), 60, kind="lunch", facility="RESTAURANT")
    if not leaving:
        visit("14:30")
        add(datetime.combine(day, time(16, 30)), 90, kind="spa", facility="SPA")
    has_table = any(a["kind"] == "table" and a["time"] >= "17:00" for a in fixed)
    if not has_table and not leaving:
        restaurants = [p for p in places.values() if p.category == "restaurant" and p.name in PLACES]
        if any(w in diet for w in _MEAT_FREE):
            restaurants = [p for p in restaurants if p.cuisine in ("vegan", "indian")] or restaurants
        if rain:
            restaurants = [p for p in restaurants if p.distance_km <= 1.0] or restaurants
        if restaurants:
            pick = restaurants[variant % len(restaurants)]
            add(datetime.combine(day, time(19)), PLACES[pick.name]["minutes"], kind="dinner", place=pick.name,
                walk_minutes=_walk(pick.distance_km))
    if not leaving:
        add(datetime.combine(day, time(21, 30)), 60, kind="bar", facility="BAR")
    for a in fixed:
        start = datetime.combine(day, _t(a["time"]))
        items.append({"start": a["time"], "end": f"{start + timedelta(minutes=90 if a['kind'] == 'table' else 60):%H:%M}",
                      "kind": f"appointment_{a['kind']}", "facility": "RESTAURANT" if a["kind"] == "table" else "SPA",
                      "people": a["people"], "fixed": True})
    items.sort(key=lambda i: (i["start"], i["end"]))
    return {"day": day, "rain": rain, "weather": forecast.model_dump(mode="json") if forecast else None,
            "considered": sorted({p.value for p in prefs if p.category in ("diet", "allergy")}), "items": items}
