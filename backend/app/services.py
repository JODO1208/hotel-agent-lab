"""Wires the app's building blocks together (used by the API and the terminal chat)."""

import logging
from dataclasses import dataclass

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agent.agent import build_agent
from app.agent.runner import AgentRunner
from app.agent.trace import TraceStore
from app.agent.workflow import build_workflow, recursion_limit
from app.config import Settings
from app.llm.providers import get_chat_model, get_embeddings
from app.rag.knowledge_base import KnowledgeBase

log = logging.getLogger("hotel_agent_lab")


@dataclass
class Services:
    runner: AgentRunner
    knowledge: KnowledgeBase
    knowledge_error: str | None


def build_knowledge_base(settings: Settings, embeddings: Embeddings | None = None) -> KnowledgeBase:
    return KnowledgeBase(
        docs_dir=settings.knowledge_base_dir,
        store_dir=settings.vector_store_dir,
        embeddings=embeddings or get_embeddings(settings),
        embedding_model=settings.embedding_model,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
        query_instruction=settings.embedding_query_instruction,
    )


def build_services(
    settings: Settings,
    checkpointer: BaseCheckpointSaver,
    traces: TraceStore,
    chat_model: BaseChatModel | None = None,
    embeddings: Embeddings | None = None,
) -> Services:
    knowledge = build_knowledge_base(settings, embeddings)
    error = None
    try:
        knowledge.ensure_index()
    except Exception as exc:  # noqa: BLE001 – the app must start even if the embedding model is down
        error = f"Knowledge base could not be indexed: {type(exc).__name__}"
        log.warning("%s (%s)", error, exc)

    model = chat_model or get_chat_model(settings)
    if settings.agent_mode == "simple":
        graph = build_agent(model, settings, checkpointer)
    else:
        graph = build_workflow(model, settings, checkpointer)
    runner = AgentRunner(graph, traces, settings.llm_model, settings.agent_timeout_seconds, recursion_limit(settings))
    return Services(runner=runner, knowledge=knowledge, knowledge_error=error)
