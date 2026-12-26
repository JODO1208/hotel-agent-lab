"""The fine-tuned small model as a tiny local service (Version 12). Runs in the TRAINING environment, started by the app (app/llm/small.py):

    data/models/lora/venv/bin/python backend/app/training/serve.py data/models/lora <port>

Only on 127.0.0.1, one request at a time, no files, no options: a text in, a text out. It ends by itself when the app is gone.
"""

import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from mlx_lm import generate, load
from mlx_lm.sample_utils import make_sampler

root, port, parent = Path(sys.argv[1]), int(sys.argv[2]), os.getppid()
model, tokenizer = load(str(root / "base"), adapter_path=str(root / "adapter"))
MAX_BODY = 20_000


def answer(messages: list[dict]) -> str:
    prompt = tokenizer.apply_chat_template(messages, add_generation_prompt=True, enable_thinking=False)
    text = generate(model, tokenizer, prompt, max_tokens=160, sampler=make_sampler(temp=0))
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {"ready": True})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_BODY:
            return self._send(413, {"error": "too large"})
        try:
            messages = json.loads(self.rfile.read(size))["messages"]
            t0 = time.perf_counter()
            self._send(200, {"answer": answer(messages), "ms": round((time.perf_counter() - t0) * 1000)})
        except (KeyError, TypeError, ValueError) as exc:
            self._send(400, {"error": type(exc).__name__})

    def log_message(self, *args):  # questions of guests do not belong into a log file
        pass


def watch() -> None:
    while os.getppid() == parent:
        time.sleep(2)
    os._exit(0)


threading.Thread(target=watch, daemon=True).start()
answer([{"role": "user", "content": "Hallo"}])  # the first call compiles the model
HTTPServer(("127.0.0.1", port), Handler).serve_forever()
