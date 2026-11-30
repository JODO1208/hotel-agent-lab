# Architecture

Current state: **Version 2** – LangGraph workflow with intent routing, RAG knowledge base, React frontend
(guest experience + AI Lab).

```
Browser (React, :5180)  ──/api (Vite proxy)──▶  FastAPI (:8010)  ──▶  Ollama (:11434)
  Rezeption: POST /api/chat (SSE)                   workflow + tools ──▶ SQLite (hotel data)
  AI Lab:    /api/traces, /api/rag/*                knowledge base   ──▶ FAISS index (data/vectorstore)
```

The browser never holds keys and never calls a model directly. See [SECURITY.md](../SECURITY.md).

## Agent workflow (`app/agent/workflow.py`)

```
START → safety_check ──(emergency, rules)──────────────────────▶ escalate → END
             │
             ▼
      classify_intent ──(emergency, LLM)───────────────────────▶ escalate
             │  structured output: intent, language, summary
             ▼
           agent ◀──────────── tools ◀──(tool calls)──┐
             │   only the tools of the intent          │  allow-list + limit enforced
             └──(answer)──▶ validate ──(ok)──▶ END      │  in a ToolNode wrapper
                               │
                               └──(retry once)──▶ agent
```

| Node | Kind | Job |
|---|---|---|
| `safety_check` | deterministic | Regex rules for emergencies (fire, smoke, injury, gas, flooding …); resets per-run counters |
| `classify_intent` | LLM, structured output | `IntentResult(intent, language, summary)`; falls back to keyword rules if the LLM fails |
| `agent` | LLM + tools | System prompt + intent guide + only that intent's tools; answers in the detected language |
| `tools` | `ToolNode` | Runs tool calls; a wrapper blocks tools outside the intent and enforces the per-run limit |
| `validate` | deterministic | Empty answer → retry. Action intents without a created request → retry, then the workflow creates the ticket itself. Fact intents without any tool result (and not a question) → retry |
| `escalate` | deterministic | Urgent front-desk ticket + fixed bilingual safety message |

Intents, tool sets and guides live in `app/agent/intents.py`. `AGENT_MODE=simple` switches back to the
MVP `create_agent` loop for comparison.

## RAG pipeline (`app/rag/`)

```
ingest (startup / on change)                     retrieve (per question)
data/knowledge_base/*.md                          question
  → load (strip disclaimer, size limit)             → instruction prefix + embed (qwen3-embedding)
  → split by ## headings, then ≤700 chars           → FAISS inner product (= cosine) top-k
  → prefix "Title › Section"                        → filter score ≥ 0.45
  → embed (qwen3-embedding, 1024 dims)              → tool result: text + source + section + score
  → FAISS IndexFlatIP + chunks.json + manifest      → agent answers from passages, UI shows sources
```

The manifest stores a fingerprint (document hashes, embedding model, chunk settings); any change triggers a
rebuild. A test checks that numbers in the documents match the database (`test_knowledge_consistency.py`).

## Tracing

`AgentRunner` consumes `astream_events` and builds both the SSE stream and the trace: workflow nodes, model
calls (per node), tool calls (incl. blocked ones), intent, route, validation result, retrieved sources,
tokens and timings. Only tokens from the `agent` node are streamed to the guest.
