"""The hotel's own small model at work (Version 12): simple questions whose facts have already been looked up.

Learning notes
- A small model that is right 9 times out of 10 is useless as a replacement and valuable as the first try – **if the code can tell which answer is
  the tenth**. Here it can, mostly: every number has to be in the facts, the language has to fit, "I do not know" is passed on. What fails goes to the
  large model, at the price of half a second.
- It only starts if it has passed its exam (`gate` in app/training/report.json), and only with exactly the weights that sat the exam.
- It lives in its own process: another Python environment (mlx), and a crash there costs nobody their answer.
"""

import asyncio
import hashlib
import json
import logging
import re
import socket
import subprocess
from pathlib import Path

import httpx

from app.config import REPO_ROOT, Settings
from app.training.task import MISSING, check, messages, numbers

log = logging.getLogger("hotel_agent_lab.llm")
REPORT = Path(__file__).parent.parent / "training" / "report.json"
SERVE = Path(__file__).parent.parent / "training" / "serve.py"
SECONDS = 4.0
MAX_FACTS = 1800
_WANTS_NUMBER = re.compile(r"\b(was kost\w*|wie ?viel\w*|wie teuer|preis\w*|um wie viel|ab wann|bis wann|wann|wie lange|wie weit|how (much|many|long|far|late|early|big)|what time|when|price|cost\w*|combien|à quelle heure|"
                           r"quel (est le )?prix|quand|cuánt\w*|a qué hora|cuándo|precio|quant\w*|a che ora|quando|prezzo)\b", re.I)
_DAY = re.compile(r"\b(heute|morgen|übermorgen|gestern|jetzt|gerade|noch offen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|wochenende|weihnacht\w*|silvester|neujahr|today|tomorrow|tonight|now|still open|"
                  r"(mon|tues|wednes|thurs|fri|satur|sun)day|weekend|christmas|new year\w*|aujourd'hui|demain|maintenant|ce soir|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|noël|hoy|mañana|ahora|esta noche|lunes|martes|"
                  r"miércoles|jueves|viernes|sábado|domingo|navidad|oggi|domani|adesso|stasera|lunedì|martedì|mercoledì|giovedì|venerdì|sabato|domenica|natale)\b", re.I)


def fingerprint(folder: Path) -> str | None:
    file = folder / "adapter" / "adapters.safetensors"
    return hashlib.sha256(file.read_bytes()).hexdigest()[:16] if file.exists() else None


def state(settings: Settings) -> tuple[bool, str]:
    """(may it work?, why not)"""
    if settings.small_model == "off":
        return False, "In den Einstellungen ausgeschaltet."
    try:
        gate = json.loads(REPORT.read_text(encoding="utf-8")).get("gate") or {}
    except (OSError, ValueError):
        gate = {}
    if not gate.get("passed"):
        return False, "Die Prüfung ist nicht bestanden."
    if not (settings.small_model_dir / "venv" / "bin" / "python").exists() or (own := fingerprint(settings.small_model_dir)) is None:
        return False, "Auf diesem Rechner ist kein trainiertes Modell vorhanden."
    if own != gate.get("weights"):
        return False, "Das Modell auf diesem Rechner ist ein anderes als das geprüfte."
    return True, ""


def suitable(question: str) -> bool:
    """It knows the facts and nothing else: not the day, not the guest, not what was said before."""
    return len(question) <= 200 and not _DAY.search(question)


def facts_of(results: list, least: float) -> str:
    """The best passage, and the second one if it fits nearly as well – as in training."""
    hits = [h for r in results if isinstance(r, dict) for h in r.get("results", []) if h.get("score", 0) >= least]
    hits = sorted(hits, key=lambda h: -h["score"])[:2]
    return "\n\n".join(f"{h['section']}\n{h['text']}" for h in hits if h["score"] >= hits[0]["score"] - .08)[:MAX_FACTS]


def problem(answer: str, facts: str, question: str, language: str) -> str | None:
    """What the code can see. The same check as in training, without knowing the right answer."""
    if MISSING.search(answer):
        return "does not know"
    wrong = check(answer, {"facts": facts, "question": question, "language": language, "key": "", "answerable": True})
    if wrong:
        return ", ".join(wrong)
    if _WANTS_NUMBER.search(question) and numbers(facts) and not numbers(answer):
        return "no number"
    return None


class SmallModel:
    def __init__(self, settings: Settings):
        self.folder, self.process, self.port, self.ready = settings.small_model_dir, None, 0, False
        self.asked = self.delivered = 0

    def start(self) -> None:
        with socket.socket() as s:  # any free port: two servers on one computer do not get into each other's way
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.process = subprocess.Popen([str(self.folder / "venv" / "bin" / "python"), str(SERVE), str(self.folder), str(self.port)], cwd=REPO_ROOT,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def wait_ready(self, seconds: float = 90) -> bool:
        async with httpx.AsyncClient(timeout=2) as client:
            for _ in range(int(seconds * 2)):
                if self.process is None or self.process.poll() is not None:
                    log.warning("The small model has not started – the large one answers everything")
                    return False
                try:
                    self.ready = (await client.get(f"http://127.0.0.1:{self.port}/")).status_code == 200
                    if self.ready:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(.5)
        return False

    def stop(self) -> None:
        self.ready = False
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()

    async def answer(self, facts: str, question: str, language: str) -> tuple[str | None, str]:
        """(answer or None, remark for the trace)"""
        if not self.ready or not facts:
            return None, "not ready"
        self.asked += 1
        try:
            async with httpx.AsyncClient(timeout=SECONDS) as client:
                r = await client.post(f"http://127.0.0.1:{self.port}/", json={"messages": messages(facts, question, language)})
                r.raise_for_status()
                text = str(r.json()["answer"]).strip()
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            if self.process is not None and self.process.poll() is not None:
                self.ready = False
            return None, f"failed: {type(exc).__name__}"
        if why := problem(text, facts, question, language):
            return None, f"passed on: {why}"
        self.delivered += 1
        return text, "ok"


_running: SmallModel | None = None


async def start(settings: Settings) -> SmallModel | None:
    """Once per process. None = it has not passed, is not here or is switched off."""
    global _running
    allowed, why = state(settings)
    if not allowed:
        log.info("Small model: %s", why)
        return None
    if _running is None:
        _running = SmallModel(settings)
        _running.start()
    await _running.wait_ready()
    return _running


def running() -> SmallModel | None:
    return _running


def stop() -> None:
    global _running
    if _running is not None:
        _running.stop()
        _running = None
