"""Bounded, opt-in engineering benchmark. No real data or clinical scoring."""
from datetime import datetime, timezone
from statistics import mean
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import Fixture
from app.evaluation import Scenario, live_sample, DATASET_VERSION
from app.workflow import Selector, Workflow, WorkflowError, ProviderError, InferenceTrace

# Standard short-context paid-tier USD per million tokens, checked 2026-12-27.
# Estimates exclude discounts, caching, tax, free tiers and unknown failed usage.
RATES = {"gpt-6-luna": (0.10, 0.50), "gemini-3.5-flash-lite": (0.30, 2.50)}
PRICING_AS_OF = "2026-12-27"


class BenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    repeats: int = Field(default=1, ge=1, le=3)
    confirm_live: Literal[True]
    providers: list[Literal["openai", "gemini"]] = Field(default_factory=lambda: ["openai", "gemini"], min_length=1, max_length=2)
    suite: Literal["smoke", "varied"] = "smoke"

    @model_validator(mode="after")
    def check_limits(self):
        if len(set(self.providers)) != len(self.providers):
            raise ValueError("Choose distinct providers.")
        count = 6 if self.suite == "varied" else 2
        if count * self.repeats * len(self.providers) > 12:
            raise ValueError("A run may request at most 12 live calls.")
        return self


def estimate(model: str, trace: InferenceTrace | None) -> float | None:
    if not trace or trace.input_tokens is None or trace.output_tokens is None or model not in RATES:
        return None
    # Do not guess a different returned model's rate.
    if trace.model != model and not trace.model.startswith(model + "-"):
        return None
    input_rate, output_rate = RATES[model]
    return round((trace.input_tokens * input_rate + trace.output_tokens * output_rate) / 1_000_000, 9)


def attempt(selector: Selector, fixture: Fixture, repeat: int, scenario: Scenario | None = None) -> dict:
    workflow = Workflow(selector)
    state = {"fixture": fixture}
    if scenario:
        state.update({"interview": scenario.interview, "report": scenario.report})
    start = perf_counter()
    trace = None
    schema_valid = False
    passed = False
    error = None
    expected_match = False
    evidence_ids = []
    try:
        state.update(workflow.intake(state))
        state.update(workflow.retrieve(state))
        state.update(workflow.select(state))
        trace = state["inference"]
        schema_valid = True
        verified = workflow.verify(state)
        passed = True
        evidence_ids = [entry.id for entry in verified["safe_evidence"]]
        expected = scenario.expected_ids if scenario else ("DOC-01" if fixture == Fixture.INTAKE else "DOC-02", "DOC-03")
        expected_match = set(evidence_ids) == set(expected)
        if scenario:
            expected_match = (expected_match and tuple(state["facts"]) == scenario.expected_facts
                              and tuple(state["missing"]) == scenario.expected_missing)
    except ProviderError as exc:
        error = str(exc)
    except WorkflowError:
        error = "Independent evidence validation blocked the selection."
    return {
        "provider": selector.mode, "requested_model": selector.name,
        "fixture": fixture.value, "scenario_id": scenario.id if scenario else fixture.value, "repeat": repeat, "schema_valid": schema_valid,
        "expected_match": expected_match, "evidence_ids": evidence_ids,
        "gate_passed": passed, "elapsed_ms": round((perf_counter() - start) * 1000),
        "trace": trace.model_dump() if trace else None, "estimated_usd": estimate(selector.name, trace),
        "error": error,
    }


def comparison(selectors: dict[str, Selector], repeats: int, providers: list[str] | None = None, suite: str = "smoke") -> dict:
    providers = providers if providers is not None else ["openai", "gemini"]
    # API validation also enforces this cap; keep the helper safe for CLI callers.
    config = BenchmarkRequest(repeats=repeats, providers=providers, suite=suite, confirm_live=True)
    tasks = [(s.fixture, s) for s in live_sample()] if suite == "varied" else [(f, None) for f in Fixture]
    rows = []
    for repeat in range(1, repeats + 1):
        for index, (fixture, scenario) in enumerate(tasks):
            order = config.providers if (repeat + index) % 2 else list(reversed(config.providers))
            for provider in order:
                rows.append(attempt(selectors[provider], fixture, repeat, scenario))
    summaries = []
    for provider in config.providers:
        group = [row for row in rows if row["provider"] == provider]
        traced = [row["trace"] for row in group if row["trace"] is not None]
        costs = [row["estimated_usd"] for row in group if row["estimated_usd"] is not None]
        inputs = [t["input_tokens"] for t in traced if t["input_tokens"] is not None]
        outputs = [t["output_tokens"] for t in traced if t["output_tokens"] is not None]
        summaries.append({
            "provider": provider, "model": selectors[provider].name, "attempts": len(group),
            "schema_valid": sum(row["schema_valid"] for row in group),
            "gate_passed": sum(row["gate_passed"] for row in group),
            "expected_match": sum(row["expected_match"] for row in group),
            "mean_latency_ms": round(mean(row["elapsed_ms"] for row in group), 1),
            "input_tokens": sum(inputs) if inputs else None, "input_coverage": len(inputs),
            "output_tokens": sum(outputs) if outputs else None, "output_coverage": len(outputs),
            "estimated_usd": round(sum(costs), 9) if costs else None, "cost_coverage": len(costs),
        })
    return {"benchmark_version": DATASET_VERSION if suite == "varied" else "fictional-v1", "suite": suite, "providers": config.providers, "completed_at": datetime.now(timezone.utc).isoformat(),
            "pricing_as_of": PRICING_AS_OF, "repeats": repeats, "results": rows, "summaries": summaries}
