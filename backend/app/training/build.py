"""Build the training data with the large model as teacher (Version 11): `python -m app.training.build data`.

Learning note: "distillation" – the large model writes the answers, the code throws away every one that breaks a rule,
the small model learns from the rest. The teacher's mistakes that pass the check are learned as well; the check is
therefore the most important part of the data set, not the number of examples.
"""

import argparse
import hashlib
import json
import random
import re
import sqlite3
import time

import httpx

from app.config import REPO_ROOT, get_settings
from app.training.task import LANGUAGES, check, messages, numbers, units

FOLDER = REPO_ROOT / "data" / "models" / "lora" / "data"


def ask(messages_: list[dict], schema: dict | None = None, tokens: int = 220) -> tuple[str, float]:
    s = get_settings()
    body = {"model": s.llm_model, "messages": messages_, "stream": False, "think": False, "keep_alive": "10m",
            "options": {"temperature": 0 if schema is None else 0.7, "num_predict": tokens}}
    if schema:
        body["format"] = schema
    for attempt in range(3):
        try:
            t0 = time.perf_counter()
            r = httpx.post(f"{s.ollama_base_url}/api/chat", json=body, timeout=180)
            r.raise_for_status()
            text = re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S).strip()
            return text, (time.perf_counter() - t0) * 1000
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(20)
    raise RuntimeError


def split_of(unit_id: str) -> str:
    n = int(hashlib.sha256(unit_id.encode()).hexdigest(), 16) % 100
    return "test" if n < 20 else "valid" if n < 28 else "train"


def questions(facts: str, langs: list[str]) -> list[dict]:
    schema = {"type": "object", "properties": {lang: {"type": "object", "properties": {
        "question": {"type": "string"}, "key": {"type": "string"}}, "required": ["question", "key"]} for lang in langs}, "required": langs}
    prompt = (f"Facts about a hotel:\n{facts}\n\nWrite one question a hotel guest could ask whose answer is a number, price, time or distance in these facts, once per language: "
              + ", ".join(LANGUAGES[x] for x in langs) + ". Each language asks about something DIFFERENT if possible, casually or formally, as in a chat. "
              "The question must not contain the answer. `key`: the exact short piece of the facts that answers it (the number with its unit).")
    text, _ = ask([{"role": "user", "content": prompt}], schema, 700)
    data = json.loads(text)
    return [{"language": x, **data[x]} for x in langs if data.get(x, {}).get("question")]


def build() -> None:
    s = get_settings()
    conn = sqlite3.connect(s.database_path)
    conn.row_factory = sqlite3.Row
    all_units = units(conn, s.knowledge_base_dir)
    rng = random.Random(11)
    FOLDER.mkdir(parents=True, exist_ok=True)
    raw = FOLDER / "raw.jsonl"  # one line per example: an interrupted run continues where it stopped
    lines = [json.loads(x) for x in raw.read_text().splitlines()] if raw.exists() else []
    done = {x["unit"] for x in lines}
    extra = [["fr", "es"], ["es", "it"], ["it", "fr"]]
    with raw.open("a", encoding="utf-8") as out:
        for i, u in enumerate(all_units):
            if not numbers(u["facts"]):
                continue  # nothing the code could check
            others = [x for x in all_units if x["id"].split(":")[0] != u["id"].split(":")[0] and split_of(x["id"]) == split_of(u["id"])]
            stranger = rng.choice(others)["facts"]
            if u["id"] in done:
                continue
            try:
                asked = questions(u["facts"], ["de", "en", *extra[i % 3]])
            except (json.JSONDecodeError, httpx.HTTPError) as exc:
                print("skip", u["id"], type(exc).__name__, flush=True)
                continue
            cases = [{**q, "facts": u["facts"], "answerable": True} for q in asked
                     if numbers(q["key"]) & numbers(u["facts"]) and not numbers(q["key"]) & numbers(q["question"])]
            if cases:  # the honest "I don't know": the same question with facts about something else
                cases.append({**rng.choice(cases), "facts": stranger, "answerable": False, "key": ""})
            for c in cases:
                answer, ms = ask(messages(c["facts"], c["question"], c["language"]))
                case = {"unit": u["id"], "split": split_of(u["id"]), **c, "answer": answer, "ms": round(ms), "wrong": check(answer, c)}
                out.write(json.dumps(case, ensure_ascii=False) + "\n")
                out.flush()
            print(f"{i + 1}/{len(all_units)} {u['id']}", flush=True)


def export() -> dict:
    """Checked examples in the format mlx-lm reads. The test set keeps the teacher's failures – they count against it."""
    rows = [json.loads(x) for x in (FOLDER / "raw.jsonl").read_text().splitlines()]
    for r in rows:
        r["wrong"] = check(r["answer"], r)  # again: the rules may have improved since the answer was written
    sizes = {}
    for split in ("train", "valid", "test"):
        part = [r for r in rows if r["split"] == split and (split == "test" or not r["wrong"])]
        path = FOLDER / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps({"messages": [*messages(r["facts"], r["question"], r["language"]), {"role": "assistant", "content": r["answer"]}],
                                    **({"case": r} if split == "test" else {})}, ensure_ascii=False) + "\n")
        sizes[split] = len(part)
    sizes["rejected"] = sum(1 for r in rows if r["split"] != "test" and r["wrong"])
    print(sizes)
    return sizes


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["data", "export"])
    if p.parse_args().step == "data":
        build()
    export()
