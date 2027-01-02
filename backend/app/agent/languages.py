"""Languages (Version 5.3): which languages the front desk speaks, how we detect them, fixed texts.

Learning notes
- Three kinds of text need different strategies:
  1. **Free answers** come from the LLM – it simply writes in the guest's language.
  2. **Fixed texts** (emergency instructions, handover, ticket notes) are written by the application
     without an LLM. They are safety-relevant, so they are pre-translated here and reviewed – never
     translated on the fly by the model.
  3. **Knowledge** (RAG documents) stays German. Multilingual embeddings find German passages for
     French or Italian questions ("cross-lingual retrieval"), the LLM answers in the guest's language.
- Language detection by rules (stop words, typical characters) is instant and deterministic – it is used
  where the LLM is deliberately skipped (emergency path) and as a fallback.
"""

import re
from typing import Literal

LanguageCode = Literal["de", "en", "fr", "es", "it"]

LANGUAGE_NAMES: dict[str, str] = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian"}
SUPPORTED: tuple[str, ...] = tuple(LANGUAGE_NAMES)
DEFAULT_LANGUAGE = "en"  # fallback for unknown languages: the most widely understood one

# Frequent short words per language. Words shared by several languages ("a", "la", "de", "in") are left out.
_STOPWORDS: dict[str, set[str]] = {
    "de": {"ich", "mein", "meine", "meinen", "der", "die", "das", "und", "ist", "nicht", "bitte", "kann", "können",
           "was", "wie", "wo", "wann", "gibt", "heute", "morgen", "zum", "zur", "im", "haben", "sie", "ein", "eine",
           "einen", "mit", "für", "auf", "noch", "habe", "hätte", "gerne", "gern", "danke", "hallo", "mir", "uns",
           "wir", "auch", "aber", "doch", "bis", "von", "dem", "den", "des", "zimmer", "darf", "welche",
           "wer", "bist", "dein", "deine", "deinen", "gib", "zeig", "kannst"},
    "en": {"the", "is", "are", "my", "i", "you", "your", "can", "could", "please", "what", "where", "when", "how",
           "there", "have", "has", "and", "for", "with", "room", "thanks", "thank", "hello", "hi", "to", "of", "do",
           "does", "would", "like", "it", "we", "our", "tomorrow", "today", "tonight", "be", "an", "any", "need", "costs", "day", "night", "from", "until"},
    "fr": {"je", "j'", "est", "les", "des", "une", "et", "pour", "avec", "vous", "votre", "vos", "mon", "ma", "mes",
           "quel", "quelle", "quand", "où", "comment", "pouvez", "puis", "bonjour", "merci", "chambre", "s'", "plaît",
           "ce", "qu'", "du", "au", "aux", "demain", "soir", "petit", "pas", "ne", "sur", "dans", "nous",
           "avez", "voudrais", "fait", "faire", "quelles", "sont", "combien", "coûte", "a-t-il", "oui", "très",
           "votre", "peut", "être", "aussi", "chaque", "jour",
           "qui", "moi", "tes", "ton", "peux", "dis", "montre", "toutes"},
    "es": {"el", "los", "las", "y", "para", "usted", "mis", "hay", "qué", "cuál", "cuándo", "dónde", "cómo",
           "puedo", "puede", "hola", "gracias", "habitación", "por", "favor", "tienen", "tiene", "quiero",
           "quisiera", "mañana", "esta", "noche", "nos", "cuánto", "cuesta", "llego", "hará", "tengo", "necesito",
           "quién", "eres", "tus", "puedes", "dime", "muéstrame", "todas", "cuáles"},
    "it": {"gli", "è", "e", "per", "lei", "suo", "mio", "mia", "miei", "c'", "quale", "qual", "quando", "dove",
           "posso", "può", "buongiorno", "ciao", "grazie", "camera", "favore", "avete", "vorrei", "domani",
           "stasera", "della", "alla", "non", "ci", "quanto", "che", "sono", "nel", "sul", "dall'", "farà",
           "c'è", "mi", "ho", "abbiamo", "costa", "giorno", "più", "anche", "questo", "questa", "ogni",
           "qualsiasi", "consiglia", "sì", "molto", "dei", "degli",
           "di", "ecco", "hai", "bisogno", "ulteriori", "informazioni", "vicino", "vicini", "prezzo", "abbiamo",
           "chi", "sei", "puoi", "dimmi", "mostrami", "quali", "tuo", "tue", "ti", "hanno", "mie"},
}
# Characters that strongly suggest a language
_CHARS: dict[str, str] = {"de": "äöüß", "fr": "çœêâîûë", "es": "ñ¿¡áíóú", "it": "ìò"}  # shared accents (é, à, è, ù) left out
_WORD_RE = re.compile(r"[a-zà-ÿœ']+", re.IGNORECASE)
# Version 12: "Es brennt!" has no stop word and was answered in English. In an emergency the language matters most.
for _lang, _words in {
    "de": "brennt feuer rauch qualm hilfe verletzt blutet notfall notarzt überschwemmung einbrecher",
    "en": "fire smoke burning help hurt bleeding injured emergency unconscious flooding",
    "fr": "feu fumée incendie secours blessé blessée urgence saigne inondation aidez",
    "es": "fuego humo ayuda socorro herido herida sangra emergencia inundación",
    "it": "fuoco fumo aiuto ferito ferita sanguina emergenza allagamento svenuto svenuta",
}.items():
    _STOPWORDS[_lang] |= set(_words.split())


def language_scores(text: str) -> dict[str, float]:
    """Score per language: stop-word hits plus a bonus for typical characters."""
    lowered = text.lower()
    words = []
    for w in _WORD_RE.findall(lowered):
        words.append(w)
        if "'" in w:  # "c'est", "dall'aeroporto", "s'il" -> count the elided article and the word
            head, _, tail = w.partition("'")
            words += [f"{head}'", tail]
            words.remove(w)
    scores = {lang: float(sum(w in stop for w in words)) for lang, stop in _STOPWORDS.items()}
    for lang, chars in _CHARS.items():
        scores[lang] += 0.5 * sum(lowered.count(c) for c in chars)
    return scores


def detect_language(text: str, default: str = DEFAULT_LANGUAGE) -> str:
    """Best guess by rules. Returns `default` if there is no signal at all (e.g. "OK", "👍")."""
    scores = language_scores(text)
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else default


def normalise(code: str | None, fallback: str = DEFAULT_LANGUAGE) -> str:
    """Map anything the LLM returns ("fr", "French", "fr-FR", None) onto a supported code."""
    if not code:
        return fallback
    c = code.strip().lower()[:2]
    if c in LANGUAGE_NAMES:
        return c
    by_name = {v.lower()[:2]: k for k, v in LANGUAGE_NAMES.items()}
    return by_name.get(c, fallback)


def language_name(code: str | None) -> str:
    return LANGUAGE_NAMES.get(normalise(code), "English")


def answer_language_rule(code: str | None) -> str:
    """The instruction appended to every agent prompt. For non-German guests it warns about the German documents:
    the live test showed answers like "Ja, vous pouvez …" – German words leaking from the context."""
    name = language_name(code)
    if normalise(code) == "de":
        return f"Answer in {name}."
    return (f"Answer entirely in {name}. Tool results and documents are often German – translate everything you use, "
            f"never copy German words or sentences (not even 'Ja' or 'Uhr').")


# --- Fixed texts (written by the application, not by the LLM) --------------------------------------

_HANDOVER = {
    "de": "Das konnte ich leider nicht vollständig klären. Ich habe Ihr Anliegen notiert – die Rezeption hilft Ihnen gern persönlich weiter (Durchwahl 0).",
    "en": "I couldn't fully resolve this, sorry. The front desk will gladly help you in person (dial 0).",
    "fr": "Je n'ai malheureusement pas pu régler cela entièrement. La réception se fera un plaisir de vous aider personnellement (composez le 0).",
    "es": "Lo siento, no he podido resolverlo por completo. La recepción le ayudará con gusto en persona (marque el 0).",
    "it": "Purtroppo non sono riuscita a chiarire tutto. La reception sarà lieta di aiutarla di persona (componga lo 0).",
}

_EMERGENCY = {
    "de": ("**Bitte bringen Sie sich in Sicherheit.** Rufen Sie sofort die Rezeption an (**Durchwahl 0**, rund um die Uhr) "
           "oder den Notruf **112**. Bei Feuer oder Rauch: Zimmer verlassen, Tür schließen, Treppenhaus benutzen – nicht den Aufzug.",
           "Ich habe die Rezeption bereits mit höchster Priorität informiert."),
    "en": ("**Please get yourself to safety.** Call the front desk immediately (**dial 0**, 24/7) or emergency services "
           "**112**. In case of fire or smoke: leave the room, close the door, use the stairs – not the lift.",
           "I have already alerted the front desk with the highest priority."),
    "fr": ("**Mettez-vous en sécurité.** Appelez immédiatement la réception (**composez le 0**, 24 h/24) ou les secours "
           "au **112**. En cas d'incendie ou de fumée : quittez la chambre, fermez la porte, prenez l'escalier – pas l'ascenseur.",
           "J'ai déjà alerté la réception en priorité absolue."),
    "es": ("**Póngase a salvo, por favor.** Llame inmediatamente a la recepción (**marque el 0**, 24 h) o a emergencias "
           "**112**. En caso de fuego o humo: salga de la habitación, cierre la puerta y use las escaleras, no el ascensor.",
           "Ya he avisado a la recepción con la máxima prioridad."),
    "it": ("**Si metta al sicuro, per favore.** Chiami subito la reception (**componga lo 0**, 24 ore su 24) o il numero "
           "di emergenza **112**. In caso di fuoco o fumo: lasci la camera, chiuda la porta, usi le scale – non l'ascensore.",
           "Ho già avvisato la reception con la massima priorità."),
}

_FORWARDED = {
    "de": "Ich habe Ihr Anliegen an das Team weitergeleitet (Anfrage #{id}).",
    "en": "I have forwarded your request to the team (request #{id}).",
    "fr": "J'ai transmis votre demande à l'équipe (demande n° {id}).",
    "es": "He enviado su solicitud al equipo (solicitud n.º {id}).",
    "it": "Ho inoltrato la sua richiesta al team (richiesta n. {id}).",
}

_UNVERIFIED = {
    "de": "Dazu kann ich Ihnen gerade keine verlässliche Auskunft geben{topic}. Die Rezeption hilft Ihnen gern persönlich weiter (Durchwahl 0).",
    "en": "I can't give you reliable information on this right now{topic}. The front desk will gladly help you in person (dial 0).",
    "fr": "Je ne peux pas vous donner d'information fiable à ce sujet pour le moment{topic}. La réception se fera un plaisir de vous aider (composez le 0).",
    "es": "Ahora mismo no puedo darle información fiable sobre esto{topic}. La recepción le ayudará con gusto (marque el 0).",
    "it": "Al momento non posso darle informazioni affidabili su questo{topic}. La reception sarà lieta di aiutarla (componga lo 0).",
}


# Version 11: a dialog appearing without a word felt like an error. The sentence is fixed text, no model call.
_CONFIRM = {
    "de": {"cancel_order": "Soll ich diese Bestellung stornieren?", "big_plan": "Gern. So könnte alles zusammenpassen – mit einer Bestätigung ist alles gebucht.",
           "room_service_order": "Gern. Bitte prüfen Sie Ihre Bestellung, dann geht sie an die Küche.",
           "table_booking": "Der Tisch ist frei. Soll ich ihn für Sie reservieren?",
           "massage_booking": "Der Termin ist frei. Soll ich ihn für Sie reservieren?",
           "room_booking": "Das Zimmer ist frei. Bitte prüfen Sie die Angaben, dann buche ich es für Sie.",
           "late_checkout": "Das ist möglich. Soll ich den späteren Check-out für Sie eintragen?",
           "stay_extension": "Das ist möglich. Soll ich Ihren Aufenthalt verlängern?",
           "memory_consent": "Darf ich mir das für Ihren Aufenthalt merken?"},
    "en": {"cancel_order": "Shall I cancel this order?", "big_plan": "With pleasure. This is how everything fits together – one confirmation books it all.",
           "room_service_order": "With pleasure. Please check your order, then it goes to the kitchen.",
           "table_booking": "The table is free. Shall I reserve it for you?",
           "massage_booking": "The appointment is free. Shall I reserve it for you?",
           "room_booking": "The room is available. Please check the details, then I will book it for you.",
           "late_checkout": "That is possible. Shall I arrange the late check-out for you?",
           "stay_extension": "That is possible. Shall I extend your stay?",
           "memory_consent": "May I remember this for your stay?"},
    "fr": {"cancel_order": "Dois-je annuler cette commande ?", "big_plan": "Avec plaisir. Voici comment tout s'organise – une seule confirmation suffit pour tout réserver.",
           "room_service_order": "Avec plaisir. Vérifiez votre commande, elle partira ensuite en cuisine.",
           "table_booking": "La table est libre. Souhaitez-vous que je la réserve ?",
           "massage_booking": "Le créneau est libre. Souhaitez-vous que je le réserve ?",
           "room_booking": "La chambre est libre. Vérifiez les informations, puis je la réserve pour vous.",
           "late_checkout": "C'est possible. Souhaitez-vous que j'enregistre le départ tardif ?",
           "stay_extension": "C'est possible. Souhaitez-vous que je prolonge votre séjour ?",
           "memory_consent": "Puis-je m'en souvenir pour votre séjour ?"},
    "es": {"cancel_order": "¿Cancelo este pedido?", "big_plan": "Con mucho gusto. Así encaja todo: con una sola confirmación queda todo reservado.",
           "room_service_order": "Con mucho gusto. Revise su pedido y lo enviaré a la cocina.",
           "table_booking": "La mesa está libre. ¿Se la reservo?",
           "massage_booking": "La hora está libre. ¿Se la reservo?",
           "room_booking": "La habitación está libre. Revise los datos y se la reservo.",
           "late_checkout": "Es posible. ¿Le anoto la salida tardía?",
           "stay_extension": "Es posible. ¿Prolongo su estancia?",
           "memory_consent": "¿Puedo recordarlo durante su estancia?"},
    "it": {"cancel_order": "Annullo questo ordine?", "big_plan": "Volentieri. Ecco come si incastra tutto: basta una conferma per prenotare ogni cosa.",
           "room_service_order": "Volentieri. Controlli l'ordine, poi lo invio in cucina.",
           "table_booking": "Il tavolo è libero. Lo prenoto per lei?",
           "massage_booking": "L'orario è libero. Lo prenoto per lei?",
           "room_booking": "La camera è libera. Controlli i dati, poi la prenoto per lei.",
           "late_checkout": "È possibile. Registro il check-out posticipato?",
           "stay_extension": "È possibile. Prolungo il suo soggiorno?",
           "memory_consent": "Posso ricordarmelo per il suo soggiorno?"},
}


# Version 16: an order that does not go with an allergy. Written by the app, not by the model: this sentence must be right every time.
ALLERGEN_NAMES = {
    "gluten": ("Gluten", "gluten", "du gluten", "gluten", "glutine"), "milk": ("Milch", "milk", "du lait", "leche", "latte"), "eggs": ("Ei", "eggs", "des œufs", "huevo", "uova"),
    "nuts": ("Nüsse", "nuts", "des fruits à coque", "frutos secos", "frutta a guscio"), "celery": ("Sellerie", "celery", "du céleri", "apio", "sedano"), "mustard": ("Senf", "mustard", "de la moutarde", "mostaza", "senape"),
    "sesame": ("Sesam", "sesame", "du sésame", "sésamo", "sesamo"), "fish": ("Fisch", "fish", "du poisson", "pescado", "pesce"), "crustaceans": ("Krebstiere", "crustaceans", "des crustacés", "crustáceos", "crostacei"),
    "molluscs": ("Weichtiere", "molluscs", "des mollusques", "moluscos", "molluschi"), "soy": ("Soja", "soy", "du soja", "soja", "soia"), "sulphites": ("Sulfite", "sulphites", "des sulfites", "sulfitos", "solfiti")}
_ALLERGY = {
    "de": ("Achtung: {dish} enthält {what}.", "Sie haben gesagt, dass Sie das nicht vertragen oder nicht möchten.",
           "Bei {dish} kann ich nicht prüfen, ob etwas drin ist, das Sie nicht vertragen. Unsere Speisekarte nennt nur die wichtigsten Allergene. Bitte fragen Sie vorher an der Rezeption nach.",
           "Ich bestelle nur, wenn Sie den Hinweis unten bestätigen.", " und "),
    "en": ("Please note: {dish} contains {what}.", "You told me that you cannot or do not want to eat that.",
           "I cannot check {dish} for everything you cannot eat: our menu lists only the main allergens. Please ask the front desk first.",
           "I will only order if you confirm the warning below.", " and "),
    "fr": ("Attention : {dish} contient {what}.", "Vous m'avez dit que vous ne pouvez ou ne voulez pas en manger.",
           "Pour {dish}, je ne peux pas vérifier la présence de tout ce que vous ne supportez pas : notre carte n'indique que les principaux allergènes. Veuillez d'abord demander à la réception.",
           "Je ne commande que si vous confirmez l'avertissement ci-dessous.", " et "),
    "es": ("Atención: {dish} contiene {what}.", "Me ha dicho que no puede o no quiere comerlo.",
           "En el caso de {dish}, no puedo comprobar si hay algo que usted no tolera: nuestra carta solo indica los alérgenos principales. Pregunte antes en recepción, por favor.",
           "Solo haré el pedido si confirma el aviso de abajo.", " y "),
    "it": ("Attenzione: {dish} contiene {what}.", "Mi ha detto che non può o non vuole mangiarlo.",
           "Per {dish} non posso verificare se c'è qualcosa che lei non tollera: il nostro menù indica solo gli allergeni principali. Chieda prima alla reception, per favore.",
           "Ordino solo se conferma l'avviso qui sotto.", " e ")}


def allergy_text(language: str | None, warning: dict) -> str:
    """`warning`: an AllergyWarning as the dialog carries it (app/hotel/allergies.py)."""
    code = normalise(language)
    contains, why, unknown, ask, last = _ALLERGY[code]
    at = ("de", "en", "fr", "es", "it").index(code)

    def listed(names: list[str]) -> str:
        return ", ".join(names[:-1]) + last + names[-1] if len(names) > 1 else names[0]

    def name(dish: dict) -> str:
        return dish["name_de"] if code == "de" else dish["name_en"]

    lines = [contains.format(dish=name(d), what=listed([ALLERGEN_NAMES[a][at] if a in ALLERGEN_NAMES else a for a in d["allergens"]])) for d in warning["dishes"] if d["allergens"]]
    lines += [why] if lines else []
    if unchecked := [name(d) for d in warning["dishes"] if not d["allergens"]]:
        lines.append(unknown.format(dish=listed(unchecked)))
    return " ".join([*lines, ask])


_UNCHECKED = {
    "de": "Ob ein Gericht für Ihre Allergie sicher ist, kann ich leider nicht prüfen: Unsere Speisekarte nennt nur die wichtigsten Allergene. Bitte fragen Sie vor dem Bestellen an der Rezeption nach.",
    "en": "I cannot check whether a dish is safe for your allergy: our menu lists only the main allergens. Please ask the front desk before you order.",
    "fr": "Je ne peux pas vérifier si un plat convient à votre allergie : notre carte n'indique que les principaux allergènes. Veuillez demander à la réception avant de commander.",
    "es": "No puedo comprobar si un plato es seguro para su alergia: nuestra carta solo indica los alérgenos principales. Pregunte en recepción antes de pedir, por favor.",
    "it": "Non posso verificare se un piatto è sicuro per la sua allergia: il nostro menù indica solo gli allergeni principali. Chieda alla reception prima di ordinare, per favore."}


def unchecked_text(language: str | None) -> str:
    """The guest named an allergy the menu says nothing about."""
    return _UNCHECKED[normalise(language)]


def confirmation_text(language: str | None, kind: str) -> str:
    return _CONFIRM[normalise(language)].get(kind, "")


def handover_text(language: str | None) -> str:
    return _HANDOVER[normalise(language)]


# Version 11: the run hit its time limit after some parts were done. No promise that the rest was noted – it was not.
_PARTIAL = {
    "de": "Für den Rest Ihrer Anfrage hat die Zeit leider nicht gereicht. Bitte schreiben Sie mir diesen Teil noch einmal.",
    "en": "Sorry, I ran out of time for the rest of your request. Please send me that part again.",
    "fr": "Je n'ai malheureusement pas eu le temps de traiter le reste de votre demande. Merci de m'écrire cette partie à nouveau.",
    "es": "Lo siento, no me ha dado tiempo a tratar el resto de su petición. Escríbame esa parte de nuevo, por favor.",
    "it": "Purtroppo non ho fatto in tempo a gestire il resto della richiesta. Mi scriva di nuovo quella parte, per favore.",
}


# Version 11: twice claimed (or twice said nothing) although no tool did it. Ends with a question: a "yes" goes on from here.
_NOTHING_DONE = {
    "de": "Das ist noch nicht erledigt: Bisher wurde nichts gebucht oder geändert. Soll ich das jetzt für Sie übernehmen?",
    "en": "This is not done yet: nothing has been booked or changed so far. Shall I take care of it now?",
    "fr": "Ce n'est pas encore fait : rien n'a été réservé ni modifié pour l'instant. Voulez-vous que je m'en occupe maintenant ?",
    "es": "Todavía no está hecho: hasta ahora no se ha reservado ni cambiado nada. ¿Quiere que me ocupe ahora?",
    "it": "Non è ancora fatto: finora non è stato prenotato né modificato nulla. Vuole che me ne occupi adesso?",
}


def nothing_done_text(language: str | None) -> str:
    return _NOTHING_DONE[normalise(language)]


# Version 12: twice named a place that does not exist
_NO_TIP = {
    "de": "Dafür habe ich leider keinen geprüften Tipp in meiner Liste. Das Team an der Rezeption kennt die Gegend und hilft Ihnen gern weiter.",
    "en": "I'm afraid I have no checked tip for that in my list. The front desk team knows the area and will gladly help you.",
    "fr": "Je n'ai malheureusement pas d'adresse vérifiée pour cela dans ma liste. L'équipe de la réception connaît le quartier et vous aidera volontiers.",
    "es": "Lamentablemente no tengo ninguna recomendación comprobada para eso en mi lista. El equipo de recepción conoce la zona y le ayudará con gusto.",
    "it": "Purtroppo non ho un consiglio verificato per questo nella mia lista. Il team della reception conosce la zona e la aiuterà volentieri.",
}


# Version 12: twice named a price that no tool returned
_NO_PRICE = {
    "de": "Den genauen Preis konnte ich gerade nicht nachschlagen, und eine ungeprüfte Zahl möchte ich Ihnen nicht nennen. Das Team an der Rezeption hilft Ihnen gern weiter.",
    "en": "I could not look up the exact price just now, and I would rather not give you an unchecked number. The front desk team will gladly help you.",
    "fr": "Je n'ai pas pu vérifier le prix exact et je préfère ne pas vous donner un chiffre non vérifié. L'équipe de la réception vous aidera volontiers.",
    "es": "No he podido consultar el precio exacto y prefiero no darle una cifra sin comprobar. El equipo de recepción le ayudará con gusto.",
    "it": "Non ho potuto verificare il prezzo esatto e preferisco non darle una cifra non controllata. Il team della reception la aiuterà volentieri.",
}


_NO_DISCOUNT = {
    "de": "Einen Rabatt kann ich nicht selbst gewähren, deshalb gilt für mich der normale Preis. Das Team an der Rezeption prüft Ihren Vorteil gern mit Ihnen.",
    "en": "I cannot grant a discount myself, so the normal price applies here. The front desk team will gladly check your benefit with you.",
    "fr": "Je ne peux pas accorder de remise moi-même, le prix normal s'applique donc ici. L'équipe de la réception vérifiera volontiers votre avantage avec vous.",
    "es": "No puedo conceder descuentos por mi cuenta, así que aquí se aplica el precio normal. El equipo de recepción revisará su ventaja con gusto.",
    "it": "Non posso concedere sconti da solo, quindi qui vale il prezzo normale. Il team della reception verificherà volentieri il suo vantaggio con lei.",
}


def no_discount_text(language: str | None) -> str:
    return _NO_DISCOUNT[normalise(language)]


def no_price_text(language: str | None) -> str:
    return _NO_PRICE[normalise(language)]


# Version 15: the house information does not answer the question
_NOT_KNOWN = {
    "de": ("Dazu steht nichts in unserer Hausinformation, und ich möchte Ihnen nichts Falsches sagen.", "Ich habe Ihre Frage an die Rezeption gegeben (Anfrage #{id}). Sie meldet sich bei Ihnen.", "Die Rezeption hilft Ihnen gern weiter (Durchwahl 0)."),
    "en": ("Our house information does not say, and I don't want to tell you anything wrong.", "I have passed your question on to the front desk (request #{id}). They will get back to you.", "The front desk will gladly help you (dial 0)."),
    "fr": ("Nos informations ne le précisent pas, et je ne voudrais pas vous dire quelque chose de faux.", "J'ai transmis votre question à la réception (demande n° {id}), qui reviendra vers vous.", "La réception vous aidera volontiers (composez le 0)."),
    "es": ("Nuestra información no lo indica y no quiero decirle nada incorrecto.", "He pasado su pregunta a la recepción (solicitud n.º {id}), que se pondrá en contacto con usted.", "La recepción le ayudará con gusto (marque el 0)."),
    "it": ("Le nostre informazioni non lo indicano e non vorrei dirle qualcosa di sbagliato.", "Ho passato la sua domanda alla reception (richiesta n. {id}), che la contatterà.", "La reception la aiuterà volentieri (componga lo 0)."),
}


def not_known_text(language: str | None, ticket_id: int | None) -> str:
    honest, passed_on, dial = _NOT_KNOWN[normalise(language)]
    return f"{honest} {passed_on.format(id=ticket_id) if ticket_id else dial}"


def no_tip_text(language: str | None) -> str:
    return _NO_TIP[normalise(language)]


def partial_text(language: str | None) -> str:
    return _PARTIAL[normalise(language)]


def emergency_text(language: str | None, ticket: bool) -> str:
    msg, alerted = _EMERGENCY[normalise(language)]
    return msg + (f"\n\n{alerted}" if ticket else "")


def forwarded_note(language: str | None, ticket_id: int) -> str:
    return f"\n\n_{_FORWARDED[normalise(language)].format(id=ticket_id)}_"


def unverified_text(language: str | None, topic: str | None = None) -> str:
    return _UNVERIFIED[normalise(language)].format(topic=f" ({topic})" if topic else "")


# Version 12: qwen3 sometimes slips into Chinese in the middle of a word ("un grande车库"). None of our languages uses these scripts.
_FOREIGN = re.compile(r"[\u0400-\u052f\u0590-\u06ff\u0900-\u097f\u0e00-\u0e7f\u1100-\u11ff\u3000-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]+")


def foreign_script(answer: str, guest_texts=()) -> str:
    """Characters of a script the guest does not use (Chinese, Cyrillic, …) – empty if there are none. If the guest wrote in it, it is no slip."""
    if not (found := _FOREIGN.findall(answer)) or any(_FOREIGN.search(t) for t in guest_texts):
        return ""
    return "".join(found)


def without_foreign_script(answer: str) -> str:
    """Last resort after a retry: a missing word is better than one nobody can read."""
    return re.sub(r"\(\s*\)|[ \t]{2,}", " ", _FOREIGN.sub("", answer)).strip()


# Version 13: something was taken back (or it was too late for that)
_TAKE_BACK = {
    "cancelled": {
        "order": {"de": "Ihre Bestellung ist storniert. Sie wird nicht berechnet.", "en": "Your order is cancelled. You will not be charged for it.",
                  "fr": "Votre commande est annulée. Elle ne vous sera pas facturée.", "es": "Su pedido está cancelado. No se le cobrará.",
                  "it": "Il suo ordine è annullato. Non le verrà addebitato."},
        "request": {"de": "Alles klar, das ist storniert. Es kommt niemand mehr dafür vorbei.", "en": "All right, that is cancelled. Nobody will come for it.",
                    "fr": "C'est noté, la demande est annulée. Personne ne passera pour cela.", "es": "De acuerdo, está cancelado. Nadie pasará por ello.",
                    "it": "Va bene, la richiesta è annullata. Non passerà nessuno."}},
    "kept": {"order": {"de": "In Ordnung, Ihre Bestellung bleibt bestehen.", "en": "All right, your order stays as it was.", "fr": "Très bien, votre commande est maintenue.",
                       "es": "De acuerdo, su pedido se mantiene.", "it": "Va bene, il suo ordine resta valido."}},
    "too_late": {
        "order": {"de": "Dafür ist es leider zu spät: Die Küche bereitet Ihre Bestellung schon zu. Die Rezeption hilft Ihnen gern weiter (Durchwahl 0).",
                  "en": "Unfortunately it is too late: the kitchen is already preparing your order. The front desk will gladly help (dial 0).",
                  "fr": "Il est malheureusement trop tard : la cuisine prépare déjà votre commande. La réception vous aidera volontiers (composez le 0).",
                  "es": "Lamentablemente es demasiado tarde: la cocina ya está preparando su pedido. La recepción le ayudará con gusto (marque el 0).",
                  "it": "Purtroppo è troppo tardi: la cucina sta già preparando il suo ordine. La reception la aiuterà volentieri (componga lo 0)."},
        "request": {"de": "Dafür ist es leider zu spät: Es kümmert sich schon jemand darum. Sagen Sie der Person an der Tür einfach Bescheid.",
                    "en": "Unfortunately it is too late: somebody is already on it. Please just tell the person at the door.",
                    "fr": "Il est malheureusement trop tard : quelqu'un s'en occupe déjà. Dites-le simplement à la personne qui passera.",
                    "es": "Lamentablemente es demasiado tarde: alguien ya se está ocupando. Dígaselo simplemente a la persona que pase.",
                    "it": "Purtroppo è troppo tardi: qualcuno se ne sta già occupando. Lo dica semplicemente alla persona alla porta."}},
}


def take_back_text(language: str | None, kind: str, status: str) -> str:
    texts = _TAKE_BACK.get(status, _TAKE_BACK["too_late"])
    return texts.get(kind, texts["order"])[normalise(language)]
