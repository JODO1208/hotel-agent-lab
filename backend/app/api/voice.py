"""Voice endpoints (Version 5.2).

GET  /api/voice/status      – can the guest UI offer the microphone? Which languages can be read aloud?
POST /api/voice/transcribe  – raw audio body (the browser's MediaRecorder output) -> text
POST /api/voice/speak       – text -> WAV, local neural voice (Version 7.7)

The transcript is NOT sent to the agent here. The browser shows it first and then sends it to
/api/chat like typed text (with channel="voice"). Keeping the two steps apart lets the guest
correct a misheard sentence – and the agent never acts on audio the guest has not seen as text.

Security
- The audio is processed in memory and never stored or logged.
- Size, duration and content type are limited; only a few transcriptions run at the same time
  (Whisper is CPU-heavy, so an open endpoint would be an easy denial-of-service target).
"""

import asyncio
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from pydantic import Field

from app.config import Settings
from app.voice.speaker import MAX_CHARS, Speaker, SpeechError
from app.voice.transcriber import AudioError, Transcriber, decode_audio

router = APIRouter(tags=["voice"])

ALLOWED_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/wave"}
MAX_WAITING = 2  # requests allowed to wait while one is being transcribed


class VoiceStatus(BaseModel):
    enabled: bool
    available: bool
    model: str | None = None
    loaded: bool = False
    max_seconds: float
    speech_languages: list[str] = []  # Version 7.7: languages with a local neural voice


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)  # trimmed to MAX_CHARS for the voice
    language: str = Field(pattern=r"^(de|en|fr|es|it)$")


class TranscriptionOut(BaseModel):
    text: str
    language: str | None
    confidence: float
    no_speech_probability: float
    audio_seconds: float
    decode_ms: float
    transcribe_ms: float
    model: str
    needs_review: bool  # True -> the UI puts the text into the input field instead of sending it
    review_reason: str | None = None


def _transcriber(request: Request) -> Transcriber | None:
    return request.app.state.transcriber


@router.get("/voice/status", response_model=VoiceStatus)
def voice_status(request: Request):
    settings: Settings = request.app.state.settings
    t = _transcriber(request)
    return VoiceStatus(enabled=settings.voice_enabled, available=t is not None,
                       model=t.model_name if t else None, loaded=bool(t and t.loaded),
                       max_seconds=settings.voice_max_seconds,
                       speech_languages=_speaker(request).languages() if _speaker(request) else [])


def _speaker(request: Request) -> Speaker | None:
    return getattr(request.app.state, "speaker", None)


@router.post("/voice/speak")
async def speak(request: Request, body: SpeakIn):
    """Read an answer aloud with a local neural voice (Piper). Nothing is stored; at most two at a time."""
    from fastapi.responses import Response

    speaker = _speaker(request)
    if speaker is None or body.language not in speaker.languages():
        raise HTTPException(status_code=503, detail="No voice for this language on this server.")
    state = request.app.state
    if state.speak_pending > MAX_WAITING:
        raise HTTPException(status_code=429, detail="Speech output is busy.")
    state.speak_pending += 1
    try:
        audio = await asyncio.to_thread(speaker.synthesize, body.text[:MAX_CHARS], body.language)
    except SpeechError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    finally:
        state.speak_pending -= 1
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


async def _read_limited(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="The recording is too large.")
    body = bytearray()
    async for chunk in request.stream():  # do not trust Content-Length alone
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(status_code=413, detail="The recording is too large.")
    return bytes(body)


@router.post("/voice/transcribe", response_model=TranscriptionOut)
async def transcribe(request: Request):
    settings: Settings = request.app.state.settings
    t = _transcriber(request)
    if not settings.voice_enabled or t is None:
        raise HTTPException(status_code=503, detail="Voice input is not available on this server.")
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported audio format.")

    state = request.app.state
    if state.voice_pending > MAX_WAITING:
        raise HTTPException(status_code=429, detail="Voice input is busy. Please try again in a moment.")
    state.voice_pending += 1
    try:
        data = await _read_limited(request, settings.voice_max_bytes)
        if not data:
            raise HTTPException(status_code=400, detail="The recording is empty.")
        t0 = time.perf_counter()
        try:
            audio = await asyncio.to_thread(decode_audio, data, settings.voice_max_seconds)
        except AudioError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        decode_ms = round((time.perf_counter() - t0) * 1000, 1)
        result = await asyncio.to_thread(t.transcribe, audio)
    finally:
        state.voice_pending -= 1

    reason = None
    if not result.text:
        reason = "no_speech"
    elif result.no_speech_probability > 0.6:
        reason = "maybe_no_speech"
    elif result.confidence < settings.voice_min_confidence:
        reason = "low_confidence"
    return TranscriptionOut(**{**result.as_dict(), "decode_ms": decode_ms},
                            needs_review=reason is not None, review_reason=reason)
