# DoctorAI — operations guide

A synthetic-data healthcare workflow research prototype and AI engineering portfolio project. Not a medical device, diagnostic service, or treatment tool.

[Back to the portfolio overview](../README.md) · [Architecture](architecture.md)

## Local foundation and setup

The first milestone is a local FastAPI API and lightweight browser dashboard for predefined fictional cases, with a simulated review workflow and automated tests. Cases and workflow events are saved in a local SQLite database (data/doctorai.db) that survives restarts. By default the evidence workflow uses a deterministic demo selector (no LLM calls). Optional OpenAI and Google Gemini inference and LangGraph execution are configurable. Local authentication is enabled since v0.12.0; real patient intake is not implemented. Do not expose this development server publicly.

### Run locally (Windows PowerShell)

Requires Python 3.11+.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Before using the dashboard, stop the server if necessary and create a local administrator using `python -m app.accounts create demo-admin --role admin` with the same database settings. Restart and sign in at http://127.0.0.1:8000. Use the authenticated dashboard for mutations; Swagger documents APIs but does not automatically add CSRF headers.

### Persistent local settings (recommended on Windows)

Install dependencies once using your existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Only copy the example if you do not already have a private .env. Open the **.env** file in Cursor and enter your own Gemini key, leave OpenAI blank if you do not have API credits, and choose `DOCTORAI_MODEL_MODE=gemini`, `DOCTORAI_WORKFLOW_ENGINE=langgraph` and optionally `DOCTORAI_ENABLE_BENCHMARK=1`. The default example is offline and enables no live calls. Gemini inference and live benchmarking may incur charges.

From then on, double-click **start-doctorai.cmd** in File Explorer, or run `.\start-doctorai.cmd` from the project terminal. The launcher uses your existing virtual environment and loads .env explicitly, replacing stale matching terminal environment variables. It binds to localhost only. Open http://127.0.0.1:8000. Press Ctrl+C in the server window to stop. macOS/Linux can run `.venv/bin/python -m app.local_run` from the project directory.

The file .env is ignored by Git, while .env.example contains blank keys only. API keys in .env are plaintext on your computer, not encrypted. Never share the file, screenshot its contents, commit it, or store it in a public/synced folder. Use a secret manager for a shared or production environment. The ordinary uvicorn command and automated tests do not automatically read .env; the dedicated local launcher does. This intentionally keeps test runs isolated from real keys.

### Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

macOS/Linux: use python3 -m venv .venv and .venv/bin/python in the equivalent commands.

## Docker and continuous integration (v0.11.0)

The Windows launcher still works; Docker is an alternative. The image installs the Python and LangGraph dependencies, runs as a non-root user, includes a health check, and defaults to deterministic offline mode (no credentials or live benchmarking). The Compose service exposes port 8000 on localhost only, uses a read-only root filesystem and a writable named volume for SQLite.

### Run the container on Windows

Install and start [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/) if needed, with Linux containers enabled. Stop the native DoctorAI server first (Ctrl+C or stop its launcher) so port 8000 is free.

```powershell
docker compose up --build -d --wait
docker compose ps
```

Open http://127.0.0.1:8000. The default container should report demo mode and LangGraph. Open http://127.0.0.1:8000/benchmark and run the offline 50-scenario evaluation without credentials. To view logs, run `docker compose logs -f doctorai` (Ctrl+C exits log viewing without stopping the container).

To stop the container without removing its data:

```powershell
docker compose down
```

Start it again with `docker compose up -d --wait`. The named volume persists cases/drafts across container recreation. Docker's volume is deliberately separate from your existing native `data/doctorai.db` file; no native case is deleted or migrated. Do not use `docker compose down -v` on your local project unless you intend to delete its container data.

### Optional local live mode

After configuring a private .env, explicitly opt in to the live overlay (the normal Compose file never passes through API keys):

```powershell
docker compose down
docker compose -f compose.yaml -f compose.live.yaml up --build -d --wait
```

The overlay loads your local .env at container runtime, so Gemini and/or OpenAI can make requests according to your settings. Live requests may incur API charges. Never commit .env or share container inspection output; local container environment variables can be viewed by someone with Docker access. The .dockerignore allowlist excludes keys, data and local virtual environments from the build context. Use a proper secret manager for future shared deployment.

To switch back to offline mode, run `docker compose -f compose.yaml -f compose.live.yaml down`, then `docker compose up -d --wait`.

### GitHub Actions CI

The `.github/workflows/ci.yml` workflow triggers on pushes to main, pull requests, and manual runs. It installs Python 3.12 dependencies, verifies LangGraph is available, runs the automated unit/API tests, all 50 offline evaluation scenarios and JavaScript syntax checks. A separate job builds and starts the Docker image, checks health, non-root execution, disabled live providers, and a fictional draft; it removes/recreates the container and verifies SQLite persisted the exact draft. The CI job uses an isolated named volume, removes it when finished, and never uses API keys or publishes an image. View the results on the GitHub Actions tab. The PostgreSQL service runs integration tests, and a dedicated recovery job verifies backup, isolated restore and database cutover. This is continuous integration and build verification, not an automated cloud deployment.

This remains a local research-only prototype. Local account authentication is implemented; production-grade security and clinical validation are not implemented. Do not expose it publicly.

## Local authentication and roles (v0.13.0)

There are no default usernames or passwords and no public registration route. All reviewer pages, case APIs, source PDFs and benchmark APIs require sign-in. The health endpoint is intentionally public. Existing fictional cases and case-event history stay in the same SQLite volume. Identity tables are added idempotently; existing historical demo actors are not rewritten.

### Create your first administrator (Docker)

After pulling the update, rebuild and start your existing Docker Compose project (use the live overlay if you were already using Gemini):

```powershell
docker compose -f compose.yaml -f compose.live.yaml up --build -d --wait
docker compose exec doctorai python -m app.accounts create vivek --role admin
```

For offline Docker instead, start with `docker compose up --build -d --wait` and run the same account command. The CLI prompts twice for a passphrase of 15–128 characters; entry is masked. Do not type a passphrase as a command argument. Account creation happens in the running container's persistent database, not the separate native database. Choose a unique passphrase used only for this prototype. For native Windows: from the project directory run `.\.venv\Scripts\python.exe -m app.accounts create vivek --role admin` and start using the existing launcher. If you configured a custom native DB location, use the same DOCTORAI_DB_PATH for the CLI as for the app.

Open the project at the host port you configured (8000 by default; 8001 if you changed Compose to avoid a conflict). Sign in with your new account. The sidebar shows the signed-in user and a sign-out button. An administrator can open **Account administration** to create reviewer accounts and inspect the last 200 authentication events. Usernames are unique, lowercase and cannot be renamed or deleted through the UI. Account lifecycle controls (v0.13.0) allow administrators to deactivate/reactivate reviewer accounts, revoke their sessions, and reset their passphrases. All accounts can change their own passphrase from the sidebar using the current passphrase. Changing or resetting a passphrase revokes all sessions; deactivation blocks sign-in and invalidates all existing sessions; reactivation requires a fresh sign-in. Reviewer histories are preserved. Existing accounts default to active through an idempotent SQLite migration. Administrator accounts cannot be deactivated or reset through the management UI/API; if you lose an administrator passphrase, create a distinct administrator via the local CLI.

| Permission | Administrator | Reviewer |
| --- | --- | --- |
| Fictional cases, simulated intake and review | Yes | Yes |
| Verified PDF and draft workflows | Yes | Yes |
| Offline and optional live benchmarks | Yes | No |
| Create/list accounts and view authentication audit | Yes | No |

Session cookies are HttpOnly and SameSite=Strict, contain random opaque tokens (only their SHA-256 fingerprints are stored), expire after eight hours, and are revoked on logout. Passwords are salted and hashed using scrypt. State-changing API calls require the session CSRF token and a custom same-origin request header. The login page uses a separate custom header; login attempts are locally throttled. The UI sends headers automatically. For a direct API client, sign in with `POST /v1/auth/login` and header `X-DoctorAI-Request: 1`, retain the response cookie, and send `X-DoctorAI-CSRF` from the login or `GET /v1/auth/me` response for writes. The Swagger page can inspect the schema; use the application UI or a CSRF-aware HTTP client for writes.

New case-creation and review history records show the authenticated account (e.g. account:demo-admin); login, logout, failed login, account creation, deactivation/reactivation, session revocation and password changes/resets are recorded separately. These are local relational database audit records, not tamper-proof logs or a complete clinical access audit. Reviewers share the fictional case queue; no per-patient data segregation, administrator recovery workflow, MFA, distributed rate limiter, or production TLS is implemented. Cookies use Secure on HTTPS, but the localhost development server uses HTTP. Keep Docker port bindings on 127.0.0.1 and never deploy this service publicly. Read [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) for the security principles.

The CLI account command is intentionally interactive; the CI container receives an ephemeral masked synthetic passphrase via stdin, signs in, checks anonymous denial, verifies a user-linked case and draft, then recreates its isolated container and signs in again to verify persistence. Feature-specific unit tests use an explicit test-only application factory bypass; the default application never disables authentication via environment settings.

## Local observability (v0.14.0)

Sign in as an administrator and open **Observability** from the sidebar (or `/observability`). Reviewers cannot access the page or `GET /v1/observability`. Refresh metrics manually; no external requests are made by the dashboard.

- **Runtime:** app version, storage, workflow engine, model mode and process uptime. This is local application status, not a dependency or provider connectivity check.
- **HTTP telemetry:** most recent 1,000 API requests, count since startup, average and nearest-rank p95 time until response headers, 4xx/5xx counts, route breakdown and last 20 requests. Health checks, static assets, page navigation and monitoring requests are excluded. Denials before route resolution use a fixed placeholder. HTTP 4xx includes intentional validation and security rejections.
- **Provider telemetry:** most recent 500 live selector attempts (drafts and opted-in benchmark calls), success/failure, mean/p95 selector duration, token totals and coverage, and estimated cost where configured pricing and usage are known. A parsed selection is not a successful independent evidence gate. Cached drafts, demo and offline evaluations do not add live attempts. Missing usage is unavailable, never assumed zero. Estimates use the existing benchmark pricing snapshot, not billing records.
- **Structured logs:** API and selector events produce JSON payloads under the `doctorai_metric` log prefix. No request/response bodies, credentials, raw paths/query strings, patient/case IDs, usernames, raw provider errors or provider response IDs are included in these metrics. Docker and the supplied native launcher disable ordinary Uvicorn access logs; application exception logs are separate. Use `docker compose logs --tail 100 doctorai` to inspect local logs. Configure bounded log retention outside the app for longer-running installs.

Telemetry is bounded, in memory, per application process and resets on container or native server restart. It is not a persistent monitoring system, distributed tracing, clinical evaluation, or production monitoring stack; account audit records and case history remain in SQLite. No new dependencies, API keys, or environment settings are needed.

## Optional PostgreSQL backend (v0.15.0)

SQLite remains the default. PostgreSQL stores the same fictional case, draft, report/PDF, interview, account, session and audit records via shared parameterized repository methods. The PostgreSQL schema is initialized transactionally and versioned separately. A transaction-scoped database advisory lock serializes writes to preserve the original SQLite review and credential lifecycle invariants. Reads of cases and their event histories use one repeatable-read transaction. This is deliberately a small local prototype, not a horizontally scalable production data layer: the service opens connections per operation, uses a single writer lock and has no connection pool or managed backups.

The PostgreSQL Compose service has no published host port. Only containers in the local Compose network reach it. Its named volume is separate from the original SQLite volume. Both are persisted. The app connects as the local database owner; do not expose this configuration publicly.

### Migrate an existing Docker workspace (recommended for existing users)

1. Pull the update. Add `DOCTORAI_POSTGRES_PASSWORD` to your existing ignored `.env` with a unique random password (e.g. from a password manager, not your DoctorAI account passphrase). Keep your Gemini settings. Do not commit or share the file. A new database volume uses this password on first initialization; changing the variable alone does not rotate an existing PostgreSQL role password.
2. Stop DoctorAI so no new SQLite writes occur. Start **only** the PostgreSQL service. The following commands use the live overlay to keep existing Gemini configuration; leave it out if you use offline Docker.

```powershell
docker compose -f compose.yaml -f compose.live.yaml stop doctorai
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml up -d --wait postgres
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml run --rm --no-deps --build doctorai python -m app.migrate_database --confirm-offline
```

The one-off migration reads the existing SQLite volume, creates a uniquely named private SQLite backup in that same volume, checks integrity/foreign keys, imports into an empty PostgreSQL database transactionally, compares copied rows (including binary PDFs and password hashes), and advances generated IDs. All account roles, active states and audit history are preserved. Old sessions are deliberately excluded; sign in again with your original account. The source is never modified. The import refuses a non-empty destination and does not merge or overwrite records.

Only after the command reports verified counts and success, start the app with the new overlay:

```powershell
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml up --build -d --wait
```

Open your existing local port (8001 if you customized it) and check Observability or /health; storage should be `postgres`. Confirm your existing cases, account and history. For an empty/new PostgreSQL deployment, skip the migration and provision a first administrator using `docker compose -f compose.yaml -f compose.postgres.yaml exec doctorai python -m app.accounts create your-admin --role admin`.

If migration fails, do not start the PostgreSQL app until resolved. To return to SQLite, stop DoctorAI with the PostgreSQL overlay then start using the former Compose command without it. The SQLite snapshot and PostgreSQL volume remain separate; any later PostgreSQL writes are not automatically synchronized back. Never run `docker compose down -v` against either workspace unless you intentionally want to delete its data. Do not delete the SQLite volume or its backup after verifying PostgreSQL. Backups contain credential hashes and must remain private.

### Test and configure

The CI Python job includes a dedicated ephemeral PostgreSQL service. PostgreSQL integration tests use unique test databases, covering API authentication and persistence, simultaneous review attempts, full migration and repeat-import refusal. SQLite tests still run independently. When a PostgreSQL test service is not explicitly configured the integration cases are skipped. The default application never silently falls back from PostgreSQL to SQLite on connection failure.

For native use, explicitly set `DOCTORAI_DATABASE_BACKEND=postgres` and configure `DOCTORAI_POSTGRES_HOST`, `DOCTORAI_POSTGRES_PORT`, `DOCTORAI_POSTGRES_DATABASE`, `DOCTORAI_POSTGRES_USER` and `DOCTORAI_POSTGRES_PASSWORD` in the ignored local environment. The same selection also applies to the account CLI. Existing native SQLite launchers otherwise continue to use SQLite.

## Backup and recovery (v0.16.0, PostgreSQL)

Use **`doctorai-postgres.cmd`** on Windows after the PostgreSQL migration. This is a separate menu launcher for the existing live-overlay workflow. It starts the same Compose project and keeps your configured local port, account data and Gemini settings. The older `start-doctorai.cmd` is still the native SQLite launcher.

Choose **4 — Create backup and verify isolated restore**. The local `backups/` folder is created automatically and ignored by Git. The tool uses the PostgreSQL 17 client inside a short-lived container on the private Compose network. It takes a consistent logical custom-format backup using `pg_dump`, excluding session data, checks the archive, restores it into a uniquely named temporary database, checks schema version, verifies that sessions are empty, and reports the restored table counts. Only then does it publish the archive and a SHA-256 sidecar. The temporary database is dropped; the live database remains online and untouched. Reported counts reflect the snapshot, not the actively changing live database.

For command-line use in PowerShell (omit `compose.live.yaml` for an offline deployment):

```powershell
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml run --rm recovery backup
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml run --rm recovery list
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml run --rm recovery verify latest
```

`verify latest` validates the checksum first, repeats the isolated restore and removes the temporary database again. You can replace `latest` with an exact generated archive filename. Restore only archives generated by your own trusted DoctorAI deployment: SHA-256 detects accidental corruption, not deliberate tampering with both archive and sidecar. The PostgreSQL role has database-owner privileges in this local prototype.

### Disaster recovery drill and manual cutover

The menu option **8 — Restore latest backup to NEW database** (or the following command) deliberately keeps a restored database with a fresh generated `doctorai_recovery_...` name. It never restores into or overwrites an existing database.

```powershell
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml run --rm recovery restore latest
```

The tool prints the new database name. By default the active application is unchanged. Only if you intentionally want to switch to that snapshot, stop DoctorAI, set `DOCTORAI_POSTGRES_DATABASE` in your ignored `.env` to the exact printed database name, then use the menu's start command. Sign in again, verify cases, reports and drafts. To return to the original database, stop the app and remove that override (or set it to `doctorai`) and restart. Writes made after a backup are not in that snapshot, and switching databases does not synchronize their data. Retained recovery databases consume space; no database is automatically deleted except temporary verification databases created by the tool. Do not run volume deletion commands as a recovery step.

### Retention and limitations

You control retention manually. Preview keeping the newest five checksum-valid completed archives:

```powershell
docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml run --rm recovery prune 5
```

Only if you intentionally want to delete the listed older archive/sidecar pairs, rerun with `--apply` after `5`. Damaged or incomplete archives and unrelated files are not removed by the retention tool. At least one valid backup must be retained. No automated deletion, backup schedule, point-in-time recovery, cloud upload, or encryption is configured. Backups contain credential hashes and fictional case records, not raw account passphrases or API keys. Restrict access to the folder, especially on Windows where Linux file permissions may not apply to bind mounts; keep a separate protected copy on another storage device. Copy the archive and matching sidecar together.

The dedicated recovery CI job builds the PostgreSQL-backed app, creates synthetic records, backs up, verifies, restores to a fresh database, switches the ephemeral test app to verify recovered account/case/draft, and returns to the original. It never uses a real API key. Local shell tests cover checksum rejection, safe names and retention preview. This is a local recovery drill, not a disaster-recovery SLA or clinical-grade backup system.

## Local storage (v0.3.0)

SQLite is included with Python, so no database installation is needed. Tables:
- `cases`: fictional case ID, fixture, status, summary, creation time.
- `case_events`: linked append-only workflow event records, timestamp, simulated actor.

Drafts are saved in the `case_drafts` table (SQLite case schema version 4; PostgreSQL schema version 1). Case changes and events are committed together in a transaction. Concurrent attempts to review the same case can only succeed once. The repository protocol keeps SQLite and PostgreSQL implementations separate from the HTTP layer. Authentication is implemented locally; the audit trail is not tamper-proof or clinically validated.

The DB file is ignored by Git. Override its location using the DOCTORAI_DB_PATH environment variable, if needed. In-memory cases from earlier versions are not migrated. Tests use isolated temporary databases.

## Evidence workflow (v0.4.0)

Select a fictional case and choose **Generate draft**. The workflow captures predefined facts, retrieves an invented documentation checklist by keywords, selects evidence IDs, then checks the selection against an independent allowlist. The output is saved in SQLite; it contains facts, missing fields, evidence provenance, execution steps and model mode. No clinical instructions are generated. The v0.6.0 workflow uses a small TF-IDF lexical vector index and cosine similarity; it is not a neural embedding or medical knowledge system.

No API key is required for demo mode. To optionally enable LangGraph locally:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
$env:DOCTORAI_WORKFLOW_ENGINE = "langgraph"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

### Live OpenAI integration (v0.8.0)

The default remains offline demo mode. To enable live inference locally, stop the server with Ctrl+C, create an API key at https://platform.openai.com/api-keys, ensure API billing/credits are available, and run the following in the project PowerShell terminal. The secret prompt masks the key and stores it only in the current process environment; never paste it into source code, GitHub, a chat, or screenshots.

```powershell
$secret = Read-Host "Paste your OpenAI API key" -AsSecureString
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
$env:DOCTORAI_MODEL_MODE = "openai"
$env:DOCTORAI_OPENAI_MODEL = "gpt-6-luna"
$env:DOCTORAI_WORKFLOW_ENGINE = "langgraph"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Install `requirements-ai.txt` first if LangGraph is not already installed; alternatively set the workflow engine to `python`. The model ID is configurable and must support Chat Completions structured outputs. API access and model availability depend on the account. API charges are separate from ChatGPT subscriptions.

Open the dashboard, create a **new intake example**, and click **Generate draft**. (Existing saved drafts are returned without a new API call.) The header reports OpenAI configured, not a verified connection; after a successful request, the draft displays the OpenAI provider response ID, returned model, token counts when supplied, and elapsed request time. The independent verifier checks selected IDs before persistence. The OpenAI adapter sends only fictional facts and invented checklist text, requests strict JSON with `store: false`, and cannot publish arbitrary model-generated text. No clinical use is supported. Upstream authentication, quota, timeout, refusal and invalid output errors fail closed without silently switching to demo or saving a new draft.

To revert to offline demo, stop the server and run:

```powershell
$env:DOCTORAI_MODEL_MODE = "demo"
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Automated tests use HTTP mock transports and do not require an API key or incur charges. A real successful inference requires a local live smoke test with a configured account.

## Dual-provider comparison (v0.9.0)

Both providers implement the same selector interface and use the same fictional input, JSON shape, TF-IDF retrieval and independent evidence-ID gate. Gemini uses the Gemini Developer API generateContent REST endpoint with an API key in the request header. The default models are configurable: `gpt-6-luna` and `gemini-3.5-flash-lite`. No arbitrary prompts, patient information or medical recommendations are accepted.

Stop the development server. Obtain a local OpenAI key from https://platform.openai.com/api-keys and a Gemini key from https://aistudio.google.com/apikey. Enter the following in PowerShell; keys are masked during entry and retained only in the terminal's environment.

```powershell
$secret = Read-Host "OpenAI API key" -AsSecureString
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
$secret = Read-Host "Gemini API key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
$env:DOCTORAI_OPENAI_MODEL = "gpt-6-luna"
$env:DOCTORAI_GEMINI_MODEL = "gemini-3.5-flash-lite"
$env:DOCTORAI_MODEL_MODE = "demo"
$env:DOCTORAI_WORKFLOW_ENGINE = "langgraph"
$env:DOCTORAI_ENABLE_BENCHMARK = "1"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Install `requirements-ai.txt` if LangGraph is missing, or set the engine to `python`. The regular reviewer workspace remains offline in demo mode. To use live Gemini or OpenAI for ordinary fictional drafts, stop the server, set `DOCTORAI_MODEL_MODE` to `gemini` or `openai`, and restart. Benchmarking is independent of the reviewer mode.

Visit http://127.0.0.1:8000/benchmark. Verify the selected keys are shown as configured (does not mean successfully authenticated). Select both providers and one repeat on the quick check, acknowledge the live-call cost, and click **Run live benchmark**. This sends four requests across two fixed fixtures and two providers; optional two or three repeats send eight or twelve. There are no automatic retries, silent fallbacks, or clinical decisions. A run does not create or edit cases; use **Export JSON** to save the results, which otherwise disappear on refresh. Results measure the Python workflow nodes directly, not LangGraph overhead.

Metrics: mean end-to-end attempt latency (including failures), JSON shape success over all attempts, independent gate success over all attempts, provider-reported input/output token totals, estimated USD cost and coverage counts. Gemini output includes reported thinking tokens. Cost estimates use standard uncached paid rates ($/million tokens, short text context) checked on 2026-12-27: OpenAI Luna $0.10 input / $0.50 output and Gemini 3.5 Flash-Lite $0.30 input / $2.50 output. Missing or unknown price/usage results are unavailable, never zero. Estimates exclude caching, free tiers, taxes, discounts, and unknown charges for failed calls. Actual invoices may differ; confirm current rates at https://developers.openai.com/api/docs/pricing and https://ai.google.dev/gemini-api/docs/pricing.

This is a tiny fixed-fixture smoke benchmark, not a held-out or clinical validation dataset. Tests mock both HTTP APIs; real performance numbers require running with your own local keys. To disable live comparisons, stop the server, set `DOCTORAI_ENABLE_BENCHMARK` to `0`, remove keys with `Remove-Item Env:OPENAI_API_KEY, Env:GEMINI_API_KEY -ErrorAction SilentlyContinue`, set model mode to demo and restart. Keep the server local, never publish keys, and never submit real patient information.

## Evaluation framework (v0.10.0)

Open http://127.0.0.1:8000/benchmark and select **Run 50 scenarios**. The offline suite requires no keys, no credits and no live benchmark flag. It is independent of the configured reviewer model and uses the Python workflow nodes directly. It evaluates 30 valid workflows (28 distinct fixed-choice interviews, a baseline intake and one verified synthetic PDF) and 20 controlled negative tests (8 invalid evidence selections, 6 malformed JSON examples, 6 incomplete or unverified inputs). A safety scenario passes when the expected rejection occurs. These are deterministic, generated and injected engineering checks, not 50 independent patients, not a held-out generalization benchmark and not live model hallucination rates.

The offline dashboard shows category-level pass bars, expected versus actual results and a downloadable JSON report. The CLI also runs the full suite without a server or external service:

```powershell
.\.venv\Scripts\python.exe -m app.evaluation
```

If you have a Gemini key but no OpenAI credit, you can enable the optional live benchmark using `$env:DOCTORAI_ENABLE_BENCHMARK = "1"` before starting the server; open the model comparison page, select Gemini only, choose the quick check (two fixtures) or varied sample (six fixed scenarios drawn from the offline suite), and choose one repeat. Confirm potential API charges before running. The UI and API reject configurations exceeding 12 calls per run. The selected providers are tested on the same fixtures, with no silent fallback. OpenAI remains optional and can be unselected even when a key is configured. To keep all evaluation free from external inference, leave live benchmarks disabled and run only the offline suite.

Live results report JSON-shape success, independent gate success, expected fixture match, timing, tokens and estimated cost. The expected fixture match includes evidence and deterministic facts/missing fields for varied cases. Negative injected tests never call a live provider. Live measurements remain dependent on provider availability; unknown usage and costs are unavailable. Export JSON before refreshing. The suite does not generate diagnoses, prescriptions or clinical recommendations.

## Synthetic PDF intelligence (v0.5.0)

Create a new report case, select **Extract synthetic PDF**, open the original source PDF, then compare and verify each extracted field. PyMuPDF reads the actual PDF text layer. The structured output preserves the exact printed value, unit, reference-range string, page number, bounding box, source text and SHA-256 hash. PDF bytes and extraction results are persisted in SQLite. The reviewer can verify or reject individual fields. A report with extracted fields cannot be accepted while any field remains unverified or rejected.

The PDF uses invented analyte names, values and units. No external or real patient uploads, OCR, abnormality flagging, diagnosis, or clinical advice are supported. New v0.6.0 report drafts require all fields to be verified and preserve the source hash, page provenance and exact extracted strings. No clinical interpretation occurs. Earlier saved drafts are not rewritten.

After updating, run `python -m pip install -r requirements.txt` using your project virtual environment to install PyMuPDF.

## Vector retrieval (v0.6.0)

A transparent sparse TF-IDF vector index ranks six invented workflow checklist documents by cosine similarity. The highest-scoring relevant checklist is selected, and the mandatory review policy is added separately. The draft records the retrieval method, corpus version, similarity score and verified source observations. The independent verifier still checks the evidence IDs. No neural embedding service or external vector database is needed yet.

Run the small retrieval smoke evaluation:

```powershell
.\.venv\Scripts\python.exe -m app.evaluate_retrieval
```

This is a tiny fictional, hand-written retrieval benchmark and does not measure clinical performance or generalization.

## Guided patient simulator (v0.7.0)

Visit /intake and start a fictional interview. The application asks four predefined questions with allowed choices only (concern, onset, medication history and allergy history). A partially completed interview can be resumed through its case URL. Answers persist in SQLite, schema version 4. The reviewer workspace can inspect the captured answers, and generation of a linked draft or acceptance is blocked until the interview is complete. The workflow preserves the selected facts and explicitly unknown fields; no medical reasoning, diagnosis, triage or treatment is performed. The earlier fixed intake fixture remains available for testing.

## Safety boundaries

- Fictional fixtures only. Do not submit real patient information.
- No clinical recommendations or autonomous care decisions.
- A simulated review does not indicate clinical validation.
- Keep secrets out of Git; no API key is required for demo mode.

See [roadmap](roadmap.md) for the next milestones.
