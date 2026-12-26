"""Version 12: no invented addresses.

Asked for a café, the model recommended the "Café am Fluss" – a place that does not exist: the list knew no cafés, the tool refused the
unknown category, and the model filled the gap itself. Two answers to that: the tool now says what is missing and what there is instead,
and this check looks up every named café, restaurant or museum in everything the hotel knows.
"""

import re
from pathlib import Path

from app.db.connection import connect

_KIND = (r"caf[eé]|kaffeehaus|restaurants?|ristorante|restaurante|bistro|brasserie|trattoria|osteria|pizzeria|taverna|gasthaus|gasthof|wirtshaus|"
         r"konditorei|bäckerei|pâtisserie|pasticceria|bar|pub|bakery|museum|musée|museo|galerie|gallery")
# without "in/im": "Restaurants in der Nähe" describes where, it is no name
_LINK = r"am|an|der|zum|zur|zu|den|dem|the|at|on|of|de|del|du|des|la|le|les|el|al|il|lo|da|di|della|dello|dei"
# "Café am Fluss", "Trattoria Fiume", "Museum of Glass"
_KINDS = "|".join(f"[{w[0].upper()}{w[0]}]{w[1:]}" for w in _KIND.split("|"))
_NAME = re.compile(rf"\b(?:{_KINDS})\s+(?P<link>(?:(?:{_LINK})\s+){{0,2}})(?P<name>[A-ZÄÖÜÉ][\w'’-]+(?:\s+[A-ZÄÖÜÉ][\w'’-]+)?)")


def _world(db_path: Path, knowledge) -> str:
    """Everything the hotel itself says: its documents, the places nearby, menu and offers."""
    parts = []
    for folder in (getattr(knowledge, "docs_dir", None), getattr(knowledge, "extra_dir", None)):
        if folder and Path(folder).is_dir():
            parts += [p.read_text(encoding="utf-8") for p in sorted(Path(folder).glob("*.md"))]
    with connect(db_path) as conn:
        for table in ("local_places", "facilities", "concierge_offers", "menu_items"):
            parts += [" ".join(str(v) for v in tuple(row) if isinstance(v, str)) for row in conn.execute(f"SELECT * FROM {table}")]
    return "\n".join(parts)


def names(answer: str) -> list[tuple[str, bool, str]]:
    """(as written, is it only a name together with its kind?, the name without the kind)"""
    text = re.sub(r"[_„“”\"«»]", "", answer).replace("**", " | ")  # "im Restaurant **Kürbis-Gnocchi**": the dish is no restaurant
    return [(m.group(0), bool(m["link"]), m["name"]) for m in _NAME.finditer(text)]


def invented_places(answer: str, said: list[str], db_path: Path, knowledge) -> list[str]:
    """Named places that neither the hotel nor the guest ever mentioned."""
    found = names(answer)
    if not found:
        return []
    known = "\n".join([_world(db_path, knowledge), *said]).lower()
    # "Restaurant Kaito" is fine when the list says "Kaito"; "Café am Fluss" is not, only because there is a "Museum am Fluss"
    return list(dict.fromkeys(whole for whole, linked, name in found
                              if not re.search(rf"\b{re.escape((whole if linked else name.split()[0]).lower())}", known)))
