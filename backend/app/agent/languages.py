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
           "does", "would", "like", "it", "we", "our", "tomorrow", "today", "tonight", "be", "an", "any", "need"},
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


def handover_text(language: str | None) -> str:
    return _HANDOVER[normalise(language)]


def emergency_text(language: str | None, ticket: bool) -> str:
    msg, alerted = _EMERGENCY[normalise(language)]
    return msg + (f"\n\n{alerted}" if ticket else "")


def forwarded_note(language: str | None, ticket_id: int) -> str:
    return f"\n\n_{_FORWARDED[normalise(language)].format(id=ticket_id)}_"


def unverified_text(language: str | None, topic: str | None = None) -> str:
    return _UNVERIFIED[normalise(language)].format(topic=f" ({topic})" if topic else "")
