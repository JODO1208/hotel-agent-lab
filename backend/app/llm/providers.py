"""Model providers.

The rest of the app only knows LangChain's `BaseChatModel` interface. Switching
from a local Ollama model to a cloud model later means adding a branch here –
the agent, tools and API stay untouched.
"""

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.config import Settings


class UnsupportedProviderError(ValueError):
    pass


def get_chat_model(settings: Settings) -> BaseChatModel:
    if settings.llm_provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            reasoning=settings.llm_reasoning,
            num_predict=settings.llm_max_output_tokens,
        )
    raise UnsupportedProviderError(
        f"LLM provider '{settings.llm_provider}' is not supported yet (available: ollama)"
    )


def get_embeddings(settings: Settings) -> Embeddings:
    """Embedding model for RAG. Swappable like the chat model."""
    if settings.embedding_provider == "ollama":
        from langchain_ollama import OllamaEmbeddings

        # Version 8.6: the router embeds every guest message – a model Ollama unloaded after 5 idle minutes costs
        # 0.6–3 s to load again (measured live), more than the whole saving. Keep it loaded longer.
        return OllamaEmbeddings(model=settings.embedding_model, base_url=settings.ollama_base_url,
                                keep_alive=settings.embedding_keep_alive)
    raise UnsupportedProviderError(
        f"Embedding provider '{settings.embedding_provider}' is not supported yet (available: ollama)"
    )
