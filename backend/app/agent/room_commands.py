"""Plain room commands without the language model (Version 12): "Licht aus und Vorhänge zu", "Heizung auf 21 Grad", "do not disturb".

Learning note – when is a rule better than a model? When a sentence can only mean one thing. "Lights off" needs no intelligence, but it
needs to happen NOW: nobody waits three seconds for the dark. The rule here is strict on purpose. Every single word of the message must be
known – a device, an action, a number or politeness. One word more ("the lights don't go off", "lights off, and when is breakfast?") and
the message goes the normal way to the model. So the rule never has to understand a "not": it simply does not know the word.
"""

import re
from dataclasses import dataclass

from app.hotel.room_control import MAX_TEMP, MIN_TEMP

_NUMBER = re.compile(r"\d{1,3}(?:[.,]\d)?")

# token → words, per language. Longer phrases are tried first; everything else must be a filler word.
_WORDS: dict[str, dict[str, str]] = {
    "de": {
        "scene:off": "alles aus|alle lichter aus|alles licht aus", "scene:night": "nachtmodus|schlafmodus|schlaflicht|(ganz )?dunkel",
        "scene:movie": "kinomodus|filmmodus|filmabend|kinolicht|filmlicht", "scene:cosy": "gemütlich(es|er)?( licht)?|romantisch(es)?( licht)?|stimmungslicht",
        "scene:reading": "lesemodus|zum lesen", "scene:bright": "(ganz )?hell|volles licht",
        "ceiling": "deckenlicht|deckenlampe|deckenleuchte|hauptlicht|große[sn]? licht",
        "bedside": "nachttischlampen?|nachttischlicht|bettlampen?|leselampen?|leselicht|nachtlicht|(licht|lampe) am bett", "lights": "lichter|licht|lampen?|beleuchtung",
        "curtain": "vorhänge|vorhang|gardinen?|rollos?|jalousien?|rollläden|rollladen", "heating": "heizung|(raum|zimmer)?temperatur|klimaanlage|klima|thermostat",
        "dnd": "(bitte )?nicht[ -]stören([ -]schild)?", "on": "an|ein|anmachen|einschalten|anschalten|anzuschalten", "off": "aus|ab|ausmachen|ausschalten|abschalten",
        "warmer": "wärmer", "colder": "kälter|kühler", "brighter": "heller", "darker": "dunkler|dimmen|dimme|dimm|gedimmt",
        "open": "auf(?! ?\\d)|aufmachen|aufziehen|öffnen|öffne", "close": "zu|zumachen|zuziehen|schließen|schließe|schliessen|schliesse",
        "up": "höher|hoch|hochdrehen|hochfahren|rauf|aufdrehen|erhöhen|erhöhe", "down": "niedriger|runter|herunter|runterdrehen|runterfahren|senken|senke|reduzieren",
        "half": "halb(hoch)?|zur hälfte", "to": "auf", "deg": "grad( celsius)?|°( ?c)?", "pct": "prozent|%", "and": "und|sowie|dann",
        "fill": "bitte|mal|mir|uns|doch|kurz|jetzt|schnell|das|die|den|der|dem|es|im|in|meinem|meinen|meine|unserem|unsere|zimmer|raum|hier|alle|alles|ganz|können|könnten|kannst|"
                "könntest|sie|du|ihr|wir|mach|mache|machen|stell|stelle|stellen|schalt|schalte|schalten|dreh|drehe|drehen|setz|setze|setzen|zieh|ziehe|ziehen|fahr|fahre|fahren|"
                "würden|würdest|hallo|hey|danke|wieder|gerne?|ich|hätten?|möchten?|um|ein bisschen|ein wenig|ein klein wenig|etwas|bisschen|leicht|komplett|nochmal|noch",
        "ask": "(wie (warm|kalt) ist es( (gerade|jetzt|denn))?( (hier|bei mir|in meinem zimmer|im zimmer))?|(welche|wie ist die) temperatur (ist|hat es)? ?(gerade )?(hier|im zimmer|in meinem zimmer))"},
    "en": {
        "scene:off": "everything off|all lights off", "scene:night": "night mode|sleep mode|dark", "scene:movie": "(movie|cinema) (mode|night|light)", "scene:cosy": "co[sz]y( light)?|romantic( light)?",
        "scene:reading": "reading mode", "scene:bright": "bright|full light",
        "ceiling": "(ceiling|main|overhead|big) (lights?|lamps?)", "bedside": "(bedside|reading|night ?stand|bed) ?(lights?|lamps?)", "lights": "lights?|lamps?|lighting",
        "curtain": "curtains?|blinds?|drapes|shades?", "heating": "heating|heater|heat|(room )?temperature|thermostat|air ?con(ditioning|ditioner)?|a/?c",
        "dnd": "(please )?(do not|don'?t) disturb( (me|us|sign|mode))?|dnd", "on": "on", "off": "off", "warmer": "warmer", "colder": "colder|cooler", "brighter": "brighter",
        "darker": "darker|dim|dimmer|dimmed", "open": "open", "close": "closed?|shut|draw", "up": "up|higher|increase|raise", "down": "down|lower|decrease|reduce",
        "half": "half( ?way)?", "to": "to|at", "deg": "degrees?( celsius)?|°( ?c)?|celsius", "pct": "per ?cent|%", "and": "and|then",
        "fill": "please|the|my|our|in|room|can|could|would|you|turn|switch|set|put|make|it|a|an|bit|little|slightly|just|now|for|me|us|all|hi|hello|hey|thanks|thank|i|want|i'd|like|have|here|by|again|this|completely|fully",
        "ask": "(how (warm|cold) is it( right now)?( (here|in here|in my room|in the room))?|what('s| is) the (room )?temperature( (here|in my room|in the room))?)"},
    "fr": {
        "scene:off": "tout éteindre|éteignez tout|éteins tout", "scene:night": "mode nuit|sombre", "scene:movie": "mode (cinéma|film)", "scene:cosy": "(lumière )?(tamisée|douce)|ambiance (douce|romantique)",
        "scene:reading": "mode lecture", "scene:bright": "pleine lumière",
        "ceiling": "plafonnier|lumière (principale|du plafond)|lampe du plafond", "bedside": "lampes? de chevet|liseuse|lumière de (chevet|lecture)", "lights": "lumières?|lampes?|éclairage",
        "curtain": "rideaux?|stores?|volets?", "heating": "chauffage|température|climatisation|clim|thermostat|radiateur",
        "dnd": "ne pas (me |nous )?déranger|ne (me|nous) dérangez pas", "on": "allumer?|allumez|allumée?s?", "off": "éteins|éteindre|éteignez|éteinte?s?|couper?|coupez",
        "warmer": "plus chaud", "colder": "plus (froid|frais)", "brighter": "plus (clair|lumineux|de lumière)", "darker": "plus sombre|tamise[rz]?|moins de lumière",
        "open": "ouvrez|ouvrir|ouvre|ouverts?", "close": "fermez|fermer?|fermés?|tirez|tirer?", "up": "montez|monter?|augmentez|augmenter?|plus (haut|fort)", "down": "baissez|baisser?|diminuez|diminuer?|réduisez|réduire|moins (haut|fort)",
        "half": "à moitié|à demi", "to": "à|sur|au", "deg": "degrés?|°( ?c)?", "pct": "pour ?cent|%", "and": "et|puis",
        "fill": "s'il (vous|te) plaît|svp|stp|le|la|les|l'|un|une|peu|de|du|des|dans|ma|mon|mes|notre|chambre|pouvez|pourriez|peux|pourrais|vous|tu|moi|me|nous|mets|mettez|mettre|règle|réglez|régler|"
                "bonjour|bonsoir|merci|légèrement|je|voudrais|veux|toutes?|tous|ici|encore",
        "ask": "(il fait combien( de degrés)?|quelle (est la )?température (fait-il|il fait)?)( (ici|dans ma chambre|dans la chambre))?"},
    "es": {
        "scene:off": "apaga(r)? todo|todo apagado|apague todo", "scene:night": "modo noche|oscuro", "scene:movie": "modo (cine|película)", "scene:cosy": "luz (suave|tenue|acogedora|romántica)",
        "scene:reading": "modo lectura", "scene:bright": "toda la luz",
        "ceiling": "(luz|lámpara) (del techo|principal)", "bedside": "lámpara de (la )?(noche|mesilla|mesita)|luz de (lectura|noche)|lamparita", "lights": "luces|luz|lámparas?|iluminación",
        "curtain": "cortinas?|persianas?|estores?", "heating": "calefacción|temperatura|aire( acondicionado)?|termostato|climatización",
        "dnd": "no molest(ar|en)|no (me|nos) molesten", "on": "enciende[rn]?|encienda|encender|prende[rn]?", "off": "apaga[rdn]?|apague",
        "warmer": "más (calor|caliente|cálid[oa])", "colder": "más (frío|fresc[oa])", "brighter": "más (luz|brillo|clar[oa]|luminos[oa])", "darker": "más oscur[oa]|menos luz|atenúa|atenuar",
        "open": "abre[n]?|abrir|abra", "close": "cierra[n]?|cerrar|cierre", "up": "sube[n]?|subir|suba|aumenta[r]?|más alt[oa]", "down": "baja[rn]?|baje|reduce|reducir|más baj[oa]",
        "half": "a la mitad|a medias", "to": "a|al", "deg": "grados?|°( ?c)?", "pct": "por ?ciento|%", "and": "y|luego",
        "fill": "por favor|el|la|los|las|un|una|poco|puede[s]?|podría[s]?|en|mi|nuestra|habitación|cuarto|de|del|me|nos|pon|ponga|poner|hola|buenas|noches|gracias|quiero|quisiera|todas|otra|vez",
        "ask": "(qué temperatura (hace|hay)|cuántos grados hay)( (aquí|en mi habitación|en la habitación))?"},
    "it": {
        "scene:off": "spegni tutto|spenga tutto|tutto spento", "scene:night": "modalità notte|buio", "scene:movie": "modalità (cinema|film)", "scene:cosy": "luce (soffusa|morbida|romantica)",
        "scene:reading": "modalità lettura", "scene:bright": "tutta la luce",
        "ceiling": "luce (principale|del soffitto)|lampadario|plafoniera", "bedside": "lampad[ae] (da|sul) comodino|abat-?jour|(luce|lampada) da lettura", "lights": "luci|luce|lampade?|illuminazione",
        "curtain": "tende|tenda|tapparell[ae]|persian[ae]", "heating": "riscaldamento|temperatura|aria condizionata|climatizzatore|condizionatore|termostato|clima",
        "dnd": "non disturb(are|ate)|non (mi|ci) disturbate", "on": "accend[iae]|accendere|accenda|acces[aeoi]", "off": "spegn[iae]|spegnere|spenga|spent[aeoi]",
        "warmer": "più cald[oa]", "colder": "più (fredd[oa]|fresc[oa])", "brighter": "più (luce|luminos[oa]|chiar[oa])", "darker": "più (scur[oa]|bui[oa])|meno luce|attenua(re)?",
        "open": "apr[iae]|aprire|apra|apert[aeoi]", "close": "chiud[iae]|chiudere|chiuda|chius[aeoi]", "up": "alza(re)?|alzi|aumenta(re)?|aumenti|più alt[oa]", "down": "abbassa(re)?|abbassi|riduc[ia]|ridurre|più bass[oa]",
        "half": "a metà", "to": "a", "deg": "gradi?|°( ?c)?", "pct": "per ?cento|%", "and": "e|poi",
        "fill": "per (favore|piacere)|il|lo|la|le|gli|i|l'|un|una|po'?|di|della|delle|in|nella|mia|nostra|camera|stanza|può|puoi|potrebbe|potresti|mi|ci|metti|metta|mettere|imposta(re)?|imposti|porta|ciao|"
                "buongiorno|buonasera|grazie|vorrei|tutte|poco|ancora|qui",
        "ask": "(che temperatura c'è|quanti gradi ci sono)( (qui|in camera|nella mia camera|nella camera))?"},
}
_ORDER = ("scene:off", "scene:night", "scene:movie", "scene:cosy", "scene:reading", "scene:bright", "dnd", "ceiling", "bedside", "warmer", "colder", "brighter", "darker", "up", "down", "half",
          "lights", "curtain", "heating", "on", "off", "open", "close", "deg", "pct", "and", "to", "fill")
_PATTERNS = {lang: [(name, re.compile(rf"(?:{words[name]})(?!\w)", re.IGNORECASE)) for name in _ORDER] for lang, words in _WORDS.items()}
_ASK = {lang: re.compile(rf"\W*(?:{words['ask']})\W*", re.IGNORECASE) for lang, words in _WORDS.items()}
_DEVICES = ("ceiling", "bedside", "lights", "curtain", "heating")
_STEPS = {"brighter": 25, "darker": -25}
WARMER = 2.0


@dataclass(frozen=True)
class Command:
    language: str
    changes: dict  # arguments of room_control.change; ("+", x) = relative to the current value
    ask: bool = False  # only the temperature was asked for


def _tokens(text: str, language: str) -> list[tuple[str, float | None]] | None:
    """The message as known words – None as soon as one word is unknown."""
    out: list[tuple[str, float | None]] = []
    i = 0
    while i < len(text):
        if text[i] in ",;.!":
            out.append(("and", None))
        elif text[i] in " \t\n?-–…'’:":
            pass
        elif m := _NUMBER.match(text, i):
            out.append(("number", float(m.group().replace(",", "."))))
            i = m.end()
            continue
        else:
            best = None  # the longest known phrase at this place
            for name, pattern in _PATTERNS[language]:
                if (m := pattern.match(text, i)) and (best is None or m.end() > best[1]):
                    best = (name, m.end())
            if best is None:
                return None
            if best[0] != "fill":
                out.append((best[0], None))
            i = best[1]
            continue
        i += 1
    return out


def _part(tokens: list[tuple[str, float | None]], inherited: str | None) -> dict | None:
    """One instruction ("Vorhänge zu") → arguments of `change`, None if it is not clear."""
    names = [n for n, _ in tokens]
    numbers = [v for n, v in tokens if n == "number"]
    devices = [n for n in names if n in _DEVICES]
    action = next((n for n in names if n in ("on", "off", "open", "close", "up", "down", "half", "warmer", "colder", "brighter", "darker")), None)
    actions = {n for n in names if n in ("on", "off", "open", "close", "up", "down", "half", "warmer", "colder", "brighter", "darker")}
    scene = next((n[6:] for n in names if n.startswith("scene:")), None)
    if "half" in actions and len(actions) == 2 and actions & {"open", "close"}:  # "open the curtains halfway"
        action, actions = "half", {"half"}
    if len(numbers) > 1 or len(set(devices)) > 1 or len(actions) > 1:
        return None
    number = numbers[0] if numbers else None
    if "dnd" in names:
        return None if devices or number is not None else {"door_sign": "none" if action == "off" else "dnd"}
    if scene:
        return None if number is not None or (devices and devices[0] == "heating") or action == "close" else {"scene": scene}
    device = devices[0] if devices else None
    if device is None:  # "etwas wärmer bitte", "21 Grad", "heller"
        device = "heating" if action in ("warmer", "colder") or ("deg" in names and number is not None) else "lights" if action in ("brighter", "darker") else None
        if device is None:
            return None
    action = action or (None if number is not None else inherited)
    if device == "heating":
        return _heating(action, number, names)
    if "deg" in names:
        return None
    if device == "curtain":
        if number is not None:
            return {"curtain": number} if number <= 100 and ("pct" in names or "to" in names) else None
        value = {"open": 100, "on": None, "up": 100, "close": 0, "down": 0, "half": 50}.get(action or "")
        return None if value is None else {"curtain": value}
    lamps = {"lights": ("ceiling", "bedside")}.get(device, (device,))
    if number is not None:
        return {lamp: number for lamp in lamps} if number <= 100 and ("pct" in names or "to" in names) and action not in ("on", "off", "open", "close") else None
    if action in ("on", "off"):
        return {lamp: 0 if action == "off" else (80 if lamp == "ceiling" else 60) for lamp in lamps}
    if action == "half":
        return dict.fromkeys(lamps, 50)
    step = _STEPS.get({"up": "brighter", "down": "darker"}.get(action or "", action or ""))
    return None if step is None else {lamp: ("+", step) for lamp in lamps}


def _heating(action: str | None, number: float | None, names: list[str]) -> dict | None:
    if "pct" in names or action in ("open", "close", "half", "brighter", "darker"):
        return None
    if number is not None:
        if 10 <= number <= 35:
            return {"target_temp": number}
        if number <= 8 and action in ("up", "warmer", "down", "colder"):  # "2 Grad wärmer"
            return {"target_temp": ("+", number if action in ("up", "warmer") else -number)}
        return None
    if action in ("up", "warmer", "down", "colder"):
        return {"target_temp": ("+", WARMER if action in ("up", "warmer") else -WARMER)}
    return {"on": {"target_temp": 21.0}, "off": {"target_temp": MIN_TEMP}}.get(action or "")


def parse(text: str, hint: str | None = None) -> Command | None:
    """The command if the whole message is nothing else, otherwise None."""
    text = " ".join(text.split())
    if not 3 <= len(text) <= 120:
        return None
    for language in sorted(_WORDS, key=lambda code: code != hint):
        if _ASK[language].fullmatch(text):
            return Command(language, {}, ask=True)
        tokens = _tokens(text, language)
        if not tokens or all(n in ("and", "to") for n, _ in tokens):
            continue
        parts: list[list] = [[]]
        for token in tokens:
            if token[0] == "and":
                parts.append([])
            else:
                parts[-1].append(token)
        parts = [p for p in parts if p]
        changes: dict = {}
        for i, part in enumerate(parts):  # "Licht und Nachttischlampe aus": a device without a verb takes the next one
            following = next((n for later in parts[i + 1:] for n, _ in later if n in ("on", "off", "open", "close")), None)
            if (one := _part(part, following)) is None:
                break
            changes |= one
        else:
            return Command(language, changes)
    return None


def resolve(changes: dict, state: dict) -> dict:
    """Relative wishes ("a bit warmer") → absolute values."""
    out = {}
    for name, value in changes.items():
        if isinstance(value, tuple):
            now = state[name]
            value = min(MAX_TEMP + 1, max(MIN_TEMP - 1, now + value[1])) if name == "target_temp" else min(100, max(5 if now else 0, now + value[1]))
        out[name] = value
    return out


# --- What the guest reads -----------------------------------------------------------------------------------------

_SAY = {
    "de": {"lights_off": "Das Licht ist aus.", "lights": "Das Licht ist an: Decke {ceiling} %, Nachttisch {bedside} %.", "ceiling_off": "Das Deckenlicht ist aus.", "ceiling": "Das Deckenlicht steht auf {ceiling} %.",
           "bedside_off": "Die Nachttischlampe ist aus.", "bedside": "Die Nachttischlampe steht auf {bedside} %.",
           "curtain_open": "Die Vorhänge sind offen.", "curtain_closed": "Die Vorhänge sind zu.", "curtain": "Die Vorhänge sind zu {curtain} % offen.",
           "temp": "Die Temperatur ist auf {target} °C eingestellt.", "temp_soon": "Gerade sind es {current} °C, in etwa {minutes} Minuten ist es so weit.", "too_warm": "Mehr als {max} °C lässt die Anlage nicht zu.", "too_cold": "Weniger als {min} °C lässt die Anlage nicht zu.",
           "dnd": "„Bitte nicht stören“ ist an. Bis Sie es ausschalten, klopft niemand bei Ihnen.", "none": "„Bitte nicht stören“ ist aus.", "clean": "Das Housekeeping weiß Bescheid und kommt zum Reinigen.",
           "failed_light": "Das Licht reagiert leider nicht. Die Technik ist schon informiert (Anfrage #{id}).", "failed_curtain": "Der Vorhang reagiert leider nicht. Die Technik ist schon informiert (Anfrage #{id}).",
           "failed_heating": "Die Heizung ist gerade gestört, die Technik ist schon informiert (Anfrage #{id}).", "ask": "In Ihrem Zimmer sind es gerade {current} °C, eingestellt sind {target} °C."},
    "en": {"lights_off": "The lights are off.", "lights": "The lights are on: ceiling {ceiling}%, bedside {bedside}%.", "ceiling_off": "The ceiling light is off.", "ceiling": "The ceiling light is at {ceiling}%.",
           "bedside_off": "The bedside lamp is off.", "bedside": "The bedside lamp is at {bedside}%.",
           "curtain_open": "The curtains are open.", "curtain_closed": "The curtains are closed.", "curtain": "The curtains are {curtain}% open.",
           "temp": "The temperature is set to {target} °C.", "temp_soon": "It is {current} °C right now and will take about {minutes} minutes.", "too_warm": "The system does not go above {max} °C.", "too_cold": "The system does not go below {min} °C.",
           "dnd": "“Do not disturb” is on. Nobody will knock until you switch it off.", "none": "“Do not disturb” is off.", "clean": "Housekeeping knows and will come to clean your room.",
           "failed_light": "I'm sorry, the light is not responding. Maintenance already knows (request #{id}).", "failed_curtain": "I'm sorry, the curtain is not responding. Maintenance already knows (request #{id}).",
           "failed_heating": "The heating has a fault at the moment, maintenance already knows (request #{id}).", "ask": "It is {current} °C in your room right now, set to {target} °C."},
    "fr": {"lights_off": "La lumière est éteinte.", "lights": "La lumière est allumée : plafonnier {ceiling} %, chevet {bedside} %.", "ceiling_off": "Le plafonnier est éteint.", "ceiling": "Le plafonnier est à {ceiling} %.",
           "bedside_off": "La lampe de chevet est éteinte.", "bedside": "La lampe de chevet est à {bedside} %.",
           "curtain_open": "Les rideaux sont ouverts.", "curtain_closed": "Les rideaux sont fermés.", "curtain": "Les rideaux sont ouverts à {curtain} %.",
           "temp": "La température est réglée sur {target} °C.", "temp_soon": "Il fait actuellement {current} °C, comptez environ {minutes} minutes.", "too_warm": "L'installation ne dépasse pas {max} °C.", "too_cold": "L'installation ne descend pas en dessous de {min} °C.",
           "dnd": "« Ne pas déranger » est activé. Personne ne frappera tant que vous ne l'aurez pas désactivé.", "none": "« Ne pas déranger » est désactivé.", "clean": "Le service d'étage est prévenu et viendra faire votre chambre.",
           "failed_light": "La lumière ne répond malheureusement pas. Le service technique est déjà prévenu (demande n° {id}).", "failed_curtain": "Le rideau ne répond malheureusement pas. Le service technique est déjà prévenu (demande n° {id}).",
           "failed_heating": "Le chauffage est en panne pour le moment, le service technique est déjà prévenu (demande n° {id}).", "ask": "Il fait actuellement {current} °C dans votre chambre, réglage {target} °C."},
    "es": {"lights_off": "La luz está apagada.", "lights": "La luz está encendida: techo {ceiling} %, mesilla {bedside} %.", "ceiling_off": "La luz del techo está apagada.", "ceiling": "La luz del techo está al {ceiling} %.",
           "bedside_off": "La lámpara de noche está apagada.", "bedside": "La lámpara de noche está al {bedside} %.",
           "curtain_open": "Las cortinas están abiertas.", "curtain_closed": "Las cortinas están cerradas.", "curtain": "Las cortinas están abiertas al {curtain} %.",
           "temp": "La temperatura está ajustada a {target} °C.", "temp_soon": "Ahora hay {current} °C, tardará unos {minutes} minutos.", "too_warm": "El sistema no pasa de {max} °C.", "too_cold": "El sistema no baja de {min} °C.",
           "dnd": "«No molestar» está activado. Nadie llamará a su puerta hasta que lo desactive.", "none": "«No molestar» está desactivado.", "clean": "El servicio de limpieza está avisado y vendrá a limpiar.",
           "failed_light": "Lo siento, la luz no responde. Mantenimiento ya está avisado (solicitud n.º {id}).", "failed_curtain": "Lo siento, la cortina no responde. Mantenimiento ya está avisado (solicitud n.º {id}).",
           "failed_heating": "La calefacción tiene una avería en este momento, mantenimiento ya está avisado (solicitud n.º {id}).", "ask": "Ahora hay {current} °C en su habitación, ajustada a {target} °C."},
    "it": {"lights_off": "La luce è spenta.", "lights": "La luce è accesa: soffitto {ceiling} %, comodino {bedside} %.", "ceiling_off": "La luce del soffitto è spenta.", "ceiling": "La luce del soffitto è al {ceiling} %.",
           "bedside_off": "La lampada da comodino è spenta.", "bedside": "La lampada da comodino è al {bedside} %.",
           "curtain_open": "Le tende sono aperte.", "curtain_closed": "Le tende sono chiuse.", "curtain": "Le tende sono aperte al {curtain} %.",
           "temp": "La temperatura è impostata su {target} °C.", "temp_soon": "Ora ci sono {current} °C, ci vorranno circa {minutes} minuti.", "too_warm": "L'impianto non supera i {max} °C.", "too_cold": "L'impianto non scende sotto i {min} °C.",
           "dnd": "«Non disturbare» è attivo. Nessuno busserà finché non lo disattiva.", "none": "«Non disturbare» è disattivato.", "clean": "Il servizio pulizie è avvisato e verrà a sistemare la camera.",
           "failed_light": "Purtroppo la luce non risponde. La manutenzione è già avvisata (richiesta n. {id}).", "failed_curtain": "Purtroppo la tenda non risponde. La manutenzione è già avvisata (richiesta n. {id}).",
           "failed_heating": "Il riscaldamento al momento è guasto, la manutenzione è già avvisata (richiesta n. {id}).", "ask": "Nella sua camera ora ci sono {current} °C, impostati {target} °C."},
}
_SPOKEN = {"de": {"°C": "Grad", " %": " Prozent"}, "en": {"°C": "degrees", "%": " percent"}, "fr": {"°C": "degrés", " %": " pour cent"}, "es": {"°C": "grados", " %": " por ciento"}, "it": {"°C": "gradi", " %": " per cento"}}


def _degrees(value: float, language: str) -> str:
    text = f"{value:g}"
    return text if language == "en" else text.replace(".", ",")


def describe(result: dict, language: str, voice: bool = False) -> str:
    """The result of `room_control.change` in one to three sentences – only what really happened."""
    say, done = _SAY.get(language, _SAY["en"]), result.get("changed", {})
    values = {k: result[k] for k in ("ceiling", "bedside", "curtain")} | {
        "target": _degrees(result["target_temp"], language), "current": _degrees(result["current_temp"], language), "minutes": result["minutes_to_target"],
        "min": f"{MIN_TEMP:g}", "max": f"{MAX_TEMP:g}"}
    lines: list[str] = []
    if "changed" not in result:
        lines.append(say["ask"])
    if "ceiling" in done and "bedside" in done:
        lines.append(say["lights_off" if not result["ceiling"] and not result["bedside"] else "lights"])
    else:
        lines += [say[lamp if result[lamp] else f"{lamp}_off"] for lamp in ("ceiling", "bedside") if lamp in done]
    if "curtain" in done:
        lines.append(say["curtain_open" if result["curtain"] == 100 else "curtain_closed" if result["curtain"] == 0 else "curtain"])
    if "target_temp" in done:
        if result.get("limited"):
            lines.append(say["too_warm" if result["target_temp"] == MAX_TEMP else "too_cold"])
        lines.append(say["temp"])
        if result["minutes_to_target"]:
            lines.append(say["temp_soon"])
    if "door_sign" in done:
        lines.append(say[done["door_sign"]])
    text = " ".join(lines).format(**values)
    broken = {f["device"]: f["request_id"] for f in result.get("failed", [])}
    if ("target_temp" in done or "changed" not in result) and (f := next((f for f in result.get("faults", []) if f["device"] == "heating"), None)):
        broken["heating"] = f["request_id"]
    text = " ".join([text, *(say[f"failed_{device}"].format(id=request) for device, request in broken.items())]).strip()
    if voice:
        for sign, word in _SPOKEN.get(language, {}).items():
            text = text.replace(sign, word)
        text = re.sub(r" ?\([^)]*#[^)]*\)| ?\([^)]*n[.°º][^)]*\)", "", text)  # nobody wants to hear a request number
    return text
