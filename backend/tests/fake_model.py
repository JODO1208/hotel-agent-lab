"""A scripted chat model for deterministic agent tests (no Ollama needed).

Each call to the model returns the next prepared AIMessage – either a tool call
or a final text answer. That lets us test the agent loop, tools, streaming and
tracing exactly, while live model quality is checked separately.
"""

import json

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk


class ScriptedToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):  # the agent binds tools; the script already knows what to call
        return self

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


def scripted(*messages: AIMessage) -> ScriptedToolModel:
    return ScriptedToolModel(messages=iter(messages))
