"""FastAPI entry point.

Run:  uvicorn app.main:app --reload --port 8010   (from the backend/ folder)
Docs: http://localhost:8010/docs
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, hotel
from app.config import Settings, get_settings
from app.db.connection import connect, is_initialized
from app.db.seed import build_database

log = logging.getLogger("hotel_agent_lab")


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


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        ensure_database(settings)
        yield

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(hotel.router, prefix="/api")
    return app


app = create_app()
