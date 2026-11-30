"""Deterministic stand-ins for the LLM and the embedding model (no Ollama needed).

- ScriptedToolModel returns prepared AIMessages one after another (tool calls or
  answers). If `intent` is set, the intent classifier gets that fixed result;
  otherwise the classifier "fails" and the workflow falls back to keyword rules.
- HashingEmbeddings maps words to vector positions, so texts sharing words are
  similar. Crude, but deterministic – enough to test the RAG plumbing.
"""

import hashlib
import json
import math
import re
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.runnables import RunnableLambda

from app.agent.intents import IntentResult


class ScriptedToolModel(GenericFakeChatModel):
    intent: Any = None  # IntentResult | None

    def bind_tools(self, tools, **kwargs):  # the agent binds tools; the script already knows what to call
        return self

    def with_structured_output(self, schema, **kwargs):
        def classify(_messages):
            if self.intent is None:
                raise RuntimeError("no scripted intent")
            return self.intent

        return RunnableLambda(classify)

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        # The base fake cannot stream tool calls; emit the whole scripted message as one chunk.
        msg = self._generate(messages, stop=stop, run_manager=None, **kwargs).generations[0].message
        chunk = AIMessageChunk(
            content=msg.content,
            tool_call_chunks=[
                {"name": tc["name"], "args": json.dumps(tc["args"]), "id": tc["id"], "index": i, "type": "tool_call_chunk"}
                for i, tc in enumerate(msg.tool_calls)
            ],
            usage_metadata=msg.usage_metadata,
        )
        if run_manager and msg.content:
            run_manager.on_llm_new_token(msg.content, chunk=ChatGenerationChunk(message=chunk))
        yield ChatGenerationChunk(message=chunk)


def tool_call(name: str, args: dict, call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
                     usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110})


def answer(text: str) -> AIMessage:
    return AIMessage(content=text, usage_metadata={"input_tokens": 150, "output_tokens": 20, "total_tokens": 170})


def scripted(*messages: AIMessage, intent: str | None = None, language: str = "de") -> ScriptedToolModel:
    result = IntentResult(intent=intent, language=language, summary=f"test: {intent}") if intent else None
    return ScriptedToolModel(messages=iter(messages), intent=result)


class HashingEmbeddings(Embeddings):
    def __init__(self, dimension: int = 512):
        self.dimension = dimension

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        for token in re.findall(r"\w+", text.lower()):
            if len(token) < 3:
                continue
            idx = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dimension
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
