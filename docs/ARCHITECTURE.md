# Architecture (draft)

This document grows with the project. Current state: **Phase 0 – planning only.**

## Target request flow (Version 2+)

```
User message
  → Intent recognition (structured output)
  → Context analysis (short-term memory, guest/booking context)
  → Router: knowledge (RAG) | database tool | action tool | escalation
  → Tool call (validated input, timeout, max iterations)
  → Result validation
  → Need another step? → loop back to router
  → Confirmation required? → ask guest before executing
  → Final response (with sources)
```

Every node writes a trace event (start/end time, input, output, model, tokens, errors) that the AI Lab renders as a live graph.

## Components

| Component | Responsibility |
|---|---|
| `backend/app` | FastAPI API, LangGraph workflow, tools, providers, RAG pipeline |
| `frontend` | Guest Experience and AI Lab (React Flow graph, traces, Learning Mode) |
| `data/knowledge_base` | Fictional hotel documents (source for RAG) |
| SQLite (generated) | Rooms, guests, bookings, menu, service requests |
| Chroma (generated) | Embeddings of knowledge-base chunks |

## Safety boundaries

- State-changing tools (bookings, orders, service requests) require explicit guest confirmation.
- Everything is simulated; no external side effects.
- API keys live only in the backend `.env`, never in the frontend or repo.
