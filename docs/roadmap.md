# Roadmap

1. Foundation: local API, fictional intake workflow, automated tests.
2. Persistence and UI: local SQLite storage, versioned schema, clinician workspace and review history first; PostgreSQL adapter and explicit reviewer roles later.
3. Document intelligence: synthetic PDFs, exact extraction with source provenance and verification.
4. Agentic workflow: bounded nodes, configurable OpenAI structured-output selector with provider trace, TF-IDF retrieval, persisted structured drafts and independent safety gate; optional LangGraph adapter, verified synthetic PDF extraction and guided fictional interview. OpenAI and Gemini share an interface and an opt-in bounded comparison dashboard with JSON export. Live smoke tests require local API credentials.
5. Evaluation and delivery: implemented 50 deterministic/injected synthetic cases and a selectable, bounded live sample; Docker and GitHub Actions definitions implemented with offline container health/persistence smoke checks; local login, scrypt password hashes, session/CSRF checks, admin/reviewer permissions and attributed case reviews implemented; next: verify updated CI, held-out evaluation, account lifecycle and production security review.
6. Portfolio release: clearly labelled synthetic demo, architecture explanation, measured engineering results.

No real patient use or clinical claims. Any future clinical study or deployment requires separate qualified clinical and regulatory oversight.
