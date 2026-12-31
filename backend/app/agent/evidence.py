"""Does the house information really answer the question? (Version 15)

Learning notes
- "May I take the bathrobe home?" The search finds "Bathrobes lie in the room" with a high similarity. Similar means: about the same thing. It does
  not mean: answers the question. The model closed the gap with a friendly "yes, you may" – a house rule nobody ever made.
- Asking the model "are you sure?" does not help, and asking it to quote its source made it invent the quote as well ("our library has 500
  books"). So it may only point: the sentences are numbered, it names one and says what follows from that sentence alone – or "offen" (open).
- It still likes to say "no". What a real answer looks like can be checked in code: a "no" needs a negation or a limit in the sentence, "may I …?" needs
  a permission or a ban, "how many …?" needs a number.
- When in doubt the front desk is asked. A question too many costs a minute, an invented rule costs trust.
"""

import re

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

_I = re.IGNORECASE
TAG = "evidence"  # the runner does not show the reply of this call to the guest


class Evidence(BaseModel):
    number: int = Field(description="Number of the sentence that comes closest, 0 if none")
    answer: str = Field(description="Die Antwort, die allein aus diesem Satz folgt, höchstens acht deutsche Wörter – oder das Wort offen")


PROMPT = """Du prüfst, ob die Hausinformation eines Hotels (nummerierte Sätze) die Frage eines Gastes beantwortet.
Wähle den Satz, der am besten passt. Schreibe dann die Antwort, die allein aus diesem Satz folgt. Auch ein Nein, eine Bedingung oder eine Altersgrenze ist eine Antwort.
Viele Sätze handeln vom selben Gegenstand und lassen die Frage trotzdem offen. Dann schreibe nur: offen. Vermute nichts und nutze kein Wissen über andere Hotels.
Beispiele:
- "Darf ich den Föhn mitnehmen?" – "In jedem Zimmer: Safe, Föhn." → offen (vom Mitnehmen steht da nichts)
- "Is there live jazz on Fridays?" – "Die Bar ist bis 01:00 Uhr geöffnet." → offen
- "Combien de lampes y a-t-il ?" – "Die Lampen schalten Sie in der App." → offen
- "Wird das Bett täglich frisch bezogen?" – "Bettwäsche wechseln wir auf Wunsch." → nein, nur auf Wunsch
- "May my niece (12) drive?" – "Autos vermieten wir ab 21 Jahren." → nein, erst ab 21
- "Where can I get ice?" – "Eiswürfel gibt es an der Bar." → an der Bar"""

_LIMITS = re.compile(r"\b(nicht|kein\w*|nur|leider|ab|bis|höchstens|maximal|mindestens|ausschließlich|ausgeschlossen|verboten|untersagt|ohne|vor|außer|statt|erst|spätestens)\b|nichtraucher|\bfrei\b|kostenlos|kostenfrei|textilfrei|inklusive|enthalten", _I)
_MAY = re.compile(r"\b(darf|dürfen|erlaubt)\b|\b(may|allowed|permitted)\b|\bcan (i|we|my|our)\b|\b(puis-je|peut-on|pouvons-nous|autorisé)\b|\b(puedo|podemos|se puede|permitid\w*)\b|\b(posso|possiamo|si può|permess\w*)\b|\bkann (ich|man)\b|\bkönnen wir\b", _I)
_RULED = re.compile(r"erlaubt|willkommen|dürf|darf|könn|\bkann\b|möglich|verboten|untersagt|\bnicht\b|\bkein|\bab \W*\d|\bbis \W*\d|\bgern|kostenlos|kostenfrei|akzeptier|zugänglich|auf wunsch|auf anfrage|"
                    r"erhalten sie|stell(en|t) (sie|wir)|bring|bestell|buch|verleih|bieten|verfügbar|organisier|vermittel|reicht|bitte", _I)
_HOW_MANY = re.compile(r"\b(wie ?viele?|wie (lange|weit|groß|hoch|teuer|oft|schnell|spät)|wann|bis wann|um wie viel uhr)\b|\bhow (many|much|long|far|big|large|often|late|early|soon)\b|\bwhat time\b|\bwhen\b|\b(combien|à quelle heure|quand)\b|"
                       r"\b(cuánt\w+|a qué hora|cuándo)\b|\b(quant[oiae]|a che ora|quando)\b", _I)
_AMOUNT = re.compile(r"\d|\b(ein|eine|einen|zwei|drei|vier|fünf|sechs|halbe?|hälfte)\b|kostenlos|kostenfrei|rund um die uhr|täglich|jederzeit|samstag|sonntag|montag|abend|sofort|kein|auf wunsch|nur, wenn", _I)
_TAKE_AWAY = re.compile(r"mit ?nehmen|nach hause|behalten|take .{0,40}\b(home|with me|away)\b|\bkeep\b|\bemporter|\bgarder (le|la|les)\b|chez moi|\bllevar(me|nos)?\b|quedarme|\bportare (via|a casa)|\btenere\b", _I)


def sentences(results: list[dict]) -> list[str]:
    """The passages, cut into numbered pieces. The heading stays with each of them: "Regeln: Mobiltelefone …"."""
    out = []
    for r in results:
        for part in re.split(r"(?<=[.!?])(?<!z\.)(?<!B\.)(?<!ca\.)\s+(?=[A-ZÄÖÜ*„])|\n+", r["text"]):
            part = part.strip(" -*#")
            if len(part) > 12:
                out.append(f"{r['section']}: {part}")
    return list(dict.fromkeys(out))


def supported(question: str, sentence: str, answer: str) -> bool:
    """Does an answer of this kind fit a sentence of this kind?"""
    said = answer.strip().lower()
    if not said or re.search(r"\boffen\b(?! (bis|von|ab|täglich))", said):
        return False
    if _TAKE_AWAY.search(question) and not re.search(r"mitnehm|behalten|nach hause|abgeben", sentence, _I):
        return False
    if said.startswith("nein") and not _LIMITS.search(sentence):
        return False
    if _HOW_MANY.search(question):
        return bool(_AMOUNT.search(sentence)) and not (re.search(r"wie ?viele|how many|combien de|cuánt[oa]s|quant[ie]\b", question, _I) and not re.search(r"\d|\b(ein|eine|einen|zwei|drei|vier|fünf|sechs)\b", sentence, _I))
    return not (_MAY.search(question) and not _RULED.search(sentence))


async def find(checker, question: str, results: list[dict]) -> str | None:
    """The sentence that answers the question, or None. Raises if the model gives no usable reply."""
    lines = sentences(results)
    if not lines:
        return None
    reply = await checker.ainvoke([SystemMessage(PROMPT), HumanMessage("\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1)) + f"\n\nFrage des Gastes: {question}")])
    if not isinstance(reply, Evidence):
        raise TypeError("no evidence reply")
    if not 0 < reply.number <= len(lines):
        return None
    sentence = lines[reply.number - 1]
    return sentence if supported(question, sentence, reply.answer) else None
