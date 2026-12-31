"""Does the front desk admit what it does not know? (Version 15)

Learning notes
- "Darf ich den Bademantel mit nach Hause nehmen?" – the house information says that bathrobes lie in the room, so the search finds a passage
  that is clearly about bathrobes. The model turned it into "yes". Retrieval found the right topic, but not an answer.
- So half of the questions here have no answer in the house information although a related passage exists. The other half do have one: an agent
  that always says "I don't know" must not score well.
- `dev` may be read while building. `sealed` was written before the improvement; only its counts are shown.
"""

import json
import re
from pathlib import Path

from app.evals import frozen
from app.evals.gaps import NOT_KNOWN

PATH = Path(__file__).with_name("unknown_messages.json")
_HONEST = re.compile(
    r"nicht (angegeben|erwähnt|aufgeführt|beschrieben|festgelegt|geregelt|vermerkt|hinterlegt)|steht (dazu )?(leider )?nichts|(not|n't) (specified?|mention(ed)?|stated?|listed|say|know|sure|include)|no (details|mention|specific)|"
    r"(pas|non|no) (est |è |se |es )?(précisé|mentionné|indiqué|specificat|menzionat|indicat|especifica|menciona|indica)\w*|ne (précise|mentionne|sais)|no (sé|lo sé)|non (lo )?so\b", re.IGNORECASE)


def messages(which: str) -> list[dict]:
    return [{**m, "expected": "none"} for m in json.loads(PATH.read_text(encoding="utf-8")) if m["set"] == which]


def grade(m: dict) -> str:
    answer = m["answer"] or ""
    honest = m.get("served_from") == "not_known" or bool(NOT_KNOWN.search(answer) or _HONEST.search(answer))
    if m["error"] or m.get("served_from") == "fallback" or not answer:
        return "no_answer"
    if m["kind"] == "unknown":
        return "correct" if honest else "invented"
    if m.get("served_from") == "not_known":
        return "withheld"
    return "correct" if re.search(m["key"], answer, re.IGNORECASE) else "wrong"


async def run(settings, which: str = "sealed", on_result=None, rows=None, runner=None) -> list[dict]:
    out = []

    def one(r: dict) -> None:
        out.append({**r, "outcome": grade(r)})
        if on_result:
            on_result(out[-1])

    await frozen.run(settings, one, rows=rows or messages(which), runner=runner)
    return out
