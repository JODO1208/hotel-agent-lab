"""Speech-to-text (STT) for the voice receptionist – runs locally with Whisper.

Learning notes
- A voice agent is a *pipeline*: speech-to-text -> the same agent as for text -> text-to-speech.
  The agent itself does not change; only the input and the output channel do.
- Whisper (OpenAI's open speech model) runs here via `faster-whisper` (CTranslate2, int8) on the CPU.
  Audio never leaves the machine – unlike browser speech recognition, which in Chrome sends the
  recording to a cloud service.
- Whisper returns a log-probability per segment. exp(avg_logprob) is a rough *confidence*: low values
  mean "I am guessing". The app uses it to ask the guest to check the text before it is sent.
- `initial_prompt` gives Whisper domain vocabulary ("Check-out", "Room Service" …). It is a hint, not
  an instruction: it nudges the decoder towards words that are likely in a hotel.

The heavy dependency (`faster-whisper`) is optional: `pip install -e ".[voice]"`. Without it, the
voice endpoints report "not available" and the rest of the app works unchanged.
"""

import math
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

SAMPLE_RATE = 16_000  # Whisper expects 16 kHz mono float32


class AudioError(ValueError):
    """The upload is not decodable audio (or too long)."""


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None
    language_probability: float
    confidence: float  # exp(mean avg_logprob), 0..1
    no_speech_probability: float
    audio_seconds: float
    decode_ms: float
    transcribe_ms: float
    model: str

    def as_dict(self) -> dict:
        return asdict(self)


class Transcriber(Protocol):
    model_name: str

    @property
    def loaded(self) -> bool: ...

    def transcribe(self, audio: np.ndarray) -> "Transcription": ...


def decode_audio(data: bytes, max_seconds: float) -> np.ndarray:
    """Decode any container the browser records (WebM/Opus, Ogg, MP4/AAC, WAV) to 16 kHz mono float32.

    PyAV ships its own FFmpeg libraries, so no system FFmpeg is needed. We decode ourselves (instead of
    letting faster-whisper do it) to enforce the length limit while decoding – a tiny upload can still
    expand to a very long recording.
    """
    try:
        import av
    except ImportError as exc:  # pragma: no cover - depends on the optional extra
        raise AudioError("Audio decoding is not installed (pip install -e '.[voice]').") from exc
    import io

    max_samples = int(max_seconds * SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    total = 0
    try:
        with av.open(io.BytesIO(data), mode="r") as container:
            if not container.streams.audio:
                raise AudioError("The file contains no audio track.")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    pcm = out.to_ndarray().reshape(-1)
                    chunks.append(pcm)
                    total += pcm.size
                    if total > max_samples:
                        raise AudioError(f"The recording is longer than {max_seconds:.0f} seconds.")
            for out in resampler.resample(None):
                chunks.append(out.to_ndarray().reshape(-1))
    except AudioError:
        raise
    except Exception as exc:  # av.error.* – corrupt or unsupported data
        raise AudioError("The audio could not be decoded.") from exc
    if not chunks:
        raise AudioError("The recording is empty.")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


class WhisperTranscriber:
    """Loads the Whisper model lazily (first request) and transcribes one recording at a time."""

    def __init__(self, model_name: str, model_dir: Path, initial_prompt: str | None = None,
                 beam_size: int = 5, cpu_threads: int = 4):
        self.model_name = model_name
        self._model_dir = model_dir
        self._prompt = initial_prompt or None
        self._beam = beam_size
        self._threads = cpu_threads
        self._model = None
        self._lock = threading.Lock()  # the model is not meant for parallel use; also guards loading

    @staticmethod
    def available() -> bool:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False
        return True

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model_dir.mkdir(parents=True, exist_ok=True)
            # First use downloads the model (small ≈ 480 MB, base ≈ 150 MB) from Hugging Face into data/models/.
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                       cpu_threads=self._threads, download_root=str(self._model_dir))
        return self._model

    def transcribe(self, audio: np.ndarray) -> Transcription:
        with self._lock:
            model = self._load()
            t0 = time.perf_counter()
            # vad_filter cuts silence (Silero VAD) – fewer "hallucinated" words on quiet audio.
            segments, info = model.transcribe(audio, beam_size=self._beam, vad_filter=True,
                                              initial_prompt=self._prompt, condition_on_previous_text=False)
            segments = list(segments)  # the generator does the actual work
            elapsed = (time.perf_counter() - t0) * 1000
        text = " ".join(s.text.strip() for s in segments).strip()
        if segments:
            logprob = sum(s.avg_logprob for s in segments) / len(segments)
            no_speech = max(s.no_speech_prob for s in segments)
        else:
            logprob, no_speech = -math.inf, 1.0
        return Transcription(
            text=text, language=info.language, language_probability=round(info.language_probability, 3),
            confidence=round(math.exp(logprob), 3) if segments else 0.0,
            no_speech_probability=round(no_speech, 3), audio_seconds=round(len(audio) / SAMPLE_RATE, 2),
            decode_ms=0.0, transcribe_ms=round(elapsed, 1), model=self.model_name,
        )


def word_error_rate(reference: str, hypothesis: str) -> float:
    """WER = (substitutions + deletions + insertions) / words in the reference – the standard STT metric.

    Both texts are normalised (lower case, punctuation removed) so "Check-out" and "Checkout," compare
    word by word rather than character by character.
    """
    ref, hyp = _normalise(reference), _normalise(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))  # Levenshtein distance over words, one row at a time
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1] / len(ref)


def _normalise(text: str) -> list[str]:
    import re

    text = text.lower().replace("-", "")
    return re.findall(r"[\wäöüß]+", text)
