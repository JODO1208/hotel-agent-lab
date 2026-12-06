"""Speech output with local neural voices (Version 7.7)."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.voice.speaker import MAX_CHARS, VOICES, Speaker, SpeechError, piper_installed
from tests.fake_model import HashingEmbeddings, answer, scripted

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt "


class FakeSpeaker(Speaker):
    def __init__(self):
        super().__init__(model_dir=None)  # type: ignore[arg-type]
        self.calls: list[tuple[str, str]] = []

    def languages(self):
        return ["de", "en"]

    def synthesize(self, text, language):
        self.calls.append((text, language))
        return WAV


def _client(settings, speaker):
    app = create_app(settings, chat_model=scripted(answer("Hallo")), embeddings=HashingEmbeddings(), speaker=speaker)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_speak_endpoint_returns_wav(settings):
    fake = FakeSpeaker()
    with _client(settings, fake) as client:
        status = client.get("/api/voice/status").json()
        assert status["speech_languages"] == ["de", "en"]
        r = client.post("/api/voice/speak", json={"text": "Guten Tag! " * 300, "language": "de"})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == WAV
        assert len(fake.calls[0][0]) <= MAX_CHARS  # long answers are trimmed
        assert client.post("/api/voice/speak", json={"text": "Bonjour", "language": "fr"}).status_code == 503
        assert client.post("/api/voice/speak", json={"text": "x", "language": "xx"}).status_code == 422


def test_without_voices_the_browser_reads_aloud(settings):
    with _client(settings, None) as client:  # tts disabled in tests -> no speaker
        assert client.get("/api/voice/status").json()["speech_languages"] == []
        assert client.post("/api/voice/speak", json={"text": "Hallo", "language": "de"}).status_code == 503


def test_missing_voice_raises(tmp_path):
    speaker = Speaker(tmp_path)
    assert speaker.languages() == []
    with pytest.raises(SpeechError):
        speaker.synthesize("Hallo", "de")


def test_one_female_voice_per_guest_language():
    assert set(VOICES) == {"de", "en", "fr", "es", "it"}


@pytest.mark.skipif(not piper_installed(), reason="piper-tts (optional extra 'tts') not installed")
def test_real_voice_if_installed():
    from app.config import get_settings as real

    speaker = Speaker(real().voice_model_dir / "piper")
    if "de" not in speaker.languages():
        pytest.skip("German voice not downloaded")
    audio = speaker.synthesize("Guten Tag.", "de")
    assert audio.startswith(b"RIFF") and len(audio) > 10_000
