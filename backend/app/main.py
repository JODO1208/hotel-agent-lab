"""FastAPI entry point.

Run:  uvicorn app.main:app --reload --port 8010   (from the backend/ folder)
Docs: http://localhost:8010/docs
"""

import asyncio
import logging
from datetime import date
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.live_runs import RunHub
from app.agent.memory import DiskSaver
from app.agent.prompts import render_system_prompt
from app.agent.trace import TraceStore
from app.api import chat, demo, evals, health, hotel, rag, voice
from app.api import integrations as integrations_api
from app.api import feedback as feedback_api
from app.api import team as team_api
from app.api import emergency as emergency_api
from app.api import proactive as proactive_api
from app.api import guest as guest_api
from app.api import observability as observability_api
from app.config import Settings, get_settings
from app.db.connection import connect, create_schema, is_initialized
from app.db.seed import build_database
from app.evals.store import EvalStore
from app.llm.providers import WarmUp
from app.observability import PersistentTraceStore
from app.integrations.services import Integrations, build_integrations
from app.llm import small
from app.services import build_services
from app.voice.transcriber import Transcriber, WhisperTranscriber

log = logging.getLogger("hotel_agent_lab")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # API responses never need device access. (The guest page itself must allow microphone=(self).)
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def ensure_database(settings: Settings) -> None:
    """Create the demo database on first start so the app is usable immediately."""
    path = settings.database_path
    if path.exists():
        conn = connect(path)
        try:
            if is_initialized(conn):
                create_schema(conn)  # idempotent: adds tables introduced in newer versions
                return
        finally:
            conn.close()
    log.info("Creating demo database at %s", path)
    build_database(path)


def sync_clock(settings: Settings) -> None:
    """The hotel clock shows the real local time (7.3.1). The hotel date catches up by itself (hotel loop);
    a hotel that a time-lapse moved into the future stays there until it is reset."""
    conn = connect(settings.database_path)
    try:
        if settings.real_time_clock:
            from app.hotel import clock

            clock.sync_real_time(conn)
        if settings.simulation_always_on:  # test operation: staff and guests are always simulated (7.5)
            from app.hotel import guest_sim, staff_sim

            staff_sim.set_enabled(conn, True)
            guest_sim.set_enabled(conn, True)
    finally:
        conn.close()


async def _hotel_loop(settings: Settings) -> None:
    """The hotel's heartbeat (Version 7.1, replaces the 6.3 escalation loop): runs what the hotel clock says is
    due – new day, check-out, check-in –, escalates unanswered alerts and moves the simulated staff.
    The sync DB work runs in a thread; the loop waits 0.5–15 s depending on the clock speed."""
    from app.hotel.staff_sim import hotel_tick

    def run() -> float:
        conn = connect(settings.database_path)
        try:
            return hotel_tick(conn, settings.alert_escalation_minutes, detect_pause=settings.real_time_clock)
        finally:
            conn.close()

    def wake_market() -> None:
        """Version 12: a hotel from an earlier version has only a handful of bookings ahead. Without waiting for midnight, guests start to book."""
        from app.hotel import clock, demand, simulation

        conn = connect(settings.database_path)
        try:
            today = clock.now(conn).date()
            if demand.nearly_empty(conn, today):
                log.info("The market wakes up: %d new bookings", len(simulation.start_day(conn, today)))
        finally:
            conn.close()

    if settings.real_time_clock:
        try:
            await asyncio.to_thread(wake_market)
        except Exception as exc:  # noqa: BLE001
            log.warning("No bookings from the market: %s", exc)
    while True:
        try:
            delay = await asyncio.to_thread(run)
        except Exception as exc:  # noqa: BLE001 – the loop must survive a single failure
            log.warning("Hotel loop failed: %s", exc)
            delay = 5.0
        await asyncio.sleep(delay)


def _finish_plans(settings: Settings) -> None:
    """Version 12: a big order that a power failure cut in half is taken back."""
    from app.hotel import big_plan

    conn = connect(settings.database_path)
    try:
        if n := big_plan.recover(conn):
            log.warning("%d unfinished plan(s) taken back", n)
    finally:
        conn.close()


async def _guest_loop(app: FastAPI, settings: Settings) -> None:
    """Simulated guests (Version 7.2): generate the messages due on the hotel clock and run them – one at a
    time – through the real agent, then grade the result against the scenario's ground truth."""
    from app.api.chat import build_context
    from app.hotel import clock, emergency, guest_sim, handover, proactive
    from app.hotel import repository as repo

    def next_proactive() -> tuple[dict, str] | None:
        conn = connect(settings.database_path)
        try:
            message = proactive.take_next(conn)
            return (message, repo.get_hotel_info(conn).name) if message else None
        finally:
            conn.close()

    def store_proactive(message_id: int, result: tuple) -> None:
        conn = connect(settings.database_path)
        try:
            proactive.finish(conn, message_id, *result)
        finally:
            conn.close()

    def next_handover() -> tuple[str, dict] | None:
        conn = connect(settings.database_path)
        try:
            slot = handover.due_slot(conn) if clock.speed(conn) == 1 else None  # not during a time-lapse
            return (slot, handover.facts(conn)) if slot else None
        finally:
            conn.close()

    def store_handover(slot: str, facts: dict, result: tuple) -> None:
        conn = connect(settings.database_path)
        try:
            handover.store(conn, slot, facts, result)
        finally:
            conn.close()

    def prepare() -> dict | None:
        conn = connect(settings.database_path)
        try:
            if clock.speed(conn) == 0 or not guest_sim.enabled(conn) or emergency.active(conn):
                return None  # paused, switched off, or a fire alarm (8.1): nobody writes to the front desk
            guest_sim.generate_due(conn)
            return guest_sim.take_next(conn)
        finally:
            conn.close()

    def store(message: dict, result: tuple) -> None:
        answer, status, trace_id, error, latency = result
        conn = connect(settings.database_path)
        try:
            guest_sim.finish(conn, message, answer, status, trace_id, latency, error)
        finally:
            conn.close()

    def recover() -> None:
        conn = connect(settings.database_path)
        try:
            guest_sim.recover(conn)
            proactive.recover(conn)
        finally:
            conn.close()

    await asyncio.to_thread(recover)
    while True:
        await asyncio.sleep(2)
        try:
            # Version 8.2: messages on the hotel's own initiative go first – short, and the occasion is now.
            # Same loop as the simulated guests, so the local model never gets two requests at once.
            if (job := await asyncio.to_thread(next_proactive)) is not None:
                message, hotel_name = job
                result = await proactive.write(app.state.chat_model, message, hotel_name)
                await asyncio.to_thread(store_proactive, message["id"], result)
                continue
            if (due := await asyncio.to_thread(next_handover)) is not None:  # Version 11: shift change
                slot, facts = due
                await asyncio.to_thread(store_handover, slot, facts, await handover.write(app.state.chat_model, facts))
                continue
            message = await asyncio.to_thread(prepare)
            if message is None:
                continue
            session = f"sim-guest-{message['id']}"
            context = build_context(app.state, settings, message["room_number"], "text", message["message"])
            result = await guest_sim.ask_agent(app.state.runner, message["message"], session, context)
            await asyncio.to_thread(store, message, result)
            await app.state.checkpointer.adelete_thread(session)  # single-turn: free the memory
        except Exception as exc:  # noqa: BLE001 – the loop must survive a single failure
            log.warning("Guest simulation failed: %s", exc)
            await asyncio.sleep(5)


async def _learning_loop(app: FastAPI, settings: Settings) -> None:
    """Version 8.6: the router's learning loop – every few minutes, retrain once enough new examples are accepted.
    Skipped while an evaluation runs (it would compete for the embedding model and change what is measured)."""
    from app.agent import router_learning, tone_learning
    from app.llm.providers import get_embeddings

    def run() -> dict:
        conn = connect(settings.database_path)
        try:
            if getattr(app.state, "tone", None) is not None:  # Version 13: clicks on "not meant that way"
                result = tone_learning.learn(settings, app.state.tone.embeddings, conn, app.state.tone)
                if result["status"] != "waiting":
                    log.info("Tone learning: %s – %s", result["status"], result["reason"])
            return router_learning.learn(settings, get_embeddings(settings), conn)
        finally:
            conn.close()

    while True:
        await asyncio.sleep(settings.router_learn_interval_minutes * 60)
        task = getattr(app.state, "eval_task", None)
        if app.state.agent_mode != "workflow" or (task is not None and not task.done()):
            continue
        try:
            result = await asyncio.to_thread(run)
            if result["status"] not in {"waiting", "nothing_new"}:
                log.info("Router learning: %s – %s", result["status"], result.get("reason"))
        except Exception as exc:  # noqa: BLE001 – the loop must survive a single failure
            log.warning("Router learning failed: %s", exc)


def _tone_listener(settings: Settings):
    """Version 12: every message of a guest in the house is checked for its tone, after the answer has gone out."""
    from functools import partial

    from app.agent.tone import ToneDetector, listen
    from app.llm.providers import get_embeddings

    detector = ToneDetector.from_settings(settings, get_embeddings(settings))
    return detector, partial(listen, detector, connect=lambda: connect(settings.database_path)) if detector else None


def _build_speaker(settings: Settings):
    """Piper is optional (GPL, separate program): without it – or without voices – the browser reads aloud."""
    from app.voice.speaker import Speaker, piper_installed

    if not settings.tts_enabled:
        return None
    speaker = Speaker(settings.voice_model_dir / "piper")
    return speaker if speaker.languages() and piper_installed() else None


def _build_transcriber(settings: Settings) -> Transcriber | None:
    """Whisper is optional: without the `voice` extra the microphone is simply not offered."""
    if not settings.voice_enabled or not WhisperTranscriber.available():
        return None
    return WhisperTranscriber(settings.voice_model, settings.voice_model_dir, settings.voice_initial_prompt)


def create_app(
    settings: Settings | None = None,
    chat_model: BaseChatModel | None = None,
    embeddings: Embeddings | None = None,
    transcriber: Transcriber | None = None,
    integrations: Integrations | None = None,
    speaker=None,
) -> FastAPI:
    """`chat_model`, `embeddings` and `transcriber` can be injected (tests use fakes instead of Ollama/Whisper)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_database(settings)
        sync_clock(settings)
        _finish_plans(settings)  # Version 12: before anybody can book
        # Short-term memory: conversation state per session (thread_id). Version 12: on disk, so a restart forgets nothing.
        keep = settings.conversation_retention_days
        app.state.checkpointer = DiskSaver(settings.conversation_db_path, keep) if keep > 0 else InMemorySaver()
        app.state.hub = RunHub()  # Version 12: answers go on when the page is closed
        app.state.traces = PersistentTraceStore(settings.trace_db_path, settings.trace_retention_days) \
            if settings.trace_retention_days > 0 else TraceStore()
        app.state.settings = settings
        # session_id -> room, see api/chat.py
        app.state.session_rooms = app.state.checkpointer.rooms() if isinstance(app.state.checkpointer, DiskSaver) else {}
        app.state.evals = EvalStore(settings.eval_dir)
        app.state.eval_task = None
        app.state.transcriber = transcriber or _build_transcriber(settings)
        app.state.voice_pending = 0
        app.state.speak_pending = 0
        app.state.speaker = speaker if speaker is not None else await asyncio.to_thread(_build_speaker, settings)
        app.state.integrations = integrations or build_integrations(settings)
        hotel_loop = asyncio.create_task(_hotel_loop(settings)) if settings.team_enabled else None
        # Building the RAG index calls the embedding model – run it off the event loop.
        services = await asyncio.to_thread(
            build_services, settings, app.state.checkpointer, app.state.traces, chat_model, embeddings
        )
        app.state.runner = services.runner
        app.state.chat_model = services.model
        if chat_model is None and settings.team_enabled:
            app.state.tone, app.state.runner.listener = await asyncio.to_thread(_tone_listener, settings)
        app.state.warm_up = WarmUp(services.model, lambda: render_system_prompt(date.today().isoformat(), "", None, None))
        app.state.agent_mode = settings.agent_mode
        app.state.knowledge = services.knowledge
        app.state.knowledge_error = services.knowledge_error
        guest_loop = asyncio.create_task(_guest_loop(app, settings)) if settings.team_enabled else None
        own_model = asyncio.create_task(small.start(settings)) if chat_model is None else None  # Version 12: takes a few seconds, nobody waits for it
        learning = settings.router_learning and settings.intent_router != "llm" and chat_model is None
        learning_loop = asyncio.create_task(_learning_loop(app, settings)) if learning else None
        try:
            yield
        finally:
            small.stop()
            for task in (hotel_loop, guest_loop, learning_loop, own_model):
                if task:
                    task.cancel()
            await app.state.hub.close()
            if isinstance(app.state.checkpointer, DiskSaver):
                app.state.checkpointer.close()

    production = settings.app_env == "production"
    app = FastAPI(
        title=settings.app_name,
        version="0.39.0",
        lifespan=lifespan,
        # Interactive docs reveal the whole API surface – development only.
        docs_url=None if production else "/docs",
        redoc_url=None,
        openapi_url=None if production else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # explicit list, never "*"
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for header, value in SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        return response

    app.include_router(health.router, prefix="/api")
    app.include_router(hotel.router, prefix="/api")
    app.include_router(chat.router, prefix="/api")
    app.include_router(voice.router, prefix="/api")
    if settings.team_enabled:
        app.include_router(team_api.router, prefix="/api")
        app.include_router(emergency_api.team_router, prefix="/api")
        app.include_router(emergency_api.guest_router, prefix="/api")
        app.include_router(proactive_api.team_router, prefix="/api")
        app.include_router(proactive_api.guest_router, prefix="/api")
    if settings.lab_enabled:
        app.include_router(hotel.lab_router, prefix="/api")
        app.include_router(chat.lab_router, prefix="/api")
        app.include_router(guest_api.lab_router, prefix="/api")
        app.include_router(demo.lab_router, prefix="/api")
        app.include_router(rag.lab_router, prefix="/api")
        app.include_router(evals.lab_router, prefix="/api")
        app.include_router(feedback_api.lab_router, prefix="/api")
        app.include_router(integrations_api.lab_router, prefix="/api")
        app.include_router(observability_api.lab_router, prefix="/api")
    return app


app = create_app()
