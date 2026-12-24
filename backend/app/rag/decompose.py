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
    return out if len(out) >= 2 else [query]


def merge_round_robin(result_lists: list[list], k: int) -> list:
    """Interleave ranked hit lists (best of each part first), drop duplicates, keep k."""
    merged, seen = [], set()
    for rank in range(max((len(r) for r in result_lists), default=0)):
        for hits in result_lists:
            if rank < len(hits) and hits[rank].id not in seen:
                seen.add(hits[rank].id)
                merged.append(hits[rank])
    return merged[:k]
