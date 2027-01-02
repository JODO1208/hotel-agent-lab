"""What the model gets to see of the menu when a guest must not eat something (Version 15, recognition since Version 16 in app/hotel/allergies.py).

Learning note – the evaluation found it: "I have a nut allergy. Which desserts can I order?" The model saw `"allergens": [… "nuts"]` next to the apple
strudel and recommended it all the same, once in a few runs. "Mostly right" is not good enough here. So the menu is filtered before the model
reads it: what it does not see it cannot recommend. Only a dish the guest asks for by name is still mentioned – as a warning, with its id, because
it may be for somebody else. Ordering it opens a dialog in which the guest has to confirm the warning separately.
"""

import json
import re

from langchain_core.messages import HumanMessage

from app.agent.languages import unchecked_text
from app.db.connection import connect
from app.hotel import allergies
from app.hotel import repository as repo

_LATELY = 3  # "An apple strudel, please." – (warning) – "It is for my wife."


def _asked_for(dish: dict, text: str) -> bool:
    words = set(re.findall(r"\w{5,}", text.lower()))
    return bool(words & set(re.findall(r"\w{5,}", f"{dish.get('name_de', '')} {dish.get('name_en', '')}".lower())))


_NOT_LISTED = "something that our menu does not list"  # also the sign for honest_answer that the menu was read for such a guest
_ADMITS = re.compile(r"nicht (?:\w+ ){0,3}(?:prüfen|garantieren|überprüfen)|(?:cannot|can't|unable to) (?:\w+ ){0,2}(?:check|guarantee|verify)|(?:ne peux|pouvons) pas (?:\w+ ){0,2}(?:vérifier|garantir)|no (?:puedo|podemos) (?:\w+ ){0,2}(?:comprobar|garantizar|verificar)|non (?:posso|possiamo) (?:\w+ ){0,2}(?:verificare|garantire|controllare)", re.I)
_CLAIMS = re.compile(r"\bsicher|\bsafe|geeignet|unbedenklich|suitable|\bsûre?s?\b|convien|adapté|\bsegur[oa]s?\b|\bapt[oa]s?\b|\bsicur[oaei]\b|\badatt[oaie]\b|allerg|enthält kein|(?:doesn't|does not|don't|do not) contain|contient pas|no contiene|non contiene|\bohne\b|\bwithout\b|[- ]free\b|können Sie (?:\w+ )?essen|you can (?:\w+ )?(?:eat|have|enjoy)", re.I)


def honest_answer(answer: str, tool_msgs, language: str | None) -> str | None:
    """Version 16: "The sorbet is safe for your kiwi allergy" – the model said so although the menu does not list kiwis and the tool had told it that.
    A promise like that is replaced, any other answer about the menu gets the honest sentence added. None: nothing to change."""
    read = any(m.status != "error" and _NOT_LISTED in str(m.content) for m in tool_msgs)
    ordered = any(m.name in ("order_room_service", "change_room_service_order") and m.status != "error" for m in tool_msgs)  # the dialog has said it already
    if not answer or not read or ordered:
        return None
    if _CLAIMS.search(_ADMITS.sub(" ", answer)) and not _ADMITS.search(answer):
        return unchecked_text(language)
    return None if _ADMITS.search(answer) else f"{answer}\n\n{unchecked_text(language)}"


def safe_menu(content: str, avoid: set[str] | frozenset[str], text: str, unclear: bool = False, instead: list[dict] | None = None) -> str:
    """The result of search_menu or get_restaurant_specials without the dishes this guest must not eat."""
    try:
        data = json.loads(content)
    except ValueError:
        return content

    def split(dishes: list[dict]) -> tuple[list[dict], list[dict]]:
        bad = [d for d in dishes if avoid & set(d.get("allergens") or [])]
        return [d for d in dishes if d not in bad], bad

    note = f"Dishes containing {', '.join(sorted(avoid))} are left out: the guest must not eat them."
    unknown = ("The guest cannot eat " + _NOT_LISTED + " (it lists only the main allergens). Tell them honestly that you cannot check whether a dish is "
               "safe for them and that they should ask the front desk before ordering. Never say that a dish is safe.") if unclear else None
    if isinstance(data, list):
        good, bad = split(data)
        warn = [{"id": d.get("id"), "name_de": d.get("name_de"), "name_en": d.get("name_en"), "price": d.get("price"), "contains": sorted(avoid & set(d["allergens"]))} for d in bad if _asked_for(d, text)]
        if not bad and not unknown:
            return content
        return json.dumps({"results": good, **({"note": note} if bad else {}), **({"available": instead} if instead and not good else {}), **({"allergy_note": unknown} if unknown else {}), **({"not_for_this_guest": warn, "warning":
                          "Tell the guest clearly which allergen the dish under not_for_this_guest contains, and offer something else. Order it only if the guest has said "
                          "that it is for another person – they then have to confirm the warning in a dialog."} if warn else {})}, ensure_ascii=False)
    if isinstance(data, dict):
        for key in ("available", "specials"):
            if isinstance(data.get(key), list):
                data[key], bad = split(data[key])
                if bad:
                    data["allergy_note"] = note + (" There is a daily special, but it is NOT for this guest." if key == "specials" else "")
        if unknown:
            data["allergy_note"] = " ".join(filter(None, [data.get("allergy_note"), unknown]))
        return json.dumps(data, ensure_ascii=False)
    return content


def _said(runtime) -> list[str]:
    found = getattr(runtime, "state", None)
    state = found if isinstance(found, dict) else {}
    return [str(m.content) for m in state.get("messages", []) if isinstance(m, HumanMessage)] or [getattr(runtime.context, "guest_message", None) or ""]


def known_to(runtime) -> allergies.Known:
    """What the guest said in this conversation or agreed to have saved."""
    if not runtime.context.room_number:
        return allergies.named(_said(runtime))
    conn = connect(runtime.context.db_path)
    try:
        booking = repo.get_current_booking_for_room(conn, runtime.context.room_number)
        return allergies.known(conn, booking.guest.id if booking else None, _said(runtime))
    finally:
        conn.close()


def for_guest(content: str, runtime, also: set[str] | frozenset[str] = frozenset(), query: str | None = None, instead: list[dict] | None = None) -> str:
    """Called by the menu tools themselves, so the trace shows exactly what the model saw. `also`: allergens the model itself wants to leave out. They are
    taken out here and not in the search, because "no hummus found" is not the same as "the hummus contains sesame"."""
    guest = known_to(runtime)
    avoid = guest.avoid | also
    return safe_menu(content, avoid, " ".join([*_said(runtime)[-_LATELY:], query or ""]), guest.unclear, instead) if avoid or guest.unclear else content
