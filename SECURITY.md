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
| Error handling | Generic error messages to clients; details only in local logs/traces |
| Production mode | `APP_ENV=production` disables `/docs`, `/openapi.json` and all lab endpoints (traces, booking lists) |
| Dependencies | Dependabot for pip, npm and GitHub Actions; least-privilege CI permissions |

## Known limitations (local lab, not production-ready yet)

- **No authentication.** The simulated "logged-in guest" is a request field. Lab endpoints are therefore only
  enabled in development. Before any public deployment, real guest authentication and an authenticated
  admin area are required.
- **No rate limiting** yet – LLM calls are expensive; add a limiter (or a reverse proxy limit) before exposing the API.
- **Prompt injection** can still influence the model's wording; it cannot bypass server-side checks
  (room binding, tool allow-lists, validation, limits, human-in-the-loop confirmations).
- Short-term memory lives in process memory and is lost on restart; long-term preferences persist in the local SQLite database (git-ignored).
- Allergies are health data (a special category under GDPR). This demo stores them only with explicit consent and only fictional guests exist; a real deployment would additionally need a legal basis, retention limits and access control.
