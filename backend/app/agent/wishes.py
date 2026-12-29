"""Which team does this message need? Rules only, no model (Version 12.15).

Learning note: the emergency mode asked "is there a question mark?" and took every "Could you bring me towels?" for a question. But
politeness turns nearly every wish into a question. What separates them is not the punctuation: a wish names something the hotel
should DO (bring, send, "can I have"), a question asks for a FACT (when, how much, is there). When the rules see neither, they say so
(None) – and the message goes to the front desk, where a person reads it.
"""

import re

from app.agent.answers import kind_of_question

_I = re.IGNORECASE


def _any(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), _I)


_NOT_CLEANED = _any(
    r"\b(nicht|nie|nichts)\s+(\w+\s+){0,2}(geputzt|gereinigt|sauber ?gemacht|aufgeräumt)\b(?!\s+(zu\s+)?werden)", r"\b(niemand|keiner)\b.{0,40}\b(geputzt|gereinigt|sauber ?(zu )?(ge)?machen|sauber ?gemacht|aufgeräumt)\b",
    r"\bungeputzt", r"\b(not|n't|never)\s+(yet\s+)?(been\s+)?(properly\s+|yet\s+)?(cleaned|made up|tidied)\b", r"\b(nobody|no one|no-one)\b.{0,20}\b(cleaned|made up|tidied)\b",
    r"\b(pas|jamais)\s+(encore\s+)?(été\s+)?(bien\s+)?nettoy[ée]", r"\bpersonne n'a.{0,15}nettoy", r"\bménage n'a.{0,20}\bfait\b",
    r"\bno (se )?(han?|está|fue)\s+(\w+\s+)?limpi", r"\bnadie ha.{0,15}limpiado", r"\bsin limpiar\b",
    r"\bnon\s+(è|hanno|ha)\s+(\w+\s+){0,2}(pulit|rifatt)", r"\bnessuno ha.{0,15}pulito",
    r"\b(zimmer|bad|badezimmer|bett|bettwäsche|dusche|toilette|boden)\b.{0,25}\b(schmutzig|dreckig)", r"\b(schmutzig|dreckig)\w*\s+(zimmer|bad|bett|dusche|toilette)",
    r"\b(room|bathroom|bed|sheets?|shower|toilet|floor)\b.{0,20}\b(dirty|filthy)\b", r"\b(dirty|filthy)\s+(room|bathroom|bed|sheets?|shower|toilet|floor)\b",
    r"\b(chambre|salle de bains?|douche|draps?|toilettes)\b.{0,20}\bsales?\b", r"\b(habitación|baño|cama|sábanas|ducha)\b.{0,20}\bsuci[oa]s?\b", r"\b(camera|bagno|letto|lenzuola|doccia)\b.{0,20}\bsporc[oahi]")
# a message with one of these needs the front desk, whatever else it says
_FOR_THE_DESK = _any(r"\blaut\b|lärm|gröl|\b(noise|noisy|loud)\b|bruit|bruyant|ruido|rumor", r"manager|hotelleitung|\bchef\b|direktion|direction\b|direcci[oó]n|direzione",
                     r"rechnung|erstatt|geld zurück|\bbill\b|refund|facture|rembours|factura|reembols|rimbors")
_NO_REPAIR = _any(r"schlüssel|\bkarte\b|kreditkarte|\bkey\b|key ?card|\bcard\b|\bcarte\b|\bclé\b|tarjeta|\bllave|\bcarta\b|\btessera\b|\bchiave", r"\b(app|website|webseite)\b",
                  r"\b(arm|bein|fuß|knöchel|leg|ankle|foot|wrist|bras|jambe|cheville|brazo|pierna|tobillo|braccio|gamba|caviglia)\b")
_BULB = _any(r"glühbirne|leuchtmittel|light ?bulb|\bampoule|bombilla|lampadina")
_DEFECT = _any(
    r"kaputt|defekt|flacker|klemmt|verstopft|nur (noch )?(warme|kalte) luft|undicht|tropft|stromausfall", r"\b(funktioniert|geht|läuft|kühlt|heizt|spült|startet|schließt|springt)\s+(\w+\s+){0,3}nicht\b(?!\s+(gut|um|darum))",
    r"\b(wird|bleibt|werden|bleiben)\s+(\w+\s+){0,2}(nicht (warm|kalt|heiß)|kalt)\b",
    r"\bkein(e|en)?\s+(warmes wasser|heißes wasser|strom|bild|ton|empfang|wlan|internet)\b",
    r"\b(not|n't) (seem|appear) to (be )?work|flicker|\bis (stuck|jammed)\b|broken|out of order|clogged|blocked|leaking|dripping", r"\b(not|isn't|aren't|doesn't|don't|won't|stopped)\s+(\w+\s+)?(work\w*|turn on|switch on|heat\w*|cool\w*|flush\w*|drain\w*|start\w*)\b",
    r"\bno (hot water|power|electricity|signal|internet)\b", r"en panne|cassée?s?\b|bloquée?s?\b|bouch[ée]|\bfuit\b", r"\bn(e|')\s?(marche|fonctionne|s'allume|chauffe|refroidit|coule)\w*\s+(\w+\s+)?(pas|plus)\b",
    r"\bpas d'(eau chaude|électricité|internet)", r"\bno (se )?(funciona|enciende|enfría|calienta|va)\w*\b(?! a\b)|sin funcionar|estropea|averiad|\brot[oa]\b|atascad|gotea", r"\bno hay (agua caliente|luz|internet)\b",
    r"\bnon (si )?(funziona|accende|raffredda|scalda|va)\w*\b(?! bene)|guast|\brott[oa]\b|intasat|perde acqua", r"\bnon c'è (acqua calda|corrente|internet)\b")
_THINGS = _any(
    r"handt[uü]ch|kissen|bettdecke|\bdecken?\b|bettwäsche|laken|babybett|kinderbett|toilettenpapier|klopapier|seife|shampoo|duschgel|bademantel|bademäntel|hausschuhe|bügeleisen|föhn|kleiderbügel|zahnbürste|zahnpasta|adapter|ladekabel|reinig|putzen",
    r"towel|pillow|blanket|duvet|\bsheets?\b|baby ?cot|\bcrib\b|toilet paper|\bsoap\b|shower gel|bathrobe|slippers|\biron\b|hair ?dryer|hangers?\b|toothbrush|toothpaste|charger|\bclean(ed|ing)?\b",
    r"serviette|oreiller|couverture|couette|\bdraps?\b|lit (bébé|pour bébé)|papier toilette|savon|gel douche|peignoir|chaussons|fer à repasser|sèche-cheveux|cintres?|brosse à dents|dentifrice|chargeur|nettoyer|ménage",
    r"toalla|almohada|\bmantas?\b|edred|sábana|cuna|papel higiénico|jabón|champú|gel de ducha|albornoz|zapatillas|plancha|secador|percha|cepillo de dientes|pasta de dientes|cargador|limpiar|limpien|limpieza",
    r"asciugaman|cuscin|copert[ae]|piumon|lenzuol|culla|carta igienica|sapone|bagnoschiuma|accappatoi|pantofole|ferro da stiro|asciugacapelli|\bphon\b|gruccia|grucce|spazzolino|dentifricio|caricabatteri|pulire|puliate|pulizia")
_DO = _any(  # the hotel should do something
    r"\b(bring\w*|schick\w*|wechsel\w*|austausch\w*|vorbei\w+|\w*bezieh\w*|liefern|aufs zimmer legen|hochbringen)\b", r"\b(bring|send|change|replace|deliver)\b",
    r"\b(kann|könnte|können|könnten)\b.{0,30}\b(jemand|wer|sie|ihr)\b.{0,60}\b(ansehen|anschauen|nachsehen|nachschauen|beziehen)\b|\bbitten\?|\b(have|get)\b.{0,20}\b(room|bed|bathroom) (cleaned|made)\b",
    r"\bapport\w*|\benvoy\w*|\bchanger\b|\bmonter\b", r"\btra(er\w*|en|igan?|iga)\b|\benv(iar\w*|ían|íen)\b|\bmand(ar\w*|an|en)\b|\bcambiar\w*|\bsub(ir\w*|en)\b",
    r"\bport(ar\w*|ate|are|ano|ino)\b|\bmandar\w*|\bmandate\b|\bcambiar\w*",
    r"\b(könn\w*|kann|würde\w*|kannst)\b.{0,50}\b(reinigen|putzen|aufräumen)\b|\b(can|could|would) (you|someone|somebody)\b.{0,30}\bclean\b|\b(pouvez|pourriez|peut)\b.{0,30}\bnettoyer\b|\b(pueden?|podrían?)\b.{0,30}\blimpiar\b|\b(potete|potreste|può)\b.{0,30}\bpulire\b")
_HAVE = _any(  # the guest would like to have something
    r"\b(kann|könnte|können|könnten|dürfte|dürften|darf) (ich|wir)\b.{0,70}\b(haben|bekommen|kriegen)\b|\bhätten? (ich|wir)?\s?.{0,20}\bgern|\b(brauche|bräuchte|benötige)n?\b|\b(hättet|habt|hätten|haben) (ihr|sie)\b.{0,30}\b(für (mich|uns)|noch (ein|zwei|mehr))|\bmöglich\b.{0,40}\b(haben|bekommen)\b|\b(bekomme|kriege) ich\b",
    r"\b(can|could|may|might) (i|we) (please )?(have|get)\b|\b(i|we)('d| would) (like|love)\b|\b(i|we) need\b|\bpossible to (have|get)\b|\bchance (of|to)\b|\bspare\b",
    r"\b(pourrais|pourrions|puis|pouvons|peux|peut)(-| )?(je|nous|on)?\b.{0,20}\bavoir\b|\b(voudrais|aimerais|voudrions|aimerions)\b|\bbesoin\b|\bpossible d'avoir\b|\bvous auriez\b|\bauriez-vous\b",
    r"\b(podría|podríamos|puedo|podemos)\b.{0,15}\b(tener|recibir)\b|\b(quisiera|querría|me gustaría|nos gustaría|necesit\w+)\b|\bme (da|dan|dais)\b|\bposible (tener|recibir)\b",
    r"\b(posso|possiamo|potrei|potremmo)\b.{0,15}\bavere\b|\b(vorrei|vorremmo|ho bisogno|abbiamo bisogno|mi serv\w+|ci serv\w+|possibile avere)\b")
_NOT_NOW = _any(  # "please do not clean", "do I need to bring my own towel"
    r"\b(muss|müssen|soll|sollen|braucht|brauchen|bitte)\b.{0,30}\b(nicht|kein\w*)\b.{0,30}\b(putzen|geputzt|reinig\w*|gereinigt|sauber|wechseln|gewechselt)", r"\b(do not|don't|no need to|need not|needn't)\b.{0,15}\b(clean|change|bring|send)|\bno (cleaning|housekeeping)\b",
    r"\bne (pas )?(nettoy|chang|fai)\w*( pas)?\b", r"\bno (limpi|cambi|hag)\w*\b", r"\bnon (puli|cambi|fa|rifa)\w*\b.{0,20}\b(camera|stanza|letto|asciugamani)",
    r"\b(muss ich|müssen wir|soll ich|do i (need|have) to|should i|dois-je|faut-il|tengo que|hay que|debo|devo|dobbiamo)\b")
_THANKS = _any(r"^\W*(danke|vielen dank|thanks?|merci|gracias|muchas gracias|grazie)\b")
_WHAT_IF = _any(r"\b(wenn|falls)\b|^\W*(what )?if\b|\bwhat (happens|do i do) if\b")
_OWN_THINGS = _any(r"\b(mein|unser)\w*\s+(hemd|anzug|kleid|auto|koffer|gepäck)|\b(my|our) (shirt|suit|dress|car|luggage|laundry)|\b(ma chemise|mon costume|mi camisa|mi traje|la mia camicia|il mio vestito)")


def not_for_repair(text: str) -> bool:
    """A key card, an app or a leg is nothing for the technician."""
    return bool(_NO_REPAIR.search(text))


def needs_cleaning(text: str | None) -> bool:
    """The room was not cleaned, or it is dirty – and nothing else in the message needs the front desk."""
    return bool(text and _NOT_CLEANED.search(text) and not _FOR_THE_DESK.search(text))


def team_for(text: str) -> str | None:
    """housekeeping | maintenance – or None: a question, or something the rules do not recognise."""
    if needs_cleaning(text):
        return "housekeeping"
    if _FOR_THE_DESK.search(text) or _WHAT_IF.search(text) or _NOT_NOW.search(text):
        return None
    asks = "?" in text
    wish = bool(_DO.search(text)) or (bool(_HAVE.search(text)) and not (asks and kind_of_question(text)))
    defect = bool(_DEFECT.search(text)) and not not_for_repair(text)
    if _BULB.search(text) and (wish or defect or not asks):
        return "housekeeping"
    if defect:
        return "maintenance"
    if _THINGS.search(text) and not _OWN_THINGS.search(text) and (wish or (not asks and not kind_of_question(text) and not _THANKS.search(text))):
        return "housekeeping"
    return None
