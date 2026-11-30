"""Central configuration, loaded from environment variables and the repo-level `.env`.

Learning note: pydantic-settings validates config at startup. A typo in `.env`
fails fast with a clear error instead of surfacing deep inside the agent later.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Hotel Agent Lab"
    database_path: Path = REPO_ROOT / "data" / "runtime" / "hotel.db"

    # Models (used from the agent step onwards; reported by /api/health already now)
    llm_provider: str = "ollama"
    llm_model: str = "qwen3:8B"
    ollama_base_url: str = "http://localhost:11434"
    llm_temperature: float = 0.2
    # qwen3 can "think" before answering. Off = faster, and no hidden reasoning to leak.
    llm_reasoning: bool = False
    embedding_provider: str = "ollama"
    embedding_model: str = "qwen3-embedding:0.6b"

    # Safety limits for one agent run
    agent_max_model_calls: int = 8
    agent_max_tool_calls: int = 12
    agent_timeout_seconds: float = 120.0

    # Simulated "today" for the hotel (empty = real date). Handy for demos and tests.
    hotel_today: str | None = None

    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
