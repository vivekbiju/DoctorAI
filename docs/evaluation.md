# Evaluation and reproducible engineering evidence

[Back to README](../README.md)

## Offline scenario suite

Run independently of an API server and without credentials:

```bash
python -m app.evaluation
python -m app.evaluate_retrieval
python -m unittest discover -s tests -v
```

| Category | Expected behaviour | Observed |
|---|---|---:|
| Valid workflows | Exact expected evidence, facts and missing fields; no recommendations; pending review | 30/30 |
| Evidence gate | Reject invalid, duplicated, irrelevant or missing required IDs | 8/8 |
| JSON schema | Reject malformed or out-of-contract selections | 6/6 |
| Input gate | Reject incomplete interviews and unverified/rejected observations | 6/6 |
| **Total** | Deterministic and injected checks, zero LLM calls | **50/50** |

The retrieval smoke test matched **12/12** manually authored queries to their expected top-1 document in a six-document corpus. It does not establish performance on unseen queries or clinical retrieval.

These results were reproduced for this repository in an offline environment on 28 December 2026. The local suite ran 80 tests: 76 passed and 4 skipped due to unavailable PostgreSQL server and optional LangGraph. [GitHub Actions v0.16.0 run](https://github.com/vivekbiju/DoctorAI/actions/runs/52201750437) completed successfully on three jobs, including PostgreSQL integration and isolated recovery. CI status is linked dynamically in the README.

## Private AWS smoke observation

On 29 December 2026, the user verified the private AWS EC2 deployment in London with SQLite, LangGraph and deterministic selector (v0.16.0). The dashboard displayed **50/50 scenarios passed** (30 valid workflows, 8 evidence gate, 6 JSON schema, 6 input gate), with zero live provider calls. The earlier observability snapshot contained 51 API requests, mean headers-ready latency 11.4 ms, p95 25 ms, zero 4xx and zero 5xx. These are user-observed process-local API metrics on a small interactive session; health probes and monitoring polling are excluded. They are neither client-side end-to-end latency nor a load benchmark or clinical evaluation. The cloud preparation CI also passed, separately verifying offline Docker behavior on a runner. See [cloud deployment guide](cloud-demo.md).

## Live Gemini smoke observation

Observed in the local DoctorAI comparison dashboard, 27 December 2026, using a quick check of two fictional fixtures (three repeats, one provider). These are the user's recorded values, not a new live run or a portable performance guarantee.

| Metric | Recorded |
|---|---:|
| Returned model | gemini-3.5-flash-lite |
| Attempts | 6 |
| Independent evidence gate | 6/6 |
| Expected fixture match | 6/6 |
| JSON shape success | 6/6 |
| Mean end-to-end attempt latency | 1,619.3 ms |
| Input tokens (reported total) | 864 |
| Output tokens (reported total) | 154 |
| Estimated measured cost | USD 0.000644 |

The model selection and provider availability may change. Cost is an estimate from the app's dated pricing snapshot, not actual billed spend. Free tiers, discounts, caching, taxes and unknown failed usage are not included. The OpenAI adapter has automated mock tests, but a successful live OpenAI run is not verified. An earlier access/authentication failure is not evidence of model quality or slower/faster model inference.

### Reproduce an opt-in live comparison

1. Configure local credentials and supported model ID for the desired provider(s); never commit the .env file.
2. Enable live benchmarks with `DOCTORAI_ENABLE_BENCHMARK=1`; restart the local app with live mode.
3. Sign in as administrator and open Model comparison.
4. Choose the quick check (2 fixtures) or varied sample (6 scenarios), provider(s), repeats and acknowledge charges. A run is capped at 12 calls.
5. Export JSON before refreshing for a reproducible run record. It does not modify case data.

Compare providers only on identical fixtures, repeats, pricing assumptions and conditions. Report failures alongside successes, token/cost coverage, latency and returned model. A successful schema or evidence gate is not a medical accuracy measurement.

## Quality and uncertainty

The offline suite is generated and injected, not a held-out cohort. Live sample scenarios come from the existing evaluation suite. A controlled rejection is a pass when the expected rejection occurs. No confidence interval, clinical performance, independent medical validation, or statistically meaningful provider superiority is claimed. The project could next add a larger independently authored held-out synthetic corpus and repeated benchmarking across deployment conditions.
