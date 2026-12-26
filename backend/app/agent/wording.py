"""Dates the way people say them (Version 12).

The tools speak ISO ("2026-12-27") because models read that without mistakes. In answers it looks like a printout – and now and then the model
connects the wrong date with "tomorrow" ("Morgen, am Sonntag, 2027-01-01"). Which day tomorrow is, is arithmetic: the code corrects it,
before the guest sees the sentence. Only full ISO dates are touched, everything else stays as the model wrote it.
"""

import re
from datetime import date, timedelta

MONTHS = {
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split(),
    "en": "January February March April May June July August September October November December".split(),
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(),
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(),
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split(),
}
WEEKDAYS = {
    "de": "Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag".split(),
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(),
    "fr": "lundi mardi mercredi jeudi vendredi samedi dimanche".split(),
    "es": "lunes martes miércoles jueves viernes sábado domingo".split(),
    "it": "lunedì martedì mercoledì giovedì venerdì sabato domenica".split(),
}
_RELATIVE = [  # the longer words first: "übermorgen" contains "morgen"
    (2, r"übermorgen|the day after tomorrow|après-demain|pasado mañana|dopodomani"),
    (1, r"morgen|tomorrow|demain|mañana|domani"),
    (0, r"heute|today|aujourd['’]hui|hoy|oggi"),
]
_ISO = r"(?P<iso>20\d\d-\d\d-\d\d)"
_NEAR = r"[^.!?\n\d]{0,28}?"


def _parse(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def say(day: date, language: str, today: date) -> str:
    """27. Dezember · 27 December · 27 décembre · 27 de diciembre · 27 dicembre – with the year only if it is another one."""
    month = MONTHS[language][day.month - 1]
    text = {"de": f"{day.day}. {month}", "en": f"{day.day} {month}", "fr": f"{'1er' if day.day == 1 else day.day} {month}",
            "es": f"{day.day} de {month}", "it": f"{'1°' if day.day == 1 else day.day} {month}"}[language]
    if day.year != today.year and abs((day - today).days) > 45:
        text += f" de {day.year}" if language == "es" else f" {day.year}"
    return text


def natural_dates(text: str, language: str | None, today: date) -> str:
    language = language if language in MONTHS else "en"
    if "-" not in text or not re.search(r"20\d\d-\d\d-\d\d", text):
        return text
    taken: set[int] = set()  # dates a word like "tomorrow" already belongs to

    def fix_relative(days: int):
        def fix(m: re.Match) -> str:
            if m.start("iso") in taken or _parse(m["iso"]) is None:
                return m.group(0)
            taken.add(m.start("iso"))
            return f"{m['word']}{m['between']}{(today + timedelta(days=days)).isoformat()}"
        return fix

    for days, words in _RELATIVE:  # same length before and after, so the positions stay valid
        text = re.sub(rf"(?P<word>(?<!\w)(?:{words})(?!\w))(?P<between>{_NEAR}){_ISO}", fix_relative(days), text, flags=re.IGNORECASE)

    names = {n.lower(): (lang, i) for lang, week in WEEKDAYS.items() for i, n in enumerate(week)}

    def fix_weekday(m: re.Match) -> str:
        day = _parse(m["iso"])
        lang, i = names[m["name"].lower()]
        if day is None or day.weekday() == i:
            return m.group(0)
        right = WEEKDAYS[lang][day.weekday()]
        return f"{right.capitalize() if m['name'][0].isupper() else right}{m['between']}{m['iso']}"

    text = re.sub(rf"(?<!\w)(?P<name>{'|'.join(names)})(?P<between>,? (?:the |den |dem |le |el |il )?\(?){_ISO}", fix_weekday, text, flags=re.IGNORECASE)
    return re.sub(rf"(?<![\w/-]){_ISO}(?![\w/-])", lambda m: say(d, language, today) if (d := _parse(m["iso"])) else m.group(0), text)
