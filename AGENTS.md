# DoctorAI development guidance
- Build a portfolio-grade research prototype, not a clinical service.
- Use fictional data only. Never add or process real patient records or secrets.
- No autonomous diagnosis, treatment, prescriptions, triage, or discharge.
- Preserve explicit human review, provenance and fail-closed workflow.
- Keep changes focused, with tests, clear documentation, and reproducible setup.
- Run python -m unittest discover -s tests -v for backend changes.
- Phase 1 uses a local SQLite database; implement authentication and production-grade storage before any shared deployment.
