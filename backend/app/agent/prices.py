"""Version 12: every price in an answer has to come from somewhere.

The regression test caught "The club sandwich costs 12 EUR" (it costs 18): the question had landed in a department without a menu, and
the model filled the gap with a number. Clock times were checked in code since Version 5, amounts were not.
"""

import json
import re

_NUMBER = r"\d{1,3}(?:[.,\u202f\u00a0 ]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{1,2})?"
_AMOUNT = re.compile(rf"(?:€|\bEUR|\bEuro)\s*(?P<a>{_NUMBER})(?!\d)|(?<![\d.,])(?P<b>{_NUMBER})\s*(?:€|EUR\b|euros?\b)", re.IGNORECASE)
# In structured results only these fields are money – a score of 0.6 or a distance of 0.3 km would make almost any sum "possible"
_MONEY = re.compile(r"price(?!_level|_changed)|total|amount|cost|fee|rate|eur|charge|converted|result", re.IGNORECASE)
_MOST = 80  # amounts considered per answer – beyond that everything could be a sum of something


def _value(text: str) -> float:
    text = re.sub(r"[\s\u202f\u00a0]", "", text)
    if m := re.fullmatch(r"(.*)[.,](\d{1,2})", text):
        return round(float(re.sub(r"[.,]", "", m[1]) + "." + m[2]), 2)
    return float(re.sub(r"[.,]", "", text))


def amounts(text: str) -> set[float]:
    """All amounts of money in a text: "18,00 €", "EUR 24", "1.250 Euro"."""
    return {_value(m["a"] or m["b"]) for m in _AMOUNT.finditer(text.replace("*", ""))}


def _in_result(value, money: bool = False) -> set[float]:
    """Amounts of a tool result. In running text only what carries a currency: "children from 7 to 12 years" is no price."""
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        return {round(float(value), 2)} if money else set()
    if isinstance(value, str):  # the menu writes its prices as "18.00"
        return {_value(value)} if money and re.fullmatch(_NUMBER, value.strip()) else amounts(value)
    parts = [(v, bool(_MONEY.search(k))) for k, v in value.items()] if isinstance(value, dict) else [(v, money) for v in value]
    return set().union(*(_in_result(v, m) for v, m in parts)) if parts else set()


def known_amounts(results: list[str], said: list[str]) -> set[float]:
    known = set().union(*(amounts(s) for s in said)) if said else set()
    for text in results:
        try:
            known |= _in_result(json.loads(text))
        except (ValueError, TypeError):
            known |= amounts(text)
    return {k for k in known if k > 0}


def unknown_amounts(answer: str, known: set[float], halves: bool = False) -> list[float]:
    """Amounts that are neither known nor a plain calculation with known ones (2 × 24, 85 + 40; with `halves` also half of one)."""
    open_ = {a for a in amounts(answer) if a > 0} - known
    if not open_:
        return []
    base = sorted(known)[:_MOST]
    if halves:
        base += [round(k / 2, 2) for k in base]
    times = {round(k * n, 2) for k in base for n in range(1, 13)}
    total = round(sum(known), 2)
    return sorted(a for a in open_ if a not in times and a != total and not any(round(a - t, 2) in times for t in times if t < a))
