"""Speech-to-text benchmark: word error rate (WER) and latency per Whisper model and setting.

    python -m app.voice.bench                      # base, with and without the hotel vocabulary hint
    python -m app.voice.bench --models base,small

The audio is synthesised with macOS `say` (local, no cloud), so the benchmark is reproducible but
*clean*: real guests speak with accents, background noise and hesitations. Treat the numbers as an
optimistic lower bound for the error rate. On other systems the benchmark is skipped.

Learning note: WER counts word substitutions, deletions and insertions against a reference text.
For an agent the *type* of error matters more than the rate: "Norden" instead of "morgen" changes
the meaning of a request, a missing comma does not.
"""

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from app.config import get_settings
from app.voice.transcriber import WhisperTranscriber, decode_audio, word_error_rate

CASES = Path(__file__).with_name("voice_cases.json")


def synthesise(text: str, voice: str, out: Path) -> bytes:
    subprocess.run(["say", "-v", voice, "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@16000", text],
                   check=True, capture_output=True)
    return out.read_bytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default="base")
    parser.add_argument("--out", type=Path, help="write the full results as JSON")
    args = parser.parse_args()
    if shutil.which("say") is None:
        raise SystemExit("This benchmark needs macOS `say` to synthesise speech.")
    if not WhisperTranscriber.available():
        raise SystemExit('Install the voice extra first: pip install -e ".[voice]"')

    settings = get_settings()
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        audio = {c["id"]: decode_audio(synthesise(c["text"], c["voice"], Path(tmp) / f"{c['id']}.wav"), 60)
                 for c in cases}

    results = []
    for model in args.models.split(","):
        for hint in (False, True):
            t = WhisperTranscriber(model, settings.voice_model_dir, settings.voice_initial_prompt if hint else None)
            t0 = time.perf_counter()
            t.transcribe(audio[cases[0]["id"]])  # warm-up: loads the model
            load_s = time.perf_counter() - t0
            rows = []
            for c in cases:
                r = t.transcribe(audio[c["id"]])
                wer = word_error_rate(c["text"], r.text)
                rows.append({"id": c["id"], "wer": round(wer, 3), "text": r.text, "confidence": r.confidence,
                             "ms": r.transcribe_ms, "critical": [w for w in c.get("key_words", [])
                                                                 if w.lower() not in r.text.lower()]})
            mean_wer = sum(r["wer"] for r in rows) / len(rows)
            exact = sum(r["wer"] == 0 for r in rows)
            missed = sum(bool(r["critical"]) for r in rows)
            ms = sorted(r["ms"] for r in rows)
            label = f"{model}{' + hint' if hint else ''}"
            print(f"\n{label}: WER {mean_wer:.1%} · exact {exact}/{len(rows)} · key word missed in {missed} · "
                  f"p50 {ms[len(ms) // 2] / 1000:.2f}s · load {load_s:.1f}s")
            for r in rows:
                if r["wer"] > 0:
                    print(f"  {r['id']:<14} WER {r['wer']:.0%} conf {r['confidence']:.2f}  {r['text']}"
                          + (f"   <- missing: {', '.join(r['critical'])}" if r["critical"] else ""))
            results.append({"model": model, "hint": hint, "mean_wer": mean_wer, "exact": exact,
                            "key_word_misses": missed, "p50_ms": ms[len(ms) // 2], "rows": rows})
    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
