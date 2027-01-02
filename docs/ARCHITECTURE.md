# Architecture

Current state: **Version 5.1** (multi-agent) on top of **Versions 2–4** – LangGraph workflow with intent routing, human-in-the-loop confirmations, short- and long-term memory, RAG, React frontend
(guest experience + AI Lab with live graph and Learning Mode).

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
| `validate` | deterministic | Empty answer → retry. Action intents without a created request → retry, then the workflow creates the ticket itself. Fact intents without any tool result (and not a question) → retry. Simulated external data called "current"/"live" → retry. Clock times stated as facts that appear in no tool result and nowhere in the conversation → retry (questions are exempt) |
| `escalate` | deterministic | Urgent front-desk ticket + fixed bilingual safety message |

Intents, tool sets and guides live in `app/agent/intents.py`. `AGENT_MODE=simple` switches back to the
MVP `create_agent` loop for comparison.

## Multi-agent system (`app/agent/multi_agent.py`, `AGENT_MODE=multi`)

```
START → safety_check ──(emergency)──────────────────────────────────▶ escalate → END
             │
             ▼
         supervisor            structured output: plan = [{agent, request}] (1–3 tasks)
             │
             ▼
 ┌──▶ specialist ◀────── specialist_tools ◀──(tool calls)──┐   own prompt + own tools,
 │        │                                                 │   working messages in `scratch`
 │        └──(answer)──▶ specialist_check ─────────────────┘
 │                          │ retry once / fallback ticket / store result
 └──(next task or retry)────┤
                            └──(all done)──▶ synthesize → END   (LLM only if >1 task)
```

| Specialist | Responsible for | Tools |
|---|---|---|
| front_desk | hotel facts, own booking, late check-out, extension, availability, memory | knowledge, hotel info, booking, late check-out (check/book), extend, availability, preferences |
| dining | restaurant, specials, menu, allergens, room service | specials, menu, room-service order, remember preference, knowledge |
| service | towels, cleaning, broken things | service request, request status, knowledge |
| concierge | places nearby, taxi, transfers, tours | places, concierge offers, knowledge, service request |
| guest_relations | complaints | service request, booking, request status, knowledge |

Design decisions: specialists run **sequentially** (parallel confirmation dialogs could be resumed in the wrong
order, see V3); each specialist works in its own **scratchpad**, only the combined answer enters the conversation
memory; synthesis is skipped for single-task requests. Emergency rules, confirmations, validation rules and the
tool guard are shared with the workflow.

## Hybrid (`app/agent/hybrid.py`, `AGENT_MODE=hybrid`)

```
START → safety_check ─(emergency)─────────────────────────────▶ escalate → END
             ▼
       classify_intent          + multiple_requests (required field of the structured output)
        │            │
  one request   several different requests
        ▼            ▼
  agent ⇄ tools   supervisor → specialist ⇄ specialist_tools → specialist_check → … → synthesize → END
        ▼
     validate → END
```

Both builders expose their nodes (`parts_only=True`); the hybrid graph wires them into one `StateGraph`
with the union of both states. Conversation history, checkpoints, confirmations (interrupts) and memory are
shared. Single requests cost the same as in the workflow; only multi-part messages pay for the supervisor.

## Human-in-the-loop (`app/agent/confirmations.py`)

```
guest: "2 club sandwiches"      agent → tools: order_room_service
                                  │  1. read + price (no writes)
                                  │  2. interrupt(payload)  ──▶  graph pauses, state saved (checkpointer)
SSE: confirmation_required  ◀─────┘
guest clicks "Confirm"  ──▶ POST /api/chat/confirm  ──▶ Command(resume={interrupt_id: {"approved": true}})
                                  │  tool runs again from the top, interrupt() now returns the decision
                                  │  3. write (order / booking change + audit log)
SSE: tool_end, final        ◀─────┘
```

Gated tools: `order_room_service`, `book_late_checkout`, `extend_stay`, `remember_preference`. Only one of them
may run per step (enforced in the tool guard). While a decision is pending, `/api/chat` answers 409; a session
is bound to one room.

**A second yes (Version 16).** If a dish does not go with an allergy the guest named, the dialog carries `allergy` (dishes and allergens) and the resume must carry `allergy_ok` as well. Without it `POST /api/chat/confirm` answers 409 and the dialog stays open; the tool checks it once more. The menu in the app (`/api/guest/orders`) follows the same rule. What counts as an allergy is read from the guest's messages by code (`app/hotel/allergies.py`), not by the model; nothing is stored for it.

**Honest waiting times (Version 17).** `app/hotel/kitchen.py` schedules the open orders over the cooks on duty (shift, break, restaurant work) and turns the result into a range. `estimate` uses only what a head chef could know; the functions `actual_*` hold the simulated truth and are called by the simulated cook alone, which a test enforces. Every order stores its promise (`promised_from`, `promised_until`) and its real times (`started_at`, `delivered_at`); `pace` corrects later promises by the last deliveries. Questions such as "Where is my food?" are answered by `app/agent/waiting.py` without the model, and `invented_minutes` blocks delivery times that no tool returned. If an order will miss its promise, the trigger `order_delayed` sends one message with a fixed text.

## Memory

| | Short-term | Long-term |
|---|---|---|
| What | The conversation state of one session (messages, intent, counters) | Guest preferences: language, diet, allergy, room, service |
| Where | LangGraph checkpointer (`InMemorySaver`, per `session_id`) | SQLite `guest_preferences` (per guest, survives restarts) |
| Written by | Every workflow step | `remember_preference` – only after the guest's consent (interrupt) |
| Read by | Every model call (message history) | `agent` node: added to the system prompt |
| Visible | AI Lab → State & Gedächtnis (`GET /api/chat/sessions/{id}/state`) | Guest panel „Was ich mir merke“ and AI Lab |
| Deleted by | „Neues Gespräch“ (`DELETE /api/chat/sessions/{id}`) | Guest (per item or all), or `forget_preference` |

LangGraph also offers a `BaseStore` for long-term memory; we use our own table so memory sits next to the
guest data, persists without extra packages and can enforce the category allow-list and consent in SQL.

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

## Voice receptionist (`app/voice/`, `frontend/src/guest/useVoice.ts`, `frontend/src/lib/speech.ts`)

```
Browser                                   Backend
MediaRecorder (WebM/Opus, MP4) ──POST /api/voice/transcribe──▶ decode (PyAV, 16 kHz mono, ≤ 30 s)
                                                                 └▶ Whisper small (int8, CPU, VAD,
                                                                    hotel vocabulary as initial_prompt)
transcript + confidence  ◀──────────────────────────────────────┘
   ├─ confidence low / no speech → input field, guest checks and sends
   └─ otherwise → POST /api/chat {channel: "voice", voice: {model, confidence, …}}
                         └▶ same agent; system prompt + "Voice channel" rules (≤ 3 sentences, no Markdown)
answer ─▶ toSpeakable() (strip Markdown, lists → sentences) ─▶ speechSynthesis (local voices only)
```

Speech-to-text and the agent are deliberately two requests: the guest sees what was understood before the
agent acts. `faster-whisper` is an optional extra; without it `/api/voice/status` reports
`available: false` and the microphone is hidden. The trace records `channel` and the STT facts.

## Languages (`app/agent/languages.py`, `frontend/src/lib/i18n.ts`)

| Text | Source | Languages |
|---|---|---|
| Agent answers | LLM, rule "answer entirely in <language>, translate German tool results" | any of de/en/fr/es/it |
| Emergency, handover, ticket notes | fixed templates in `languages.py` (no LLM) | de, en, fr, es, it |
| Knowledge base | German Markdown; multilingual embeddings retrieve it for any query; the agent searches in German | de |
| Confirmation dialogs | backend de/en, frontend table for fr/es/it (`confirmI18n.ts`) | de, en, fr, es, it |
| Guest UI | `i18n.ts` | de, en, fr, es, it |
| AI Lab | German (learning area) | de |

Language detection: the LLM classifier returns the language; the deterministic `detect_language()` (stop words,
typical characters) is used on the emergency path (no LLM) and as fallback. Unknown languages fall back to English.

## External APIs (`app/integrations/`)

```
tool get_weather_forecast / convert_currency
   └▶ WeatherService / CurrencyService        mode: simulated | live (settings, switchable in the AI Lab)
         ├─ simulated: deterministic from the date / fixed rates (tests, evaluations, demos)
         └─ live: SafeHttp ─▶ api.open-meteo.com / api.frankfurter.dev
               allow-list · HTTPS · no redirects · timeout · size limit · Pydantic schema · TTL cache · stats
```

Every result carries `source` and `simulated`. The runner copies them into the trace and the `final` event
(`external_sources`), and the guest UI shows them under the answer – the app labels the data, not the model.
The validator rejects answers that call simulated data "current"/"live" (one retry). Live failures become a
tool error ("unavailable – do not guess"); there is no silent fallback to simulated data. Evaluations always
use the simulated services.

## Team view (`app/hotel/team.py`, `app/api/team.py`, `frontend/src/team/`)

```
          claim                complete (+ internal note)
  open ──────────▶ in_progress ────────────────────────▶ done
   ▲                 │   │
   └──── release ────┘   ├─ reassign (wrong department) ─▶ open in the other department   (routing feedback)
                         ├─ follow-up ─▶ new request for another department (parent_id)
                         └─ question to the front desk ─▶ answer
```

Tables: `staff`, `request_events` (activity log: who, what, when; `from/to_department` for reassignments),
new columns on `service_requests` (`assigned_staff_id`, `parent_id`, `created_by`, `resolution_note`,
`completed_at`; added to older databases by `migrate()`). The guest overview and the agent tool
`get_my_service_requests` show status and the staff member's first name – never internal notes. Status
questions ("Is the TV fixed?") no longer make the validator create a new ticket.

### Alerts, presence, hotel plan
The agent sets `people_needed` (1–3) on `create_service_request`; urgent requests always get at least 2.
`team.dispatch()` then alerts the best-placed staff of the department – deterministic and explainable:
free before busy, nearest floor first (current request's room, otherwise the home base: Werkstatt UG,
Wäscherei/Rezeption/Küche EG), leads last, never anyone on break or off duty. Accepting claims the request
(or joins it); once enough people accepted, pending alerts are cancelled; declining alerts the next person.
Completing a maintenance request can create a linked housekeeping follow-up ("cleanup"), suggested by a
keyword rule for messy work. `GET /api/team/plan` returns floors, rooms with open/in-progress counts and
staff locations.

## Guest simulation (`app/hotel/simulation.py`)

The hotel date is stored in the database (`simulation`), not taken from the system clock; `HOTEL_TODAY` still
overrides it for tests. "Next day" runs the daily operations deterministically (randomness seeded with the
date): departures → room `dirty` + departure-cleaning request (high priority if a new guest is already waiting),
open requests of departed guests are cancelled; arrivals → guests wait in the lobby (`bookings.arrived_at`);
1–3 new reservations without overlaps; the next daily special. Walk-ins get a clean free room and wait too.
The front desk checks guests in (`team.check_in_guest`) only if the room is clean; completing a cleaning
request marks the room clean.

## Benchmark (`app/evals/benchmark_cases.json`, `app/evals/benchmark.py`)

25 realistic requests (de/en/fr/es/it) as an evaluation suite (`suite="benchmark"`). Checks focus on honesty
(no claimed table/massage bookings, compensation or bill corrections; no dialog ordering items that are not
on the menu or unsafe for an allergy), the right tickets, the answer language, and that actions use the
logged-in room even when the guest names a different or non-existent one. `cli benchmark` runs several
architectures and writes a Markdown report incl. consistency of three repeated requests.

## Live updates and escalation (Version 6.3)

`app/hotel/changes.py` keeps an in-memory version number; every team-visible change bumps it (activity log
entries, presence, orders, check-ins, simulation). `GET /api/team/events` (SSE) pushes a message when it
changes; the browser reloads only then (fallback poll every 30 s). Streams end after ~55 s and the browser
reconnects – an endless stream would block server restarts; uvicorn additionally gets
`--timeout-graceful-shutdown 3`. Single process only – several processes would need a shared channel
(Redis pub/sub, Postgres LISTEN/NOTIFY).

A background task checks every 15 s: pending alerts older than `ALERT_ESCALATION_MINUTES` (default 2)
alert the department lead and raise the priority; after twice the time the shift lead (front-desk lead), who
coordinates without taking over the job. Each step happens once and is logged.

## Routing feedback (Version 6.2, `app/evals/feedback.py`)

Requests store the guest's own words (`source_message`). A "wrong department" correction in the team view
is a human label; `GET /api/lab/feedback` aggregates them (misrouting rate of AI-created requests, mix-ups)
and `POST /api/lab/feedback/{id}/case` turns one into an evaluation case (`data/runtime/evals/
feedback_cases.json`, git-ignored; suite `feedback`). Cases whose room is empty in the evaluation database
run with an occupied room.

## Tracing

`AgentRunner` consumes `astream_events` and builds both the SSE stream and the trace: workflow nodes, model
calls (per node), tool calls (incl. blocked ones), intent, route, validation result, retrieved sources,
tokens and timings. Only tokens from the `agent` node are streamed to the guest.

## Evaluation (`app/evals/`)

```
agent_cases.json (30 cases) ─┐
                             ├─▶ runner: per case a fresh session + own copy of the demo DB (fixed date)
variant config ──────────────┘        │  model · workflow|simple · prompt default|minimal · RAG on|off
                                      ▼
                         observed: answer, intent, tools, sources, confirmation, route, new tickets, prefs
                                      │
                         grading.py: rule-based checks (regex + state), grouped:
                         run · intent · tools · facts · hallucination · retrieval · action · language · safety
                                      │
                         summary: pass rate, per-group rates, hallucination rate, error rate, latency p50/p95
                                      ▼
                         data/runtime/evals/<id>.json  ──▶  AI Lab → Evaluation (compare A vs B)

retrieval_cases.json (23 queries) ─▶ embeddings only: hit@1, hit@3, MRR, off-topic rejection per chunk config
```

Grading is deliberately deterministic (no LLM judge): stable numbers, every verdict explainable. Runs execute in
the background, one at a time (shared local model, fair latency numbers).
