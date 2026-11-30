"""FastAPI entry point.

Run:  uvicorn app.main:app --reload --port 8010   (from the backend/ folder)
Docs: http://localhost:8010/docs
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.agent import build_agent
from app.agent.runner import AgentRunner
from app.agent.trace import TraceStore
from app.api import chat, demo, health, hotel
from app.config import Settings, get_settings
from app.db.connection import connect, is_initialized
from app.db.seed import build_database
from app.llm.providers import get_chat_model

log = logging.getLogger("hotel_agent_lab")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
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
                return
        finally:
            conn.close()
    log.info("Creating demo database at %s", path)
    build_database(path)


def create_app(settings: Settings | None = None, chat_model: BaseChatModel | None = None) -> FastAPI:
    """`chat_model` can be injected (tests use a fake model instead of Ollama)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_database(settings)
        # Short-term memory: conversation state per session (thread_id), kept in RAM.
        app.state.checkpointer = InMemorySaver()
        app.state.traces = TraceStore()
        agent = build_agent(chat_model or get_chat_model(settings), settings, app.state.checkpointer)
        app.state.runner = AgentRunner(agent, app.state.traces, settings.llm_model, settings.agent_timeout_seconds)
        yield

    production = settings.app_env == "production"
    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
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
        allow_methods=["GET", "POST", "DELETE"],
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
    if settings.lab_enabled:
        app.include_router(hotel.lab_router, prefix="/api")
        app.include_router(chat.lab_router, prefix="/api")
        app.include_router(demo.lab_router, prefix="/api")
    return app


app = create_app()
