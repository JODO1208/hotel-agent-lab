"""Checked answers to frequent questions (Version 12): "When is breakfast?" needs no language model.

Learning notes
- A **semantic cache** is the usual trick for speed: embed the question, look for a similar one that was answered before, return
  that answer. Two things go wrong with it. (1) *Similar is not the same*: "Can I bring my dog?" and "Can I bring my dog to the
  restaurant?" are 0.9 alike and have opposite answers. (2) *Poisoning*: if answers to live messages are stored, one guest can
  phrase a question so that every later guest gets a wrong answer.
- So nothing is stored from live conversations. The answers are written and checked by people, in five languages, and every one
  names the sections of the knowledge base it comes from. The file remembers the fingerprint of these sections: edit the
  breakfast times in the knowledge base, and the old answer is not used any more until somebody has checked it.
- And similarity alone never decides. Four checks in code, and each of them can only err on the slow side:
  1. *Words*: every meaningful word of the question must be known for this topic – from a sample question or from the answer.
     "restaurant" does not appear in the answer about dogs, so the model takes over.
  2. *Kind of question*: "Where is the gym?" has only known words, but the answer says when it is open, not where it is. A
     where/when/how-much question needs a sample question of the same kind about the same thing.
  3. *Wishes and own data*: "book", "my rate", "can you …", "am I …" ask for an action or for the guest's booking – never for a
     fixed text. Numbers ("for a child of 8") decide the case and must be in a sample question, too.
  4. *Department*: the intent router must have come to a matching result by itself.
"""

import hashlib
import json
import logging
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from app.agent.languages import language_scores
from app.agent.router import looks_multi_part, without_price_tail
from app.agent.wording import WEEKDAYS
from app.hotel.holidays import holiday_name

log = logging.getLogger("hotel_agent_lab.answers")
FILE = Path(__file__).with_name("checked_answers.json")
# Calibrated on checked_answers_test.json with qwen3-embedding:0.6b – see `python -m app.evals.cli answers`
MIN_SIMILARITY = 0.69
MIN_DEPARTMENT = 0.7  # probability the router gives to the departments this answer belongs to
MAX_WORDS = 16

# Actions and personal data: these words must be in a SAMPLE question – that the answer mentions them is not enough.
_STRICT = re.compile(
    r"^(\d|buch|gebucht|mitgebucht|reserv|bestell|storn|absag|verschieb|abhol|book|order|cancel|chang|move|pick|bring|command|annul|pedir|pedido|prenot|ordin|"
    r"rate|raten|buchung|rechnung|konto|zimmernummer|bill|invoice|stay|reservation|facture|sejour|tarif|cuenta|factura|estancia|prenotazione|conto|soggiorno)")
# "Can you …?" asks for an action, "please" + verb as well. "Can I …?" and "Do you have …?" ask for information.
_REQUEST = re.compile(
    r"\b(können|könnten|würden) sie\b|\b(könnt|könntet|würdet) ihr\b|\b(kannst|könntest|würdest) du\b|\b(kann|könnte) (jemand|wer)\b|\b(bringen|bringt|schicken|schickt|"
    r"wechseln|reinigen|holen|holt|buchen|reservieren|bestellen|sagen|geben) (sie|ihr) (mir|uns|bitte|das|die|den|mein|meine|meinen)\b|"
    r"\b(can|could|would|will) (you|someone|somebody)\b(?! (rent|charge|pay|park|smoke))|\bi('d| would) like\b|\bpouvez-vous\b|\bpourriez-vous\b|\b(puede|podría)n? (usted|traer|enviar|"
    r"limpiar|reservar|cambiar)|\b(può|potete|potrebbe) (portar|mandar|pulire|prenotar|cambiar)"
    # "Can I have a baby cot?" wants the cot; "Can I have a shirt ironed?" asks about a service
    r"|\b(kann|könnte|können|könnten|dürfte|dürften) (ich|wir)\b.{0,60}\b(haben|bekommen|kriegen)\b|\b(can|could|may) (i|we) (have|get) (?!visitors)(?!.*\b(ironed|washed|cleaned)\b)"
    r"|\b(puis-je|pouvons-nous|peut-on|pourrais-je) avoir\b|\b(puedo|podemos|podría) (tener|recibir (?!visitas))|\b(posso|possiamo|potrei) avere\b"
    # "Am I a Gold member?", "Did I book breakfast?" ask for the guest's own data
    r"|^\W*(bin|hab|habe|hatte) ich\b|^\W*(haben|hatten) wir\b|^\W*(am i (?!allowed)|did (i|we)\b|have (i|we)\b|do (i|we) have (?!to\b))"
    r"|^\W*(suis-je|ai-je|avons-nous|est-ce que (j'ai|je suis))\b|^\W*(soy|he|hemos|tengo (?!que))\b|^\W*(sono (un|una|gold|silver)|ho|abbiamo)\b", re.IGNORECASE)
KINDS = {  # the first match counts
    "why": r"\b(warum|wieso|weshalb|why|pourquoi|por qué|perché)\b",
    "how long": r"\b(wie lange (dauert|braucht|hebt)|how long (does|do|is the|until)|combien de temps|cuánto (dura|tarda|tiempo)|quanto (dura|tempo)|per quanto tempo)\b",
    "how far": r"\b(wie weit|how far|à quelle distance|a qué distancia|quanto dista)\b",
    "how much": r"\b(kostet|kosten|wie ?viel(?! uhr)|wie teuer|wie hoch|preis|how much|costs?|price|charge|coûte|combien|prix|s'élève|cuesta|cuánto|precio|costa|quanto|prezzo|paga)\b",
    "when": r"\b(wann|wie lange|um wie viel uhr|ab wie viel uhr|uhrzeit|öffnungszeit\w*|zeiten|\w+zeiten|when|what time|which time|(opening |breakfast )?hours|how long|until|latest|earliest|quand|"
            r"quelle heure|horaires?|heures|cuándo|qué hora|horario|horas|quando|che ora|orari|orario)\b",
    "where": r"\b(wo|wohin|woher|where|où|dónde|adónde|dove|dov'è)\b",
    "who": r"\b(wer|wem|wen|who|whom|qui|quién|quiénes|chi)\b",
}
_KINDS = [(k, re.compile(p, re.IGNORECASE)) for k, p in KINDS.items()]
# Words that only repeat the kind of question ("teuer", "close") – covered as soon as the topic answers this kind.
_IMPLIED = {
    "how much": re.compile(r"^(teuer|kost\w*|preis\w*|charg\w*|cost\w*|price\w*|pay|pag\w*|prix|cout\w*|cuest\w*|precio\w*|prezz\w*|hoch|eleve\w*|"
                           r"person\w*|nacht|tag|night|day|nuit|jour|noche|dia|notte|giorno)$"),
    "when": re.compile(r"^(offen|geoffnet|offnet|offnen|schliesst?|schliessen|macht|zeiten|open\w*|clos\w*|start\w*|ends?|begins?|serv\w*|times?|ouv\w*|ferme\w*|"
                       r"abre\w*|abiert\w*|cierra\w*|empieza\w*|termina\w*|apre\w*|apert\w*|chiud\w*|inizi\w*|finisc\w*|earliest|latest|fruhestens|spatestens)$"),
}
_QUESTION_START = re.compile(
    r"^\W*(wann|was|wie|wo|wer|welche\w*|gibt|kann|darf|dürfen|hat|habt|haben|ist|sind|muss|nehmt|akzeptier\w*|ab|bis|von|um|zu|what|when|where|which|how|is|are|do|does|can|may|"
    r"until|from|quel\w*|quand|où|comment|combien|est-ce|y a-t-il|avez|peut|puis|à|qué|cuál\w*|cuándo|dónde|cómo|cuánto|hay|tienen|puedo|se|a|che|quale|quali|quando|dove|dov'è|"
    r"come|quanto|c'è|avete|posso|si|da|fino)\b", re.IGNORECASE)


def kind_of_question(text: str) -> str:
    """"when" | "where" | "how much" | … – "" for yes/no, "what", "which" and "how", which the words already decide."""
    return next((k for k, p in _KINDS if p.search(text)), "")


_GREETING = re.compile(
    r"^\W*(hallo|hi|hey|moin|servus|grüß gott|guten (tag|morgen|abend)|liebes team|hello|good (morning|evening|afternoon)|dear team|bonjour|bonsoir|salut|"
    r"hola|buenos días|buenas (tardes|noches)|ciao|salve|buongiorno|buonasera)\b[\s,!.:–-]*", re.IGNORECASE)

# Words that carry no topic. Deliberately NOT here: "today", "now", "not", "without", "room" – they change the question.
_FUNCTION = {
    "de": "ich du er sie es wir ihr mein meine meinen meinem meiner mich mir uns unser unsere unseren euch eure euer ihre ihren ihnen der die das den dem des ein "
          "eine einen einem einer eines und oder ist sind war gibt geben gibts gibt's hat haben habt hab habe kann können könnt könnte könnten könnt darf dürfen dürfte muss "
          "müssen soll sollte will wollen möchte möchten würde würden mal bitte danke dank wann was wie wo welche welcher welches welchen wer womit wohin viel viele lange "
          "bis von vom ab um an am im in ins zum zur zu bei mit für auf aus nach pro uhr zeit uhrzeit eigentlich denn auch noch schon so da hier dort alles etwas man sich "
          "hotel haus maison lumen wissen sagen sag sagt frage kurz gerne gern genau dass ob als hätte hätten wäre werden wird bekomme bekommen kriege finde finden dazu "
          "lautet zahlen bezahlen brauche brauchen braucht ok okay soll akzeptiert akzeptieren nehmt nehmen möglich überhaupt eigenes eigene eigenen direkt",
    "en": "the a an is are was be been do does did can could may might must should will would i you he she it we they my your our me us them there this that these those "
          "what what's when where which who how much many long time o'clock at in on to from of for with and or by per any some please thanks thank have has had got get tell "
          "know like want need hotel house maison lumen here also just s re ll d m if about until till into up as so i'd i'm you're it's there's let "
          "yours options am ok okay accept accepted possible take offer provide which exactly",
    "fr": "je tu il elle on nous vous ils elles mon ma mes votre vos notre nos me te se le la les l d un une des du de au aux à a et ou où est sont était y en dans sur "
          "pour avec par que qu quel quelle quels quelles quand comment combien qui quoi ce cet cette ces ça c s j m t peut peux puis pouvez peuvent pourrais pourrait "
          "pourriez avez avons ont ai as voudrais aimerais souhaite svp plaît plait merci heure heures temps hôtel maison lumen ici aussi fait faire se trouve dire si "
          "jusqu'à jusqu accepte acceptez acceptés possible ok proposez faut dois doit venir quoi c'est est-ce",
    "es": "yo tú él ella nosotros usted ustedes mi mis su sus nuestro nuestra me te se nos lo la el los las un una unos unas de del al a en y e o u con por para que qué "
          "cuál cuáles cuándo dónde cómo cuánto cuánta cuántos quién es son está están hay ser era puede puedo pueden podemos podría podrían tengo tiene tienen quiero quisiera "
          "necesito gustaría favor gracias hora horas tiempo hotel maison lumen aquí también si saber decirme hacer "
          "partir permite permiten decir dice algo acepta aceptan posible ok hasta desde usted hace ofrecen",
    "it": "io tu lei noi voi mio mia miei mie suo sua vostro vostra nostro mi ti si ci vi lo la il gli i le l un uno una di del della dei degli delle al alla ai dal dalla da "
          "in nel nella sul sulla con per e ed o che cosa cos cos'è quale quali qual quando dove dov dov'è come quanto quanta chi è sono c c'è era può posso possono possiamo "
          "potrei potete ho ha hanno avete abbiamo vorrei voglio bisogno favore grazie ora ore tempo hotel maison lumen qui anche se sapere dirmi fare trova "
          "dice dire dirmi accettate accettano possibile ok fino offrite mi",
}
FUNCTION = {lang: set(words.split()) for lang, words in _FUNCTION.items()}
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?|\d+")
_SAME = [(re.compile(r"\bwi[- ]?fi\b", re.I), "wifi"), (re.compile(r"\bw[- ]?lan\b", re.I), "wlan"), (re.compile(r"\be[- ]?bike", re.I), "ebike")]


def _plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", word.lower().replace("’", "'")) if not unicodedata.combining(c)).replace("ß", "ss")


def content_words(text: str, language: str) -> list[str]:
    """The words that decide what the question is about, without accents and elided articles (l'hôtel → hotel)."""
    skip, out = FUNCTION[language], []
    for pattern, word in _SAME:
        text = pattern.sub(word, text)
    for raw in _WORD.findall(text):
        word = raw.lower().replace("’", "'")
        if word in skip:
            continue
        if "'" in word:
            head, tail = word.split("'", 1)
            if len(head) <= 3 or head in skip:  # l', d', qu', dell' …
                word = tail
        if word not in skip and len(word) > 1:
            out.append(_plain(word))
    return out


def same_word(a: str, b: str) -> bool:
    """frühstück ~ frühstücken, parken ~ parkplatz – but bar ≠ barrierefrei. A cheap stemmer that works in five languages."""
    if a == b:
        return True
    short = min(len(a), len(b))
    if short < 4 or a.isdigit() or b.isdigit():
        return False
    if a[:-1] == b[:-1] and a[-1] in "aeio" and b[-1] in "aeio":  # cane ~ cani
        return True
    prefix = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), short)
    return prefix >= max(4, short - 2)


def section_hash(content: str) -> str:
    return hashlib.sha256(" ".join(content.split()).encode()).hexdigest()[:12]


@dataclass
class Entry:
    topic: str
    language: str
    answer: str
    questions: list[str]
    sources: list[dict]
    intents: list[str]
    hours: str | None = None  # "daily": the same every day · "weekday": the answer names the times per weekday → "tomorrow" is no obstacle
    on_days: dict | None = None  # the same facts for one day: {"weekday": …, "weekend": …} – nobody asking about Sunday wants to read Monday's hours
    asked: list[tuple[str, set[str]]] = field(default_factory=list)  # kind of question and words of every sample
    vocabulary: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.asked = [(kind_of_question(q), set(content_words(q, self.language))) for q in self.questions]
        self.vocabulary = {w for _, words in self.asked for w in words} | set(content_words(self.answer, self.language))

    def knows(self, word: str) -> bool:
        known = {w for _, words in self.asked for w in words} if _STRICT.match(word) else self.vocabulary
        return any(same_word(word, k) for k in known)

    def answers_kind(self, kind: str, words: list[str]) -> bool:
        """Is there a sample question of this kind that shares a word with the guest's question?"""
        return not kind or any(k == kind and any(same_word(w, x) for w in words for x in sample) for k, sample in self.asked)


@dataclass
class Match:
    entry: Entry | None  # the closest topic
    similarity: float
    unknown: list[str]
    reason: str  # "ok" or why the model has to answer

    @property
    def hit(self) -> bool:
        return self.reason == "ok"


# --- "When is breakfast tomorrow?" -------------------------------------------------------------------------------

_DAYS = [
    (2, re.compile(r"\b(übermorgen|(the )?day after tomorrow|après-demain|pasado mañana|dopodomani)\b", re.IGNORECASE)),
    (1, re.compile(r"\b(morgen früh|morgen|tomorrow morning|tomorrow|demain matin|demain|mañana por la mañana|mañana|domani mattina|domani)\b", re.IGNORECASE)),
    (0, re.compile(r"\b(heute|today|aujourd['’]hui|hoy|oggi)\b", re.IGNORECASE)),
]
_DAY_IS = {
    "de": ("Heute ist {}.", "Morgen ist {}.", "Übermorgen ist {}.", " ({}, ein Feiertag)"), "en": ("Today is {}.", "Tomorrow is {}.", "The day after tomorrow is {}.", " ({}, a public holiday)"),
    "fr": ("Aujourd'hui, nous sommes {}.", "Demain, nous serons {}.", "Après-demain, nous serons {}.", " ({}, jour férié)"),
    "es": ("Hoy es {}.", "Mañana es {}.", "Pasado mañana es {}.", " ({}, festivo)"), "it": ("Oggi è {}.", "Domani è {}.", "Dopodomani è {}.", " ({}, giorno festivo)"),
}


def split_day(text: str) -> tuple[str, int | None]:
    """("Wann gibt es Frühstück?", 1) for "Wann gibt es morgen Frühstück?" – only for questions about a time."""
    if kind_of_question(text) != "when":
        return text, None
    for days, pattern in _DAYS:
        if (m := pattern.search(text)) is not None:
            rest = re.sub(r"\s+([?.!,])", r"\1", re.sub(r"\s{2,}", " ", text[:m.start()] + text[m.end():])).strip(" ,")
            return rest, days
    return text, None


def on_day(entry: "Entry", days: int, today: date) -> str:
    """The answer for that day: if the times depend on the weekday, say first which one it is."""
    if entry.hours != "weekday":
        return entry.answer
    day, sentences = today + timedelta(days=days), _DAY_IS[entry.language]
    h = holiday_name(day, entry.language)
    name = WEEKDAYS[entry.language][day.weekday()] + (sentences[3].format(h) if h else "")
    text = entry.on_days["weekend" if h or day.weekday() >= 5 else "weekday"] if entry.on_days else entry.answer
    return f"{sentences[days].format(name)} {text}"


SPOKEN_CHARS = 330


def spoken(answer: str) -> str | None:
    """The text for the ear: no Markdown – and no lists, those the model has to put into sentences."""
    if len(answer) > SPOKEN_CHARS or re.search(r"(?m)^\s*(?:[-*|]|\d+\.)\s", answer):
        return None
    return answer.replace("**", "")


class CheckedAnswers:
    def __init__(self, embed, sections: dict[tuple[str, str], str] | None = None, path: Path = FILE, cache: Path | None = None,
                 embed_many=None, extra: list[dict] | None = None):
        """`embed`: async text → vector. `sections`: (file, section) → fingerprint of the current knowledge base; None = do not check."""
        self.embed, self._embed_many, self.cache = embed, embed_many, cache
        self.data = json.loads(path.read_text(encoding="utf-8"))["answers"] + (extra or [])
        self.sections = sections
        self.entries: list[Entry] = []
        self.stale: dict[str, list[str]] = {}
        for item in self.data:
            changed = [s["section"] for s in item["sources"] if sections is not None and sections.get((s["source"], s["section"])) != s.get("checked")]
            if changed:
                self.stale[item["topic"]] = changed
                continue
            self.entries += [Entry(item["topic"], lang, v["answer"], v["questions"], item["sources"], item.get("intents", ["hotel_info"]), item.get("hours"), v.get("on_days"))
                             for lang, v in item["languages"].items()]
        self._texts = [(e, q) for e in self.entries for q in e.questions]
        self._matrix: np.ndarray | None = None
        self._lock = threading.Lock()

    # --- embeddings of the sample questions, kept on disk (567 texts take about 15 s) ---

    def prepare(self) -> None:
        with self._lock:
            if self._matrix is not None or not self._texts or self._embed_many is None:
                return
            known = {}
            if self.cache is not None and self.cache.exists():
                try:
                    stored = np.load(self.cache, allow_pickle=False)
                    known = dict(zip(stored["texts"].tolist(), stored["vectors"]))
                except (OSError, ValueError, KeyError) as exc:
                    log.warning("Embeddings of the checked answers unusable, computing them again: %s", exc)
            missing = [q for q in dict.fromkeys(q for _, q in self._texts) if q not in known]
            for i in range(0, len(missing), 32):
                known.update(zip(missing[i:i + 32], np.asarray(self._embed_many(missing[i:i + 32]), dtype=np.float32)))
            x = np.stack([known[q] for _, q in self._texts])
            self._matrix = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
            if missing and self.cache is not None:
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                np.savez(self.cache, texts=np.array(list(known)), vectors=np.stack(list(known.values())))

    @property
    def ready(self) -> bool:
        return self._matrix is not None

    # --- decision ---

    def judge(self, text: str, vector, departments: list[tuple[str, float]] | None = None) -> Match:
        """The closest topic and whether its answer may be given. `departments`: intents and probabilities from the router."""
        v = np.asarray(vector, dtype=np.float32)
        sims = self._matrix @ (v / max(float(np.linalg.norm(v)), 1e-9))
        plain = _GREETING.sub("", text)
        scores = language_scores(text)
        best_score = max(scores.values())
        spoken = {lang for lang, s in scores.items() if s == best_score} if best_score > 0 else set(scores)
        order = [i for i in np.argsort(-sims) if self._texts[i][0].language in spoken]
        if not order:
            return Match(None, 0.0, [], "no answer in this language")
        first = None
        seen: set[tuple[str, str]] = set()
        for i in order[:60]:
            entry = self._texts[i][0]
            if (entry.topic, entry.language) in seen:
                continue
            seen.add((entry.topic, entry.language))
            match = self._check(entry, float(sims[i]), text, plain, departments)
            if match.hit:
                return match
            first = first or match
            if len(seen) == 3:
                break
        return first

    @staticmethod
    def _check(entry: Entry, similarity: float, text: str, plain: str, departments) -> Match:
        plain, with_price = without_price_tail(plain)
        kind = kind_of_question(plain)
        words = list(dict.fromkeys(content_words(plain, entry.language)))
        if (implied := _IMPLIED.get(kind)) is not None and any(k == kind for k, _ in entry.asked):
            words = [w for w in words if not implied.match(w)]
        unknown = [w for w in words if not entry.knows(w)]
        if len(text.split()) > MAX_WORDS or looks_multi_part(plain):
            reason = "long or several questions"
        elif _REQUEST.search(plain):
            reason = "a wish, not a question"
        elif "?" not in text and not _QUESTION_START.match(plain) and len(plain.split()) > 3:
            reason = "a statement, not a question"
        elif not words:
            reason = "no topic word"
        elif unknown:
            reason = "word not covered by the answer"
        elif not entry.answers_kind(kind, words) or (with_price and not any(k == "how much" for k, _ in entry.asked)):
            reason = "another kind of question"
        elif similarity < MIN_SIMILARITY:
            reason = "not similar enough"
        elif departments is not None and sum(p for i, p in departments if i in entry.intents) < MIN_DEPARTMENT:
            reason = f"other department ({departments[0][0]})"
        else:
            reason = "ok"
        return Match(entry, round(similarity, 3), unknown, reason)

    async def find(self, text: str, departments: list[tuple[str, float]] | None = None, vector=None) -> Match | None:
        if not self.ready:
            return None
        return self.judge(text, vector if vector is not None else await self.embed(text), departments)

    def find_by_words(self, text: str) -> Entry | None:
        """Without the embedding model: all checks on the words, and at least one sample question that shares most of them."""
        plain, best = _GREETING.sub("", text), (0.0, None)
        scores = language_scores(text)
        for entry in self.entries:
            if scores[entry.language] < max(scores.values()):
                continue
            if self._check(entry, 1.0, text, plain, None).hit:
                words = set(content_words(plain, entry.language))
                shared = max((sum(any(same_word(w, x) for x in sample) for w in words) / max(len(words | sample), 1) for _, sample in entry.asked), default=0.0)
                best = max(best, (shared, entry), key=lambda b: b[0])
        return best[1] if best[0] >= 0.3 else None

    def by_section(self, source: str, section: str, language: str) -> Entry | None:
        """For the fallback without a model: the checked answer that belongs to a section of the knowledge base."""
        return next((e for e in self.entries if e.language == language and any(s["source"] == source and s["section"] == section for s in e.sources)), None)


def current_sections(knowledge) -> dict[tuple[str, str], str]:
    """Fingerprint of every section of the documents as they are now – independent of how the index cuts them into chunks."""
    from app.rag.chunking import chunk_documents

    return {(c.source, c.section): section_hash(c.content) for c in chunk_documents(knowledge.load(), 10**6, 0)}


def confirm(knowledge, topics: set[str] | None = None, path: Path = FILE) -> list[str]:
    """Somebody has read the answers against the knowledge base: store the current fingerprints."""
    now, data, done = current_sections(knowledge), json.loads(path.read_text(encoding="utf-8")), []
    for item in data["answers"]:
        if topics is None or item["topic"] in topics:
            for s in item["sources"]:
                s["checked"] = now[(s["source"], s["section"])]
            done.append(item["topic"])
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return done
