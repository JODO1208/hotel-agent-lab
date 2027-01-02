"""'Where is my food?' and 'How long does a burger take?' – answered by the app, not by the model (Version 17).

Learning note: with the right time in the order dialog, the model still said "usually about 30 minutes" when somebody only asked. The kitchen knows the
answer, so nobody has to formulate it: rules recognise the question, `kitchen.py` calculates, a fixed sentence says it. Whatever is not recognised
still goes to the model, and `invented_minutes` keeps it from making up a delivery time.
"""

import re
import sqlite3
from contextlib import closing

from app.agent.router import looks_multi_part
from app.db.connection import connect
from app.hotel import kitchen
from app.hotel import repository as repo
from app.hotel.guest_service import room_service_hours

MAX_CHARS = 140
_I = re.IGNORECASE
_FOOD = (r"essen|bestellung|bestellt\w*|mahlzeit|abendessen|mittagessen|frühstück|room ?service|food|order(?:ed)?|meal|dinner|lunch|breakfast|commande|commandé|repas|dîner|déjeuner|plat|"
         r"pedido|pedí|comida|cena|desayuno|servicio de habitaciones|ordine|ordinato|cibo|cena|pranzo|colazione|servizio in camera")
_HOW_LONG = r"wie lange|wie viel(?:e)? (?:zeit|minuten)|dauert|how long|how much longer|how many minutes|combien de temps|cu[aá]nto (?:tiempo|tarda|falta|se demora)|quanto (?:tempo|manca|ci vuole|ci mette)"
_WHEN = (r"wann (?:kommt|wird|ist|kriege|bekomme)|wo (?:bleibt|ist|steckt)|when (?:will|does|is|do)|where(?:'s| is| are)|quand (?:arrive|est|sera|vais)|o[uù] (?:est|en est)|"
         r"cu[aá]ndo (?:llega|viene|est[aá]|estar[aá])|d[oó]nde est[aá]|quando (?:arriva|sar[aà]|viene)|dov(?:'|’)?\s?[eè]")
_ON_ITS_WAY = r"unterwegs|on (?:its|the) way|en route|en chemin|en camino|in arrivo|(?:schon|bald) fertig|ready (?:yet|soon)|almost ready|bientôt prête?|casi listo|quasi pronto"
_MY = r"\b(?:mein\w*|unser\w*|my|our|ma|mon|mes|notre|mi|mis|nuestr\w+|mio|mia|nostr\w+|il|la)\b"
_STILL = r"^\W*(?:und )?(?:wie lange (?:dauert (?:es|das) )?(?:denn )?noch|how much longer|quanto manca(?: ancora)?|combien de temps encore|cu[aá]nto falta(?: todav[ií]a)?)\W*$"
_TO_ORDER = r"bestell|order|command|pid[oe]|pedir|ordin|liefer|deliver|livr|entreg|consegn|room ?service|servicio de habitaciones|servizio in camera"
# another day, or something else that takes time
_OTHER = re.compile(r"\bmorgen\b|übermorgen|tomorrow|demain|mañana|domani|handt[uü]ch|towel|serviette|toalla|asciugaman|techniker|technician|taxi|massage|masaje|massaggio|restaurant|ristorante|"
                    r"buffet|geöffnet|open|ouvert|abiert|apert|zimmer fertig|check.?(?:in|out)|stornier|cancel|annul|falsch|wrong|kalt|cold|froid|fr[ií]o|fredd", _I)
_QUESTION = re.compile(rf"\?|{_HOW_LONG}|{_WHEN}|{_ON_ITS_WAY}", _I)

TEXT = {  # (being prepared, still queueing, late)
    "de": ("Ihre Bestellung ({}) ist gerade in der Küche. Sie ist in etwa {} Minuten bei Ihnen.", "Ihre Bestellung ({}) ist bei der Küche eingegangen und bald an der Reihe. Sie ist in etwa {} Minuten bei Ihnen.",
           "Es tut mir leid, es dauert länger als versprochen. "),
    "en": ("Your order ({}) is being prepared right now. It will be with you in about {} minutes.", "Your order ({}) has reached the kitchen and its turn is coming up. It will be with you in about {} minutes.",
           "I am sorry, it is taking longer than promised. "),
    "fr": ("Votre commande ({}) est en préparation. Elle sera chez vous dans environ {} minutes.", "Votre commande ({}) est bien arrivée en cuisine et sera bientôt préparée. Elle sera chez vous dans environ {} minutes.",
           "Je suis désolé, cela prend plus de temps que promis. "),
    "es": ("Su pedido ({}) se está preparando. Lo tendrá en unos {} minutos.", "Su pedido ({}) ya está en la cocina y pronto será su turno. Lo tendrá en unos {} minutos.", "Lo siento, está tardando más de lo prometido. "),
    "it": ("Il suo ordine ({}) è in preparazione. Arriverà tra circa {} minuti.", "Il suo ordine ({}) è arrivato in cucina e presto sarà il suo turno. Arriverà tra circa {} minuti.",
           "Mi dispiace, ci vuole più tempo del previsto. "),
}


def asks_where_it_is(text: str, dishes: str = "") -> bool:
    """About an order that exists. Only meant for a guest who has one. `dishes`: what they ordered, so that "the sandwich" counts as well."""
    if len(text) > MAX_CHARS or _OTHER.search(text):
        return False
    if re.search(_STILL, text, _I):
        return True
    if re.search(_TO_ORDER, text, _I) and re.search(r"\b(?:wenn|falls|if|si|se)\b", text, _I):
        return False  # "if I order now"
    named = set(re.findall(r"\w{4,}", dishes.casefold())) & set(re.findall(r"\w{4,}", text.casefold()))
    if not re.search(rf"(?:{_WHEN}|{_HOW_LONG}|{_ON_ITS_WAY})", text, _I):
        return False
    return bool(named) or bool(re.search(rf"\b(?:{_FOOD})\b", text, _I) and re.search(_MY, text, _I))


def asks_how_long(text: str) -> bool:
    """Before ordering: how long would it take?"""
    return (len(text) <= MAX_CHARS and not _OTHER.search(text) and not looks_multi_part(text) and bool(re.search(_HOW_LONG, text, _I))
            and bool(re.search(_TO_ORDER, text, _I)))


def reply(db_path: str, room: str, text: str, language: str) -> str | None:
    """The finished answer, or None: then the normal way takes over."""
    if not _QUESTION.search(text):
        return None
    with closing(connect(db_path)) as conn:
        if said := _my_order(conn, room, text, language):
            return said
        if asks_how_long(text) and room_service_hours(conn)[1] and (wait := _for_dish(conn, text)):
            return kitchen.TEXT[language][0].format(*wait) + "."
    return None


def _my_order(conn: sqlite3.Connection, room: str, text: str, language: str) -> str | None:
    if len(text) > MAX_CHARS or _OTHER.search(text):
        return None
    booking = repo.get_current_booking_for_room(conn, room)
    if booking is None:
        return None
    waiting = [o for o in repo.list_room_service_orders(conn, booking.id) if o.status in ("placed", "preparing")]
    if len(waiting) != 1 or waiting[0].minutes_left is None:  # two orders: the model looks them up
        return None
    if re.search(_STILL, text, _I) and any(r.status in ("open", "in_progress") for r in repo.list_service_requests(conn, booking_id=booking.id)):
        return None  # "how much longer?" could mean the technician
    order = waiting[0]
    if not asks_where_it_is(text, " ".join(f"{x.name_de} {x.name_en}" for x in order.lines)):
        return None
    names = ", ".join(x.name_de if language == "de" else x.name_en for x in order.lines)
    preparing, queueing, late = TEXT[language]
    return (late if order.late else "") + (preparing if order.status == "preparing" else queueing).format(names, kitchen.rounded(order.minutes_left))


def note(db_path: str) -> str:
    """For the model's instructions: free questions ("will I have it within half an hour?") need the time as well."""
    with closing(connect(db_path)) as conn:
        wait = kitchen.wait_now(conn) if room_service_hours(conn)[1] else None
    return (f"\nRoom service delivery takes about {wait[0]} to {wait[1]} minutes right now (main course; drinks are faster). Say so if the guest asks about time or is in a "
            "hurry. Never name another delivery time.") if wait else ""


def _for_dish(conn: sqlite3.Connection, text: str) -> tuple[int, int] | None:
    """For the dish the guest names, otherwise for a main course."""
    words = {w for w in re.findall(r"\w{4,}", text.casefold())}
    for item in repo.search_menu(conn, room_service_only=True):
        if words & set(re.findall(r"\w{4,}", f"{item.name_de} {item.name_en}".casefold())) - {"room", "service"}:
            minutes = kitchen.estimate(conn, [(item.category, 1)])
            return kitchen.as_range(minutes * kitchen.pace(conn)) if minutes is not None else None
    return kitchen.wait_now(conn)


# --- Guard: no invented delivery time --------------------------------------------------------------------------------

_MINUTES = re.compile(r"(\d{1,3})(?:\s*(?:-|–|bis|to|à|a|y|e|und|and|et)\s*(\d{1,3}))?\s*(?:min\b|minut)", _I)
_DELIVERY = re.compile(rf"liefer|bestell|deliver|order|livr|command|entreg|pedido|consegn|ordin|room ?service|zimmer-?service|servicio de habitaciones|servizio in camera|{_FOOD}", _I)


def invented_minutes(answer: str, sources: list[str]) -> list[str]:
    """Delivery times in minutes that stand in no tool result and that nobody mentioned."""
    known = set(re.findall(r"(?<![\d:.,])\d{1,3}(?![\d:]|[.,]\d)", " ".join(sources)))  # "06:30" proves no 30 minutes
    return sorted({n for s in re.split(r"(?<=[.!?])\s+", answer) if _DELIVERY.search(s) for m in _MINUTES.finditer(s) for n in m.groups() if n and n not in known}, key=int)
