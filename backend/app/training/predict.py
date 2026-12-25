"""Answer the test set with the small model (Version 11). Runs in the training environment, NOT in the app's:

    data/models/lora/venv/bin/python backend/app/training/predict.py data/models/lora base
    data/models/lora/venv/bin/python backend/app/training/predict.py data/models/lora tuned
"""

import json
import re
import sys
import time
from pathlib import Path

from mlx_lm import generate, load
from mlx_lm.sample_utils import make_sampler

root, which = Path(sys.argv[1]), sys.argv[2]
model, tokenizer = load(str(root / "base"), adapter_path=str(root / "adapter") if which == "tuned" else None)
rows = [json.loads(x) for x in (root / "data" / "test.jsonl").read_text().splitlines()]


def answer(row: dict) -> tuple[str, float]:
    prompt = tokenizer.apply_chat_template(row["messages"][:-1], add_generation_prompt=True, enable_thinking=False)
    t0 = time.perf_counter()
    text = generate(model, tokenizer, prompt, max_tokens=220, sampler=make_sampler(temp=0))
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip(), (time.perf_counter() - t0) * 1000


answer(rows[0])  # warm up: the first call compiles the model
with (root / f"answers_{which}.jsonl").open("w", encoding="utf-8") as out:
    for row in rows:
        text, ms = answer(row)
        out.write(json.dumps({"answer": text, "ms": round(ms)}, ensure_ascii=False) + "\n")
print(which, len(rows), "answers")
