"""From one long sentence to a list of wishes (Version 12).

Learning note – let the model do only what a rule cannot
"Anniversary: massage at 5, then a table for two, check out later tomorrow" holds three wishes. Free tool calling with an 8B model loses one of
them, books the first and forgets the rest, or invents a time. So the work is split:

- **Code notices** that a message contains several bookable wishes (`looks_like_plan`) – otherwise this module costs nothing.
- **Code cuts** the sentence at commas, "and" and "then" (`by_rules`). That is enough for clear sentences, and it takes no time.
- **The model cuts** only where a rule would have to understand something: "no massage, but …", "or", "if the weather is bad" (`_TRICKY`). It
  answers with structured output and must quote the guest's words for every wish.
- **Code reads the pieces:** a quote that is not in the message is thrown away; day, time and number of people come from the quote, not from
  the model. What the model cannot prove does not count.
- **Code calculates** the plan (app/hotel/big_plan.py): free slots, order, prices.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.agent.languages import detect_language, normalise
from app.agent.stated import _COUNT_WORDS, _TIMES, _ARTICLE, named_day

Kind = Literal["massage", "table", "late_checkout", "request"]

_KINDS: dict[str, re.Pattern] = {
    "massage": re.compile(r"massage|massieren|\bmasaje|massaggi", re.I),
    "table": re.compile(
        r"\btisch\b|abendessen|mittagessen|essen gehen|dinner|\blunch\b|\btable\b|\bdîner|\bdéjeuner|\bmesa\b|\bcenar?\b|\balmuerzo|\btavolo|\bpranzo", re.I),
    "late_checkout": re.compile(
        r"(spät\w*|länger)\W+(\w+\W+){0,3}(aus(zu)?check|check-?\s?out|abreis|bleiben|im zimmer)|(aus(zu)?check\w*|check-?\s?out)\W+(\w+\W+){0,4}?(später|spät|bis|um|erst|länger)\b|"
        r"\blate(r)? (check-?\s?out|departure)|check(ing)?[- ]?out\W+(\w+\W+){0,3}(later|late|until|at)\b|(stay|keep the room)\W+(\w+\W+){0,3}longer|"
        r"départ (plus )?tardif|(partir|libérer la chambre|check-?out|quitter la chambre)\W+(\w+\W+){0,3}plus tard|"
        r"salida (más )?tard|(salir|dejar la habitación|check-?out)\W+(\w+\W+){0,3}más tarde|check-?out (posticipat|tardiv)|(partire|lasciare la camera|check-?out|uscire)\W+(\w+\W+){0,3}più tardi", re.I),
    "request": re.compile(r"\bblumen|rosen\b|blumenstrauß|\bkerzen|\btorte|\bkuchen|champagner|\bsekt\b|\btaxi|dekor|\bflowers|\broses|\bcandles|\bcake\b|champagne|"
                          r"\bfleurs|\bbougies|\bgâteau|\bflores|\brosas|\bvelas|\btarta\b|champán|\bfiori|\brose\b|\bcandele|\btorta", re.I),
}
_OCCASION = re.compile(r"hochzeitstag|jahrestag|geburtstag|flitterwochen|verlobung|heiratsantrag|jubiläum|romantisch\w* (abend|tag)|anniversary|birthday|honeymoon|proposal|romantic (evening|day)|"
                       r"anniversaire|lune de miel|fiançailles|soirée romantique|aniversario|cumpleaños|luna de miel|noche romántica|anniversario|compleanno|luna di miele|serata romantica", re.I)
_COUPLE = re.compile(r"hochzeitstag|jahrestag|flitterwochen|verlobung|heiratsantrag|romant|\bwir\b|\buns\b|\bbeide|zu zweit|paar|anniversary|honeymoon|proposal|\bwe\b|\bus\b|\bboth\b|couple|"
                     r"anniversaire de mariage|lune de miel|\bnous\b|à deux|luna de miel|\bnos(otros)?\b|pareja|luna di miele|\bnoi\b|\bci\b|coppia", re.I)
_PLAN = re.compile(r"\bplan(en|e|ung|st|t)?\b|organisier|überrasch|vorbereiten|gestalte|\bplan(ning)?\b|organi[sz]e|surprise|arrange|organise[rz]|préparer|organiza|sorpr|prepar", re.I)
# Questions and cancellations are something else, however many nouns they contain
_OTHER = re.compile(r"(was|wie ?viel) (kostet|kosten)|\bpreis|wann (ist|hat|macht|öffnet|gibt|beginnt)|bis wann|stornier|absag|verschieb|\bcancel|how much|what (does|do|time)|when (is|does|are)|\bprices?\b|"
                    r"annul|combien|quand|à quelle heure|cuánto|cuándo|a qué hora|cancela|quanto cost|quando|a che ora|\b(hatte|hatten|war|waren|gestern)\b|\b(was|were|had|yesterday)\b", re.I)
_AFTER = re.compile(r"danach|anschließend|hinterher|nachher|im anschluss|\bdann\b|\bthen\b|after(wards)?|followed by|ensuite|puis|\baprès\b|después|luego|\bpoi\b|\bdopo\b", re.I)
_BEFORE = re.compile(r"\bdavor\b|\bvorher\b|\bzuvor\b|\bbefore(hand)?\b|\bavant\b|\bantes\b|\bprima\b", re.I)
_PARTS = [("morning", r"vormittag|morgens|in the morning|le matin|por la mañana|al mattino|di mattina"), ("noon", r"mittag|\bnoon|lunch|midi|déjeuner|mediodía|almuerzo|pranzo|mezzogiorno"),
          ("afternoon", r"nachmittag|afternoon|après-midi|por la tarde|pomeriggio"), ("evening", r"abend|evening|tonight|dinner|\bsoir|dîner|noche|\bcen|\bsera|stasera")]
_NUMBERS = {w: n for n, words in {1: "ein eine einen einer one un une uno una", 2: "zwei zweit beide both two deux dos due", 3: "drei three trois tres tre", 4: "vier four quatre cuatro quattro",
                                  5: "fünf five cinq cinco cinque", 6: "sechs six seis sei", 7: "sieben seven sept siete sette", 8: "acht eight huit ocho otto"}.items() for w in words.split()}


# Words that turn a sentence around: here cutting is not enough
_TRICKY = re.compile(r"\b(kein\w*|ohne|nicht|statt|außer|oder|falls|wenn|sofern|lieber|no|not|don.t|without|instead|or|if|unless|rather|pas|sans|ou|si|plutôt|sin|o|en vez|senza|non|se|invece|piuttosto)\b", re.I)


class Wish(BaseModel):
    """One thing the hotel should arrange."""

    kind: Kind = Field(description="massage = massage or spa treatment; table = table, dinner or lunch in the restaurant; late_checkout = leave the room later than usual; "
                                   "request = something else the staff should prepare, e.g. flowers, a cake, a taxi")
    quote: str = Field(description="The guest's exact words for this wish, copied from the message, with its day, time and number of people")
    relation: Literal["none", "after_previous", "before_previous"] = Field(
        description="after_previous if it should happen after the wish named before it ('then', 'danach'), before_previous if before it ('davor'), otherwise none")


class Order(BaseModel):
    wishes: list[Wish] = Field(description="Every wish in the message, in the order the guest names them. Never add a wish the guest did not name.")


PROMPT = """You split a hotel guest's message into the separate wishes it contains. Copy the guest's exact words into `quote`, never translate or \
complete them. Leave out what the guest does NOT want. Do not answer the guest. An occasion ("anniversary", "Hochzeitstag") is no wish.

Example: "Hochzeitstag: Massage um 17 Uhr, danach Tisch für zwei, morgen später auschecken" →
massage "Massage um 17 Uhr" none · table "danach Tisch für zwei" after_previous · late_checkout "morgen später auschecken" none"""


_FILLER = re.compile(r"^((und|and|et|y|e|dann|danach|then|puis|ensuite|luego|poi|bitte|please|noch|außerdem|gern)\b[ ,]*)+", re.I)


@dataclass
class Reading:
    """What the message says, checked against its words. `wishes` goes to big_plan.draft."""
    language: str
    occasion: bool
    wishes: list[dict] = field(default_factory=list)


def kinds_in(text: str) -> list[str]:
    return [k for k, p in _KINDS.items() if p.search(text)]


def looks_like_plan(text: str) -> bool:
    """Several bookable wishes in one message – or "plan our anniversary" without any detail."""
    if _OTHER.search(text) or len(text) > 700:
        return False
    kinds = kinds_in(text)
    if len([k for k in kinds if k != "request"]) >= 2 or (len(kinds) >= 2 and _OCCASION.search(text)):
        return True
    return bool(_OCCASION.search(text) and _PLAN.search(text) and len(kinds) <= 1)


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _time(quote: str) -> str | None:
    """A clock time in the guest's words. "17 Uhr", "5 pm", "halb acht", "um 5", "à 19h"."""
    from app.agent.workflow import extract_times

    if found := sorted(extract_times(quote)):
        return found[0].zfill(5)
    low = quote.lower()
    number = rf"(\d{{1,2}}|{_COUNT_WORDS}|neun|zehn|elf|zwölf|nine|ten|eleven|twelve)"
    more = {"neun": 9, "nine": 9, "zehn": 10, "ten": 10, "elf": 11, "eleven": 11, "zwölf": 12, "twelve": 12}

    def value(word: str) -> int:
        return int(word) if word.isdigit() else more.get(word) or _NUMBERS.get(word, 0)

    if m := re.search(rf"\bhalb {number}\b", low):
        return f"{(value(m.group(1)) - 1) % 24:02d}:30"
    if m := re.search(rf"\b(?:um|gegen|bis|ab|at|around|until|by|vers|à|a las?|hasta las|alle|fino alle|verso le) {number}(?! ?(?:person|people|gäst|guest|pers|pax|adult))\b", low):
        return f"{value(m.group(1)):02d}:00" if 0 < value(m.group(1)) < 24 else None
    if re.search(r"\b(bis|um|gegen|at|until|by) (mittag|noon)|\bà midi\b|jusqu'à midi|a mediodía|a mezzogiorno", low):
        return "12:00"
    return None


def _day(quote: str, today: date) -> date | None:
    if day := named_day(re.sub(r"\b(nächst|kommend|next|prochain|próxim|prossim)\w*\b", " ", quote, flags=re.I), today):
        return day
    if m := re.search(r"\b(\d{1,2})\.\s?(\d{1,2})\.|(?:\bam|\bthe|\ble|\bel|\bil) (\d{1,2})(?:\.|st|nd|rd|th)?(?!\s?(?:uhr|h\b|:|pm|am))", quote.lower()):
        number, month = int(m.group(1) or m.group(3)), int(m.group(2)) if m.group(2) else None
        return next((d for d in (today + timedelta(days=i) for i in range(60)) if d.day == number and month in (None, d.month)), None)
    return None


def _iso(day: date | None) -> str | None:  # the wishes live in the conversation state, and that is JSON
    return day.isoformat() if day else None


def _people(quote: str) -> int | None:
    said = _ARTICLE.sub(" ", _TIMES.sub(" ", quote.lower()))
    if m := re.search(r"\b([1-9])\b", said):
        return int(m.group(1))
    words = [_NUMBERS[w] for w in re.findall(r"\w+", said) if w in _NUMBERS and not (_NUMBERS[w] == 1 and not re.search(r"person|pers\b|adult|für (eine|mich)", said))]
    if words:
        return words[0]
    if re.search(r"\b(paar|couple|pareja|coppia)|partnermassage", said):
        return 2
    return 1 if re.search(r"für mich|for me\b|pour moi|para mí|per me\b|allein|alone", said) else None


def read(text: str, order: Order, today: date, adults: int) -> Reading:
    """Check the model's pieces against the message and read the details out of the guest's own words."""
    whole, reading = _plain(text), Reading(detect_language(text), bool(_OCCASION.search(text)))
    couple, seen, position = bool(_COUPLE.search(text)), set(), 0
    general = None
    if not any(_day(w.quote, today) for w in order.wishes if w.kind != "late_checkout"):  # "On Saturday: massage at 5, then …"
        first = min((whole.find(_plain(w.quote)) for w in order.wishes if _plain(w.quote) and _plain(w.quote) in whole), default=0)
        general = _day(whole[:first], today)
    for w in order.wishes:
        quote = _plain(w.quote)
        if not quote or quote not in whole or (w.kind != "request" and w.kind not in kinds_in(w.quote) and w.kind not in kinds_in(text)):
            continue
        key = (w.kind, quote)
        if key in seen or (w.kind == "late_checkout" and any(k == "late_checkout" for k, _ in seen)):
            continue
        seen.add(key)
        people = _people(w.quote) if w.kind in ("massage", "table") else None
        # "a massage" is one massage; a table on an anniversary is for two
        assumed = 1 if w.kind == "massage" and not re.search(r"\b(wir|uns|we|us|nous|nos|noi|ci)\b", w.quote, re.I) else 2 if couple else adults
        reading.wishes.append({
            "kind": w.kind, "day": _iso(_day(w.quote, today) or (general if not position else None)), "time": _time(w.quote),
            "part": next((p for p, pattern in _PARTS if re.search(pattern, w.quote, re.I)), ""),
            "relation": ("before" if _BEFORE.search(w.quote) else "after" if _AFTER.search(w.quote) else {"after_previous": "after", "before_previous": "before"}.get(w.relation, "")) if position else "",
            "people": people or assumed, "people_assumed": people is None, "text": _FILLER.sub("", " ".join(w.quote.split()))[:120]})
        position += 1
    return reading


def by_rules(text: str) -> Order:
    """Without the model: cut at commas, "and" and "then", keep the pieces that name something bookable."""
    pieces = re.split(r"[,;:.!?\n]+\s+|\s+(?=(?:und|and|et|e|y|danach|dann|anschließend|then|puis|ensuite|luego|después|poi|dopo)\b)", text)
    wishes, open_piece = [], ""
    for piece in pieces:
        # "On Monday:" belongs to what follows, "It is my birthday!" does not
        open_piece = f"{open_piece} {piece}".strip() if kinds_in(piece) or named_day(piece, date(2026, 1, 1)) or re.search(r"\d", piece) else ""
        if found := kinds_in(piece):
            quote = open_piece if _plain(open_piece) in _plain(text) else piece
            wishes.append(Wish(kind=found[0], quote=quote, relation="none"))
            open_piece = ""
        elif wishes and (_time(piece) or _people(piece)):  # "a table, for two, at 7"
            joined = f"{wishes[-1].quote} {piece}"
            if _plain(joined) in _plain(text):
                wishes[-1].quote = joined
                open_piece = ""
    return Order(wishes=wishes)


async def understand(text: str, splitter, today: date, adults: int) -> tuple[Reading | None, str]:
    """→ (what the guest wants, who split it). None if it is no plan after all."""
    if not kinds_in(text) or (len(kinds_in(text)) == 1 and _PLAN.search(text) and _OCCASION.search(text) and not _time(text)):
        # "Plan our anniversary": a classic evening as a proposal – the guest decides
        base = {"day": _iso(_day(text, today)), "time": None, "part": "", "people": 2 if _COUPLE.search(text) else adults, "people_assumed": True, "text": ""}
        return Reading(detect_language(text), True, [{**base, "kind": "massage", "relation": ""}, {**base, "kind": "table", "day": None, "relation": "after"}]), "rules"
    ruled, source = read(text, by_rules(text), today, adults), "rules"
    reading = ruled
    if splitter is not None and (_TRICKY.search(text) or {w["kind"] for w in ruled.wishes} < set(kinds_in(text))):
        try:
            reading, source = read(text, await splitter.ainvoke([("system", PROMPT), ("human", text)]), today, adults), "llm"
        except Exception:  # noqa: BLE001 – busy or broken: the rules still work, and the guest sees the plan before anything happens
            reading = ruled
    return (reading, source) if len(reading.wishes) >= 2 else (None, source)


_WITHOUT = re.compile(r"\b(ohne|kein\w*|nicht|weglassen|lass\w* .* weg|streich\w*|without|no|not|skip|drop|sans|pas|sin|quita|senza|niente)\b", re.I)


def changed(wishes: list[dict], text: str, today: date) -> list[dict] | None:
    """The guest has declined the plan and says what should be different: "massage at 4 instead", "without the massage". None = something else."""
    if _OTHER.search(text) or len(text) > 200:
        return None
    named = kinds_in(text)
    if len(named) == 1 and _WITHOUT.search(text) and not _time(text):
        return [w for w in wishes if w["kind"] != named[0]] or None
    new = read(text, by_rules(text), today, 2).wishes
    if not new:
        day, time = _day(text, today), _time(text)
        if len(wishes) == 1 and (day or time):  # only one thing it can be about
            return [{**wishes[0], "day": _iso(day) or wishes[0]["day"], "time": time or wishes[0]["time"]}]
        return [{**wishes[0], "day": _iso(day)}, *wishes[1:]] if day and not time else None
    out = list(wishes)
    for w in new:
        i = next((i for i, old in enumerate(out) if old["kind"] == w["kind"]), None)
        if i is None:
            out.append(w)
            continue
        old = out[i]
        fixed = bool(w["time"] or w["part"])
        out[i] = {**old, "day": w["day"] or old["day"], "time": w["time"] if fixed else old["time"], "part": w["part"] or old["part"],
                  "relation": "" if fixed else old["relation"],
                  **({} if w["people_assumed"] else {"people": w["people"], "people_assumed": False})}
    return out if out != wishes else None


# --- What the front desk says --------------------------------------------------------------------------------

def _t(de: str, en: str, fr: str, es: str, it: str) -> dict[str, str]:
    return {"de": de, "en": en, "fr": fr, "es": es, "it": it}


_LINE = {
    "massage": _t("Massage im Quellraum Spa", "massage at Quellraum Spa", "massage au Quellraum Spa", "masaje en el Quellraum Spa", "massaggio al Quellraum Spa"),
    "table": _t("Tisch im Restaurant Lene", "table at Restaurant Lene", "table au Restaurant Lene", "mesa en el Restaurant Lene", "tavolo al Restaurant Lene"),
    "late_checkout": _t("später Check-out", "late check-out", "départ tardif", "salida tardía", "check-out posticipato"),
    "request": _t("Ihr Wunsch", "your wish", "votre souhait", "su deseo", "il suo desiderio"),
}
_PEOPLE = _t("für {n}", "for {n}", "pour {n}", "para {n}", "per {n}")
_WHEN = _t("{day}, {time} Uhr", "{day}, {time}", "{day}, {time}", "{day}, {time}", "{day}, {time}")
_UNTIL = _t("{day}, bis {time} Uhr", "{day}, until {time}", "{day}, jusqu'à {time}", "{day}, hasta las {time}", "{day}, fino alle {time}")
_DONE = _t("Alles ist gebucht:", "Everything is booked:", "Tout est réservé :", "Todo está reservado:", "È tutto prenotato:")
_DONE_END = _t("Sie finden alles in Ihrem Tagesplan. Wir erinnern Sie rechtzeitig.", "You will find everything in your day plan. We will remind you in time.",
               "Vous retrouvez tout dans votre programme. Nous vous le rappellerons à temps.", "Lo encontrará todo en su plan del día. Se lo recordaremos a tiempo.",
               "Trova tutto nel suo programma. Glielo ricorderemo in tempo.")
_WISHED = _t("Ihren Wunsch habe ich an die Rezeption weitergegeben, sie meldet sich bei Ihnen.", "I have passed your wish on to the front desk, they will get back to you.",
             "J'ai transmis votre souhait à la réception, qui reviendra vers vous.", "He pasado su deseo a la recepción, que se pondrá en contacto con usted.",
             "Ho inoltrato il suo desiderio alla reception, che la contatterà.")
_CANCELLED = _t("In Ordnung, ich habe nichts gebucht. Sagen Sie mir einfach, was ich ändern soll, zum Beispiel: „Massage lieber um 16 Uhr“.",
                "All right, nothing has been booked. Just tell me what to change, for example: “massage at 4 pm instead”.",
                "Très bien, rien n'a été réservé. Dites-moi simplement ce que je dois changer, par exemple : « massage plutôt à 16 h ».",
                "De acuerdo, no he reservado nada. Dígame qué debo cambiar, por ejemplo: «masaje mejor a las 16:00».",
                "Va bene, non ho prenotato nulla. Mi dica cosa devo cambiare, per esempio: «massaggio piuttosto alle 16:00».")
_ROLLED_BACK = _t("Das hat leider nicht geklappt: {what} ist gerade nicht mehr frei. Damit nichts Halbes übrig bleibt, habe ich alles andere wieder zurückgenommen – es ist nichts gebucht. "
                  "Soll ich den Tag neu planen?",
                  "Sorry, that did not work: {what} is no longer available. So that nothing is left half done, I have taken everything else back – nothing is booked. Shall I plan the day again?",
                  "Cela n'a malheureusement pas fonctionné : {what} n'est plus disponible. Pour ne rien laisser à moitié fait, j'ai tout annulé – rien n'est réservé. Voulez-vous que je refasse le programme ?",
                  "Lo siento, no ha funcionado: {what} ya no está disponible. Para no dejar nada a medias, lo he deshecho todo: no hay nada reservado. ¿Quiere que vuelva a planificar el día?",
                  "Purtroppo non ha funzionato: {what} non è più disponibile. Per non lasciare nulla a metà ho annullato tutto il resto: non è prenotato nulla. Vuole che pianifichi di nuovo la giornata?")
_PROBLEM = {
    "taken": _t("{what}: Um diese Zeit ist leider nichts mehr frei.", "{what}: nothing is free around that time.", "{what} : plus rien de libre à cette heure-là.",
                "{what}: no queda nada libre a esa hora.", "{what}: a quell'ora non c'è più nulla di libero."),
    "stay": _t("{what}: Das liegt außerhalb Ihres Aufenthalts.", "{what}: this is outside your stay.", "{what} : c'est en dehors de votre séjour.", "{what}: está fuera de su estancia.",
               "{what}: è al di fuori del suo soggiorno."),
    "day": _t("{what}: Dieser Tag ist noch nicht buchbar.", "{what}: this day cannot be booked yet.", "{what} : ce jour n'est pas encore réservable.", "{what}: ese día aún no se puede reservar.",
              "{what}: questo giorno non è ancora prenotabile."),
    "next_guest": _t("{what}: Ihr Zimmer ist am Abreisetag schon für den nächsten Gast reserviert.", "{what}: your room is already reserved for the next guest on your day of departure.",
                     "{what} : votre chambre est déjà réservée pour le client suivant le jour du départ.", "{what}: su habitación ya está reservada para el siguiente huésped el día de salida.",
                     "{what}: la sua camera è già riservata al prossimo ospite nel giorno di partenza."),
    "already": _t("{what}: Den haben Sie schon.", "{what}: you already have it.", "{what} : vous l'avez déjà.", "{what}: ya lo tiene.", "{what}: ce l'ha già."),
}
_NOTHING = _t("Das kann ich leider so nicht einrichten.", "Unfortunately I cannot arrange it this way.", "Je ne peux malheureusement pas l'organiser ainsi.",
              "Lamentablemente no puedo organizarlo así.", "Purtroppo non posso organizzarlo così.")
_OTHERWISE = _t("Nennen Sie mir gern eine andere Zeit.", "Please tell me another time.", "Indiquez-moi volontiers un autre horaire.", "Dígame otra hora, por favor.", "Mi indichi pure un altro orario.")


def _what(item: dict, language: str) -> str:
    text = _LINE[item["kind"]][language]
    return text[0].upper() + text[1:]


def _line(item: dict, language: str, today: date) -> str:
    from app.agent.wording import WEEKDAYS, say

    day = date.fromisoformat(item["day"])
    name = {0: _t("heute", "today", "aujourd'hui", "hoy", "oggi"), 1: _t("morgen", "tomorrow", "demain", "mañana", "domani")}.get((day - today).days)
    when = name[language] if name else f"{WEEKDAYS[language][day.weekday()]} {say(day, language, today)}"
    when = when[0].upper() + when[1:]
    if item.get("time"):
        when = (_UNTIL if item["kind"] == "late_checkout" else _WHEN)[language].format(day=when, time=item["time"])
    text = _LINE[item["kind"]][language]
    if item["kind"] == "request":
        text += f" („{item['text']}“)" if language == "de" else f" (“{item['text']}”)"
    if item.get("people"):
        text += " " + _PEOPLE[language].format(n=item["people"])
    return f"- {when}: {text}"


def describe(result: dict, language: str | None, today: date) -> str:
    """The result of the tool `arrange_plan` as a finished text – nothing in it comes from a model."""
    language = normalise(language)
    if result["status"] == "cancelled_by_guest":
        return _CANCELLED[language]
    if result["status"] == "rolled_back":
        return _ROLLED_BACK[language].format(what=_LINE[result["failed"]["kind"]][language])
    lines = [_DONE[language], *(_line(i, language, today) for i in result["items"]), "", _DONE_END[language]]
    if any(i["kind"] == "request" for i in result["items"]):
        lines.append(_WISHED[language])
    return "\n".join(lines)


def refused(impossible: list[dict], language: str | None) -> str:
    """Nothing of the plan is possible."""
    language = normalise(language)
    return " ".join([_NOTHING[language], *(problem_text(i, language) for i in impossible), _OTHERWISE[language]])


def problem_text(item: dict, language: str) -> str:
    return _PROBLEM.get(item["problem"], _PROBLEM["taken"])[language].format(what=_what(item, language))
