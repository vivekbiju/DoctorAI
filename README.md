# DoctorAI — synthetic workflow research prototype

[![DoctorAI CI](https://github.com/vivekbiju/DoctorAI/actions/workflows/ci.yml/badge.svg)](https://github.com/vivekbiju/DoctorAI/actions/workflows/ci.yml)
[![AWS demo CI](https://github.com/vivekbiju/DoctorAI/actions/workflows/cloud-demo.yml/badge.svg)](https://github.com/vivekbiju/DoctorAI/actions/workflows/cloud-demo.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688)
![LangGraph](https://img.shields.io/badge/LangGraph-orchestration-225A50)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1)

**An end-to-end applied AI engineering portfolio project.** DoctorAI demonstrates a constrained evidence-selection workflow, provider abstraction, reproducible evaluation, access control, relational persistence, observability and recovery. It uses invented case fixtures and documentation checklists only.

> **Research prototype, not medical software for clinical use.** No real patient information, arbitrary patient uploads, diagnosis, treatment or prescriptions. A human records a simulated review decision; the system does not make care decisions.

## What it demonstrates

| Engineering area | Implementation |
| --- | --- |
| API and frontend | FastAPI, Pydantic, lightweight HTML/CSS/JavaScript reviewer workspace and guided fictional interview |
| Retrieval and orchestration | Sparse TF-IDF / cosine retrieval over six invented documents; optional LangGraph execution; explicit input and evidence-ID gates |
| Provider abstraction | Deterministic offline selector, OpenAI and Gemini adapters with structured JSON evidence selection and provider telemetry |
| Document intelligence | Generated synthetic PDFs, PyMuPDF extraction, source SHA-256, exact page/row provenance and simulated field verification |
| Model evaluation | Offline deterministic/injected suite, opt-in live comparison, latency, tokens, cost estimates and JSON/gate/fixture-match coverage |
| Security | Local administrator/reviewer roles, hashed passphrases, sessions, CSRF checks, revocation and attributed audit history |
| Data and operations | SQLite or PostgreSQL, migration, verified backup/restore, bounded API/provider metrics, Docker Compose, GitHub Actions | 
| Cloud deployment | CloudFormation, Amazon EC2, encrypted EBS, IAM instance profile and authenticated Systems Manager port forwarding; verified private offline demonstration |

## Product preview

![DoctorAI review workspace with an evidence-linked fictional draft](docs/screenshots/review-workspace.jpg)

Captured from an isolated offline synthetic demo. [Document review and evaluation screenshots](docs/demo.md#screenshots).

## Architecture at a glance

```mermaid
flowchart LR
    U["Administrator / reviewer"] --> W["Browser workspace"]
    W --> API["FastAPI + session / RBAC / CSRF"]
    API --> F["Fictional intake / PDF fixtures"]
    F --> I["Input gate"]
    I --> R["TF-IDF retrieval"]
    R --> S["Selector interface"]
    S --> D["Demo"]
    S --> G["Gemini"]
    S --> O["OpenAI"]
    D --> V["Independent evidence gate"]
    G --> V
    O --> V
    V --> P["Persist structured draft"]
    P --> H["Simulated human review"]
    API --> DB[("SQLite or PostgreSQL")]
    P --> DB
    H --> DB
    API -.-> M["Local metrics"]
```

The selector returns only allowed evidence IDs. Facts, missing information and final draft structure come from application code, not model-generated clinical text. The independent verifier can reject even schema-valid output. See [architecture and data flow](docs/architecture.md) for workflow, authentication, data model and deployment diagrams.

## Evidence and validation

| Check | Observed result | Scope |
| --- | --- | --- |
| Offline evaluation | **50/50 scenarios passed** | 30 valid workflows + 20 controlled rejection checks; zero live calls |
| Retrieval smoke test | **12/12 top-1 matches** | Hand-written queries over six invented documents |
| Automated test suite | **80 passed, 4 skipped** in the local dependency-limited environment | Includes API, authorization, workflow, migration and recovery safeguards; skipped PostgreSQL integration/LangGraph tests run in CI |
| GitHub Actions | **All three jobs passed** in [v0.16.0 run](https://github.com/vivekbiju/DoctorAI/actions/runs/52201750437) | Python/real PostgreSQL tests, Docker persistence, real PostgreSQL backup and isolated recovery |
| AWS private demo | **50/50 offline checks; 51 sampled API requests, 11.4 ms mean, 25 ms p95, zero HTTP errors** | User-observed cloud smoke session on 29 Dec 2026; server-side headers-ready latency, not a load test or full client latency |
| AWS deployment CI | **Passed** in [cloud-demo run](https://github.com/vivekbiju/DoctorAI/actions/runs/52369493590) | Infrastructure lint, isolated Docker workflow and persisted data after recreation |
| Live Gemini smoke run | 6/6 JSON shape, independent gate and expected-fixture checks; mean 1,619.3 ms | User-observed quick check of two synthetic fixtures × three repeats; not a clinical or generalisation result |
| OpenAI | Adapter and mock transport tested | Successful live inference is not verified; requires API access/credits |

Live Gemini smoke telemetry: 864 reported input tokens, 154 reported output tokens, estimated USD 0.000644 for six attempts using the app's historical pricing snapshot (not an invoice). This is a small local observation, not a replicated benchmark; no provider ranking is claimed. Details, reproducible commands and interpretation: [evaluation](docs/evaluation.md).

## Verified AWS private demo

The prototype was deployed and tested in AWS London (`eu-west-2`) using the CloudFormation template, an EC2 instance and authenticated Systems Manager port forwarding. The deployed application used SQLite, LangGraph and the deterministic selector, with no provider credentials or public inbound access. The 29 December 2026 walkthrough confirmed an authenticated dashboard, offline evaluation and application metrics. See [deployment and cleanup guide](docs/cloud-demo.md). The instance is intended for short demos; availability is not guaranteed and cloud resources can consume credits even when the app is unused.

## Run the demo (without API credits)

Install Docker with Linux containers, clone the project, and run from the repository root:

```bash
docker compose up --build -d --wait
docker compose exec doctorai python -m app.accounts create demo-admin --role admin
```

Choose a unique passphrase at the masked prompt (15+ characters). Open **http://127.0.0.1:8000**, sign in, create a fictional intake or report example, generate an evidence-linked draft and record a simulated review. Open **Model comparison → Run 50 scenarios** for free offline evaluation.

The base compose profile uses SQLite + deterministic selector + LangGraph, without provider credentials. If port 8000 is occupied, change only the host port in the localhost binding. Keep the service local. Do not use `docker compose down -v` unless you intend to delete data.

For existing PostgreSQL/Gemini workspaces on Windows, use `doctorai-postgres.cmd` (after initial setup) instead of the native SQLite launcher. See the [operations guide](docs/operations.md) for configuration, migration, backup, recovery, provider settings and tests. API keys remain in the ignored local `.env`; live calls may incur charges.

## Documentation

- [Architecture, workflows, ERD and deployment](docs/architecture.md)
- [Design decisions and limitations](docs/design-decisions.md)
- [Evaluation evidence and reproduction](docs/evaluation.md)
- [Setup, administration and recovery runbook](docs/operations.md)
- [Portfolio demo script and screenshots](docs/demo.md)
- [AWS private-demo deployment and cleanup](docs/cloud-demo.md)
- [Implementation roadmap](docs/roadmap.md)

## Repository layout

```text
app/main.py           FastAPI routes and security middleware
app/workflow.py       Workflow nodes, selectors, verification
app/retrieval.py      Sparse TF-IDF index
app/reports.py        Synthetic PDF generation / extraction
app/interview.py      Fixed-choice interview state
app/accounts.py       Authentication, roles, lifecycle and audit
app/store.py          Relational case operations and SQLite
app/postgres.py       PostgreSQL storage and transactions
app/database.py       Explicit backend selection
app/evaluation.py     Offline regression scenario suite
app/benchmark.py      Bounded live provider evaluation
app/observability.py  Process-local metrics and redacted events
app/web/              Browser interface
scripts/              Container smoke, backup/recovery and demo tooling
deploy/aws/           CloudFormation template and private demo tooling
tests/                Unit, integration and safeguard tests
docs/                 Portfolio architecture and operations
.github/workflows/    Continuous integration and demo preview
```

## Limitations and next steps

Local deployment and a single private AWS smoke session verified; not a public or production service. No clinical evaluation, external patient uploads or production security certification. Retrieval is sparse lexical ranking on a tiny synthetic corpus, not neural embeddings or medical knowledge. Live results are smoke tests, not statistically robust comparisons. Logs/metrics are bounded and process-local, PostgreSQL uses connection-per-operation and a single advisory writer lock, and backups are manual and unencrypted. Production deployment would require scoped identity/access, TLS, secret management, resource controls, security review and managed backup/monitoring. No shared clinical deployment is proposed.

