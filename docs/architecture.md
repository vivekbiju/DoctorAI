# Architecture and data flow

[Back to README](../README.md) · [Operations guide](operations.md) · [Design decisions](design-decisions.md)

## Scope and system boundaries

DoctorAI is a local synthetic-only engineering prototype. Inputs are fixed-choice interviews and generated fictional PDFs. The invented checklist corpus is versioned inside `app/workflow.py`; there is no external medical data, vector database, free-text diagnosis or autonomous treatment. Live provider calls are optional and receive only predefined fictional facts and checklist entries.

### System context

```mermaid
flowchart TB
    User["Local administrator or reviewer"]
    subgraph Local["Local machine / Docker network"]
        UI["Browser: review, interview, benchmark, observability, accounts"]
        HTTP["FastAPI / Pydantic"]
        Auth["Session, RBAC, origin / CSRF middleware"]
        Cases["Case / document / interview operations"]
        Workflow["Python nodes or LangGraph"]
        Eval["Offline evaluation / bounded live comparison"]
        Store["Shared relational repositories"]
        DB[("SQLite OR PostgreSQL")]
        Metric["Process-local telemetry"]
        UI --> HTTP --> Auth
        Auth --> Cases
        Auth --> Eval
        Cases --> Workflow
        Cases --> Store --> DB
        Auth --> Store
        HTTP -.-> Metric
        Workflow -.-> Metric
        Eval -.-> Metric
        Auth --> Metric
    end
    User --> UI
    Workflow --> Adapter["Selector interface"]
    Eval --> Adapter
    Adapter --> Demo["Deterministic selector · no network"]
    Adapter -. "Optional synthetic request" .-> OpenAI["OpenAI API"]
    Adapter -. "Optional synthetic request" .-> Gemini["Gemini API"]
```

### 1. Evidence workflow

```mermaid
flowchart TD
    Start["New draft request"] --> Cache{"Saved draft?"}
    Cache -- Yes --> Return["Return exact saved draft"]
    Cache -- No --> Pending{"Awaiting review?"}
    Pending -- No --> Block["Reject request; no new draft"]
    Pending -- Yes --> Input["Intake: fixed fixture / complete interview / all PDF fields verified"]
    Input --> Valid{"Input prerequisites satisfied?"}
    Valid -- No --> Block
    Valid -- Yes --> Retrieve["Retrieve: TF-IDF + cosine · top-1 score ≥ 0.12"]
    Retrieve --> Policy["Add mandatory DOC-03 review policy"]
    Policy --> Select["Select: demo, Gemini or OpenAI"]
    Select --> Parsed{"Strict evidence_ids JSON parsed?"}
    Parsed -- No --> Block
    Parsed -- Yes --> Gate{"Independent gate: unique IDs, subset of supplied evidence, required fixture ID and DOC-03"}
    Gate -- No --> Block
    Gate -- Yes --> Assemble["Assemble deterministic facts / missing fields / provenance"]
    Assemble --> Save["Transaction rechecks case state and provenance; save draft"]
    Save --> Reviewer["Available for simulated human review"]
```

The optional LangGraph engine runs `intake → retrieve → select → verify` as a bounded linear graph. The evidence workflow is **not** a multi-agent autonomous diagnostic system. The model may return IDs only; output is independently checked before draft persistence. A separate case review records acceptance/rejection; accepting a baseline case is not a clinical approval or proof a draft was generated. The workflow blocks an incomplete guided interview and refuses document-linked draft generation until extracted fields are verified.

### 2. Document processing and provenance

```mermaid
flowchart LR
    F["Generated synthetic PDF"] --> E["PyMuPDF exact text extraction"]
    E --> P["Original bytes + SHA-256 + page / source row"]
    P --> R["Reviewer compares invented strings with original PDF"]
    R --> V{"All observations verified?"}
    V -- No --> B["Block document-linked draft"]
    V -- Yes --> D["Verified report facts enter bounded workflow"]
```

The original PDF is stored with structured observations. No OCR, interpretation of reference ranges or arbitrary file upload is implemented.

### 3. Authentication and authorization

```mermaid
sequenceDiagram
    actor U as Local user
    participant B as Browser
    participant A as FastAPI
    participant DB as Account repository
    U->>B: Enter local credentials
    B->>A: POST login + custom request header
    A->>DB: Lookup account / verify salted scrypt hash
    DB-->>A: Active user and role
    A->>DB: Store SHA-256 of opaque session token + CSRF + expiry
    A-->>B: HttpOnly SameSite=Strict session cookie + CSRF value
    B->>A: Protected request with cookie
    A->>DB: Check session expiry and active user
    A->>A: Enforce server role, origin and CSRF for writes
    alt authorized
        A-->>B: API response
    else blocked
        A-->>B: 401/403 or page redirect
    end
    U->>B: Sign out / change passphrase
    B->>A: Protected logout or password change
    A->>DB: Revoke session(s); record audit event
    A-->>B: Clear cookie
```

Administrators and reviewers share the fictional case queue. Administrators also manage accounts, benchmarks and metrics; reviewers are denied these routes server-side. Account deactivation and credential changes revoke sessions. Login throttling is process-local. The localhost HTTP deployment has no production TLS, MFA or SSO. Usernames in audit rows are attribution strings, not foreign-key-linked immutable identity records.

### 4. Relational entity model

```mermaid
erDiagram
    CASES ||--o{ CASE_EVENTS : records
    CASES ||--o| CASE_DRAFTS : has
    CASES ||--o| CASE_REPORTS : has
    CASES ||--o| CASE_INTERVIEWS : has
    USERS ||--o{ SESSIONS : owns
    CASES {
        text id PK
        text fixture
        text status
        text summary
        text created_at
        int synthetic
    }
    CASE_EVENTS {
        bigint id PK
        text case_id FK
        text event_type
        text occurred_at
        text actor
    }
    CASE_DRAFTS {
        text case_id PK,FK
        text draft_json
    }
    CASE_REPORTS {
        text case_id PK,FK
        binary source_pdf
        text report_json
    }
    CASE_INTERVIEWS {
        text case_id PK,FK
        text interview_json
    }
    USERS {
        bigint id PK
        text username UK
        text role
        binary password_hash
        binary salt
        text created_at
        int active
    }
    SESSIONS {
        text token_hash PK
        bigint user_id FK
        text csrf
        bigint expires_at
    }
    AUTH_EVENTS {
        bigint id PK
        text occurred_at
        text actor
        text action
        text target
    }
```

Case events and state writes are transactional; the draft/report/interview JSON is stored as structured serialized text. Auth events deliberately have no user FK. SQLite tracks case schema version 4 via PRAGMA, while PostgreSQL has its own schema version table (version 1). PostgreSQL uses a transaction-scoped advisory lock to preserve the single-writer guarantees of SQLite, plus repeatable-read case queries. The application enforces synthetic fixture types and state transitions. No silent storage fallback exists.

### 5. Docker and recovery topology

```mermaid
flowchart LR
    Browser["Local browser"]
    subgraph Compose["Docker Compose project"]
        API["DoctorAI non-root container\nFastAPI + LangGraph"]
        SQL[("SQLite volume · default")]
        PG["PostgreSQL 17 · optional\nprivate network, no published port"]
        PGVol[("PostgreSQL data volume")]
        Tool["One-off recovery service\npg_dump / pg_restore"]
        Isolate[("Fresh recovery DB name")]
        API -->|default| SQL
        API -->|postgres overlay| PG
        PG --> PGVol
        Tool --> PG
        Tool --> Isolate
    end
    Browser -->|"127.0.0.1:8000 (or custom host port)"| API
    Private["Ignored local .env"] -. "live / DB settings" .-> API
    Private -. "database credential" .-> Tool
    Tool --> Archives["Ignored local backups/\ncustom dump + SHA-256"]
    CI["GitHub Actions"] -. "isolated test environment" .-> Compose
```

The backup tool excludes old sessions, restores to a new temporary DB, validates schema and restores data before publishing the archive and checksum. It never overwrites the original database. A retained recovery database can be selected by explicit manual cutover. The application does not implement scheduled backups or automatic cloud deployment.

## Source map

| Area | Source |
|---|---|
| API, middleware, safety gates | [app/main.py](../app/main.py) |
| Selectors, graph and verifier | [app/workflow.py](../app/workflow.py) |
| TF-IDF retrieval | [app/retrieval.py](../app/retrieval.py) |
| Relational schema / backend | [app/store.py](../app/store.py), [app/postgres.py](../app/postgres.py) |
| Account controls | [app/accounts.py](../app/accounts.py) |
| Benchmark / offline evaluation | [app/benchmark.py](../app/benchmark.py), [app/evaluation.py](../app/evaluation.py) |
| Observability | [app/observability.py](../app/observability.py) |
| Backup and restore | [scripts/pg_recovery.sh](../scripts/pg_recovery.sh) |
