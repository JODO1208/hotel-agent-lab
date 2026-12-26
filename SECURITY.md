# Security

Hotel Agent Lab is a public learning project. All hotel, guest and booking data is fictional, and
no real reservations, orders or payments are ever executed.

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository.

## Secrets

- No API keys, tokens, passwords or personal data are committed – ever. Configuration lives in a local
  `.env` (git-ignored); [`.env.example`](.env.example) only contains placeholders and defaults.
- Cloud provider keys are read **only by the backend** and held as `SecretStr` (not printed in logs or reprs).
  The frontend never receives keys and never talks to an LLM directly.
- Every push runs [gitleaks](https://github.com/gitleaks/gitleaks) over the full git history (CI), and
  GitHub secret scanning with push protection is enabled for the repository.
- Local data (SQLite database, vector store, traces, logs, model files) is generated at runtime and git-ignored.

## Application baseline

| Area | Measure |
|---|---|
| Transport/headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, restrictive `Permissions-Policy`, CSP `default-src 'none'` on API responses |
| CORS | Explicit origin allow-list, no credentials, only needed methods/headers |
| Input validation | Pydantic models with length limits and patterns (message ≤ 2000 chars, room `^\d{3}$`, session id `^[A-Za-z0-9_-]{1,64}$`) |
| SQL | Parameterised queries only |
| Agent boundaries | Guest room bound via server-side context (the model cannot read other rooms); model/tool call limits; run timeout; maximum answer length; bookings only with a name and head count the guest stated; tool errors handled; no hidden reasoning exposed |
| Side effects | Simulated only; state-changing actions are limited to demo service requests |
| Agent workflow | Room service can only be ordered when the guest's message asks for it (or confirms an order the agent just offered) – enforced in the tool guard, in addition to the confirmation dialog. Emergencies detected by deterministic rules (no LLM) in all five supported languages (de, en, fr, es, it), with fixed, pre-translated safety instructions; tool allow-list per intent enforced in code; validator blocks ungrounded answers and promised-but-missing actions |
| Human-in-the-loop | Orders, booking changes and storing preferences pause the workflow via LangGraph `interrupt()`; only the guest's request to `/api/chat/confirm` can resume it (the model cannot approve). No writes happen before approval. Only one confirmation-gated action per step (parallel interrupts could otherwise be resumed in the wrong order). A session is bound to one room; new messages are refused while a decision is pending |
| Memory / privacy | Long-term memory only with explicit consent, only allow-listed categories (language, diet, allergy, room, service), max. 80 chars, filter rejects contact/payment/ID data (card numbers, phone, e-mail, IBAN, passwords); visible and deletable by the guest at any time; consent timestamp and purpose stored |
| RAG | Knowledge documents are repository files (trusted); size limit per document; document paths validated; index stored locally and git-ignored. Uploads (planned) will need type/size checks and a review step, because uploaded text can carry prompt-injection content |
| Evaluation | Lab-only endpoints; one run at a time; run ids validated before they become file names; only locally installed models can be selected; every case runs on a throw-away copy of the demo database, results stay local (`data/runtime/evals`, git-ignored) |
| Voice | Audio is processed in memory and never stored or logged; content-type allow-list, size limit (2 MB) and duration limit (30 s, enforced while decoding); max. 3 concurrent transcription requests (429 otherwise); speech recognition runs locally (no cloud STT), read-aloud uses only local OS voices. A transcript is shown to the guest before it reaches the agent; low-confidence transcripts are never sent automatically; confirmations stay on-screen buttons (a misheard "yes" cannot approve an order). The guest page must allow `microphone=(self)` in its own Permissions-Policy; API responses keep `microphone=()` |
| External APIs | Simulated by default (no network). Live mode only calls a fixed allow-list of HTTPS hosts (no URLs from model or guest input → no SSRF), no redirects, 4 s timeout, 200 KB response limit, strict Pydantic schemas (only numbers and known codes reach the model – no third-party free text, no prompt injection), currency allow-list, TTL cache. Requests contain only hotel coordinates and currency codes, never guest data. Outages are reported honestly – never replaced by simulated data. Switching modes is a lab-only endpoint. Both APIs need no key; a future keyed API would read it from `.env` as `SecretStr` on the server only |
| Team view | Staff endpoints have no login yet (the acting staff member is a request field, like the simulated guest room) – mounted only in development (`TEAM_API_ENABLED` / `APP_ENV`). Every state change is checked server-side (department, state machine) and written to an activity log. Internal notes and questions are never returned to the guest or the agent. Staff locations are derived from their tasks (room of the current request, otherwise the department's home base) – nobody is tracked. A real deployment needs staff authentication and roles |
| Live updates / feedback | The SSE stream only says "something changed" (a version number) – no data; it is part of the dev-only team API. Routing feedback contains guests' messages and is lab-only; feedback cases are stored locally under `data/runtime` (git-ignored) |
| Online booking, bill, check-out | Names may contain only letters, spaces, hyphens and apostrophes (a name ends up in the agent's prompt); no contact or payment data is asked for or stored; the server recalculates every price and refuses if it differs from the one the guest saw; availability is checked again inside the write transaction |
| Stored runs | Runs are kept for 30 days in a git-ignored local database; e-mail addresses, phone and card numbers are masked before storing; messages and answers leave the app in the OpenTelemetry export only when explicitly ticked; lab-only |
| Prompt workshop | Edited instructions are used only inside evaluation runs on throw-away databases, never for guests; length and placeholders validated |
| Fine-tuning | Training examples come from fictional hotel facts only, never from guest messages; data, model and adapter stay local and git-ignored |
| Conversations on disk | The agent needs the wording, so conversations cannot be masked like stored runs. They stay in their own git-ignored database for 3 days at most; "new conversation" deletes them at once. The number of answers written at the same time is limited (429) |
| Online check-in | Booking code and last name are sent only in POST bodies, never in an address. The same error for a wrong code and a wrong name; 10 wrong attempts in 5 minutes lead to 429. On the guest's device the key stays in local storage and can be removed |
| Room control | Simulated devices, no real door. A guest can only switch the room they are bound to; limits (temperature, times) are checked in code, not by the model |
| Big orders | Every part is checked before the dialog and again inside the bookings. If one part fails or the power goes off halfway, everything already booked is taken back |
| Prices and shifts | The forecast and the shift planner only make proposals. Prices and shifts change when a member of the team accepts them; confirmed bookings keep their price |
| Mood of guests | Only upset messages leave a signal: the strength and a quote of at most 160 characters (no quote if the text contains contact or payment data). Deleted after 48 hours, visible to the team only. Every signal comes with its reason; a gesture is always given by a person |
| Knowledge entries | Facts come from a person; the model only words them, and code refuses numbers or "free of charge" that the person has not written. Entries stay in a git-ignored folder next to the documents of the repository and can be removed |
| Self-improvement | The model may propose one short rule; code refuses rules that touch the safety rules, name tools or contain numbers. A rule is tested against attacks as well and goes live only when a person adopts it; it can be taken back at any time |
| Time travel | Continues a stored run in memory on a copy of the database; nothing reaches the hotel. Lab-only |
| Own small model | Separate process, bound to 127.0.0.1 on a random port, ends with the app. Works only with the exact weights that passed the exam; every answer is checked in code; questions are not logged |
| Error handling | Generic error messages to clients; details only in local logs/traces |
| Production mode | `APP_ENV=production` disables `/docs`, `/openapi.json` and all lab endpoints (traces, booking lists) |
| Dependencies | Dependabot for pip, npm and GitHub Actions; least-privilege CI permissions |

## Known limitations (local lab, not production-ready yet)

- **No authentication.** The simulated "logged-in guest" is a request field. Lab endpoints are therefore only
  enabled in development. Before any public deployment, real guest authentication and an authenticated
  admin area are required.
- **No rate limiting per guest** yet – only the number of simultaneous answers is limited. LLM calls are expensive; add a limiter (or a reverse proxy limit) before exposing the API.
- **Prompt injection** can still influence the model's wording; it cannot bypass server-side checks
  (room binding, tool allow-lists, validation, limits, human-in-the-loop confirmations).
- Long-term preferences persist in the local SQLite database (git-ignored), unencrypted.
- Allergies are health data (a special category under GDPR). This demo stores them only with explicit consent and only fictional guests exist; a real deployment would additionally need a legal basis, retention limits and access control.
