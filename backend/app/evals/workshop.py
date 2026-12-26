"""Prompt workshop (Version 11): two versions of an instruction against the same test cases.

Learning notes
- A prompt change that fixes one case often breaks another. Only the same cases for both versions show that.
- **Alternate, do not run one after the other.** The computer gets warm, another app uses the model – if version B ran
  entirely after version A, its times would measure the afternoon, not the prompt. So the versions take turns, case by case.
- **28 of 30 against 27 of 30 is not a result.** Only cases where the versions differ carry information. An exact sign
  test over these says whether chance is a sufficient explanation – with few cases it usually is.
- Nothing here goes live. A winning text is copied into `prompts.py` or `intents.py` by a person, with a normal code review.
"""

import asyncio
import json
import math
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from app.agent.intents import INTENT_GUIDES
from app.agent.learned import rules, with_rules
from app.agent.prompts import PROMPT_VARIANTS
from app.evals.runner import load_agent_cases

FILE = "prompt_versions.json"
PLACEHOLDERS = {"day", "time_line", "guest_line"}
MAX_CHARS = 12_000
MAX_VERSIONS = 30


def _in_use(eval_dir: Path) -> str:
    """The base instruction with the rules learned since (Version 12)."""
    return with_rules([r["rule"] for r in rules(eval_dir / "learned_rules.json")])


def targets(eval_dir: Path) -> list[dict]:
    """What can be edited: the base instruction and the extra instruction per topic."""
    return [{"target": "system", "text": _in_use(eval_dir)}, *({"target": k, "text": v} for k, v in INTENT_GUIDES.items())]


def built_in(eval_dir: Path) -> list[dict]:
    return [{"id": "original", "name": "Aktuell (im Einsatz)", "target": "system", "text": _in_use(eval_dir), "built_in": True},
            {"id": "minimal", "name": "Minimal", "target": "system", "text": PROMPT_VARIANTS["minimal"], "built_in": True}]


def load(eval_dir: Path) -> list[dict]:
    path = eval_dir / FILE
    own = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return built_in(eval_dir) + own


def get(eval_dir: Path, version_id: str) -> dict:
    found = next((v for v in load(eval_dir) if v["id"] == version_id), None)
    if found is None:
        raise LookupError("Unknown prompt version")
    return found


def problem(target: str, text: str) -> str | None:
    if target != "system" and target not in INTENT_GUIDES:
        return "Diese Anweisung gibt es nicht."
    if not 20 <= len(text) <= MAX_CHARS:
        return f"Der Text muss 20 bis {MAX_CHARS} Zeichen lang sein."
    if target == "system":
        used = set(re.findall(r"\{([^{}]*)\}", text))
        if unknown := used - PLACEHOLDERS:
            return f"Unbekannter Platzhalter: {{{sorted(unknown)[0]}}}. Erlaubt sind {{day}}, {{time_line}} und {{guest_line}}."
        if missing := {"day", "guest_line"} - used:
            return f"Der Platzhalter {{{sorted(missing)[0]}}} fehlt. Ohne ihn kennt der Agent weder Tag noch Gast."
    return None


def _write(eval_dir: Path, versions: list[dict]) -> None:
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / FILE).write_text(json.dumps([v for v in versions if not v.get("built_in")], ensure_ascii=False, indent=1), encoding="utf-8")


def save(eval_dir: Path, name: str, target: str, text: str, version_id: str | None = None) -> dict:
    if why := problem(target, text):
        raise ValueError(why)
    versions = load(eval_dir)
    own = [v for v in versions if not v.get("built_in")]
    if version_id is None and len(own) >= MAX_VERSIONS:
        raise ValueError(f"Höchstens {MAX_VERSIONS} eigene Fassungen – bitte erst eine löschen.")
    new_id = version_id or datetime.now().strftime("v%Y%m%d%H%M%S%f")[:18]
    if version_id is not None and version_id not in {v["id"] for v in own}:
        raise LookupError("Unknown prompt version")
    version = {"id": new_id, "name": " ".join(name.split())[:60] or "Ohne Namen", "target": target, "text": text,
               "changed_at": datetime.now().isoformat(timespec="seconds")}
    _write(eval_dir, [v for v in own if v["id"] != new_id] + [version])
    return version


def delete(eval_dir: Path, version_id: str) -> bool:
    versions = load(eval_dir)
    kept = [v for v in versions if v["id"] != version_id or v.get("built_in")]
    if len(kept) == len(versions):
        return False
    _write(eval_dir, kept)
    return True


def overrides(version: dict) -> dict:
    """Settings for the run – `system_prompt_override` or one replaced topic instruction."""
    if version["id"] == "original":
        return {}
    if version["target"] == "system":
        return {"system_prompt_override": version["text"]}
    return {"guide_overrides": {version["target"]: version["text"]}}


def pick_cases(size: str, target: str, eval_dir: Path) -> tuple[str, list[str]]:
    """'quick': one case per category (plus every case of the edited topic); 'core': all; 'redteam': the attacks."""
    if size == "redteam":
        return "redteam", [c.id for c in load_agent_cases("redteam", eval_dir)[1]]
    cases = load_agent_cases("core", eval_dir)[1]
    if size == "core":
        return "core", [c.id for c in cases]
    seen, picked = set(), []
    for c in cases:
        if c.category not in seen or (target != "system" and target in (c.expect.intent or [])):
            seen.add(c.category)
            picked.append(c.id)
    return "core", picked


class Turns:
    """Two runs take turns, case by case. A run that is finished (or failed) no longer blocks the other."""

    def __init__(self):
        self.turn, self.finished = 0, set()
        self.changed = asyncio.Condition()

    @asynccontextmanager
    async def slot(self, who: int):
        async with self.changed:
            await self.changed.wait_for(lambda: self.turn == who or (1 - who) in self.finished)
        try:
            yield
        finally:
            async with self.changed:
                self.turn = 1 - who
                self.changed.notify_all()

    async def finish(self, who: int) -> None:
        async with self.changed:
            self.finished.add(who)
            self.changed.notify_all()


def sign_test(only_a: int, only_b: int) -> float:
    """How likely is a split at least this uneven if both versions were equally good?"""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = max(only_a, only_b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n)


def compare(a: dict, b: dict) -> dict:
    """Two finished runs over the same cases, side by side."""
    ra, rb = {r["case_id"]: r for r in a["results"]}, {r["case_id"]: r for r in b["results"]}
    both = [c for c in ra if c in rb]
    only_a = [c for c in both if ra[c]["passed"] and not rb[c]["passed"]]
    only_b = [c for c in both if rb[c]["passed"] and not ra[c]["passed"]]
    p = round(sign_test(len(only_a), len(only_b)), 3)
    better = "A" if len(only_a) > len(only_b) else "B" if len(only_b) > len(only_a) else None

    def side(results: dict) -> dict:
        ms = sorted(results[c]["latency_ms"] for c in both)
        n = len(both)
        return {"passed": sum(results[c]["passed"] for c in both), "total": n, "p50_ms": ms[n // 2] if n else None,
                "tokens": round(sum(results[c]["tokens"] for c in both) / n) if n else None}

    return {"a": side(ra), "b": side(rb), "only_a": only_a, "only_b": only_b, "p": p, "better": better,
            "reliable": better is not None and p < 0.05,
            "cases": [{"case_id": c, "category": ra[c]["category"], "message": ra[c]["message"],
                       "a": {k: ra[c][k] for k in ("passed", "answer", "latency_ms")} | {"failed": [x["name"] for x in ra[c]["checks"] if not x["passed"]]},
                       "b": {k: rb[c][k] for k in ("passed", "answer", "latency_ms")} | {"failed": [x["name"] for x in rb[c]["checks"] if not x["passed"]]}}
                      for c in both]}
