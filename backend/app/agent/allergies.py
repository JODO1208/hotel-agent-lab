"""What a guest must not eat is decided in code (Version 15).

Learning note – the evaluation found it: "I have a nut allergy. Which desserts can I order?" The model saw `"allergens": [… "nuts"]` next to the apple
strudel and recommended it all the same, once in a few runs. "Mostly right" is not good enough here. So the menu is filtered before the model
reads it: what it does not see it cannot recommend. Only a dish the guest asks for by name is still mentioned – as a warning.
"""

import json
import re

from langchain_core.messages import HumanMessage

from app.db.connection import connect
from app.hotel import repository as repo

_I = re.IGNORECASE
_SPEAKS = re.compile(r"all?[eé]rg|unverträg|intoleran|intoller|zöliak|c(o)?eliac|cœliaque|celíac|celiac|vertrag\w* (\w+ )?kein|\b(can(no|')t|must not|not allowed to) (eat|have)\b|ne (peux|dois) pas manger|no puedo (comer|tomar)|non posso mangiare", _I)
_DENIES = re.compile(r"\b(keine|no|not|pas d'|sin|non ho|nessuna|aucune|ninguna)\s?(\w+[- ]?){0,2}(all?[eé]rg|unverträg|intoleran|intoller)", _I)
_WORDS = {
    "nuts": r"nuss|nüsse|\bnuts?\b|mandel|almond|\bnoix\b|noisette|arachide|frutos secos|nue(z|ces)|frutta secca|noci|nocciol|cacahu|erdnuss|peanut",
    "gluten": r"gluten|weizen|wheat|\bblé\b|trigo|frumento|grano\b|zöliak|c(o)?eliac|cœliaque|celíac|celiac", "milk": r"milch|la(k|c)to|\bmilk\b|dairy|\blait\b|leche|lácte|latte\b|latticin|la(tt)osio",
    "eggs": r"\beier?\b|\bei[- ]?allerg|hühnerei|\beggs?\b|œufs?|\bhuevos?\b|\buov[ao]\b", "fish": r"\bfisch|\bfish\b|poisson|pescado|\bpesce\b", "soy": r"\bsoja|\bsoya\b|\bsoia\b|\bsoy\b(?! (cel|al[ée]rg|intoler|veg|una?\b|muy|el|la))", "sesame": r"sesam|sésame|sésamo",
    "crustaceans": r"krebstier|schalentier|garnele|meeresfr|shellfish|crustace|shrimp|prawn|crustacé|crevette|fruits de mer|marisco|gamba|crostace|gamber", "mustard": r"\bsenf|mustard|moutarde|mostaza|senape",
    "celery": r"sellerie|celery|céleri|apio\b|sedano", "sulphites": r"sulfit|sulphit|solfit"}
_PATTERNS = {k: re.compile(v, _I) for k, v in _WORDS.items()}


def stated(texts: list[str]) -> set[str]:
    """The allergens a guest named together with a word like "allergic"."""
    return {name for t in texts if _SPEAKS.search(t) and not _DENIES.search(t) for name, p in _PATTERNS.items() if p.search(t)}


def _asked_for(dish: dict, text: str) -> bool:
    words = set(re.findall(r"\w{5,}", text.lower()))
    return bool(words & set(re.findall(r"\w{5,}", f"{dish.get('name_de', '')} {dish.get('name_en', '')}".lower())))


def safe_menu(content: str, avoid: set[str], text: str) -> str:
    """The result of search_menu or get_restaurant_specials without the dishes this guest must not eat."""
    try:
        data = json.loads(content)
    except ValueError:
        return content

    def split(dishes: list[dict]) -> tuple[list[dict], list[dict]]:
        bad = [d for d in dishes if avoid & set(d.get("allergens") or [])]
        return [d for d in dishes if d not in bad], bad

    note = f"Dishes containing {', '.join(sorted(avoid))} are left out: the guest must not eat them."
    if isinstance(data, list):
        good, bad = split(data)
        warn = [f"{d.get('name_en')} / {d.get('name_de')} contains {', '.join(sorted(avoid & set(d['allergens'])))}: NOT for this guest" for d in bad if _asked_for(d, text)]
        return json.dumps({"results": good, "note": note, **({"warning": warn} if warn else {})}, ensure_ascii=False) if bad else content
    if isinstance(data, dict):
        for key in ("available", "specials"):
            if isinstance(data.get(key), list):
                data[key], bad = split(data[key])
                if bad:
                    data["allergy_note"] = note + (" There is a daily special, but it is NOT for this guest." if key == "specials" else "")
        return json.dumps(data, ensure_ascii=False)
    return content


def for_guest(content: str, runtime) -> str:
    """Called by the menu tools themselves, so the trace shows exactly what the model saw."""
    found = getattr(runtime, "state", None)
    state = found if isinstance(found, dict) else {}
    said = [str(m.content) for m in state.get("messages", []) if isinstance(m, HumanMessage)] or [getattr(runtime.context, "guest_message", None) or ""]
    avoid = stated(said) | _remembered(runtime.context)
    return safe_menu(content, avoid, said[-1]) if avoid else content


def _remembered(ctx) -> set[str]:
    """Allergies the guest agreed to have saved."""
    if not ctx.room_number:
        return set()
    conn = connect(ctx.db_path)
    try:
        booking = repo.get_current_booking_for_room(conn, ctx.room_number)
        saved = [p.value for p in repo.list_preferences(conn, booking.guest.id) if p.category == "allergy"] if booking else []
    finally:
        conn.close()
    return {name for value in saved for name, p in _PATTERNS.items() if p.search(value) and not _DENIES.search(value)}
