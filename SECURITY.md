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
| Agent boundaries | Guest room bound via server-side context (the model cannot read other rooms); model/tool call limits; run timeout; tool errors handled; no hidden reasoning exposed |
| Side effects | Simulated only; state-changing actions are limited to demo service requests |
| Agent workflow | Emergencies detected by deterministic rules (no LLM); tool allow-list per intent enforced in code; validator blocks ungrounded answers and promised-but-missing actions |
| RAG | Knowledge documents are repository files (trusted); size limit per document; document paths validated; index stored locally and git-ignored. Uploads (planned) will need type/size checks and a review step, because uploaded text can carry prompt-injection content |
| Error handling | Generic error messages to clients; details only in local logs/traces |
| Production mode | `APP_ENV=production` disables `/docs`, `/openapi.json` and all lab endpoints (traces, booking lists) |
| Dependencies | Dependabot for pip, npm and GitHub Actions; least-privilege CI permissions |

## Known limitations (local lab, not production-ready yet)

- **No authentication.** The simulated "logged-in guest" is a request field. Lab endpoints are therefore only
  enabled in development. Before any public deployment, real guest authentication and an authenticated
  admin area are required.
- **No rate limiting** yet – LLM calls are expensive; add a limiter (or a reverse proxy limit) before exposing the API.
- **Prompt injection** can still influence the model's wording; it cannot bypass server-side checks
  (room binding, tool allow-lists, validation, limits). Guest confirmation before bookings/orders (human-in-the-loop interrupts) follows in a later phase.
- Short-term memory and traces live in process memory and are lost on restart.
