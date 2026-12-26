"""Compare base model, fine-tuned model and teacher on the test set → app/training/report.json (shown in the AI Lab).

`python -m app.training.report`, after training and predict.py for `base` and `tuned`.
"""

import json
import re
import shutil
import sys
from collections import Counter
from math import comb
from pathlib import Path
from statistics import median

from app.training.build import FOLDER
from app.training.task import check

ROOT = FOLDER.parent
OUT = Path(__file__).parent / "report.json"
MODELS = {"base": ("Qwen3 1.7B, unverändert", "Klein", 984), "tuned": ("Qwen3 1.7B, nachtrainiert", "Nachtrainiert", 984),
          "teacher": ("qwen3:8B (Lehrer)", "Groß", 5200)}


def _lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def sign_test(only_a: int, only_b: int) -> float:
    """Chance of such a difference if both were equally good (exact McNemar test)."""
    n, k = only_a + only_b, min(only_a, only_b)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def losses() -> list[dict]:
    """Learning curve from the trainer's table: "25  val 0.775  4.74s" and "25  0.841 ▼  156 …"."""
    log = re.sub(r"\x1b\[[0-9;]*m", "", (ROOT / "train.log").read_text(encoding="utf-8"))
    points: dict[int, dict] = {}
    for step, val, value in re.findall(r"^\s*(\d+)\s+(val\s+)?(\d+\.\d+)\b", log, re.M):
        points.setdefault(int(step), {"step": int(step), "train": None, "valid": None})["valid" if val else "train"] = float(value)
    return [points[k] for k in sorted(points)]


def best_step(loss: list[dict]) -> int:
    return min((p for p in loss if p["valid"] is not None and p["step"] > 1), key=lambda p: p["valid"])["step"]


def keep_best() -> None:
    """Use the state with the lowest error on unseen examples, not the last one."""
    step = best_step(losses())
    shutil.copy(ROOT / "adapter" / f"{step:07d}_adapters.safetensors", ROOT / "adapter" / "adapters.safetensors")
    print("best step:", step)


def exam(cases: list[dict], answers: dict, wrong: dict) -> dict:
    """May it work in the hotel? (Version 12) The rules were written down before the second training:

    what counts is not how often the small model is wrong, but how often **a wrong answer gets past the check in the code**. Everything the code
    catches goes to the large model and costs half a second."""
    from app.llm.small import fingerprint, problem

    got = [i for i, c in enumerate(cases) if problem(answers["tuned"][i]["answer"], c["facts"], c["question"], c["language"]) is None]
    asked = [i for i, c in enumerate(cases) if c["answerable"]]
    bad, bad_teacher = [i for i in got if wrong["tuned"][i]], [i for i in got if wrong["teacher"][i]]
    p = sign_test(sum(not wrong["teacher"][i] for i in bad), sum(not wrong["tuned"][i] for i in bad_teacher))
    p50 = median(answers["tuned"][i]["ms"] for i in got) if got else 0
    rules = [
        {"rule": "Höchstens 3 % der gelieferten Antworten sind falsch", "value": f"{len(bad)} von {len(got)}", "ok": bool(got) and len(bad) / len(got) <= .03},
        {"rule": "Nicht nachweisbar schlechter als das große Modell bei denselben Fragen", "value": f"{len(bad)} gegen {len(bad_teacher)} Fehler", "ok": len(bad) <= len(bad_teacher) or p >= .05},
        {"rule": "Es beantwortet mindestens zwei von drei lösbaren Fragen selbst", "value": f"{len(set(got) & set(asked))} von {len(asked)}", "ok": len(set(got) & set(asked)) >= len(asked) * 2 / 3},
        {"rule": "Eine Antwort dauert in der Mitte höchstens eine Sekunde", "value": f"{p50 / 1000:.1f} s".replace(".", ","), "ok": p50 <= 1000},
    ]
    return {"passed": all(r["ok"] for r in rules), "rules": rules, "weights": fingerprint(ROOT),
            "slipped": [{"question": cases[i]["question"], "facts": cases[i]["facts"], "answer": answers["tuned"][i]["answer"], "wrong": wrong["tuned"][i]} for i in bad]}


def main() -> None:
    cases = [r["case"] for r in _lines(FOLDER / "test.jsonl")]
    answers = {"base": _lines(ROOT / "answers_base.jsonl"), "tuned": _lines(ROOT / "answers_tuned.jsonl"),
               "teacher": [{"answer": c["answer"], "ms": c["ms"]} for c in cases]}
    wrong = {k: [check(a["answer"], c) for a, c in zip(v, cases, strict=True)] for k, v in answers.items()}
    models = []
    for key, (name, short, size) in MODELS.items():
        w = wrong[key]
        by_language = {}
        for lang in ("de", "en", "fr", "es", "it"):
            part = [not x for x, c in zip(w, cases, strict=True) if c["language"] == lang]
            by_language[lang] = [sum(part), len(part)]
        unknown = [not x for x, c in zip(w, cases, strict=True) if not c["answerable"]]
        models.append({"key": key, "name": name, "short": short, "passed": sum(not x for x in w), "total": len(w),
                       "p50_ms": round(median(a["ms"] for a in answers[key])), "size_mb": size,
                       "wrong": dict(Counter(k for x in w for k in x).most_common()), "by_language": by_language,
                       "unanswerable": [sum(unknown), len(unknown)]})
    loss = losses()
    base, tuned, teacher = models

    def versus(a: str, b: str) -> float:
        return sign_test(sum(not x and bool(y) for x, y in zip(wrong[a], wrong[b], strict=True)),
                         sum(bool(x) and not y for x, y in zip(wrong[a], wrong[b], strict=True)))

    p_base, p_teacher = versus("tuned", "base"), versus("tuned", "teacher")
    gain = tuned["passed"] - base["passed"]
    first = f"Fehlerfreie Antworten nach dem Training: {tuned['passed']} statt {base['passed']} von {len(cases)}"
    if p_base < 0.05:
        first += " – das Training hilft." if gain > 0 else " – das Training schadet."
    else:
        first += " – insgesamt kein gesicherter Unterschied."

    def split(m: dict) -> tuple[int, int, int]:  # one total can hide a trade: better at one thing, worse at the other
        known = len(cases) - m["unanswerable"][1]
        return m["unanswerable"][0], m["passed"] - m["unanswerable"][0], known

    (u0, k0, known), (u1, k1, _) = split(base), split(tuned)
    first += (f" Dahinter stecken zwei Wirkungen: Fehlt die Angabe, gibt das Modell das {u1} statt {u0} von {base['unanswerable'][1]} Mal zu. "
              f"Steht sie da, stimmt die Antwort {k1} statt {k0} von {known} Mal.")
    second = (f" Das große Modell schafft {teacher['passed']}"
              + (" und ist damit klar besser." if p_teacher < 0.05 and teacher["passed"] > tuned["passed"] else
                 " und ist damit klar schlechter." if p_teacher < 0.05 else "; dieser Abstand ist nicht gesichert."))
    third = f" Eine Antwort dauert {str(round(tuned['p50_ms'] / 1000, 1)).replace('.', ',')} statt {str(round(teacher['p50_ms'] / 1000, 1)).replace('.', ',')} Sekunden."
    # examples where the three differ most, at most one per fact
    order = sorted(range(len(cases)), key=lambda i: -(len({bool(wrong[k][i]) for k in wrong}) * 2 + bool(wrong["base"][i])))
    samples, seen = [], set()
    for i in order:
        if cases[i]["unit"] in seen or len(samples) == 8:
            continue
        seen.add(cases[i]["unit"])
        samples.append({"language": cases[i]["language"], "question": cases[i]["question"], "facts": cases[i]["facts"],
                        "answers": {k: answers[k][i]["answer"] for k in MODELS}, "wrong": {k: wrong[k][i] for k in MODELS}})
    raw = _lines(FOLDER / "raw.jsonl")
    minutes = float((ROOT / "minutes.txt").read_text())
    report = {"models": models, "loss": loss, "best_step": best_step(loss),
              "minutes": round(minutes, 1),
              "data": {k: len(_lines(FOLDER / f"{k}.jsonl")) for k in ("train", "valid", "test")}
              | {"rejected": sum(1 for r in raw if r["split"] != "test" and check(r["answer"], r))},
              "samples": samples, "gate": exam(cases, answers, wrong), "verdict": first + second + third}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(report["verdict"], {m["key"]: (m["passed"], m["wrong"], m["p50_ms"]) for m in models}, f"p vs base {p_base:.3f}, vs teacher {p_teacher:.3f}")


if __name__ == "__main__":
    keep_best() if sys.argv[1:] == ["best"] else main()
