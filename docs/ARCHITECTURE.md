# Architecture

Current state: **MVP complete** – agent backend + React frontend (guest experience and AI Lab trace view).

```
Browser (React, :5180)  ──/api (Vite proxy)──▶  FastAPI (:8010)  ──▶  Ollama (:11434)
  Rezeption: chat via POST /api/chat (SSE)          agent + tools ──▶ SQLite
  AI Lab:    GET /api/traces (polling)               traces (memory)
```

The browser never holds keys and never calls a model directly. See [SECURITY.md](../SECURITY.md).

## Today: generic tool-calling loop (`create_agent`)

```
POST /api/chat ──▶ AgentRunner ──▶ create_agent graph (LangGraph)
  {message,             │            ┌──────────────┐  tool calls  ┌───────────┐
   session_id,          │            │  model node  │─────────────▶│ tools node│
   room_number}         │            │ (qwen3:8B)   │◀─────────────│ 10 tools  │
                        │            └──────┬───────┘   results    └─────┬─────┘
                        │                   │ no tool calls              │
                        │                   ▼                            ▼
                        │                  END                  repository.py ─▶ SQLite
                        │
                        ├──▶ SSE events to the client (token, tool_start, tool_end, final, error)
                        └──▶ TraceStore (steps, timings, tokens)  ──▶ GET /api/traces
```

| Piece | File | Role |
|---|---|---|
| Provider | `app/llm/providers.py` | Returns a LangChain `BaseChatModel` (Ollama today) |
| Prompt | `app/agent/prompts.py` | Role, rules, boundaries – no facts |
| Context | `app/agent/context.py` | Guest room, date, DB path – set by the app, not the model |
| Tools | `app/agent/tools.py` | Thin wrappers around `app/hotel/repository.py` |
| Agent | `app/agent/agent.py` | `create_agent` + middleware (dynamic prompt, limits, tool errors) |
| Runner | `app/agent/runner.py` | `astream_events` → UI events + trace, timeout, error handling |
| Memory | `InMemorySaver` | Conversation per `session_id` (thread), lost on restart |

### Safety boundaries
- **Room from context:** booking and service tools read the room from `GuestContext`; the model cannot query other rooms.
- **Limits:** max model calls and tool calls per run (middleware), overall timeout (runner).
- **Tool errors:** expected errors (invalid input, not found) go back to the model as error messages; unexpected errors end the run and are traced.
- **No real side effects:** service requests are rows in the demo database. Booking changes and orders are not exposed as tools yet.
- **No hidden reasoning:** qwen3's thinking mode is off; traces show only tool calls, outputs and answers.

## Next: controlled LangGraph workflow (Version 2)

```
User message
  → Intent recognition (structured output)
  → Context analysis (short-term memory, guest/booking context)
  → Router: knowledge (RAG) | database tool | action tool | escalation
  → Tool call (validated input)
  → Result validation
  → Need another step? → loop back to router
  → Confirmation required? → interrupt, ask guest before executing
  → Final response (with sources)
```

Why: MVP 2 showed that an 8B model in a generic loop sometimes skips tools or picks the wrong data
(see LEARNING_LOG). Explicit routing and validation nodes make that behaviour controllable and observable.
