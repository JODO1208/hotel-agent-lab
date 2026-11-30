# 🏨 Hotel Agent Lab

> An interactive AI Agent laboratory featuring an autonomous hotel receptionist, LangChain, LangGraph, RAG, tool calling, memory and AI workflow visualization.

**Hotel Agent Lab** simulates a modern boutique hotel whose front desk and concierge are run by an AI agent. Guests talk to the agent in natural language (German & English); the agent understands requests, looks up knowledge, picks tools, prepares actions, asks for confirmation and escalates critical cases to a human.

At the same time, the project is a **learning platform**: an *AI Lab* cockpit makes visible what happens inside the agent — intents, routing, workflow nodes, tool calls, retrieval, memory and evaluation.

> ⚠️ Everything is simulated. No real bookings, orders, payments or external services are triggered. All guests and data are fictional.

---

## Vision

| Area | What it shows |
|---|---|
| **Guest Experience** | Elegant hotel chat with branding, quick actions, confirmations and service-request status |
| **AI Lab** | Live agent graph, execution traces, tool inputs/outputs, RAG pipeline, memory inspector |
| **Learning Mode** | Optional explanations of the concept currently in use (tool calling, RAG, embeddings, nodes, state …) |
| **Evaluation** | Test suites comparing models, prompts, retrieval strategies and agent versions |

The agent never exposes hidden chain-of-thought. The Lab shows status, decisions, tool executions and short, high-level rationales.

## Planned tech stack

| Layer | Technology |
|---|---|
| Frontend | React · TypeScript · Vite · Tailwind CSS · React Flow |
| Backend | Python · FastAPI · Pydantic |
| Agents | LangChain · LangGraph |
| Data | SQLite (hotel data) · Chroma (vector store) |
| Models | Ollama (local, default) · optional cloud providers · swappable embeddings |
| Infra | Git · GitHub · `.env` config · pytest / Vitest · Docker (optional) |

The stack will be verified against current stable versions before implementation starts. Architecture decisions are recorded in [`LEARNING_LOG.md`](LEARNING_LOG.md).

## Project structure

```
hotel-agent-lab/
├── backend/            # FastAPI app, LangGraph agent, tools, RAG, tests
│   ├── app/
│   │   ├── agent/      # agent, tools, prompt, runner (streaming), traces
│   │   ├── api/        # REST endpoints (health, hotel data, chat, traces)
│   │   ├── llm/        # model providers (Ollama)
│   │   ├── db/         # schema.sql, connection, demo seed
│   │   ├── hotel/      # Pydantic models + repository (business logic)
│   │   ├── cli.py      # terminal chat
│   │   ├── config.py   # settings from .env
│   │   └── main.py     # FastAPI app
│   └── tests/
├── frontend/           # React + Vite: Guest Experience & AI Lab
├── data/
│   └── knowledge_base/ # Fictional hotel documents for RAG
├── docs/               # Architecture & concept documentation
├── LEARNING_LOG.md     # Concepts, decisions and lessons learned
└── README.md
```

## Roadmap

- [x] **Phase 0 – Repository setup**: public repo, structure, README, license, `.gitignore`
- [ ] **MVP**
  - [x] FastAPI backend skeleton with health check & config via `.env`
  - [x] SQLite hotel simulation (rooms, guests, bookings, menu, services) with demo seed data
  - [x] Read-only hotel API + tests
  - [x] Ollama LLM integration behind a provider interface
  - [x] Agent (`create_agent`) with 10 hotel tools, call limits, timeout and tool error handling
  - [x] `POST /api/chat` with SSE streaming, session memory, execution traces (`/api/traces`), terminal chat
  - [ ] React guest chat with streaming and tool-call display
  - [ ] Basic execution-trace view
- [ ] **Version 2** – LangGraph workflow, intent routing, more hotel tools, RAG knowledge base with source citations
- [ ] **Version 3** – Short- & long-term memory, Learning Mode, live workflow graph & agent state view
- [ ] **Version 4** – Evaluation dashboard, benchmarking, model & prompt comparison
- [ ] **Version 5** – Multi-agent system, specialised hotel agents, voice receptionist, more languages, optional external APIs

## Principles

- Modular, testable, runnable after every phase
- No real hotel or guest data, no real transactions
- No secrets in the repository — configuration via local `.env` (never committed)
- Confirmation before every state-changing action; escalation for critical cases
- Transparent agents: observable state instead of hidden reasoning

## Getting started

Requirements: Python ≥ 3.11 (3.12 recommended), [Ollama](https://ollama.com) with a tool-calling model.

```bash
# 1. Models (defaults, change via .env)
ollama pull qwen3:8B
ollama pull qwen3-embedding:0.6b

# 2. Backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.db.seed          # optional: the app also creates the DB on first start
.venv/bin/uvicorn app.main:app --reload --port 8010
```

Chat with the agent in the terminal (shows tool calls live; `/trace` prints the last run):

```bash
.venv/bin/python -m app.cli --room 102
```

Or via HTTP – `POST /api/chat` streams Server-Sent Events (`token`, `tool_start`, `tool_end`, `final`, …):

```bash
curl -N -X POST localhost:8010/api/chat -H 'content-type: application/json' \
  -d '{"message": "Ich hätte gerne zwei zusätzliche Kissen.", "room_number": "208", "session_id": "demo"}'
curl localhost:8010/api/traces?session_id=demo     # execution trace: steps, timings, tokens
```

`room_number` simulates a logged-in guest; in-house rooms include 101, 102, 110, 208, 209, 301, 407.

Open http://localhost:8010/docs for the interactive API, or check `GET /api/health`:

```json
{"status":"ok","database":true,"ollama_reachable":true,
 "llm":{"provider":"ollama","name":"qwen3:8B","installed":true}, ...}
```

Run the tests with `.venv/bin/pytest`.

### The simulated hotel

**Maison Lumen**, a fictional boutique hotel on the river Lene in the fictional city of Altenbrück:
38 rooms in 5 room types, 20 guests, 20 bookings, 28 menu items with allergens, daily specials,
6 facilities, concierge offers and local places. Booking dates are generated **relative to today**,
so there are always guests in-house, arriving and departing. Re-run the seed to reset all data.
Schema: [`backend/app/db/schema.sql`](backend/app/db/schema.sql).

## License

[MIT](LICENSE)
