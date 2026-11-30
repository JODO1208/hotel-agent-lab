"""Health check: is the database ready, is Ollama reachable, are the configured models installed?"""

import sqlite3

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_db
from app.config import Settings, get_settings
from app.db.connection import is_initialized

router = APIRouter(tags=["health"])


class ModelStatus(BaseModel):
    provider: str
    name: str
    installed: bool | None  # None = could not be checked


class HealthResponse(BaseModel):
    status: str  # ok | degraded
    database: bool
    ollama_reachable: bool
    llm: ModelStatus
    embedding: ModelStatus


async def _ollama_models(base_url: str) -> set[str] | None:
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{base_url}/api/tags")
            resp.raise_for_status()
            return {m["name"].lower() for m in resp.json().get("models", [])}
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def _installed(models: set[str] | None, provider: str, name: str) -> bool | None:
    if provider != "ollama" or models is None:
        return None
    name = name.lower()
    return name in models or f"{name}:latest" in models


@router.get("/health", response_model=HealthResponse)
async def health(
    settings: Settings = Depends(get_settings), conn: sqlite3.Connection = Depends(get_db)
) -> HealthResponse:
    db_ok = is_initialized(conn)
    models = await _ollama_models(settings.ollama_base_url)
    llm = ModelStatus(
        provider=settings.llm_provider,
        name=settings.llm_model,
        installed=_installed(models, settings.llm_provider, settings.llm_model),
    )
    embedding = ModelStatus(
        provider=settings.embedding_provider,
        name=settings.embedding_model,
        installed=_installed(models, settings.embedding_provider, settings.embedding_model),
    )
    ok = db_ok and models is not None and llm.installed is not False and embedding.installed is not False
    return HealthResponse(
        status="ok" if ok else "degraded",
        database=db_ok,
        ollama_reachable=models is not None,
        llm=llm,
        embedding=embedding,
    )
