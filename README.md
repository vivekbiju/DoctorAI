# DoctorAI

A synthetic-data healthcare workflow research prototype and AI engineering portfolio project. Not a medical device, diagnostic service, or treatment tool.

## Phase 1 — foundation

The first milestone is a local FastAPI API and lightweight browser dashboard for predefined fictional cases, with a simulated review workflow and automated tests. Cases and workflow events are saved in a local SQLite database (data/doctorai.db) that survives restarts. By default the evidence workflow uses a deterministic demo selector (no LLM calls). Optional OpenAI inference and LangGraph execution are configurable. Authentication and real patient intake are not implemented. Do not expose this development server publicly.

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

Drafts are saved in the `case_drafts` table (schema version 3). Case changes and events are committed together in a transaction. Concurrent attempts to review the same case can only succeed once. The repository protocol keeps a future PostgreSQL adapter separate from the HTTP layer. This is not a tamper-proof clinical audit log or an authenticated system.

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

To use actual OpenAI inference, set DOCTORAI_MODEL_MODE to openai, DOCTORAI_OPENAI_MODEL to a model ID that supports Chat Completions structured outputs, and OPENAI_API_KEY securely in your local environment. OpenAI API usage is separately billed; only fictional fixtures and invented checklist text are sent. The provider can select IDs, never publish arbitrary generated text. Keep the API key out of Git and screenshots. No live inference is performed by the default configuration; the adapter is tested with a mock transport. The optional LangGraph path is tested when the dependency is available. Do not run live mode unless you intend to incur API usage.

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
- Keep secrets out of Git; no API key is required for this milestone.

See [roadmap](docs/roadmap.md) for the next milestones.
