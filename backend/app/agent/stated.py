"""Did the guest really say it? (Version 11, found by the conversation tests)

The model booked a massage "for 1" after "nous voulons le massage" and invented the name "Anna Meier" for a room. The
tool description forbids both, and the guest clicked "confirm" anyway. So the code checks the two details nobody can
look up: the number of people and the name. It asks for "was it said at all", not for "is it right" – reading the value
is the model's job, and the guest still sees it in the dialog.
"""

import re
import unicodedata
from datetime import date, timedelta

from langchain_core.messages import AIMessage, HumanMessage

_COUNT_WORDS = (
    r"eine[rn]?|zwei|zweit|drei|dritt|vier|viert|fünf|fünft|sechs|sieben|acht|one|two|three|four|five|six|seven|eight|"
    r"une?|deux|trois|quatre|cinq|sept|huit|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|due|tre|quattro|cinque|sei|sette|otto|both|beide")
# Clock times and dates are numbers, too – but not people.
_TIMES = re.compile(
    r"\d{1,2}\s*[:.h]\s*\d{2}|\d{1,2}\s*(uhr|h\b|heures?|pm|am|p\.m\.|a\.m\.|o.?clock)|\d{1,4}\s*(€|eur|euro)|"
    r"\d{1,2}(\.|st|nd|rd|th|er)(?=\s|$|\d|,)|\d{4}|"
    rf"\b(um|gegen|ab|at|around|by|à|vers|a las?|alle|per le|verso le)\s+(\d{{1,2}}|{_COUNT_WORDS})\b(?!\s*(person|people|gäst|guest|adult|erwachs|pers))|"
    rf"\b({_COUNT_WORDS})\s+(uhr|heures?|o.?clock)", re.IGNORECASE)
# "einen Tisch", "une table", "a room": an article is no number of people.
_ARTICLE = re.compile(r"\b(eine[rn]?|une?|una|uno|one)\s+(?!person|pers|adult|erwachs|single|gast|guest|huésped|ospite)\w+", re.IGNORECASE)
_PEOPLE = re.compile(
    rf"\b[1-9]\b|\b({_COUNT_WORDS})\b|\ballein|\balone\b|\bseule?\b|\bsol[oa]\b|\bda sol[oa]\b|by myself|just me|"
    r"\b(für mich|for me|for myself|pour moi|para mí|per me)\b|"
    r"\b(meine?r?|my|mon|ma|mes|mi|mio|mia)\s+(\w+\s+)?(frau|mann|partner\w*|freund\w*|famil\w*|sohn|tochter|kind\w*|mutter|vater|wife|husband|"
    r"girlfriend|boyfriend|friend|son|daughter|mother|father|femme|mari|copine?|ami\w*|fils|fille|mujer|marido|esposa|pareja|hij[oa]|moglie|"
    r"marito|compagn[oa]|amic[oa]|figli[oa])", re.IGNORECASE)
_ASKED_PEOPLE = re.compile(r"wie viele|personen|how many|people|combien|personnes|cuánt|personas|quant[ei]|persone|gäste|guests", re.IGNORECASE)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold().replace("ß", "ss"))
    return "".join(c for c in text if not unicodedata.combining(c))


def people_stated(messages) -> bool:
    texts = list(messages)
    for i, m in enumerate(texts):
        if not isinstance(m, HumanMessage):
            continue
        said = _ARTICLE.sub(" ", _TIMES.sub(" ", str(m.content)))
        if _PEOPLE.search(said):
            return True
    # The agent asked and got an answer in words the patterns do not know: never ask twice for the same thing.
    return any(isinstance(m, AIMessage) and "?" in str(m.content) and _ASKED_PEOPLE.search(str(m.content))
               and any(isinstance(x, HumanMessage) for x in texts[i + 1:]) for i, m in enumerate(texts))


def name_stated(first: str, last: str, messages, guest_name: str | None = None) -> bool:
    said = _plain(" ".join(str(m.content) for m in messages if isinstance(m, HumanMessage)) + " " + (guest_name or ""))
    words = set(re.findall(r"[^\W\d_]+", said))
    parts = re.findall(r"[^\W\d_]+", _plain(f"{first} {last}"))
    return bool(parts) and all(p in words for p in parts)


# Which day did the guest name? Live test: "Massage am Sonntag" was booked for Saturday and confirmed as "Sonntag" –
# with the dates of the next days in the prompt.
_WEEKDAYS = [
    r"montags?|monday|lundi|lunes|lunedì", r"dienstags?|tuesday|mardi|martes|martedì", r"mittwochs?|wednesday|mercredi|miércoles|mercoledì",
    r"donnerstags?|thursday|jeudi|jueves|giovedì", r"freitags?|friday|vendredi|viernes|venerdì", r"samstags?|sonnabend|saturday|samedi|sábado|sabato",
    r"sonntags?|sunday|dimanche|domingo|domenica"]
_DAY_PART = r"(abend|nacht|mittag|vormittag|nachmittag|morgen|früh)?"
_RELATIVE = [
    (2, r"übermorgen|day after tomorrow|après-demain|pasado mañana|dopodomani"),
    (1, r"(?<!guten )(?<!heute )(?<!am )(?<!jeden )morgen|tomorrow|demain|(?<!la )(?<!buena )(?<!esta )(?<!pasado )mañana|domani"),
    (0, r"heute|today|tonight|this (evening|afternoon)|aujourd.hui|ce (soir|midi)|cet après-midi|hoy|esta (noche|tarde)|oggi|stasera|stanotte"),
]
_VAGUE = re.compile(r"\b(nächst\w*|kommend\w*|next|prochain\w*|próxim\w*|prossim\w*|jeden|every|chaque|cada|ogni|nicht|not|pas|statt|instead|sondern)\b", re.IGNORECASE)


def named_day(text: str, today: date) -> date | None:
    """The one day a message names ("morgen", "Sunday"), or None if it names none, several, or a vague one."""
    if _VAGUE.search(text):
        return None
    found, rest = set(), text.lower()
    for offset, pattern in _RELATIVE:
        rest, n = re.subn(rf"\b({pattern})\b", " ", rest)
        if n:
            found.add(today + timedelta(days=offset))
    for i, pattern in enumerate(_WEEKDAYS):
        if re.search(rf"\b({pattern}){_DAY_PART}\b", rest):
            if i == today.weekday():
                return None  # today or in a week?
            found.add(today + timedelta(days=(i - today.weekday()) % 7))
    return found.pop() if len(found) == 1 else None


def wrong_day(tool: str, args: dict, messages, today: date) -> str | None:
    """Error text if the tool is called for another day than the guest named last."""
    if tool not in ("check_appointment_times", "book_appointment", "plan_my_day"):
        return None
    try:
        wanted = date.fromisoformat(str(args.get("day")))
    except ValueError:
        return None  # the tool explains the format
    humans = 0
    for m in reversed(messages):
        if isinstance(m, AIMessage) and humans and m.content:  # the agent offered another day and the guest accepted
            said = str(m.content).lower()
            if wanted.isoformat() in said or re.search(rf"\b({_WEEKDAYS[wanted.weekday()]})\b|\b0?{wanted.day}\.", said) or named_day(said, today) == wanted:
                return None
        if isinstance(m, HumanMessage):
            humans += 1
            if humans > 4:
                return None
            text = str(m.content)
            if re.search(r"\d{1,2}\s*\.\s*(\d|[a-zä])|\d{4}-\d|\b\d{1,2}(st|nd|rd|th)?( of| de| di)? ?(jan|feb|m[aä]r|ap|ma[iy]|jun|jul|aug|sep|o[kc]t|nov|de[zc]|gen|giu|lug|ago|set|ott|dic|ene|abr|juin|juil|avr|fév)", text, re.I):
                return None  # a calendar date: the model reads those reliably
            if (day := named_day(text, today)) is not None:
                if str(args.get("day")) == day.isoformat():
                    return None
                return (f"Error: wrong day, nothing was done. The guest means {day:%A}, {day.isoformat()}, not {args.get('day')}. "
                        f"Call {tool} again with day={day.isoformat()}.")
    return None


def missing_detail(tool: str, args: dict, messages, guest_name: str | None = None) -> str | None:
    """Error text for the model if it is about to book with a detail the guest never gave, else None."""
    missing = []
    if tool in ("book_appointment", "book_room") and not people_stated(messages):
        missing.append("for how many people")
    if tool == "book_room" and not name_stated(str(args.get("first_name", "")), str(args.get("last_name", "")), messages, guest_name):
        missing.append("the guest's first and last name")
    if not missing:
        return None
    return (f"Error: nothing was booked. The guest has not said {' and '.join(missing)}. Do not guess. "
            "Ask the guest for it now, in one short question.")
