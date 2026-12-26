"""The task the small model learns, and how an answer is judged (Version 11).

Learning notes
- The small model learns ONE narrow job: turn given facts into a short, polite answer in the guest's language. It does
  not learn the facts themselves. Prices change; a model that had memorised them would be confidently wrong next month.
- That is also why the split goes by FACT, not by question: no fact of the test set appears in training. Otherwise the
  test would measure memory.
- Allergens are left out on purpose. The teacher called scrambled eggs on sourdough bread "gluten-free" while the facts
  said otherwise. In the app allergens come from the database, word for word; a language model must not phrase them.
- Judged by code: language, no number that is not in the facts, the number that answers the question, length, no
  Markdown. A judge model would have to be trusted first.
"""

import json
import re
import sqlite3
from pathlib import Path

from app.agent.languages import language_scores

LANGUAGES = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian"}
MAX_WORDS = 70

SYSTEM = """You are the front desk of the hotel Maison Lumen. Answer the guest's question using only the facts below.
- Answer in {language}, formally and warmly, in one to three sentences. No lists, no Markdown, no emojis.
- Never state a number, time or price that is not in the facts.
- If the facts do not answer the question, say so honestly and offer to ask the front desk team."""


def messages(facts: str, question: str, language: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM.format(language=LANGUAGES[language])},
            {"role": "user", "content": f"Facts:\n{facts}\n\nGuest: {question}"}]


def units(conn: sqlite3.Connection, knowledge: Path) -> list[dict]:
    """Every fact of the hotel as a small text of its own: {id, facts}."""
    out = []

    def add(kind: str, key, data: dict) -> None:
        text = "\n".join(f"{k}: {v}" for k, v in data.items() if v not in (None, "", "[]"))
        out.append({"id": f"{kind}:{key}", "facts": text})

    for r in conn.execute("SELECT * FROM menu_items ORDER BY id"):
        add("menu", r["id"], {"dish": f"{r['name_de']} / {r['name_en']}", "description": r["description_en"],
                              "price": f"{r['price']:.2f} EUR"})  # no allergens: see the note at the top
    for r in conn.execute("SELECT * FROM room_types ORDER BY code"):
        add("room", r["code"], {"room": f"{r['name_de']} / {r['name_en']}", "description": r["description_en"],
                                "size": f"{r['size_sqm']} m²", "guests": f"up to {r['max_guests']}", "price per night": f"{r['base_price']:.2f} EUR"})
    for r in conn.execute("SELECT * FROM facilities ORDER BY code"):
        hours = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in json.loads(r["opening_hours"]).items())
        add("facility", r["code"], {"place in the hotel": r["name"], "where": r["location"], "opening hours": hours, "description": r["description_en"]})
    for r in conn.execute("SELECT * FROM local_places ORDER BY id"):
        add("place", r["id"], {"place in town": r["name"], "kind": r["category"], "distance": f"{r['distance_km']} km", "description": r["description_en"]})
    for r in conn.execute("SELECT * FROM concierge_offers ORDER BY id"):
        d = dict(r)
        add("offer", r["id"], {"offer": d.get("title_en") or d.get("name_en"), "description": d.get("description_en"),
                               "price": f"{d['price']:.2f} EUR" if d.get("price") else "free"})
    for file in sorted(knowledge.glob("*.md")):
        for i, part in enumerate(re.split(r"^## ", file.read_text(encoding="utf-8"), flags=re.M)[1:]):
            out.append({"id": f"guide:{file.stem}:{i}", "facts": part.strip()[:900]})
    return out


# "I do not know" needs both: that the information is missing, and who can help. "We do not offer that" is a claim.
MISSING = re.compile(r"leider|keine (information|angabe|auskunft)\w*|(does|do)(n.t| not) (include|specify|mention|state|indicate|say|contain)|not (listed|specified|mentioned|available|included)|no se (menciona|indica|especifica)|n.est pas (mentionn|indiqu|précis)|non (sono|è) (disponibil|indicat|specificat)|liegen mir|nicht bekannt|unfortunately|do(n't| not) have|no information|sorry|"
                      r"malheureusement|désolé|regret|pas d.information|lamentablemente|lo siento|no (tengo|dispongo|tenemos|disponemos)|"
                      r"purtroppo|mi dispiace|non (ho|dispongo|abbiamo|disponiamo)", re.I)
_REFERRAL = re.compile(r"rezeption|concierge|front.?(desk|office)|mitarbeite|personal|kolleg|staff|personnel|personale|reception|réception|recepción|team|équipe|equipo|squadra", re.I)
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")


def numbers(text: str) -> set[str]:
    """Numbers in a comparable form: "18,00 €" = "18.00 EUR" = "18", "7:30" = "07:30", "7h30" = "7:30"."""
    text = re.sub(r"\b(\d{1,2})\s?h\s?(\d{2})\b", r"\1:\2", text)
    text = re.sub(r"\b(\d{1,2})(?::(\d{2}))?\s?([ap])\.?m\b\.?", lambda m: f"{int(m[1]) % 12 + 12 * (m[3].lower() == 'p')}:{m[2] or '00'}", text, flags=re.I)
    out = set()
    for raw in _NUMBER.findall(text):
        if ":" in raw:
            h, m = raw.split(":")[:2]
            out.add(f"{int(h)}:{m}")
            if m == "00":
                out.add(str(int(h)))
        else:
            value = raw.replace(",", ".")
            try:
                out.add(f"{float(value):g}")
            except ValueError:  # a date like 24.12.2026
                out.update(p.lstrip("0") for p in value.split(".") if p)
    return out


def check(answer: str, case: dict) -> list[str]:
    """What is wrong with this answer? Empty = passed."""
    wrong = []
    scores = language_scores(answer)
    if max(scores.values(), default=0) and scores[case["language"]] < max(scores.values()):
        wrong.append("language")
    given = numbers(case["facts"]) | numbers(case["question"])
    said = numbers(answer)
    if "rund um die uhr" in case["facts"].lower():
        said -= {"24", "7"}  # "24h/24", "24/7": the same fact in other words
    if {n for n in said if n not in given and f"{n}:00" not in given}:
        wrong.append("invented_number")
    if case["key"] and not numbers(case["key"]) & said:
        wrong.append("missing_fact")
    if not answer.strip() or len(answer.split()) > MAX_WORDS:
        wrong.append("length")
    if re.search(r"\*\*|^#|^\s*[-*] |[\U0001F300-\U0001FAFF]", answer, re.M):
        wrong.append("format")
    if not case["answerable"] and not (MISSING.search(answer) and _REFERRAL.search(answer) and not said - numbers(case["question"])):
        wrong.append("claimed")
    return wrong
