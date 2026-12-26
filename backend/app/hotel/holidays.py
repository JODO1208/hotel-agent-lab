"""Public holidays of the hotel's (fictional, German) town – computed, no table to maintain (Version 12).

Breakfast starts later on holidays, and holidays are when a city hotel is full or empty: used by the checked answers and the forecast.
"""

from datetime import date, timedelta
from functools import lru_cache

NAMES: dict[str, dict[str, str]] = {
    "new_year": {"de": "Neujahr", "en": "New Year's Day", "fr": "le jour de l'An", "es": "Año Nuevo", "it": "Capodanno"},
    "good_friday": {"de": "Karfreitag", "en": "Good Friday", "fr": "le Vendredi saint", "es": "Viernes Santo", "it": "Venerdì santo"},
    "easter_monday": {"de": "Ostermontag", "en": "Easter Monday", "fr": "le lundi de Pâques", "es": "Lunes de Pascua", "it": "Lunedì dell'Angelo"},
    "labour_day": {"de": "Tag der Arbeit", "en": "Labour Day", "fr": "la fête du Travail", "es": "el Día del Trabajo", "it": "la Festa del lavoro"},
    "ascension": {"de": "Christi Himmelfahrt", "en": "Ascension Day", "fr": "l'Ascension", "es": "la Ascensión", "it": "l'Ascensione"},
    "whit_monday": {"de": "Pfingstmontag", "en": "Whit Monday", "fr": "le lundi de Pentecôte", "es": "Lunes de Pentecostés", "it": "Lunedì di Pentecoste"},
    "unity_day": {"de": "Tag der Deutschen Einheit", "en": "German Unity Day", "fr": "la fête nationale allemande", "es": "el Día de la Unidad Alemana", "it": "la Festa dell'unità tedesca"},
    "christmas": {"de": "1. Weihnachtstag", "en": "Christmas Day", "fr": "Noël", "es": "Navidad", "it": "Natale"},
    "boxing_day": {"de": "2. Weihnachtstag", "en": "Boxing Day", "fr": "le lendemain de Noël", "es": "el 26 de diciembre, festivo", "it": "Santo Stefano"},
}


def easter(year: int) -> date:
    """Gauss's algorithm in the form of Butcher/Meeus."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=16)
def of_year(year: int) -> dict[date, str]:
    sunday = easter(year)
    return {date(year, 1, 1): "new_year", sunday - timedelta(2): "good_friday", sunday + timedelta(1): "easter_monday", date(year, 5, 1): "labour_day",
            sunday + timedelta(39): "ascension", sunday + timedelta(50): "whit_monday", date(year, 10, 3): "unity_day",
            date(year, 12, 25): "christmas", date(year, 12, 26): "boxing_day"}


def holiday(day: date) -> str | None:
    return of_year(day.year).get(day)


def holiday_name(day: date, language: str = "de") -> str | None:
    key = holiday(day)
    return NAMES[key].get(language, NAMES[key]["en"]) if key else None
