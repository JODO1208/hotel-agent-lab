"""Central configuration, loaded from environment variables and the repo-level `.env`.

Learning note: pydantic-settings validates config at startup. A typo in `.env`
fails fast with a clear error instead of surfacing deep inside the agent later.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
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
    # production: no interactive API docs, no lab endpoints unless explicitly enabled
    app_env: Literal["development", "production"] = "development"
    # Lab endpoints expose traces and all (fictional) guest data. They have no authentication yet,
    # so they are only meant for local use.
    lab_api_enabled: bool | None = None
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

    # Qwen3-Embedding is asymmetric: queries get an instruction prefix, documents don't.
    embedding_query_instruction: str = (
        "Instruct: Given a hotel guest's question, retrieve hotel information passages that answer it\nQuery: "
    )

    # RAG
    knowledge_base_dir: Path = REPO_ROOT / "data" / "knowledge_base"
    vector_store_dir: Path = REPO_ROOT / "data" / "vectorstore"
    rag_chunk_size: int = 700
    rag_chunk_overlap: int = 100
    rag_top_k: int = 4
    # Calibrated for qwen3-embedding + query instruction: relevant hits ~0.5–0.7, off-topic ~0.4
    rag_min_score: float = 0.45
    eval_dir: Path = REPO_ROOT / "data" / "runtime" / "evals"

    # "workflow" = LangGraph workflow with intent routing (V2); "multi" = supervisor + specialists (V5);
    # "simple" = MVP create_agent loop (for comparison)
    agent_mode: Literal["workflow", "multi", "simple"] = "workflow"
    # Experiments (evaluation): system prompt variant and whether the knowledge base is used at all
    prompt_variant: Literal["default", "minimal"] = "default"
    rag_enabled: bool = True

    # Safety limits for one agent run
    agent_max_model_calls: int = 8
    agent_max_tool_calls: int = 12
    agent_timeout_seconds: float = 120.0

    # Simulated "today" for the hotel (empty = real date). Handy for demos and tests.
    hotel_today: str | None = None

    # Optional cloud provider keys – server-side only. SecretStr keeps them out of logs and reprs.
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def lab_enabled(self) -> bool:
        return self.lab_api_enabled if self.lab_api_enabled is not None else self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
