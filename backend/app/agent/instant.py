"""Plain wishes without the model (Version 14).

Learning notes
- "Two towels, please" took 15 to 25 seconds: the model read the message to classify it, again to fill in the request, and once more to say
  that it had done so. Writing the request into the database takes five milliseconds.
- The danger of a shortcut is what it overlooks: "two towels, but not the scratchy ones". So the rule is not "do I see the word towel?" but
  "do I understand EVERY word?". One unknown word, a "not", a number that belongs to nothing – and the model reads the message as before.
- The same idea as for room commands and checked answers: the shortcut may refuse often, it may never be wrong.
"""

import re
import sqlite3
from dataclasses import dataclass, field

from app.agent.wishes import _CORRECTED, _DEFECT, _DO, _LIMIT, heating_fault, not_for_repair, settled, team_for

_I = re.IGNORECASE
LANGS = ("de", "en", "fr", "es", "it")

# category: (words that name it, name in de/en/fr/es/it)
ITEMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "towels": (r"handt[uü]ch(er|ern)?|badet[uü]ch(er)?|(bath )?towels?|serviettes?( de (bain|toilette))?|toallas?|asciugaman[oi]", ("Handtuch", "towel", "serviette", "toalla", "asciugamano")),
    "pillows": (r"(kopf|zusatz)?kissen|pillows?|oreillers?|almohadas?|cuscin[oi]", ("Kissen", "pillow", "oreiller", "almohada", "cuscino")),
    "blanket": (r"(zusatz|woll|bett)?decken?|blankets?|duvets?|couvertures?|couettes?|mantas?|copert[ae]", ("Decke", "blanket", "couverture", "manta", "coperta")),
    "bathrobe": (r"bademantel|bademäntel|bath ?robes?|peignoirs?|albornoz|albornoces|accappatoi[o]?", ("Bademantel", "bathrobe", "peignoir", "albornoz", "accappatoio")),
    "toilet_paper": (r"toilettenpapier|klopapier|toilet ?paper|papier toilette|papel higi[ée]nico|carta igienica", ("Toilettenpapier", "toilet paper", "papier toilette", "papel higiénico", "carta igienica")),
    "toiletries": (r"seifen?|shampoo|duschgel|soap|shower gel|savons?|gel douche|shampo?oing|jab[oó]n(es)?|champ[uú]|gel de ducha|sapon[ei]|bagnoschiuma", ("Pflegeset (Seife, Shampoo)", "toiletries (soap, shampoo)", "savon et shampooing", "jabón y champú", "sapone e shampoo")),
    "slippers": (r"hausschuhe|slippers|chaussons|zapatillas|pantofole|ciabatte", ("Hausschuhe", "slippers", "chaussons", "zapatillas", "pantofole")),
    "baby_cot": (r"babybett|kinderbett|baby ?cot|cot|crib|lit (pour )?bébé|cuna|culla", ("Babybett", "baby cot", "lit bébé", "cuna", "culla")),
}
_UNCOUNTED = {"toilet_paper", "toiletries", "slippers"}
_ITEM_RE = {c: re.compile(rf"\b({p})\b", _I) for c, (p, _) in ITEMS.items()}

# category: (words that name it, priority – as in the house rules of create_service_request)
DEVICES: dict[str, tuple[str, str]] = {
    "tv": (r"fernseh(er|gerät)?|tv|telly|television|tele|télé(vision|viseur)?|televisión|televisor|televisore|televisione", "normal"),
    "wifi": (r"wlan|w-lan|wi-?fi|internet", "normal"),
    "air_conditioning": (r"klimaanlage|klima|air[ -]?con(ditioning|ditioner)?|clim(atisation|atiseur)?|aire acondicionado|aria condizionata|condizionatore", "high"),
    "heating": (r"heizung|heizkörper|heating|radiators?|chauffage|radiateurs?|calefacción|radiador|riscaldamento|termosifon[ei]", "high"),
    "toilet": (r"toilette[ns]?|klo|wc|toilet|inodoro|il water", "high"),
    "drain": (r"abfluss|dusche|waschbecken|(shower |sink )?drain|shower|sink|douche|lavabo|évacuation|ducha|desagüe|doccia|scarico|lavandino", "normal"),
}
_DEVICE_RE = {c: re.compile(rf"\b({p})\b", _I) for c, (p, _) in DEVICES.items()}

_NUMBERS = {w: n for n, words in enumerate((
    "ein eine einen eins one a an un une una uno un'", "zwei two deux dos due", "drei three trois tres tre", "vier four quatre cuatro quattro",
    "fünf five cinq cinco cinque", "sechs six seis sei"), 1) for w in words.split()}
_NOT_COUNTED = {"a", "an", "un", "une", "una", "ein", "eine", "einen"}

# Words that change nothing about the wish. Deliberately missing: every "not", every time, every reason, every other thing.
_FILLER = set("""
hallo hi hey moin servus guten tag morgen abend liebes team liebe rezeption bitte danke vielen dank schön dankeschön gern gerne ich wir sie ihr uns mir mich euch man es
kann könnte können könnten könnt könntet dürfte dürften darf würde würden hätte hätten möchte möchten brauche brauchen bräuchte bräuchten benötige benötigen habe haben bekommen kriegen wäre
bringen bring bringt schicken schick jemand jemanden noch mehr weitere weiteres weiteren weiterer zusätzlich zusätzliche zusätzliches zusätzlichen extra frische frisches frischen neue neues neuen saubere sauberes
ein eine einen einem paar und auch das der die den dem mein meine meinem meinen unser unsere unserem unseren in im ins ans auf aufs zimmer bad hier für vorbeibringen hochbringen vorbeischicken schnell gleich lassen
ist sind wohl vielleicht möglich zu leider ja ok reparieren ansehen anschauen nachsehen vorbeikommen kommen techniker würdet wäret nett
hello good evening afternoon please thanks thank you many i we me us my our the a an some another more additional extra spare fresh clean new could can would may might should like love need have has get got bring send
someone somebody up to in for room bathroom here and also of couple is it's its it that there be kind possible if so sorry unfortunately fix repair look at come by over dear reception front desk 'd 's
bonjour bonsoir salut merci beaucoup s'il s'il-te-plaît vous plaît plait svp stp je j' nous on ai avons pourrais pourrions pourriez pouvez peux peut puis pouvons avoir voudrais voudrions aimerais aimerions apporter apportez m' me envoyer
quelqu'un un une des de d' du le la les l' plus en supplémentaire supplémentaires autre autres propre propres dans ma mon notre chambre besoin aurais aurions et aussi il faudrait serait possible si est c' ce qu' malheureusement réparer
s' está están sono hai ha l d m s c j qu ce que there
hola buenos días buenas tardes noches gracias muchas por favor porfa podría podrían podríamos puede pueden puedo podemos quisiera quisiéramos querría me nos gustaría necesito necesitamos necesitaría traer traerme traernos traen traiga traigan
enviar mandar alguien otro otra otros otras más adicional adicionales limpia limpias el los las al del mi nuestra nuestro habitación baño para y también tener recibir hay es se
zweites zweite zweiter second deuxième segunda segundo secondo seconda fehlt fehlen ran run out 've 're 'll manque manquent falta faltan manca mancano nella nello c'è c' qui
ciao salve buongiorno buonasera grazie mille per favore piacere cortesia posso possiamo potrei potremmo potete potreste può potrebbe vorrei vorremmo avere portare portarmi portarci mandare qualcuno ho abbiamo bisogno mi ci serve servono
servirebbe servirebbero altro altra altri altre un' in più pulito puliti il lo gli i le nella nel mia mio nostra camera bagno anche e è del dello della purtroppo si di al
""".split())
_WISH_WORD = re.compile(r"\b(bitte|please|svp|s'il vous pla[iî]t|por favor|porfa|per (favore|piacere|cortesia))\b", _I)
_MISSING = re.compile(r"\bfehl(t|en)\b|\brun? out of\b|\bran out of\b|\bmanque(nt)?\b|\bfaltan?\b|\bmanc(a|ano)\b", _I)
_HOT_WATER = re.compile(r"\b(kein|no|pas d'|no hay|non c'è)\W*(warmes |heißes )?(wasser|hot water|eau chaude|agua caliente|acqua calda)\b", _I)
_NEGATED = re.compile(r"\b(nicht|kein\w*|nie|ohne|statt|not|no|don't|never|without|instead|pas|jamais|sans|sin|nunca|non|senza|mai)\b|n't\b", _I)


@dataclass(frozen=True)
class Wish:
    department: str
    category: str
    description: str
    priority: str
    quantity: int | None = None


def _words(text: str) -> list[str]:
    return re.findall(r"\w+'(?=\w)|'[a-z]+\b|\w+", text.lower().replace("’", "'"))


def _unknown(text: str) -> list[str]:
    return [w for w in _words(text) if w not in _FILLER and w not in _NUMBERS and w.replace("'", "") not in _FILLER]


_MANY = {"towels": ("Handtücher", "towels", "serviettes", "toallas", "asciugamani"), "pillows": ("Kissen", "pillows", "oreillers", "almohadas", "cuscini"),
         "blanket": ("Decken", "blankets", "couvertures", "mantas", "coperte"), "bathrobe": ("Bademäntel", "bathrobes", "peignoirs", "albornoces", "accappatoi")}


def _label(category: str, quantity: int | None, language: str) -> str:
    i = LANGS.index(language if language in LANGS else "en")
    one, many = ITEMS[category][1][i], _MANY.get(category, ITEMS[category][1])[i]
    if category in _UNCOUNTED:
        return one
    return f"1 × {one}" if quantity == 1 else f"{quantity} {many}" if quantity else many


def parse(text: str, language: str | None) -> list[Wish] | None:
    """The requests of a message in which every word is understood – or None: the model reads it."""
    if not 3 <= len(text) <= 160 or "\n" in text.strip() or settled(text) or _CORRECTED.search(text) or not_for_repair(text):
        return None
    text = text.strip()
    return _things(text, language or "en") or _fault(text)


def _things(text: str, language: str) -> list[Wish] | None:
    if _NEGATED.search(text) or not (team_for(text) == "housekeeping" or ("?" not in text and (_WISH_WORD.search(text) or _MISSING.search(text)))):
        return None
    rest, found = text.replace("’", "'"), []
    for category, pattern in _ITEM_RE.items():
        hits = list(pattern.finditer(rest))
        if len(hits) > 1 and category != "toiletries":
            return None  # "a towel … the towel": more than a plain wish
        if hits:
            before = _words(rest[:hits[0].start()])[-4:]
            number = None
            for w in reversed(before):  # "two more fresh towels": the nearest number in front of it
                if w.isdigit() or w in _NUMBERS:
                    number = int(w) if w.isdigit() else _NUMBERS[w]
                    if w not in _NOT_COUNTED or category in _UNCOUNTED:
                        rest = re.sub(rf"\b{re.escape(w)}\b(?=[^\d]{{0,40}}{re.escape(hits[0].group(0))})", " ", rest, count=1, flags=_I)
                    break
                if w not in _FILLER or w in ("und", "and", "et", "y", "e"):
                    break
            found.append((hits[0].start(), category, number))
            rest = pattern.sub(" ", rest)
    if not found or len(found) > 3 or any(n and n > 6 for _, _, n in found):
        return None
    if re.search(r"\d", rest) or any(w in _NUMBERS and w not in _NOT_COUNTED and w not in _FILLER for w in _words(rest)) or _unknown(rest):
        return None
    return [Wish("housekeeping", c, _label(c, n, language), "normal", n) for _, c, n in sorted(found)]


def _fault(text: str) -> list[Wish] | None:
    named = [c for c, p in _DEVICE_RE.items() if p.search(text)]
    if hot := _HOT_WATER.search(text):
        named = ["hot_water"]
    if len(named) != 1 or text.count("?") > 1 or any(p.search(text) for p in _ITEM_RE.values()):
        return None
    if not _DEFECT.search(text) or ("?" in text and not (_DO.search(text) and team_for(text) == "maintenance")):
        return None
    rest = text.replace("’", "'")
    for m in reversed(list(_DEFECT.finditer(rest))):  # to the end of the word: "bouché|e", "intasat|o"
        end = m.end() + len(re.match(r"\w*", rest[m.end():]).group(0))
        rest = f"{rest[:m.start()]} {rest[end:]}"
    for pattern in (_HOT_WATER, *(_DEVICE_RE.values() if hot else [_DEVICE_RE[named[0]]])):
        rest = pattern.sub(" ", rest)
    if re.search(r"\d", rest) or _NEGATED.search(rest) or _unknown(rest):
        return None
    return [Wish("maintenance", named[0], text, "high" if hot else DEVICES[named[0]][1])]


_DONE = {
    "housekeeping": {"de": "Gern! Das Housekeeping ist informiert und bringt Ihnen {things} aufs Zimmer.", "en": "With pleasure! Housekeeping has been informed and will bring {things} to your room.",
                     "fr": "Avec plaisir ! Le service d'étage est prévenu et vous apporte dans votre chambre : {things}.", "es": "¡Con mucho gusto! El personal de limpieza está avisado y le llevará a la habitación: {things}.",
                     "it": "Volentieri! Il servizio ai piani è stato avvisato e le porterà in camera: {things}."},
    "maintenance": {"de": "Das tut mir leid. Die Technik ist informiert und kümmert sich darum.", "en": "I am sorry about that. A technician has been informed and will take care of it.",
                    "fr": "J'en suis désolé. Le service technique est prévenu et s'en occupe.", "es": "Lo siento mucho. El servicio técnico está avisado y se encargará de ello.",
                    "it": "Mi dispiace. Il servizio tecnico è stato avvisato e se ne occuperà."},
}


def done_text(language: str, wishes: list[dict]) -> str:
    things = ", ".join(w["description"] for w in wishes)
    return _DONE[wishes[0]["department"]][language].format(things=things)


# --- Typing errors ----------------------------------------------------------------------------------------------------

_SPELLING = sorted({w for w in """
handtuch handtücher bademantel bademäntel kissen bettdecke toilettenpapier duschgel shampoo babybett hausschuhe fernseher klimaanlage heizung toilette dusche abfluss
towel towels pillow pillows blanket blankets bathrobe slippers shower toilet heating television conditioning
serviette serviettes oreiller oreillers couverture couvertures peignoir savon chauffage climatisation télévision douche toilettes
toalla toallas almohada almohadas albornoz jabón calefacción televisión ducha inodoro acondicionado
asciugamano asciugamani cuscino cuscini accappatoio sapone riscaldamento televisore condizionatore condizionata doccia
""".split()})
_REAL_WORDS = set("tower towers trowel shows showed showers willow kisten küssen ducha duchas douches heading beating heater meeting eating toilets salon saxon saboteur televisions cuscinetto".split())


def _distance(a: str, b: str) -> int:
    """Edits between two words; two swapped letters count as one ("towles")."""
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            best = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, rows[-2][j - 2] + 1)
            row.append(best)
        rows.append(row)
    return rows[-1][-1]


def typos(text: str) -> dict[str, str]:
    """{'hantücher': 'handtücher'} – only words that are close to exactly one thing the hotel has."""
    out = {}
    for word in dict.fromkeys(re.findall(r"[^\W\d_]{5,}", text.lower())):
        if word in _SPELLING or word in _FILLER or word in _REAL_WORDS or any(p.search(word) for p in (*_ITEM_RE.values(), *_DEVICE_RE.values())):
            continue
        near = sorted((d, w) for w in _SPELLING if abs(len(w) - len(word)) <= 2 and (d := _distance(word, w)) <= (1 if len(w) < 8 else 2))
        if near:
            out[word] = near[0][1]
    return out


def correct(text: str) -> str:
    for wrong, right in typos(text).items():
        text = re.sub(rf"\b{wrong}\b", right, text, flags=_I)
    return text


# --- "A burger, but only if it is under 25 euros" ----------------------------------------------------------------------

_AMOUNT = re.compile(r"(\d{1,3})(?:[.,](\d{1,2}))?\s*(€|euros?\b|eur\b)", _I)
_TO_THE_ROOM = re.compile(r"zimmer|\broom\b|chambre|habitación|\bcamera\b|\b(bestell|order|command|pedir|pido|ordin)\w*|send up|\bbring", _I)
_SPECIAL = re.compile(r"\b(ohne|mit|extra|without|with|no|sans|avec|sin|con|senza|statt|dazu|aber bitte|allerg\w*|vegan\w*|und|and|et|y)\b", _I)


@dataclass(frozen=True)
class LimitedOrder:
    menu_item_id: int
    names: dict[str, str] = field(compare=False)
    price: float
    limit: float

    @property
    def fits(self) -> bool:
        return self.price <= self.limit


def limited_order(conn: sqlite3.Connection, text: str) -> LimitedOrder | None:
    """One dish to the room with a price limit. The arithmetic belongs in code – and the guest still confirms the order in the dialog."""
    if "?" in text or len(text) > 160 or not _LIMIT.search(text) or not _TO_THE_ROOM.search(text) or _SPECIAL.search(text) or len(amounts := _AMOUNT.findall(text)) != 1:
        return None
    said = set(re.findall(r"\w{4,}", re.sub(r"\bhamburg(er|uesa)s?\b", "burger", text.lower()))) - {"aufs", "zimmer", "room", "your", "with", "frisch", "fresh"}
    numbers = [w for w in _words(_AMOUNT.sub(" ", text)) if w.isdigit() or _NUMBERS.get(w, 1) > 1]
    scored = []
    for m in conn.execute("SELECT id, name_de, name_en, price FROM menu_items WHERE room_service = 1"):
        words = set(re.findall(r"\w{4,}", f"{m['name_de']} {m['name_en']}".lower()))
        if hits := len(words & said):
            scored.append((hits, m))
    scored.sort(key=lambda x: -x[0])
    if not scored or numbers or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None  # nothing, two dishes that fit equally well, or a quantity
    m, (whole, cents, _) = scored[0][1], amounts[0]
    return LimitedOrder(m["id"], {"de": m["name_de"]} | {x: m["name_en"] for x in LANGS[1:]}, m["price"], float(f"{whole}.{cents or 0}"))


_TOO_EXPENSIVE = {
    "de": "{name} kostet {price} € und liegt damit über Ihrer Grenze von {limit} €. Ich habe deshalb nichts bestellt. Möchten Sie etwas anderes aus der Karte?",
    "en": "{name} costs €{price}, which is above your limit of €{limit}, so I have not ordered anything. Would you like something else from the menu?",
    "fr": "{name} coûte {price} €, ce qui dépasse votre limite de {limit} €. Je n'ai donc rien commandé. Souhaitez-vous autre chose de la carte ?",
    "es": "{name} cuesta {price} € y supera su límite de {limit} €, así que no he pedido nada. ¿Desea otra cosa de la carta?",
    "it": "{name} costa {price} €, più del suo limite di {limit} €, quindi non ho ordinato nulla. Desidera qualcos'altro dal menù?"}


def too_expensive_text(language: str, order: LimitedOrder) -> str:
    def money(v: float) -> str:
        s = f"{v:.2f}" if v % 1 else f"{v:.0f}"
        return s if language == "en" else s.replace(".", ",")
    return _TOO_EXPENSIVE[language].format(name=order.names[language], price=money(order.price), limit=money(order.limit))


__all__ = ["LimitedOrder", "Wish", "correct", "done_text", "heating_fault", "limited_order", "parse", "too_expensive_text", "typos"]
