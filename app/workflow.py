"""Bounded workflow over fictional, versioned fixtures.

The model may select evidence identifiers only. It cannot generate clinical text.
No real patient inputs, web retrieval, diagnostic guidance, or treatment.
"""
from datetime import datetime, timezone
import json
import os
from time import perf_counter
from typing import Literal, Protocol, TypedDict

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.models import Fixture
from app.reports import Report, Observation, Verification
from app.interview import Interview, Answer
from app.retrieval import TfidfIndex


class WorkflowError(Exception):
    """A workflow was blocked, timed out or produced invalid output."""


class ProviderError(WorkflowError):
    """Sanitized provider failure; never expose raw upstream responses."""


class InferenceTrace(BaseModel):
    provider: Literal["openai"] = "openai"
    response_id: str
    model: str
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    latency_ms: int = Field(ge=0)


class Evidence(BaseModel):
    id: str
    title: str
    text: str
    score: float | None = None


class Draft(BaseModel):
    fixture: Fixture
    model_mode: Literal["demo", "openai"]
    model_name: str
    inference: InferenceTrace | None = None
    engine: Literal["python", "langgraph"]
    corpus_version: str = "fictional-v1"
    retrieval_method: str = "keyword-v1"
    report_sha256: str | None = None
    verified_observations: list[Observation] = Field(default_factory=list)
    intake_answers: list[Answer] = Field(default_factory=list)
    interview_version: str | None = None
    facts: list[str]
    missing_fields: list[str]
    evidence: list[Evidence]
    steps: list[str]
    status: Literal["review_required"] = "review_required"
    generated_at: datetime
    clinical_recommendations: tuple[()] = ()


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_ids: list[str]


class ProviderResult(BaseModel):
    selection: Selection
    trace: InferenceTrace | None = None


# Deliberately invented documentation checklist; never clinical guidelines.
CORPUS = (
    Evidence(id="DOC-01", title="Fictional intake checklist", text="Record the stated concern, onset, and context; explicitly record missing fields."),
    Evidence(id="DOC-02", title="Fictional laboratory document checklist", text="Keep every extracted field linked to its original report and mark unverified fields."),
    Evidence(id="DOC-03", title="Review workflow policy", text="All draft summaries require a simulated human reviewer; no care decisions are generated."),
    Evidence(id="DOC-04", title="Software release checklist", text="Run automated tests, build the application and record release versions."),
    Evidence(id="DOC-05", title="Infrastructure backup checklist", text="Keep backup snapshots, test restore, and record database recovery."),
    Evidence(id="DOC-06", title="Accessibility checklist", text="Check keyboard navigation, readable text, and accessible interface labels."),
)
RECORDS = {
    Fixture.INTAKE: {
        "facts": ["Example subject reports a fictional concern.", "Onset is recorded as unknown."],
        "missing": ["Onset", "Medication history", "Allergy history"],
        "query": ["fictional intake checklist concern onset context missing fields"],
    },
    Fixture.REPORT: {
        "facts": ["Example laboratory document is marked fictional.", "This draft uses the predefined case fixture, not the extracted PDF."],
        "missing": ["Specimen date", "Report verification status (see separate document review)"],
        "query": ["fictional laboratory document checklist extracted field original report"],
    },
}
INDEX = TfidfIndex({entry.id: entry.title + " " + entry.text for entry in CORPUS})
BY_ID = {entry.id: entry for entry in CORPUS}


class Selector(Protocol):
    mode: Literal["demo", "openai"]
    name: str
    def select(self, facts: list[str], evidence: list[Evidence]) -> ProviderResult: ...


class DemoSelector:
    mode: Literal["demo"] = "demo"
    name = "deterministic-selector-v1"

    def select(self, facts: list[str], evidence: list[Evidence]) -> ProviderResult:
        return ProviderResult(selection=Selection(evidence_ids=[entry.id for entry in evidence]))


class OpenAISelector:
    mode: Literal["openai"] = "openai"

    def __init__(self, key: str, model: str, transport: httpx.BaseTransport | None = None):
        self.key = key
        self.name = model
        self.transport = transport

    def select(self, facts: list[str], evidence: list[Evidence]) -> ProviderResult:
        allowed = [entry.id for entry in evidence]
        schema = {
            "type": "object",
            "properties": {"evidence_ids": {"type": "array", "items": {"type": "string", "enum": allowed}}},
            "required": ["evidence_ids"],
            "additionalProperties": False,
        }
        payload = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": "Select relevant documentation checklist IDs for the fictional facts. Return only IDs from the supplied list. Include the review policy. Never provide clinical guidance."},
                {"role": "user", "content": json.dumps({"facts": facts, "evidence": [e.model_dump() for e in evidence]})},
            ],
            "response_format": {"type": "json_schema", "json_schema": {"name": "evidence_selection", "strict": True, "schema": schema}},
            "max_completion_tokens": 300,
            "store": False,
        }
        if self.name.startswith("gpt-6"):
            payload["reasoning_effort"] = "none"
        started = perf_counter()
        try:
            with httpx.Client(timeout=30, transport=self.transport) as client:
                response = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}"},
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
                choice = body["choices"][0]
                if choice.get("finish_reason") != "stop" or choice["message"].get("refusal"):
                    raise ProviderError("OpenAI did not complete the selection; no draft saved.")
                selection = Selection.model_validate_json(choice["message"]["content"])
                usage = body.get("usage") or {}
                trace = InferenceTrace(
                    response_id=body["id"], model=body["model"],
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    latency_ms=round((perf_counter() - started) * 1000),
                )
                return ProviderResult(selection=selection, trace=trace)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (401, 403):
                message = "OpenAI authentication or access denied. Check your local API key and project permissions."
            elif status == 429:
                message = "OpenAI rate or quota limit. Check API credits, billing and limits."
            elif status in (400, 404):
                message = "OpenAI rejected the request. Check the configured model and its structured-output support."
            else:
                message = "OpenAI service request failed. Please retry later."
            raise ProviderError(message + " No draft saved.") from None
        except httpx.TimeoutException:
            raise ProviderError("OpenAI request timed out. No draft saved.") from None
        except (httpx.HTTPError, ValidationError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError("OpenAI request failed or returned invalid structured data. No draft saved.") from None


class State(TypedDict, total=False):
    fixture: Fixture
    report: Report | None
    interview: Interview | None
    facts: list[str]
    missing: list[str]
    query: list[str]
    evidence: list[Evidence]
    selected: Selection
    inference: InferenceTrace | None
    safe_evidence: list[Evidence]
    steps: list[str]


class Workflow:
    def __init__(self, selector: Selector, engine: Literal["python", "langgraph"] = "python"):
        self.selector = selector
        self.engine = engine
        self.nodes = (
            ("intake", self.intake),
            ("retrieve", self.retrieve),
            ("select", self.select),
            ("verify", self.verify),
        )
        self.graph = None
        if engine == "langgraph":
            try:
                from langgraph.graph import END, START, StateGraph
            except ImportError as exc:
                raise RuntimeError("Install requirements-ai.txt to enable LangGraph.") from exc
            graph = StateGraph(State)
            for name, node in self.nodes:
                graph.add_node(name, node)
            graph.add_edge(START, "intake")
            graph.add_edge("intake", "retrieve")
            graph.add_edge("retrieve", "select")
            graph.add_edge("select", "verify")
            graph.add_edge("verify", END)
            self.graph = graph.compile()

    def intake(self, state: State) -> State:
        record = RECORDS[state["fixture"]]
        facts = list(record["facts"])
        missing = list(record["missing"])
        interview = state.get("interview")
        if interview is not None:
            if state["fixture"] != Fixture.INTAKE or not interview.complete:
                raise WorkflowError("Complete the fictional interview first.")
            facts = [answer.label for answer in interview.answers if not answer.unknown]
            missing = [answer.field for answer in interview.answers if answer.unknown]
        report = state.get("report")
        if report is not None:
            if state["fixture"] != Fixture.REPORT or not report.observations or any(item.verification != Verification.VERIFIED for item in report.observations):
                raise WorkflowError("Document fields must all be verified before generating a linked draft.")
            facts = ["Fictional report extracted and all fields verified against the source document."] + [f"Verified source row (page {item.source_page}): {item.source_text}" for item in report.observations]
            missing = ["Specimen date (not printed in the fictional fixture)"]
        return {"facts": facts, "missing": missing, "query": record["query"], "steps": ["intake"]}

    def retrieve(self, state: State) -> State:
        hits = INDEX.search(" ".join(state["query"]), limit=1)
        if not hits or hits[0].score < 0.12:
            raise WorkflowError("No sufficiently relevant evidence retrieved.")
        primary = BY_ID[hits[0].document_id].model_copy(update={"score": round(hits[0].score, 4)})
        # Mandatory governance policy is injected separately, not represented as a search hit.
        entries = [primary, BY_ID["DOC-03"]] if primary.id != "DOC-03" else [primary]
        return {"evidence": entries, "steps": state["steps"] + ["retrieve"]}

    def select(self, state: State) -> State:
        selected = self.selector.select(state["facts"], state["evidence"])
        return {"selected": selected.selection, "inference": selected.trace, "steps": state["steps"] + ["select"]}

    def verify(self, state: State) -> State:
        allowed = {entry.id: entry for entry in state["evidence"]}
        ids = state["selected"].evidence_ids
        if not ids or len(ids) != len(set(ids)) or not set(ids).issubset(allowed) or "DOC-03" not in ids:
            raise WorkflowError("Evidence selection failed independent validation.")
        expected = "DOC-01" if state["fixture"] == Fixture.INTAKE else "DOC-02"
        if expected not in ids:
            raise WorkflowError("Relevant fixture checklist is missing.")
        return {"safe_evidence": [allowed[id_] for id_ in ids], "steps": state["steps"] + ["verify"]}

    def run(self, fixture: Fixture, report: Report | None = None, interview: Interview | None = None) -> Draft:
        state: State = {"fixture": fixture, "report": report, "interview": interview}
        if self.graph is not None:
            state = self.graph.invoke(state)
        else:
            for _, node in self.nodes:
                state.update(node(state))
        return Draft(
            fixture=fixture,
            model_mode=self.selector.mode,
            model_name=self.selector.name,
            inference=state.get("inference"),
            engine=self.engine,
            corpus_version="fictional-v2",
            retrieval_method="tfidf-cosine-v1",
            report_sha256=report.sha256 if report else None,
            verified_observations=report.observations if report else [],
            intake_answers=interview.answers if interview else [],
            interview_version=interview.version if interview else None,
            facts=state["facts"],
            missing_fields=state["missing"],
            evidence=state["safe_evidence"],
            steps=state["steps"],
            generated_at=datetime.now(timezone.utc),
        )


def configured_workflow() -> Workflow:
    mode = os.environ.get("DOCTORAI_MODEL_MODE", "demo")
    engine = os.environ.get("DOCTORAI_WORKFLOW_ENGINE", "python")
    if engine not in ("python", "langgraph"):
        raise RuntimeError("Invalid workflow engine.")
    if mode == "demo":
        return Workflow(DemoSelector(), engine)
    if mode == "openai":
        key, model = os.environ.get("OPENAI_API_KEY"), os.environ.get("DOCTORAI_OPENAI_MODEL")
        if not key or not model:
            raise RuntimeError("OpenAI mode requires OPENAI_API_KEY and DOCTORAI_OPENAI_MODEL.")
        return Workflow(OpenAISelector(key, model), engine)
    raise RuntimeError("Invalid model mode.")
