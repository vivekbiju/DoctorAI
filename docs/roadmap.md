# Roadmap

1. Foundation: local API, fictional intake workflow, automated tests.
2. Persistence and UI: local SQLite storage, versioned schema, clinician workspace and review history first; PostgreSQL adapter and explicit reviewer roles later.
3. Document intelligence: synthetic PDFs, exact extraction with source provenance and verification.
4. Agentic workflow: bounded nodes, configurable OpenAI structured-output selector with provider trace, TF-IDF retrieval, persisted structured drafts and independent safety gate; optional LangGraph adapter, verified synthetic PDF extraction and guided fictional interview. Live smoke test requires local API credentials.
5. Evaluation and delivery: held-out synthetic tests, security review, Docker, CI and documentation.
6. Portfolio release: clearly labelled synthetic demo, architecture explanation, measured engineering results.

No real patient use or clinical claims. Any future clinical study or deployment requires separate qualified clinical and regulatory oversight.
