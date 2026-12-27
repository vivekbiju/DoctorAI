"""Bounded, opt-in engineering benchmark. No real data or clinical scoring."""
from datetime import datetime, timezone
from statistics import mean
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import Fixture
from app.workflow import Selector, Workflow, WorkflowError, ProviderError, InferenceTrace

# Standard short-context paid-tier USD per million tokens, checked 2026-12-27.
# Estimates exclude discounts, caching, tax, free tiers and unknown failed usage.
RATES = {"gpt-6-luna": (0.10, 0.50), "gemini-3.5-flash-lite": (0.30, 2.50)}
PRICING_AS_OF = "2026-12-27"


class BenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    repeats: int = Field(default=1, ge=1, le=3)
    confirm_live: Literal[True]


def estimate(model: str, trace: InferenceTrace | None) -> float | None:
    if not trace or trace.input_tokens is None or trace.output_tokens is None or model not in RATES:
        return None
    # Do not guess a different returned model's rate.
    if trace.model != model and not trace.model.startswith(model + "-"):
        return None
    input_rate, output_rate = RATES[model]
    return round((trace.input_tokens * input_rate + trace.output_tokens * output_rate) / 1_000_000, 9)


def attempt(selector: Selector, fixture: Fixture, repeat: int) -> dict:
    workflow = Workflow(selector)
    state = {"fixture": fixture}
    start = perf_counter()
    trace = None
    schema_valid = False
    passed = False
    error = None
    try:
        state.update(workflow.intake(state))
        state.update(workflow.retrieve(state))
        state.update(workflow.select(state))
        trace = state["inference"]
        schema_valid = True
        workflow.verify(state)
        passed = True
    except ProviderError as exc:
        error = str(exc)
    except WorkflowError:
        error = "Independent evidence validation blocked the selection."
    return {
        "provider": selector.mode, "requested_model": selector.name,
        "fixture": fixture.value, "repeat": repeat, "schema_valid": schema_valid,
        "gate_passed": passed, "elapsed_ms": round((perf_counter() - start) * 1000),
        "trace": trace.model_dump() if trace else None, "estimated_usd": estimate(selector.name, trace),
        "error": error,
    }


def comparison(selectors: dict[str, Selector], repeats: int) -> dict:
    rows = []
    for repeat in range(1, repeats + 1):
        for fixture in Fixture:
            # Alternate order to reduce systematic ordering bias.
            order = ("openai", "gemini") if (repeat + (fixture == Fixture.REPORT)) % 2 else ("gemini", "openai")
            for provider in order:
                rows.append(attempt(selectors[provider], fixture, repeat))
    summaries = []
    for provider in ("openai", "gemini"):
        group = [row for row in rows if row["provider"] == provider]
        traced = [row["trace"] for row in group if row["trace"] is not None]
        costs = [row["estimated_usd"] for row in group if row["estimated_usd"] is not None]
        inputs = [t["input_tokens"] for t in traced if t["input_tokens"] is not None]
        outputs = [t["output_tokens"] for t in traced if t["output_tokens"] is not None]
        summaries.append({
            "provider": provider, "model": selectors[provider].name, "attempts": len(group),
            "schema_valid": sum(row["schema_valid"] for row in group),
            "gate_passed": sum(row["gate_passed"] for row in group),
            "mean_latency_ms": round(mean(row["elapsed_ms"] for row in group), 1),
            "input_tokens": sum(inputs) if inputs else None, "input_coverage": len(inputs),
            "output_tokens": sum(outputs) if outputs else None, "output_coverage": len(outputs),
            "estimated_usd": round(sum(costs), 9) if costs else None, "cost_coverage": len(costs),
        })
    return {"benchmark_version": "fictional-v1", "completed_at": datetime.now(timezone.utc).isoformat(),
            "pricing_as_of": PRICING_AS_OF, "repeats": repeats, "results": rows, "summaries": summaries}
