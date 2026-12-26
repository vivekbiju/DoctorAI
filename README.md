# DoctorAI

A synthetic-data healthcare workflow research prototype and AI engineering portfolio project. Not a medical device, diagnostic service, or treatment tool.

## Phase 1 — foundation

The first milestone is a local FastAPI API and lightweight browser dashboard for predefined fictional cases, with a simulated review workflow and automated tests. Cases and workflow events are saved in a local SQLite database (data/doctorai.db) that survives restarts. No AI inference, authentication, or real patient intake is implemented yet. Do not expose this development server publicly.

### Run locally (Windows PowerShell)

Requires Python 3.11+.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 for the reviewer dashboard, or visit http://127.0.0.1:8000/docs and try POST /v1/cases with {"fixture":"demo-report"}. Then use the returned ID to simulate a review via POST /v1/cases/{case_id}/review.

### Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

macOS/Linux: use python3 -m venv .venv and .venv/bin/python in the equivalent commands.

## Local storage (v0.3.0)

SQLite is included with Python, so no database installation is needed. Tables:
- `cases`: fictional case ID, fixture, status, summary, creation time.
- `case_events`: linked append-only workflow event records, timestamp, simulated actor.

Case changes and events are committed together in a transaction. Concurrent attempts to review the same case can only succeed once. The repository protocol keeps a future PostgreSQL adapter separate from the HTTP layer. This is not a tamper-proof clinical audit log or an authenticated system.

The DB file is ignored by Git. Override its location using the DOCTORAI_DB_PATH environment variable, if needed. In-memory cases from earlier versions are not migrated. Tests use isolated temporary databases.

## Safety boundaries

- Fictional fixtures only. Do not submit real patient information.
- No clinical recommendations or autonomous care decisions.
- A simulated review does not indicate clinical validation.
- Keep secrets out of Git; no API key is required for this milestone.

See [roadmap](docs/roadmap.md) for the next milestones.
