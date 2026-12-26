"""Rules the front desk has learned from its own mistakes (Version 12). Proposed and tested by app/evals/improve.py, adopted by a person.

Learning note – why single rules and not a rewritten prompt?
A model that rewrites the whole instruction changes thirty things at once: nobody can say which change helped, and the security rules may
disappear unnoticed. One added sentence can be read, tested and taken back on its own.
"""

import json
from pathlib import Path

from app.agent.prompts import SYSTEM_PROMPT

HEADING = "Learned from mistakes"
MAX_RULES = 8  # a small model follows ten rules worse than five – room has to be made first

_cache: dict[Path, tuple[int, list[dict]]] = {}


def rules(path: Path) -> list[dict]:
    """The adopted rules; the file is only read again when it has changed."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return []
    if path not in _cache or _cache[path][0] != stamp:
        _cache[path] = (stamp, json.loads(path.read_text(encoding="utf-8")))
    return _cache[path][1]


def save(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".tmp").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    path.with_suffix(".tmp").replace(path)
    _cache.pop(path, None)


def with_rules(texts: list[str], prompt: str = SYSTEM_PROMPT) -> str:
    """Before "Context": everything above stays the same, so the prompt cache of the model survives a new rule."""
    if not texts:
        return prompt
    return prompt.replace("\nContext\n", f"\n{HEADING}\n" + "".join(f"- {t}\n" for t in texts) + "\nContext\n", 1)


def learned_prompt(settings) -> str | None:
    """The instruction in use – None as long as nothing has been learned (or another variant is being measured)."""
    texts = [r["rule"] for r in rules(settings.learned_rules_path)]
    return with_rules(texts) if texts and settings.prompt_variant == "default" else None
