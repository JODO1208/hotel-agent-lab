"""Query decomposition for the knowledge search (Version 9.1).

Learning notes
- One embedding per query means ONE point in the vector space. A query with two questions ("When is check-out, and
  may I bring my dog?") lands between both topics: the top hits are a mix, and the decisive passage ("one dog up to
  15 kg") fell from place 2 (asked alone) to place 4 or out of the top 4 – the answer missed the weight limit.
- Fix in code, not in the prompt: split such a query into its parts, search each part, and merge the hits round-robin
  so every part keeps its best passages. Same detector as the router's multi-part guard (Version 8.5).
"""

import re

from app.agent.router import _JOINED_QUESTION

_SENTENCE = re.compile(r"(?<=[^\d.][.!?])\s+")


# Version 11: "What should I know about breakfast, parking and the spa?" is ONE question about three topics. The breakfast
# passage was not among the four hits, and the model filled the gap ("daily from 07:00"). Only lists of three or more:
# "towels and a bathrobe" or "check-in and check-out" belong together.
_LIST = re.compile(r"([^,?.!:;]+(?:,[^,?.!:;]+)+),?\s+(?:und|and|et|y|e|sowie|oder|or|ou|o)\s+([^,?.!:;]+)", re.IGNORECASE)
_LEAD = re.compile(r"^.*\b(über|about|zu|zum|zur|sur|sobre|su|sul|sulla|für|for|ist|sind|kosten?|is|are)\s+", re.IGNORECASE)


def _topics(query: str) -> list[str]:
    m = _LIST.search(query)
    if not m:
        return []
    items = [i.strip() for i in m[1].split(",")] + [re.split(r"\s+(?:wissen|beachten|know|savoir|saber|sapere|kosten)\b", m[2].strip(), flags=re.I)[0]]
    items[0] = _LEAD.sub("", items[0])
    return items if len(items) >= 3 and all(i and len(i.split()) <= 4 for i in items) else []


def split_query(query: str) -> list[str]:
    """The parts of a multi-part query (each ≥ 2 words), or [query] if it asks one thing."""
    parts = [p.strip(" ,;–-") for p in _SENTENCE.split(query.strip())]
    out: list[str] = []
    for part in parts:
        m = _JOINED_QUESTION.search(part)
        if m and m.start() > 0:  # "..., und darf ich ..." → two questions
            out += [part[:m.start()].strip(" ,;–-"), part[m.end(1):].strip(" ,;–-")]
        else:
            out.append(part)
    out = [p for p in out if len(p.split()) >= 2]
    return out if len(out) >= 2 else _topics(query) or [query]


def merge_round_robin(result_lists: list[list], k: int) -> list:
    """Interleave ranked hit lists (best of each part first), drop duplicates, keep k."""
    merged, seen = [], set()
    for rank in range(max((len(r) for r in result_lists), default=0)):
        for hits in result_lists:
            if rank < len(hits) and hits[rank].id not in seen:
                seen.add(hits[rank].id)
                merged.append(hits[rank])
    return merged[:k]
