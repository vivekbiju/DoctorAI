# DoctorAI

A synthetic-data healthcare workflow research prototype and AI engineering portfolio project. Not a medical device, diagnostic service, or treatment tool.

## Phase 1 — foundation

The first milestone is a local FastAPI API and lightweight browser dashboard for predefined fictional cases, with a simulated review workflow and automated tests. No AI inference, database, authentication, or real patient intake is implemented yet. The data store is in-memory and resets on restart. Do not expose this development server publicly.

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

## Safety boundaries

- Fictional fixtures only. Do not submit real patient information.
- No clinical recommendations or autonomous care decisions.
- A simulated review does not indicate clinical validation.
- Keep secrets out of Git; no API key is required for this milestone.

See [roadmap](docs/roadmap.md) for the next milestones.
