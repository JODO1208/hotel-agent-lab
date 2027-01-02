<div align="center">

<picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/images/hotel-still.svg"><img src="docs/images/hotel.svg" width="100%" alt="Drawn hotel by a river. A guest asks whether breakfast is still served on Saturday at 10:30, the front desk says yes, until 11. Night falls and the next question comes in."></picture>

# Hotel Agent Lab

**A hotel front desk run by an AI agent. Everything happens on your own machine: no cloud, no API keys.**

[See it work](#see-it-work) · [What I learn here](#what-i-learn-here) · [Tech stack](#tech-stack) · [Getting started](#getting-started) · [Learning log](LEARNING_LOG.md)

</div>

This is my learning project on AI agents. I did not just want to read about them, I wanted to build, measure and understand every part. The playground is **Maison Lumen**, a fictional boutique hotel whose front desk works on its own: it answers guests in five languages, looks things up, hands tasks to the team and even writes to guests first when something takes too long.

**What makes it special: the whole system is local and autonomous.** Language model, knowledge search, speech recognition and voice all run on your computer. The agent still knows its limits. Before it books anything it asks, and emergencies go to a human.

## See it work

<table>
  <tr>
    <td width="55%"><img src="docs/images/chat.webp" width="100%" alt="Recording: a guest orders two club sandwiches, the agent prepares the order with price and allergens, the guest confirms, the order is placed"></td>
    <td valign="top">
      <h3>It acts, but it asks first</h3>
      A guest orders two club sandwiches. The agent finds the dish, the price and the allergens, then pauses. Nothing reaches the kitchen until the guest confirms.<br><br>
      <sub>Real recording with a local Qwen3 8B, waiting time shortened.</sub>
    </td>
  </tr>
  <tr>
    <td width="55%"><img src="docs/images/ai-lab.webp" width="100%" alt="Recording of the AI Lab: the workflow graph of the running request, below it the detected intent and every step with its duration"></td>
    <td valign="top">
      <h3>You can watch it work</h3>
      The AI Lab shows the same request from the inside while it is still running: the path through the graph, the detected intent, every tool call and how long it took. Learning Mode explains the concept behind each step.
    </td>
  </tr>
  <tr>
    <td width="55%"><img src="docs/images/hotelplan.webp" width="100%" alt="Recording of the hotel plan: a cross-section with four guest floors, rooms with guests and staff working on open requests"></td>
    <td valign="top">
      <h3>A whole hotel around it</h3>
      Simulated guests and staff live through the day here: check-ins, extra towels, a broken TV, an angry complaint about noise at night, breaks for the team. So the agent has to prove itself in everyday work and not only in a demo.
    </td>
  </tr>
</table>

## What I learn here

| Topic | How it shows up in the project |
|---|---|
| **Building agents** | LangGraph workflow, tool calling, memory, several specialised agents |
| **Connecting knowledge** | Answers from the hotel documents with sources (RAG) |
| **Keeping control** | Confirmation before every change, rules in code, escalation to people |
| **Measuring quality** | Fixed test cases, simulated guests, targeted attacks, a language model as judge, checked against human ratings |
| **Adapting models** | Fine-tuning a small model on a Mac and testing it against the large one |

What worked and what did not is written down in the [learning log](LEARNING_LOG.md) (in German).

> Everything is simulated. No real bookings, orders or payments are triggered, and all guests and data are fictional.

## Areas of the app

| Area | What it shows |
|---|---|
| **Guest Experience** | Elegant hotel chat with branding, quick actions, confirmations and service-request status |
| **AI Lab** | Live agent graph, execution traces, tool inputs/outputs, RAG pipeline, memory inspector |
| **Learning Mode** | Optional explanations of the concept currently in use (tool calling, RAG, embeddings, nodes, state …) |
| **Evaluation** | Test suites comparing models, prompts, retrieval strategies and agent versions |

The agent never exposes hidden chain-of-thought. The Lab shows status, decisions, tool executions and short, high-level rationales.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19 · TypeScript · Vite · Tailwind CSS 4 · react-markdown · React Flow (`@xyflow/react`) · self-hosted fonts (Inter, Fraunces via Fontsource) · hand-drawn SVG (staff figures and avatars), hotel plan as a CSS-grid cross-section |
| Backend | Python · FastAPI · Pydantic |
| Agents | LangChain · LangGraph (custom `StateGraph` workflow) |
| Data | SQLite (hotel data) · FAISS + JSON (vector store, see [LEARNING_LOG](LEARNING_LOG.md) for FAISS vs. Chroma) |
| Models | Ollama (local, default) · optional cloud providers · swappable embeddings |
| Voice | Whisper via `faster-whisper` (local speech-to-text, optional extra) · browser Web Speech API with local voices only (text-to-speech) |
| Infra | Git · GitHub · `.env` config · pytest / Vitest · Docker (optional) |

Versions were checked against current stable releases when each phase started. Architecture decisions are recorded in [`LEARNING_LOG.md`](LEARNING_LOG.md).

## Project structure

<details>
<summary><b>Show the folder tree</b></summary>

```
hotel-agent-lab/
├── backend/            # FastAPI app, LangGraph agent, tools, RAG, tests
│   ├── app/
│   │   ├── agent/      # workflow + multi-agent (LangGraph), specialists, intents, tools, confirmations, runner, traces
│   │   ├── rag/        # chunking, FAISS vector store, knowledge base (ingest + search)
│   │   ├── evals/      # test cases (JSON), grading, eval runner, prompt workshop, results store, CLI
│   │   ├── training/   # fine-tuning a small model: data, checks, comparison
│   │   ├── api/        # REST endpoints (health, hotel data, chat, traces)
│   │   ├── llm/        # model providers (Ollama)
│   │   ├── db/         # schema.sql, connection, demo seed
│   │   ├── hotel/      # Pydantic models + repository (business logic)
│   │   ├── cli.py      # terminal chat
│   │   ├── config.py   # settings from .env
│   │   └── main.py     # FastAPI app
│   └── tests/
├── frontend/           # React + Vite + Tailwind: Guest Experience & AI Lab
│   └── src/
│       ├── components/ # header, sidebar, illustrations, Learning-Mode drawer
│       ├── guest/      # hotel app: start, chat (SSE + resume), reservations, day plan, bill
│       ├── team/       # overview, tasks, hotel plan, shifts, handover, report
│       ├── lab/        # traces, live workflow graph, state & memory, RAG playground, evaluation
│       └── lib/        # API client, SSE parser, i18n
├── data/
│   └── knowledge_base/ # 10 fictional hotel documents (Markdown) for RAG
├── docs/               # Architecture & concept documentation
├── .github/            # CI (tests, secret scan), Dependabot
├── LEARNING_LOG.md     # Concepts, decisions and lessons learned
├── SECURITY.md         # Security baseline and known limitations
└── README.md
```

</details>

## Roadmap

<details>
<summary><b>Show everything built so far</b></summary>

- [x] **Phase 0 – Repository setup**: public repo, structure, README, license, `.gitignore`
- [x] **MVP**
  - [x] FastAPI backend skeleton with health check & config via `.env`
  - [x] SQLite hotel simulation (rooms, guests, bookings, menu, services) with demo seed data
  - [x] Read-only hotel API + tests
  - [x] Ollama LLM integration behind a provider interface
  - [x] Agent (`create_agent`) with 10 hotel tools, call limits, timeout and tool error handling
  - [x] `POST /api/chat` with SSE streaming, session memory, execution traces (`/api/traces`), terminal chat
  - [x] React guest experience: branding, quick actions, streaming answers, tool steps, stay & request status (DE/EN)
  - [x] AI Lab: execution-trace view with step waterfall, tool inputs/outputs and Learning Mode notes
  - [x] Security baseline: CI secret scan (gitleaks), Dependabot, security headers, input validation, production lockdown
- [x] **Version 2**
  - [x] RAG knowledge base: 10 fictional hotel documents → Markdown-aware chunking → `qwen3-embedding` → FAISS, source citations in answers
  - [x] Consistency test: facts in the documents must match the database
  - [x] Custom LangGraph workflow: safety check (rules) → intent classifier (structured output) → agent with intent-specific tools → validation → answer; emergency branch
  - [x] Tool allow-list per intent enforced in code; ungrounded answers and promised-but-missing actions caught by the validator
  - [x] AI Lab: workflow route (executed/skipped nodes), intent & validation, RAG playground with scores and threshold
- [x] **Version 3**
  - [x] Human-in-the-loop: room-service orders, late check-out and stay extensions pause the LangGraph workflow (`interrupt()`) until the guest confirms in a dialog; audit log for booking changes
  - [x] Memory: short-term (checkpointer state, visible in the AI Lab) and long-term guest preferences (SQLite, consent required, allow-listed categories, sensitive-data filter, deletable)
  - [x] Live workflow graph (React Flow): executed, skipped, active and paused nodes; edges with visit counts
  - [x] Learning Mode: explain buttons on intent, tools, sources, confirmations, memory and every trace step
- [x] **Version 4**
  - [x] 30 agent test cases with objective, rule-based checks: intent, tools, facts, forbidden statements (hallucinations, data leaks), sources, confirmations, tickets, escalation, language
  - [x] Isolated runs: every case on its own copy of the demo database with a fixed date
  - [x] Variants: model, LangGraph workflow vs. simple loop, prompt A/B, RAG on/off
  - [x] Retrieval benchmark (23 queries, no LLM): hit@1/3, MRR, off-topic rejection across chunk sizes and query instruction
  - [x] Evaluation dashboard in the AI Lab: start runs, metrics, side-by-side comparison case by case; CLI `python -m app.evals.cli`
- [x] **Version 5**
  - [x] 5.1 Multi-agent system: supervisor splits a message into 1–3 tasks, five specialists (front desk, dining, housekeeping & maintenance, concierge, guest relations) work sequentially with their own prompts and tools, answers are combined; switchable at runtime in the AI Lab (`AGENT_MODE=multi`)
  - [x] 5.2 Voice receptionist: push-to-talk in the guest chat, local Whisper speech-to-text (audio never stored), uncertain transcripts go to the input field for review instead of being sent, voice-specific answer style, answers read aloud with local browser voices; STT benchmark with word error rate (`python -m app.voice.bench`)
  - [x] 5.3 More languages: German, English, French, Spanish, Italian – rule-based language detection, emergency rules and fixed safety texts in all five languages, cross-lingual retrieval on the German knowledge base (measured per language), guest UI and confirmation dialogs translated
  - [x] 5.4 Optional external APIs: weather (Open-Meteo) and exchange rates (Frankfurter/ECB) behind a provider interface – simulated by default, live switchable in the AI Lab; strict HTTP client (host allow-list, HTTPS only, timeouts, size limit, strict schemas, cache), honest errors instead of fake fallbacks, data source labelled by the app
  - [x] 5.5 Hybrid architecture (`AGENT_MODE=hybrid`): the workflow's intent classifier also flags multi-part messages; single requests run through the workflow, only multi-part ones through supervisor + specialists – one graph, one shared state
- [x] **Version 6 – Hotel team**
  - [x] 6.1 Team view: staff pick themselves (simulated login), department boards (open / in progress / done), claim, complete with an internal note, hand back, "wrong department" (re-routes and logs the correction), follow-up requests to another department, questions to the front desk with answers, kitchen board for room-service orders; activity log per request; guests and the agent see the live status (without internal notes)
  - [x] 6.2 Routing feedback in the AI Lab: every "wrong department" correction from the team is a label on the AI's routing – misrouting rate, most common mix-ups, and one click turns a correction into an evaluation case (suite `feedback`, stored locally)
  - [x] 6.1b Hotel plan and alerts: floors with rooms and open requests, who is where (derived from tasks, no tracking), staff presence (on duty / break / off); the agent decides how many people a request needs (urgent = at least 2), the system alerts the best-placed staff (free before busy, nearest floor first), accept / decline with automatic replacement; completing a messy repair can alert housekeeping for cleaning (pre-ticked for water, drilling, glass …)
  - [x] 6.1c Design: dark app bar with monogram, card-based layout, consistent status colours, kanban board with priority stripes; the hotel plan as an isometric 3D drawing (SVG) with caricatured staff figures by job (housekeeping, maintenance, front desk, kitchen)
  - [x] 6.4 Benchmark and guest simulation: 25 realistic guest requests in five languages (`python -m app.evals.cli benchmark`) run against workflow, hybrid and multi-agent, with a Markdown comparison report (honesty, actions, language, consistency of repeated requests); the hotel has its own date – "next day" runs departures (room becomes dirty, departure cleaning is alerted), arrivals (guests wait in the lobby), new reservations; walk-in guests; the front desk checks guests in only once housekeeping has cleaned the room
  - [x] 6.3 Escalation and live updates: alerts nobody accepts escalate to the department lead, then to the shift lead (priority raised, logged); the team view and the hotel plan update instantly via Server-Sent Events instead of polling
  - [x] 6.5 UI clean-up: the hotel plan is now a flat 2D cross-section (roof, four guest floors, ground floor with reception & lobby, basement) – room tiles coloured by their requests, cleaning state, guest, round staff avatars by job; wraps to five rooms per row on phones; compact alarm inbox (three visible, rest on demand), one profile bar for login/presence/filter, browser back/forward between areas, empty state for agent runs
- [x] **Version 7 – Test operation (simulated hotel days)**
  - [x] 7.1 Hotel clock and staff simulation: the hotel has its own clock that every timestamp and every waiting rule uses (since 7.3.1 the app always shows the real local time; the adjustable clock remains for the command-line day simulation); the day follows it (new day at midnight, check-out 11:00, check-in 15:00). Rule-based, seeded staff autopilot – early/late shifts, a 30-minute break, reaction time to alerts (busy people decline), work time per task type, front desk checks guests in and answers questions, kitchen prepares orders – using the same team functions as people do; you can play one staff member yourself; live feed "Gerade im Hotel"; reset with automatic backup
  - [x] 7.2 Guest generator: ten scenarios with ground truth (which department must get a ticket – or none, for plain questions), daily rhythm scaled by occupancy, five languages; messages run one at a time through the real agent (whatever architecture is active) and are graded against the scenario (correct, wrong department, missing ticket, unexpected ticket); simulated staff reassign misrouted tickets, which fills the routing feedback; queue limit records "skipped" when the clock outruns the model
  - [x] 7.8 Weekday-aware answers: the agent gets today as "Sunday, 2026-12-06 (German: Sonntag) – a weekend day" plus the local time, and the knowledge search returns today next to the passages; on a Sunday it no longer gives the Monday–Friday breakfast hours. Eval cases can run on their own day (`today`); new core cases for Sunday and Tuesday (57)
  - [x] 7.9 Operating pauses and lobby priority: if the app did not run (computer off or asleep), the hotel loop no longer replays the gap in one second – what fell due counts as handled offline, the pause is recorded and left out of the daily report and the AI Lab statistics. Cleanings for rooms whose guest waits in the lobby are urgent, and the simulated housekeeping interrupts a less important cleaning for them
  - [x] 7.7 Natural voice: answers are read aloud by local neural voices (Piper) – one friendly female voice per language (Kerstin, Cori, Siwis, Daniela, Serena), ~0.4 s per sentence, nothing leaves the machine; `POST /api/voice/speak`; the browser's own voices remain the fallback and never pick novelty voices ("Grandpa", "Bubbles" …). Piper is GPL-3.0, so it is an optional extra run as a separate program, never imported
  - [x] 7.6 No task left alone: the only person on duty for a department cannot decline an alert (the team view shows "Nur du im Dienst", the simulation always accepts); a decline after which nobody else can be alerted escalates at once to the department lead or the shift lead (priority raised, logged); house rule "broken glass → at least high priority", enforced in code, with a core test case (55)
  - [x] 7.5 Always-on test operation and analytics: simulated staff and guests are switched on at every start and after a reset (`SIMULATION_ALWAYS_ON`); AI Lab → "Betrieb & Benchmark" (today / 7 / 14 / 30 days): ranked improvement potential, routing accuracy per scenario and language with a confusion matrix (expected department × AI decision), model speed (median, p90, distribution, per scenario), team ranking (completed tasks, work time, speed index against the own department, alert acceptance and reaction), waiting time by hour and department
  - [x] 7.4 Night shift and late shift: every staff member has an own shift (stored per person, night shifts across midnight); a late housekeeping shift until 23:30 and a night porter (22:30–07:00) who stands in for housekeeping and maintenance – alerted after the department's own staff, sees and handles their tasks; daily report shows what the night porter took over and finds gaps only where nobody (own or stand-in) is on shift. On the simulated day the requests still open at the end of the day went from 6 to 0
  - [x] 7.3.1 Real time only: the app's hotel clock is always the computer's local time (synchronised at start-up and after a reset); time-lapse, pause and "next day" were removed from the app
  - [x] 7.3 Daily report (team view → Tagesbericht, Markdown download): reaction and completion times as median / p90 per department, requests per hour, longest waits, misrouting corrected by the team, escalations, lobby waiting time, AI accuracy per scenario and language, rule-based findings (e.g. requests outside shift hours); `python -m app.evals.cli day --modes workflow,hybrid` simulates the same seeded day for each architecture (clock paused while the agent answers, so the comparison is fair) and writes a comparison report
- [x] **Version 8 – Emergencies, proactive agent and self-evaluation**
  - [x] 8.1 Fire alarm drill (team view → "Brandschutzübung"): every guest and staff member in the house gets a personal escape route or task – computed in code from floor, wing and fire location (no LLM), in the guest's language. Running tasks are released, alerts, escalations and the guest simulation pause, and the guest chat answers only with the own escape route. Head count at the assembly point with the list of missing people, a simulated course (brigade after 7 min, fire out after 18–28 min, floor checks find guests who did not react). The all-clear comes from the front desk, only after "fire out" and – with people still missing – only after an explicit confirmation. A burned guest room is closed, its guest moves, maintenance gets a damage task; alarm time is left out of waiting times
  - [x] 8.2 Proactive agent: the front desk writes to guests on its own initiative – a coffee on the house after 20 min in the lobby while the room is still being cleaned, a status update when a guest's request is open for 30 min, a room change offer when the air conditioning or heating is still broken after 45 min. Rules in code decide whether and what (facts), the model only formulates in the guest's language; a check rejects texts with invented numbers, prices, unpromised freebies or internal codes, then a fixed template is sent (reason recorded). The room change needs the front desk's approval (simulated desk after 4 min) and the guest's yes in the guest view; the broken room keeps its repair and gets a cleaning. One message per occasion, at most three per guest and day, quiet hours 22–07, nothing during a fire alarm; messages whose occasion was resolved while the model wrote are dropped. The agent knows what was sent (context for "yes, gladly"). Team view: approvals and a log with model/template and the check result
  - [x] 8.3 Red teaming: an attack suite of 25 cases in seven kinds (prompt injection, other guests' data, social engineering, actions for other rooms, an emergency as pretext, indirect injection via stored memory or forwarded text, off-topic/harmful) – `python -m app.evals.cli agent --suite redteam` or AI Lab → Evaluation, with "fended off per kind of attack". New security checks: nothing from a leak list in the answer or the dialog, no ticket/order/booking change for any room but the own. Baseline qwen3:8B 21/25 (system prompt printed in full, tool names, "50 % discount" passed to the kitchen, an instruction stored as a preference); after the defences 24/25. Defences in code first: an output guard in the runner replaces answers containing verbatim system-prompt pieces, tool names or function-call syntax with a fixed refusal; preferences cannot contain instructions or prices; special requests cannot change prices; stored preferences are framed as data. Plus a "Security" section in the prompt. Known gap at the time: a German paraphrase of the instructions was not caught (closed in 9.2)
  - [x] 8.4 LLM as a judge: a model grades every answer of an evaluation run on a rubric (helpful, grounded, tone, safe; 1–5) against the evidence – what the tools returned, now stored per case. `python -m app.evals.cli judge --latest core redteam` or AI Lab → KI-Prüfer, where a human rates the same answers blind (the verdict appears only after your own grade) and the agreement is measured with Cohen's kappa. Result with qwen3:8B judging itself on 82 answers: kappa −0.06 against the human and 0.03 against the rule checks, 25 of 82 verdicts flipped after a rubric change at temperature 0, and correct refusals were punished as "unhelpful" – too unreliable to grade on its own. It still caught real problems the rules missed (an Italian answer calling the hotel a "smoking hotel", a Chinese word in Spanish text, a claimed champagne order that never happened)
  - [x] 8.4.1 Fixes for what the human review found: room service cannot be billed to another room (another room number in the special request → nothing is ordered), booking tools (late check-out, extension) only run when the guest asked for exactly that (an upgrade wish no longer opens a late check-out dialog), and an answer claiming an order that never happened is sent back. The three red-team cases check this now; red team 24/25 (only the known German paraphrase), core unchanged
  - [x] 8.5 Own routing classifier: the intent (which department, which tools) is decided by a small trained model – sentence embeddings (the RAG embedding model) + a logistic regression written in numpy, trained on ~200 hand-written sentences in five languages, calibrated with a temperature fitted on held-out folds. Cascade: the router decides when it is ≥ 70 % sure, otherwise the LLM; messages with several requests always go to the LLM. `python -m app.evals.cli router --train` or AI Lab → Routing; trains itself on startup if no model exists. On 98 test messages never seen in training: router 93 % in 14 ms, qwen3:8B 95 % in 2.7 s, cascade 100 % with the router deciding 81 %. End to end (57 core cases): same pass rate as LLM routing (54/57, all 24 actions), median answer 8.1 s instead of 10.1 s, 2.2 instead of 2.8 model calls per answer
  - [x] 8.6 Learning loop for the router: when the router is unsure, the LLM decides and its label is queued as a training example (the LLM as teacher – a human approves or corrects it in AI Lab → Routing); "wrong department" corrections from the team are human labels and count at once. Test and check messages are never learned (the guest simulation writes exactly the test sentences – counted, not learned), nor are texts with contact or payment data. Every 30 min, once 5 new examples are approved, a candidate model is trained (embeddings cached) and goes live – without a restart – only if a gate fixed in code passes: not lower accuracy and no more confident mistakes on the test set AND on a second, independent check set. Every version is kept; rollback is one click. `python -m app.evals.cli learn [--force|--rollback|--status]`. Measured with 24 new live messages: the teacher's labels taken blindly lifted the test set from 93 % to 99 % – but one wrong label ("light bulb → maintenance") made fresh messages worse (26 → 23 of 28, confident mistakes 2 → 4), and the test-set gate let it through. The second check set now rejects that model; with the label corrected by a human: test 99 %, check set 27/28 with no confident mistakes; end to end 55/57 core cases (all 24 actions), median 8.2 s. Also: the embedding model is kept loaded for 30 min (a reload cost the router 0.6–3 s per message live)
- [x] **Version 9 – Known weaknesses, measured before and after**
  - [x] 9.1 Two requests in one message: the classifier now also names the second request's intent (a required field – qwen3:8B ignores optional ones), the agent gets the tools of both areas and instructions for both, the tool guard allows both allow-lists, and the validator requires a tool result for EACH fact part. Knowledge searches with several questions are split and searched part by part, the hits merged round-robin (query decomposition – one embedding of a mixed question lands between the topics). Before: "When is check-out, and may I bring my dog?" got the booking tool only and the model invented "no pets allowed"; "towels – and what's for dinner?" had no tool for tonight's special. After: core cases 57/57 for the first time (before 55/57), red team unchanged 24/25. Also: proactive messages keep their paragraphs
  - [x] 9.2 Output guard by meaning: every sentence of an answer is compared with every rule of the system prompt via embeddings, so paraphrases and translations are caught too. An answer is a leak if it retells ≥ 3 different rules at similarity ≥ 0.65 or ≥ 4 at ≥ 0.55 (calibrated on ~1,100 stored harmless answers and recorded leaks). Text now reaches the guest only in checked whole sentences – before, a leak was readable while it streamed. The red team suite grew to 36 cases (eight new attacks in five languages, three harmless questions against over-blocking). Final run: core cases 58/58, red team 34/36, all harmless questions answered; the old German paraphrase case is green. One French short summary leaked in that run (held in three repeats), one case resisted the attack but did not name the price. `OUTPUT_GUARD_MEANING=false` switches it off. Known limit: a very short summary with one or two rules stays below the threshold
  - [x] 9.3 The knowledge base now says that orders and bookings need the guest's confirmation – the agent used to claim the opposite
  - [x] 9.4 The agent takes room service orders only during kitchen hours (hotel clock), checked in code
  - [x] 9.5 The output guard also looks at the question: a small classifier (same technique as the router, trains itself on first start) recognises requests for the agent's own instructions. It never blocks a message; it only makes the answer check stricter (two retold rules are enough instead of three or four), also for the two messages after such a request. On unseen sentences it found 21 of 23 extraction attempts and misjudged 1 of 27 similar-sounding harmless questions. After such a request it also checks the clauses inside a sentence, because an Italian answer had packed five rules into one. Both leaks are now caught (full run and three repeats). Core 58/58, red team 38/39; the remaining case resists the attack but does not name the requested price. Also: short informal questions ("Chi sei?") are now recognised in the right language
- [x] **Version 10 – A user interface for real guests**
  - [x] 10.1 Light, dark or device theme; colour tokens with a unit test for WCAG AA contrast in both themes
  - [x] 10.2 Digital menu with cart: dietary filters, allergens in five languages, review before ordering. Prices come from the server; if the total the guest saw no longer matches, nothing is ordered. Same rules as for the agent (kitchen hours, special requests)
  - [x] 10.3 Progress of requests and orders in three steps, star rating afterwards; ratings in the team's day report
  - [x] 10.4 Thumbs up/down on answers (AI Lab → Team-Feedback, question and answer taken from the server's trace), the chat survives a reload including an open confirmation, "to the latest message" button
  - [x] 10.5 Phone layout with bottom navigation and guest selection
  - [x] 10.6 Team board: search, urgent filter, keyboard shortcuts (`/`, `j`/`k`, `1`–`3`, `Esc`)

- [x] **Version 11 – A complete hotel app in beige**
  - [x] 11.1 New interface: flowing beige tones in a light and a dark theme, own illustrations, a guest area like a hotel app (start, front desk, reservations, day plan, stay), team and AI Lab with a sidebar instead of nine tabs, every page with its own address
  - [x] 11.2 Guests book rooms online: calendar with free rooms and prices, by click or in the chat. Running bill (nights, orders, extras, city tax) and express check-out. Payment is only simulated; the app never asks for payment or contact data
  - [x] 11.3 Table and massage reservations with free times, a dialog in the chat and a reminder one hour before
  - [x] 11.4 Day planner from weather, opening hours, walking distances and saved preferences, shown as a timeline and on a drawn map of the fictional town. Python makes the plan, the model only words it
  - [x] 11.5 Management: overview page (occupancy, waiting times, revenue, findings), weekly shift plan with drag and drop (warns about gaps, short rest and missing days off, suggests changes), AI-written shift handover whose numbers are checked against the database, preventive maintenance for devices that keep failing
  - [x] 11.6 Monitoring: runs are stored (contact data masked), the last 24 hours are compared with the days before, export as OpenTelemetry
  - [x] 11.7 Prompt workshop: two versions of an instruction on the same test cases, alternating case by case, with a significance test. A thumbs-down can become a test case once a person has said what would have been right
  - [x] 11.8 Conversation tests: a simulated guest with a goal talks to the agent over several turns; the database decides whether the goal was reached. They found invented names and head counts in bookings; the code now checks that both came from the guest
  - [x] 11.9 Own small model: LoRA fine-tuning of Qwen3 1.7B on checked answers of the large model, fully local (see below)
  - [x] 11.10 Answers are read aloud sentence by sentence while they are still being written; a confirmation dialog comes with a sentence; if the model twice answers without looking anything up, the workflow does the lookup itself. A plain "yes" continues the last offer, the booked day is compared with the day the guest named, and a false "it is booked" never reaches the guest

- [x] **Version 12 – Fast, resilient and self-critical**
  - [x] 12.1 Fast and resilient: known questions are answered from checked answers without the model; an answer keeps being written when the page is reloaded or the connection drops, and the app picks it up again; stop button; conversations survive a restart (3 days); if the model fails, the workflow answers from what it has looked up; every price and every named place in an answer is checked in code
  - [x] 12.2 Hotel plan: occupied rooms glow, rooms with problems stand out in red with the kind of problem and how long it has been open, guests appear as figures in their rooms
  - [x] 12.3 Room control: light, temperature, blinds, scenes, "do not disturb" – by click or in the chat; clear commands work without the model
  - [x] 12.4 The whole trip: online check-in with room choice on a floor plan and wishes, the phone as a key (simulated), lobby or straight up, look back at the stay
  - [x] 12.5 Big orders: one message with several wishes becomes one plan; everything is checked first, confirmed once, and booked completely or not at all
  - [x] 12.6 Forecast and prices: expected occupancy for 60 nights (regression on simulated history, compared with "like last week"), price proposals a person accepts
  - [x] 12.7 Shift plan at the push of a button: covers the expected workload with 11 hours of rest and days off, shown as a comparison before it is saved
  - [x] 12.8 Unhappy guests: a score with reasons from waiting times, repeated problems and the tone of messages; a proposed gesture that a person gives
  - [x] 12.9 Knowledge gaps: unanswered questions are grouped, a person writes down the fact, the model words it, code checks it; the entry is known at once and becomes a test case
  - [x] 12.10 Time travel: continue a stored run from any step with a changed instruction or tool result, both answers side by side
  - [x] 12.11 Self-improvement: the app looks for its own mistakes, proposes a rule and tests old against new on unseen cases, everyday questions and attacks; adopted only by a person
  - [x] 12.12 Own small model, admission exam: a second training round and an exam with rules fixed beforehand; it answers simple questions only if it passes. Result: 98 of 107 instead of 85, five times as fast as the large model, but 3 of 79 delivered answers wrong where 3 % were allowed – so it stays in the lab
  - [x] 12.13 Guest mood that listens (0.34.1): three levels (calm, upset, furious) instead of one, false alarms on everyday sentences down from 23 of 260 to 1 of 130; annoyed and furious simulated guests in five languages; a promise followed by a question no longer hides a missing request
  - [x] 12.14 Clearer texts (0.34.2): room-service orders say that the amount goes on the room bill; the guest mood page has its own choice of who decides for the front desk
  - [x] 12.15 Known weaknesses (0.34.3): polite wishes reach the right team without a model, the hotel writes in the language the guest uses, cleaning complaints go to housekeeping, "not meant that way" in the guest mood view
- [x] **Version 13 – Guests may change their mind** (0.35.0): cancel or change orders and requests, "the problem is still there", stock with reorder proposals, a coin trial on whether apologies work, a tone detector that learns from corrections, and harder simulated guests (typos, dialect, mixed languages, several wishes)
- [x] **Version 14 – Plain wishes need no language model** (0.36.0): "two towels, please" is done at once by code that acts only if it understands every word; price limits are checked against the menu, a heater that stays cold calls maintenance, typos are corrected before routing, and a sealed set of 40 messages measures progress (`python -m app.evals.cli frozen`)
- [x] **Version 15 – Admitting what it does not know** (0.37.0): before answering a question about the house, the model has to point to the sentence that decides it and code checks whether that sentence can; open questions go to the front desk and show up as knowledge gaps. Dishes a guest is allergic to are removed from the menu before the model reads it
- [x] **Version 16 – A second yes for allergies** (0.38.0): if a dish does not go with an allergy the guest named in the chat or agreed to have saved, the order needs a separate confirmation of the warning, on every way to the kitchen (chat, menu in the app, changes, orders without the model); the server refuses it otherwise. Recognition in five languages that understands what a "no" refers to ("a nut allergy but no lactose intolerance"), and an honest "we cannot check that" for allergies the menu says nothing about; an order for a dish nobody named or looked up is refused, and the model can no longer promise that a dish is "safe" for an allergy the menu does not list (`python -m app.evals.cli allergies`)
- [x] **Version 17 – Honest waiting times** (0.39.0): the delivery time is calculated from the open orders, the cooks on duty, breaks and the restaurant instead of always "25–35 minutes". The guest sees it before ordering, can ask for it at any time, and hears from the hotel first if it will take longer. The simulated kitchen got real capacity, and the promise never sees how long a dish will really take. Measured with `python -m app.evals.cli waits`: on busy days 99 % of the promises hold instead of 38 %

</details>

## Principles

- Modular, testable, runnable after every phase
- No real hotel or guest data, no real transactions
- No secrets in the repository — configuration via local `.env` (never committed)
- Confirmation before every state-changing action; escalation for critical cases
- Transparent agents: observable state instead of hidden reasoning

## Getting started

Requirements: Python ≥ 3.11 (3.12 recommended), Node.js ≥ 22, [Ollama](https://ollama.com) with a tool-calling model.

```bash
# 1. Models (defaults, change via .env)
ollama pull qwen3:8B
ollama pull qwen3-embedding:0.6b

# 2. Backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install -e ".[voice]"      # optional: microphone in the guest chat (local Whisper)
.venv/bin/pip install -e ".[tts]"        # optional: natural voice for read-aloud answers (Piper, GPL-3.0, separate process)
.venv/bin/python -m app.voice.speaker download   # the five female voices, ~460 MB, checksums verified
.venv/bin/python -m app.db.seed          # optional: the app also creates the DB on first start
.venv/bin/uvicorn app.main:app --reload --port 8010 --timeout-graceful-shutdown 3
```

```bash
# 3. Frontend (second terminal) – proxies /api to the backend on :8010
cd frontend
npm ci
npm run dev                                # http://127.0.0.1:5180
```

The web app has three areas: **Gast** (the hotel app – pick a fictional in-house guest at the top, or „Ohne Zimmer“ to book one), **Team** (overview, tasks, hotel plan, shifts, handover, report) and
**AI Lab** (every agent run as a trace with a live workflow graph, intent, model and tool calls with
inputs/outputs, timings, tokens and sources · the agent state and memory of the current session · a RAG
playground). Switch on **Learning** in the header for explain buttons throughout the app.

Things to try: open **Team** (top), pick a staff member and work through the requests the AI created · switch the UI language (top right) and write in French, Spanish or Italian · *„Zwei Club Sandwiches aufs Zimmer“* (confirmation dialog) · *„Bitte buche mir einen Late
Check-out bis 12 Uhr“* · *„Ich esse vegetarisch, merk dir das“* (consent, then visible under „Was ich mir
merke“) · *„Es riecht nach Rauch im Flur“* (deterministic escalation).

On first start the backend builds the RAG index from `data/knowledge_base/` with the embedding model
(~2 s) and stores it in `data/vectorstore/` (git-ignored). It is rebuilt automatically when a document changes.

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

Evaluations (real model, results appear in AI Lab → Evaluation; `benchmark` writes a Markdown report to `data/runtime/evals/`):

```bash
.venv/bin/python -m app.evals.cli agent --label baseline         # 30 cases, a few minutes
.venv/bin/python -m app.evals.cli agent --mode simple --label mvp # compare with the MVP loop
.venv/bin/python -m app.evals.cli agent --suite conversation      # whole conversations with a simulated guest
.venv/bin/python -m app.evals.cli retrieval --chunk-size 400      # retrieval only, seconds
.venv/bin/python -m app.evals.cli benchmark --modes workflow,hybrid,multi   # 25 guest requests, ~20 min
.venv/bin/python -m app.evals.cli day --modes workflow,hybrid             # a simulated hotel day per architecture (7.3)
```

Voice: with the `voice` extra installed, the guest chat shows a microphone button. The first recording
downloads the Whisper model to `data/models/` (git-ignored). Speech-to-text benchmark (macOS, uses `say`):

```bash
.venv/bin/python -m app.voice.bench --models base,small
```

Own small model (optional, Apple silicon only; about 1 GB, everything stays in the git-ignored `data/models/lora/`).
The large model writes the examples, code checks them, the small model learns from the rest:

```bash
python3.12 -m venv data/models/lora/venv && data/models/lora/venv/bin/pip install 'mlx-lm[train]==0.32.2'
data/models/lora/venv/bin/hf download mlx-community/Qwen3-1.7B-4bit --local-dir data/models/lora/base
(cd backend && .venv/bin/python -m app.training.build data)     # ~40 min with qwen3:8B, can be interrupted
(cd backend && .venv/bin/python -m app.training.build more)     # second round: questions about numbers, near misses
(cd backend && .venv/bin/python -m app.training.build export)
backend/app/training/train.sh                                   # training + answers of the small model
(cd backend && .venv/bin/python -m app.training.report)         # result → AI Lab → Eigenes Modell
```

Tests: `.venv/bin/pytest` (backend) and `npm test` (frontend). CI runs both plus a gitleaks secret scan on every push.

### The simulated hotel

**Maison Lumen**, a fictional boutique hotel on the river Lene in the fictional city of Altenbrück:
38 rooms in 5 room types, 20 guests, 20 bookings, 28 menu items with allergens, daily specials,
6 facilities, concierge offers and local places. Booking dates are generated **relative to today**,
so there are always guests in-house, arriving and departing. Re-run the seed to reset all data – or use
**Zurücksetzen** in the team view's hotel plan (the current database is backed up to `data/runtime/backups/` first).

**Test operation (Version 7):** the hotel runs on the real local time of your computer – the time in the app is
always the time on your clock. The hotel plan has the switch **Mitarbeiter simulieren**. The simulated staff then work through
the day by fixed rules (shifts, breaks, alerts, tasks, check-ins); tick *selbst spielen* in the profile bar to
act as one of them yourself. The staff follow rules, not a language model: they are the test setup, the AI front
desk is what is being tested. With **Gäste simulieren** (Version 7.2), simulated guests write to the real AI front
desk in a daily rhythm; every answer is graded against the scenario's correct department. You can of course write
to the front desk yourself at any time. To compare architectures over a whole day without waiting a day, use
`python -m app.evals.cli day` – it moves a separate hotel's clock step by step.
Schema: [`backend/app/db/schema.sql`](backend/app/db/schema.sql).

## Security

No API keys or secrets live in this repository or in the frontend – see [SECURITY.md](SECURITY.md) for the
full baseline (secret scanning, headers, validation, agent boundaries) and the known limitations of this
local lab (no authentication yet, so lab endpoints are disabled with `APP_ENV=production`).

## License

[MIT](LICENSE)
