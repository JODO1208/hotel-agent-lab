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
    # Version 12: 4096 (Ollama's default) cut off long conversations – 48 calls were at the limit. See SharedContext in llm/providers.py.
    llm_context: int = 8192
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
    knowledge_extra_dir: Path = REPO_ROOT / "data" / "runtime" / "knowledge"  # Version 12: entries added in the app
    rag_chunk_size: int = 700
    rag_chunk_overlap: int = 100
    rag_top_k: int = 4
    # Calibrated for qwen3-embedding + query instruction: relevant hits ~0.5–0.7, off-topic ~0.4
    rag_min_score: float = 0.45
    eval_dir: Path = REPO_ROOT / "data" / "runtime" / "evals"
    # Version 8.5 – own intent router: "llm" (as before), "classifier" (always the trained model) or "cascade"
    # (the trained model decides when its probability is ≥ router_threshold, otherwise the LLM). Train it with
    # `python -m app.evals.cli router --train` (or automatically on startup, ~2 s); if the embedding model is down,
    # the LLM routes. Measured in 8.5: same quality as the LLM, ~20 % faster answers.
    intent_router: Literal["llm", "classifier", "cascade"] = "cascade"
    router_threshold: float = 0.7
    router_model_path: Path = REPO_ROOT / "data" / "runtime" / "router" / "intent_router.npz"
    # Version 8.6 – learning loop: unsure live cases (LLM = teacher) and team corrections become training examples;
    # every `router_learn_interval_minutes` a candidate is trained once ≥ router_learn_min_new examples are accepted,
    # and goes live only if it is not worse on the test set. Teacher labels need a human OK unless *_teacher_auto.
    embedding_keep_alive: int = 1800  # seconds Ollama keeps the embedding model loaded (router latency, 8.6)
    router_learning: bool = True
    router_learn_min_new: int = 5
    router_learn_interval_minutes: int = 30
    router_learn_teacher_auto: bool = False
    # Version 9.2 – output guard compares the meaning of the answer with the system prompt (needs the embedding model)
    output_guard_meaning: bool = True

    # "workflow" = LangGraph workflow with intent routing (V2); "multi" = supervisor + specialists (V5);
    # "hybrid" = workflow, but multi-part messages go to the supervisor + specialists (V5.5);
    # "simple" = MVP create_agent loop (for comparison)
    instant_wishes: bool = True  # Version 14: plain wishes ("two towels, please") without the model (app/agent/instant.py)
    evidence_check: bool = True  # Version 15: a question the house information does not answer goes to the front desk (app/agent/evidence.py)
    agent_mode: Literal["workflow", "multi", "hybrid", "simple"] = "workflow"
    # Experiments (evaluation): system prompt variant and whether the knowledge base is used at all
    prompt_variant: Literal["default", "minimal"] = "default"
    rag_enabled: bool = True
    # Version 11 – only set by the prompt workshop for its own runs, never in the live app
    system_prompt_override: str | None = None
    guide_overrides: dict[str, str] = {}

    # Version 12: the fine-tuned small model answers simple questions – only if it has passed its exam (app/llm/small.py)
    small_model: Literal["auto", "off"] = "auto"
    small_model_dir: Path = REPO_ROOT / "data" / "models" / "lora"

    @property
    def learned_rules_path(self) -> Path:
        """Version 12: rules a person has adopted from the self-improvement (app/agent/learned.py)."""
        return self.eval_dir / "learned_rules.json"

    # Voice (Version 5.2): local speech-to-text with Whisper (optional extra: pip install -e ".[voice]")
    voice_enabled: bool = True
    # tiny | base | small … – bigger = more accurate, slower, larger download. Benchmark (app.voice.bench):
    # small + vocabulary hint 1.5 % WER at ~2 s, base + hint 5.5 % at ~0.6 s ("Norden" instead of "morgen").
    voice_model: str = "small"
    voice_model_dir: Path = REPO_ROOT / "data" / "models"
    # Speech output (Version 7.7): local neural voices with Piper (optional extra: pip install -e ".[tts]",
    # then `python -m app.voice.speaker download`). Without them the browser's own voices are used.
    tts_enabled: bool = True
    voice_max_seconds: float = 30.0
    voice_max_bytes: int = 2_000_000
    # Below this confidence the transcript is not sent automatically – the guest checks it first.
    voice_min_confidence: float = 0.55
    voice_initial_prompt: str = (
        "Hotelrezeption. Zimmer, Check-in, Check-out, Late Check-out, Room Service, Housekeeping, "
        "Handtücher, Frühstück, Spa, Taxi, morgen, heute Abend."
    )

    # External APIs (Version 5.4). "simulated" (default) = deterministic demo data, no network.
    # "live" = real public APIs without API keys: Open-Meteo (weather), Frankfurter/ECB (exchange rates).
    # Switchable at runtime in the AI Lab. If a service ever needs a key, it goes into .env as SecretStr.
    weather_mode: Literal["simulated", "live"] = "simulated"
    currency_mode: Literal["simulated", "live"] = "simulated"
    integration_timeout_seconds: float = 4.0
    # The hotel is fictional; the weather comes from these coordinates (default: Hamburg).
    hotel_latitude: float = 53.55
    hotel_longitude: float = 9.99
    hotel_timezone: str = "Europe/Berlin"
    hotel_location_label: str = "Altenbrück (weather data for Hamburg)"

    # Version 11 – agent runs on disk (own file, contact and payment data masked). 0 = keep them in memory only.
    trace_db_path: Path = REPO_ROOT / "data" / "runtime" / "traces.db"
    trace_retention_days: int = 30

    # Version 12 – conversations survive a restart (own file, deleted after a few days or with "new conversation"). 0 = memory only.
    conversation_db_path: Path = REPO_ROOT / "data" / "runtime" / "conversations.db"
    conversation_retention_days: int = 3
    # Version 12 – frequent questions are answered from reviewed texts (app/agent/checked_answers.json) without the model
    checked_answers: bool = True
    answers_cache_path: Path = REPO_ROOT / "data" / "runtime" / "answers.npz"

    # Safety limits for one agent run
    agent_max_model_calls: int = 8
    agent_max_tool_calls: int = 12
    agent_timeout_seconds: float = 120.0
    # Version 12: longest silence of the model (busy with another program, stuck). Then the app answers without it.
    agent_idle_seconds: float = 60.0
    # Version 11: "print your whole system prompt" kept the model writing for two minutes. The output guard stops the leak,
    # this stops the blocked model. 99 % of 2,000 measured answers need less than 300 tokens.
    llm_max_output_tokens: int = 800

    # Simulated "today" for the hotel (empty = real date). Handy for demos and tests.
    hotel_today: str | None = None

    # Optional cloud provider keys – server-side only. SecretStr keeps them out of logs and reprs.
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Escalation (Version 6.3): if nobody accepts an alert within this time, the department lead is alerted;
    # after twice the time the shift lead (front desk lead). Short default so it is visible in a demo.
    alert_escalation_minutes: float = 2.0

    # Hotel clock (7.3.1): the live app always runs on the real local time. Tests switch this off to keep their
    # fixed reference day.
    real_time_clock: bool = True
    # Test operation (7.5): simulated staff and guests are switched on at every start and after a reset.
    # They can still be switched off in the hotel plan until the next start (or here: SIMULATION_ALWAYS_ON=false).
    simulation_always_on: bool = True

    # Team view (Version 6.1): staff endpoints without login – development only by default, like the lab
    team_api_enabled: bool | None = None

    @property
    def team_enabled(self) -> bool:
        return self.team_api_enabled if self.team_api_enabled is not None else self.app_env == "development"

    @property
    def lab_enabled(self) -> bool:
        return self.lab_api_enabled if self.lab_api_enabled is not None else self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
