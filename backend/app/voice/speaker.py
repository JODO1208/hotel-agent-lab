"""Text-to-speech for the voice receptionist (Version 7.7): local neural voices with Piper.

    python -m app.voice.speaker download        # fetch the configured voices into data/models/piper (~470 MB)
    python -m app.voice.speaker say de "Guten Tag!" > hallo.wav

Learning notes
- Like speech-to-text (Whisper), speech output runs entirely on this computer: no cloud service, no API key,
  the guest's answer never leaves the machine. Piper uses small neural voices (ONNX, ~60–120 MB each) and needs
  well under a second per sentence on a laptop.
- Before 7.7 the browser read the answers with the operating system's voices – on a Mac without the (separately
  downloadable) premium voices those sound robotic, and the code could even pick novelty voices. A server-side
  voice sounds the same in every browser.
- Licensing: piper-tts is GPL-3.0, this project is MIT. Piper is therefore an OPTIONAL extra that is started as a
  separate program (`python -m piper`, text via stdin, WAV via stdout) – it is never imported into our code.
  The voice models have their own licences (see the MODEL_CARD next to each voice after the download).
- Security: no shell, a fixed argument list, the text goes through stdin, the length is limited, and only a few
  syntheses run at the same time.
"""

import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

# One friendly female voice per guest language (Piper voice catalogue, pinned to one commit for reproducibility)
VOICES = {
    "de": "de_DE-kerstin-medium",
    "en": "en_GB-cori-high",
    "fr": "fr_FR-siwis-medium",
    "es": "es_AR-daniela-high",
    "it": "it_IT-serena-high",
}
CATALOGUE = "https://huggingface.co/rhasspy/piper-voices/resolve/b9110752e0ab85cfcf6fc4606b9a08df4c5c1c25"
MAX_CHARS = 1200
TIMEOUT_SECONDS = 30


class SpeechError(RuntimeError):
    pass


def piper_installed() -> bool:
    try:
        return subprocess.run([sys.executable, "-m", "piper", "--version"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class Speaker:
    def __init__(self, model_dir: Path, voices: dict[str, str] | None = None, length_scale: float = 1.05):
        self.model_dir = model_dir
        self.voices = voices or VOICES
        self.length_scale = length_scale  # >1 = a little slower, calmer

    def model(self, language: str) -> Path | None:
        name = self.voices.get(language)
        if not name:
            return None
        path = self.model_dir / f"{name}.onnx"
        return path if path.exists() and path.with_suffix(".onnx.json").exists() else None

    def languages(self) -> list[str]:
        return [lang for lang in self.voices if self.model(lang)]

    def synthesize(self, text: str, language: str) -> bytes:
        """Text -> WAV bytes. Raises SpeechError if the voice is missing or Piper fails."""
        model = self.model(language)
        if model is None:
            raise SpeechError(f"No voice installed for '{language}'.")
        text = " ".join(text.split())[:MAX_CHARS]
        if not text:
            raise SpeechError("Nothing to say.")
        try:
            done = subprocess.run(
                [sys.executable, "-m", "piper", "-m", str(model), "-f", "-", "--length-scale", str(self.length_scale)],
                input=text.encode("utf-8"), capture_output=True, timeout=TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired as exc:
            raise SpeechError("Speech synthesis took too long.") from exc
        if done.returncode != 0 or not done.stdout.startswith(b"RIFF"):
            raise SpeechError("Speech synthesis failed.")
        return done.stdout


# --- Download (developer command) -------------------------------------------------------------------------

def _files(catalogue: dict, voice: str) -> dict[str, dict]:
    entry = catalogue.get(voice)
    if entry is None:
        raise SystemExit(f"Unknown voice {voice}")
    return {path: meta for path, meta in entry["files"].items()
            if path.endswith((".onnx", ".onnx.json")) or path.endswith("MODEL_CARD")}


def download(model_dir: Path, voices: dict[str, str] | None = None) -> None:
    """Fetch the voices from the pinned Piper catalogue and verify every file's MD5 from the catalogue."""
    model_dir.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"{CATALOGUE}/voices.json", timeout=30) as r:  # noqa: S310 – fixed https URL
        catalogue = json.load(r)
    for lang, voice in (voices or VOICES).items():
        for path, meta in _files(catalogue, voice).items():
            name = Path(path).name if not path.endswith("MODEL_CARD") else f"{voice}.MODEL_CARD.txt"
            target = model_dir / name
            if target.exists() and hashlib.md5(target.read_bytes()).hexdigest() == meta["md5_digest"]:  # noqa: S324
                continue
            print(f"{lang}: {path} ({meta['size_bytes'] / 1e6:.0f} MB)")
            tmp = target.with_suffix(target.suffix + ".part")
            with urllib.request.urlopen(f"{CATALOGUE}/{path}", timeout=120) as r, tmp.open("wb") as f:  # noqa: S310
                shutil.copyfileobj(r, f)
            if hashlib.md5(tmp.read_bytes()).hexdigest() != meta["md5_digest"]:  # noqa: S324 – integrity, not security
                tmp.unlink(missing_ok=True)
                raise SystemExit(f"Checksum mismatch for {path}")
            tmp.replace(target)
    print(f"Voices in {model_dir}")


def main() -> None:
    from app.config import get_settings

    settings = get_settings()
    folder = settings.voice_model_dir / "piper"
    if len(sys.argv) >= 2 and sys.argv[1] == "download":
        download(folder)
    elif len(sys.argv) >= 4 and sys.argv[1] == "say":
        sys.stdout.buffer.write(Speaker(folder).synthesize(" ".join(sys.argv[3:]), sys.argv[2]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
