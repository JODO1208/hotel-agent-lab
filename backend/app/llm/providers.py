"""Model providers.

The rest of the app only knows LangChain's `BaseChatModel` interface. Switching
from a local Ollama model to a cloud model later means adding a branch here –
the agent, tools and API stay untouched.
"""

import asyncio
import logging
import time
from functools import cache

import httpx
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from pydantic import PrivateAttr

from app.agent.patience import is_transient
from app.config import Settings

log = logging.getLogger("hotel_agent_lab.llm")
RETRY_PAUSES = (0.7, 2.5)  # seconds before the second and the third attempt


MAX_ADOPTED_CONTEXT = 16_384


class UnsupportedProviderError(ValueError):
    pass


class SharedContext:
    """The context size to ask for (Version 12). Ollama loads a model anew whenever a call wants another size than the one in memory: 2–5 s, and
    the prompt cache is gone. On a computer where several programs use the same model they push each other out with every call (367 times
    in two weeks on the development machine). So: use the size that is loaded already if it is large enough for us, otherwise our own."""

    CHECK_EVERY = 2.0

    def __init__(self, base_url: str, model: str, ours: int):
        self.url, self.model, self.ours, self.size, self._checked = f"{base_url}/api/ps", model, ours, ours, -60.0

    async def refresh(self) -> int:
        if time.monotonic() - self._checked >= self.CHECK_EVERY:
            self._checked = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=1.0) as client:
                    loaded = (await client.get(self.url)).json().get("models", [])
                self.size = self.choose([m.get("context_length") or 0 for m in loaded if m.get("name", "").lower() == self.model.lower()])
            except Exception as exc:  # noqa: BLE001 – only an optimisation
                log.debug("Loaded models unknown: %s", exc)
        return self.size

    def choose(self, loaded: list[int]) -> int:
        fitting = [n for n in loaded if self.ours <= n <= MAX_ADOPTED_CONTEXT]
        return max(fitting) if fitting else self.ours


@cache
def shared_context(base_url: str, model: str, ours: int) -> SharedContext:
    return SharedContext(base_url, model, ours)


@cache
def patient_ollama():
    """ChatOllama that tries again when a call fails before the first word (Version 12): the model is just being loaded for
    another program, or the connection did not survive the Mac's sleep. Sitting inside the model class, the rule holds for every
    caller – agent, specialists, judge, reports. Once words have been written there is no second try here: the runner continues
    from the last checkpoint instead."""
    from langchain_ollama import ChatOllama

    class PatientChatOllama(ChatOllama):
        _shared: SharedContext | None = PrivateAttr(default=None)

        def _chat_params(self, messages, stop=None, **kwargs):
            params = super()._chat_params(messages, stop, **kwargs)
            if self._shared is not None:
                params["options"] = {**params["options"], "num_ctx": self._shared.size}
            return params

        async def _astream(self, *args, **kwargs):
            if self._shared is not None:
                await self._shared.refresh()
            for pause in (*RETRY_PAUSES, None):
                started = False
                try:
                    async for chunk in super()._astream(*args, **kwargs):
                        started = True
                        yield chunk
                    return
                except Exception as exc:  # noqa: BLE001 – everything that is not transient is raised again
                    if started or pause is None or not is_transient(exc):
                        raise
                    log.warning("Model call failed (%s) – trying again in %.1f s", type(exc).__name__, pause)
                    await asyncio.sleep(pause)

        async def _agenerate(self, *args, **kwargs):
            if self._shared is not None:
                await self._shared.refresh()
            for pause in (*RETRY_PAUSES, None):
                try:
                    return await super()._agenerate(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    if pause is None or not is_transient(exc):
                        raise
                    log.warning("Model call failed (%s) – trying again in %.1f s", type(exc).__name__, pause)
                    await asyncio.sleep(pause)

    return PatientChatOllama


def get_chat_model(settings: Settings) -> BaseChatModel:
    if settings.llm_provider == "ollama":
        model = patient_ollama()(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            reasoning=settings.llm_reasoning,
            num_predict=settings.llm_max_output_tokens,
        )
        model._shared = shared_context(settings.ollama_base_url, settings.llm_model, settings.llm_context)
        return model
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


class WarmUp:
    """Loads the model and reads the system prompt while the guest is still typing (Version 12). The first answer after a break took
    23 s instead of 5 s – the model had to come from the disk first."""

    EVERY = 120.0  # seconds; a loaded model stays in memory for five minutes after its last use

    def __init__(self, model: BaseChatModel, prompt):
        self.model, self.prompt = model, prompt  # prompt: () → system prompt as the agent uses it
        self._last, self._task = -self.EVERY, None

    def start(self) -> bool:
        if (self._task is not None and not self._task.done()) or time.monotonic() - self._last < self.EVERY:
            return False
        self._last = time.monotonic()
        self._task = asyncio.create_task(self._run())
        return True

    async def _run(self) -> None:
        try:
            await self.model.ainvoke([("system", self.prompt()), ("human", "Hallo")], options={"num_predict": 1})
        except Exception as exc:  # noqa: BLE001 – the guest's question will tell whether it really does not work
            log.info("Warm-up failed: %s", type(exc).__name__)
