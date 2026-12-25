"""Wires the app's building blocks together (used by the API and the terminal chat)."""

import logging
from dataclasses import dataclass

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agent.agent import build_agent
from app.agent.extraction import ExtractionDetector
from app.agent.guard import MeaningGuard
from app.agent.hybrid import build_hybrid, hybrid_recursion_limit
from app.agent.multi_agent import build_multi_agent, multi_recursion_limit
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
    model: BaseChatModel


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
    runner = build_runner(settings, checkpointer, traces, model)
    return Services(runner=runner, knowledge=knowledge, knowledge_error=error, model=model)


def build_graph(settings: Settings, model: BaseChatModel, checkpointer: BaseCheckpointSaver):
    """The agent architecture selected by AGENT_MODE."""
    if settings.agent_mode == "simple":
        return build_agent(model, settings, checkpointer), recursion_limit(settings)
    if settings.agent_mode == "hybrid":
        return build_hybrid(model, settings, checkpointer), hybrid_recursion_limit(settings)
    if settings.agent_mode == "multi":
        return build_multi_agent(model, settings, checkpointer), multi_recursion_limit(settings)
    from app.agent.router import IntentRouter  # Version 8.5: own intent router (only for the workflow)

    router = IntentRouter.from_settings(settings, get_embeddings(settings)) if settings.intent_router != "llm" else None
    if router is not None and settings.router_learning:  # Version 8.6: live app only (evaluations switch it off)
        from app.agent.router_learning import LearningStore, Recorder, register_live

        router.recorder = Recorder(LearningStore(settings.router_model_path.parent), settings.router_learn_teacher_auto)
        register_live(router)
    return build_workflow(model, settings, checkpointer, router=router), recursion_limit(settings)


def build_runner(settings: Settings, checkpointer: BaseCheckpointSaver, traces: TraceStore,
                 model: BaseChatModel) -> AgentRunner:
    graph, limit = build_graph(settings, model, checkpointer)
    # Version 9.2: the output guard also compares the meaning (paraphrased or translated system prompt)
    # Version 9.5: and is stricter when the guest asked for the instructions
    guard = None
    if settings.output_guard_meaning:
        embeddings = get_embeddings(settings)
        guard = MeaningGuard(embeddings, ExtractionDetector.from_settings(settings, embeddings))
    return AgentRunner(graph, traces, settings.llm_model, settings.agent_timeout_seconds, limit, guard)
