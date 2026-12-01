"""Voice receptionist (Version 5.2): transcription endpoint, voice channel, WER metric.

Whisper itself is never loaded in tests – a fake transcriber stands in. Real audio decoding is
tested only where the optional `voice` extra (PyAV) is installed.
"""

import io
import math
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.agent.prompts import render_system_prompt
from app.config import get_settings
from app.main import create_app
from app.voice.transcriber import AudioError, Transcription, word_error_rate
from tests.conftest import sse_events
from tests.fake_model import HashingEmbeddings, answer, scripted


class FakeTranscriber:
    model_name = "fake-whisper"

    def __init__(self, text="Zwei Handtücher bitte.", confidence=0.9):
        self.text, self.confidence, self.calls = text, confidence, 0

    @property
    def loaded(self):
        return self.calls > 0

    def transcribe(self, audio):
        self.calls += 1
        return Transcription(text=self.text, language="de", language_probability=0.99, confidence=self.confidence,
                             no_speech_probability=0.01, audio_seconds=round(len(audio) / 16000, 2), decode_ms=0,
                             transcribe_ms=12.0, model=self.model_name)


def wav_bytes(seconds: float = 1.0, rate: int = 16000) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    pcm = (0.2 * np.sin(2 * math.pi * 440 * t) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes(pcm.tobytes())
    return buf.getvalue()


@pytest.fixture
def voice_client(settings):
    clients = []

    def _make(transcriber=None, **overrides):
        s = settings.model_copy(update=overrides)
        app = create_app(s, chat_model=scripted(answer("Guten Abend! Wie kann ich helfen?"), intent="smalltalk"), embeddings=HashingEmbeddings(),
                         transcriber=transcriber)
        app.dependency_overrides[get_settings] = lambda: s
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def test_status_reports_availability(voice_client):
    assert voice_client(FakeTranscriber()).get("/api/voice/status").json()["available"] is True
    off = voice_client(None, voice_enabled=False).get("/api/voice/status").json()
    assert off["enabled"] is False and off["available"] is False


def test_transcribe_without_transcriber_is_503(voice_client):
    r = voice_client(None, voice_enabled=False).post("/api/voice/transcribe", content=b"x",
                                                     headers={"Content-Type": "audio/wav"})
    assert r.status_code == 503


def test_transcribe_rejects_wrong_type_large_and_empty(voice_client):
    c = voice_client(FakeTranscriber(), voice_max_bytes=1000)
    assert c.post("/api/voice/transcribe", content=b"abc", headers={"Content-Type": "text/plain"}).status_code == 415
    assert c.post("/api/voice/transcribe", content=b"0" * 2000,
                  headers={"Content-Type": "audio/webm"}).status_code == 413
    assert c.post("/api/voice/transcribe", content=b"", headers={"Content-Type": "audio/webm"}).status_code == 400


def test_garbage_audio_is_422(voice_client):
    pytest.importorskip("av")
    r = voice_client(FakeTranscriber()).post("/api/voice/transcribe", content=b"not audio at all" * 10,
                                             headers={"Content-Type": "audio/webm"})
    assert r.status_code == 422


def test_transcribe_wav_and_review_flag(voice_client):
    pytest.importorskip("av")
    good = voice_client(FakeTranscriber()).post("/api/voice/transcribe", content=wav_bytes(1.0),
                                                headers={"Content-Type": "audio/wav"}).json()
    assert good["text"] == "Zwei Handtücher bitte." and good["needs_review"] is False
    assert good["audio_seconds"] == pytest.approx(1.0, abs=0.05)

    unsure = voice_client(FakeTranscriber(confidence=0.3)).post(
        "/api/voice/transcribe", content=wav_bytes(1.0), headers={"Content-Type": "audio/wav"}).json()
    assert unsure["needs_review"] is True and unsure["review_reason"] == "low_confidence"


def test_too_long_recording_is_rejected(voice_client):
    pytest.importorskip("av")
    from app.voice.transcriber import decode_audio

    with pytest.raises(AudioError):
        decode_audio(wav_bytes(3.0), max_seconds=2)
    r = voice_client(FakeTranscriber(), voice_max_seconds=2).post(
        "/api/voice/transcribe", content=wav_bytes(3.0), headers={"Content-Type": "audio/wav"})
    assert r.status_code == 422


def test_voice_channel_changes_prompt_only_for_voice():
    text = render_system_prompt("2026-12-01", "Tuesday", "214", None)
    voice = render_system_prompt("2026-12-01", "Tuesday", "214", None, channel="voice")
    assert "Voice channel" not in text
    assert voice.startswith(text) and "read aloud" in voice and "No Markdown" in voice


def test_voice_message_is_traced(voice_client):
    c = voice_client(FakeTranscriber())
    body = {"message": "Hallo, guten Abend!", "session_id": "voice1", "room_number": "214", "channel": "voice",
            "voice": {"model": "base", "language": "de", "confidence": 0.8, "audio_seconds": 2.1,
                      "transcribe_ms": 900, "edited": False}}
    events = sse_events(c.post("/api/chat", json=body))
    assert events[-1]["type"] == "final"
    trace = c.get("/api/traces", params={"session_id": "voice1"}).json()[0]
    assert trace["channel"] == "voice" and trace["voice"]["model"] == "base"


def test_voice_meta_is_validated(voice_client):
    c = voice_client(FakeTranscriber())
    bad = {"message": "hi", "channel": "voice",
           "voice": {"model": "<script>", "confidence": 3, "audio_seconds": 1, "transcribe_ms": 1}}
    assert c.post("/api/chat", json=bad).status_code == 422


@pytest.mark.parametrize("ref,hyp,wer", [
    ("Zwei Handtücher bitte", "zwei handtücher bitte.", 0.0),
    ("wann ist morgen der späte Check-out", "wann ist Norden der späte Checkout", 1 / 6),
    ("ein zwei drei", "", 1.0),
    ("", "", 0.0),
])
def test_word_error_rate(ref, hyp, wer):
    assert word_error_rate(ref, hyp) == pytest.approx(wer)
