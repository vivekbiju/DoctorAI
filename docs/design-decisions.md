# Technical design decisions

[Back to README](../README.md) · [Architecture](architecture.md)

These decisions are appropriate for a small local research prototype. They are not claims of production or clinical readiness.

| Decision | Why | Consequence / next step |
|---|---|---|
| Bounded predefined fictional inputs | Make test behaviours reproducible and keep real patient material out of the system | No unrestricted patient chat, uploads or clinical use |
| Sparse TF-IDF retrieval | Transparent, offline, inexpensive ranking over six invented documents | Lexical matching is insensitive to semantic paraphrases; a larger held-out corpus and embedding comparison would be needed for generalisation |
| Model selects IDs, not clinical text | Constrain model output to explicit retrieved candidates; preserve deterministic facts | Limits the task's expressiveness. Structured JSON alone is not sufficient; the independent gate validates membership, required IDs and uniqueness |
| Optional sequential LangGraph | Explicit nodes and observable workflow state; Python engine allows lightweight offline tests | Current graph is linear and bounded; no agent teams, arbitrary tools or autonomous clinical action |
| Shared selector interface | Run same evidence-selection contract with a deterministic implementation or either live provider | Provider schemas, quota, model availability and prices differ. Failed live calls stop instead of silently falling back |
| FastAPI and thin browser frontend | Easy API inspection, strict Pydantic requests and minimal build dependencies | UI is local, with no separate frontend deployment or multitenant architecture |
| Shared relational repositories | Preserve consistent business rules across SQLite and PostgreSQL | SQLite is convenient; PostgreSQL gives an alternate deployment topology but introduces credentials and operations |
| Transactional single writer | Preserve review and credential invariants across the two backends | PostgreSQL serialises writes with an advisory lock; connection-per-operation and global lock limit scaling |
| Persist source receipts and drafts | Show provenance, support repeat review, avoid a paid call for a stored draft | Two concurrent *new* draft requests may both call the provider before the transaction saves one; no generation single-flight guard |
| Local session-based RBAC | Explicit lifecycle, role boundaries and attribution without a hosted identity dependency | Not MFA, SSO, distributed limiting or independently security-audited. All local reviewers share the synthetic case queue |
| Process-local metrics | Low-complexity visibility without external monitoring cost or data export | No persistent metrics, distributed tracing or alerting; raw request payloads/identifiers excluded from custom metric logs |
| Logical backups with fresh-DB restore checks | Demonstrate recoverability, not simply existence of a backup file | Backup and restore are manual; sidecar checksums are not signatures or encryption. No offsite replication or point-in-time recovery |
| Docker and CI-first | Make setup and verification repeatable without provider credentials | CI is build/test automation, not cloud delivery. Local credentials and Docker volumes are never committed |

## Deployment readiness checklist (not implemented)

Before any **nonclinical shared demo**: dedicated environment; secure TLS and identity; scoped database roles; private secret manager; robust rate limiting and provider budget caps; separate test/staging environments; dependency and application security checks; durable metrics and log retention; encrypted backups and rehearsed recovery; explicit owner/permission review. Keep synthetic fixtures. Do not open the present localhost service to the internet.

Any future clinical use would be a different project requiring separate qualified clinical, privacy, security and regulatory oversight and validation.

## Technical interview talking points

- Explain the difference between parsing structured JSON and verifying an evidence selection. Demonstrate an injected invalid ID that passes JSON shape but is blocked by the independent gate.
- Explain why TF-IDF is used here rather than a neural embedding service, and what evidence would justify changing it.
- Compare SQLite transactions and PostgreSQL advisory locks; explain why a concurrent review can succeed only once.
- Demonstrate migration without overwriting the source, and recovery into a fresh database with old sessions excluded.
- Distinguish offline rejection-test pass rate, live schema pass rate, independent gate pass rate and clinical accuracy. Only the engineering checks are reported.
- Discuss the missing production controls honestly; the strongest portfolio claim is a tested, constrained end-to-end prototype.
