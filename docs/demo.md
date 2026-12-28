# Five-minute portfolio demonstration

[Back to README](../README.md) · [Operations](operations.md) · [Architecture](architecture.md)

Use only an isolated fictional demo. This is not a demonstration of a clinical service.

| Time | Show | Explain |
|---|---|---|
| 0:00–0:40 | Review workspace, create intake example | FastAPI, fixed fixtures and local sign-in; no real patient information |
| 0:40–1:30 | Generate evidence-linked draft | TF-IDF retrieval, bounded graph and independent ID verification; model only selects IDs |
| 1:30–2:15 | Synthetic report extraction and verification | Original bytes, hash, source row and human verification, no clinical interpretation |
| 2:15–3:00 | Model comparison: run 50 scenarios | Offline controls require no credits; distinguish JSON success, gate and expected fixture matching |
| 3:00–3:45 | Admin account and Observability | Server-side role restrictions, request timing and usage coverage; do not show passphrases or keys |
| 3:45–5:00 | CI, PostgreSQL and backup recovery | Tested transactional persistence, non-destructive migration and isolated restore; explain remaining production limitations |

## Screenshots

The repository has an optional **Portfolio preview** GitHub Actions workflow that launches the actual local application with a fresh temporary SQLite database, deterministic selector, invented records and an ephemeral demo administrator. It has no real credentials, account history, patient records or external model calls. The [successful capture run](https://github.com/vivekbiju/DoctorAI/actions/runs/52203730670) produced the screenshots below. The workflow also provides a temporary downloadable artifact.

- [Review workspace](screenshots/review-workspace.jpg) — fictional intake and evidence-linked draft.
- [Document review](screenshots/document-review.jpg) — verified invented laboratory fields and source provenance.
- [Offline evaluation](screenshots/offline-evaluation.jpg) — 50 deterministic and injected engineering checks.

![Offline evaluation results on synthetic scenarios](screenshots/offline-evaluation.jpg)

To generate the same shots locally, install the optional browser dependency separately from runtime dependencies:

```bash
python -m pip install playwright
python -m playwright install chromium
python -m scripts.capture_portfolio
```

Alternatively, set `DOCTORAI_CHROMIUM` to a locally installed compatible Chromium executable. The script uses an ephemeral localhost port and temporary database; it never opens your existing DoctorAI data or takes a screenshot of your private workspace. It writes the images under `docs/screenshots/`. Review images before publishing them. Do not share any screenshots containing real account names, keys, tokens, personal information or sensitive local paths.

## Suggested concise project introduction

DoctorAI is a synthetic-only applied AI engineering prototype that demonstrates constrained retrieval and evidence selection, structured outputs, human-in-the-loop workflow, backend security, PostgreSQL persistence, provider evaluation and operational recovery. I built it to practise the end-to-end engineering lifecycle, not to deliver medical advice or assess clinical performance.
