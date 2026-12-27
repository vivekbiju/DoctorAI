"""Bounded workflow over fictional, versioned fixtures.

The model may select evidence identifiers only. It cannot generate clinical text.
No real patient inputs, web retrieval, diagnostic guidance, or treatment.
"""
from datetime import datetime, timezone
import json
import os
from typing import Literal, Protocol, TypedDict

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.models import Fixture


class WorkflowError(Exception):
    """A workflow was blocked, timed out or produced invalid output."""


class Evidence(BaseModel):
    id: str
    title: str
    text: str


class Draft(BaseModel):
    fixture: Fixture
    model_mode: Literal["demo", "openai"]
    model_name: str
    engine: Literal["python", "langgraph"]
    corpus_version: str = "fictional-v1"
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


# Deliberately invented documentation checklist; never clinical guidelines.
CORPUS = (
    Evidence(id="DOC-01", title="Fictional intake checklist", text="Record the stated concern, onset, and context; explicitly record missing fields."),
    Evidence(id="DOC-02", title="Fictional laboratory document checklist", text="Keep every extracted field linked to its original report and mark unverified fields."),
    Evidence(id="DOC-03", title="Review workflow policy", text="All draft summaries require a simulated human reviewer; no care decisions are generated."),
)
RECORDS = {
    Fixture.INTAKE: {
        "facts": ["Example subject reports a fictional concern.", "Onset is recorded as unknown."],
        "missing": ["Onset", "Medication history", "Allergy history"],
        "query": ["intake", "review"],
    },
    Fixture.REPORT: {
        "facts": ["Example laboratory document is marked fictional.", "This draft uses the predefined case fixture, not the extracted PDF."],
        "missing": ["Specimen date", "Report verification status (see separate document review)"],
        "query": ["laboratory", "review"],
    },
}


class Selector(Protocol):
    mode: Literal["demo", "openai"]
    name: str
    def select(self, facts: list[str], evidence: list[Evidence]) -> Selection: ...


class DemoSelector:
    mode: Literal["demo"] = "demo"
    name = "deterministic-selector-v1"

    def select(self, facts: list[str], evidence: list[Evidence]) -> Selection:
        return Selection(evidence_ids=[entry.id for entry in evidence])


class OpenAISelector:
    mode: Literal["openai"] = "openai"

    def __init__(self, key: str, model: str, transport: httpx.BaseTransport | None = None):
        self.key = key
        self.name = model
        self.transport = transport

    def select(self, facts: list[str], evidence: list[Evidence]) -> Selection:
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
        try:
            with httpx.Client(timeout=20, transport=self.transport) as client:
                response = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}"},
                    json=payload,
                )
                response.raise_for_status()
                choice = response.json()["choices"][0]
                if choice.get("finish_reason") != "stop" or choice["message"].get("refusal"):
                    raise WorkflowError("Model did not complete the selection.")
                return Selection.model_validate_json(choice["message"]["content"])
        except (httpx.HTTPError, ValidationError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise WorkflowError("Model request failed or returned invalid structured data.") from exc


class State(TypedDict, total=False):
    fixture: Fixture
    facts: list[str]
    missing: list[str]
    query: list[str]
    evidence: list[Evidence]
    selected: Selection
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
        return {"facts": record["facts"], "missing": record["missing"], "query": record["query"], "steps": ["intake"]}

    def retrieve(self, state: State) -> State:
        hits = [entry for entry in CORPUS if any(word in entry.title.lower() for word in state["query"])]
        if not hits:
            raise WorkflowError("No evidence retrieved.")
        return {"evidence": hits, "steps": state["steps"] + ["retrieve"]}

    def select(self, state: State) -> State:
        selected = self.selector.select(state["facts"], state["evidence"])
        return {"selected": selected, "steps": state["steps"] + ["select"]}

    def verify(self, state: State) -> State:
        allowed = {entry.id: entry for entry in state["evidence"]}
        ids = state["selected"].evidence_ids
        if not ids or len(ids) != len(set(ids)) or not set(ids).issubset(allowed) or "DOC-03" not in ids:
            raise WorkflowError("Evidence selection failed independent validation.")
        if not set(ids).intersection({"DOC-01", "DOC-02"}):
            raise WorkflowError("Relevant fixture checklist is missing.")
        return {"safe_evidence": [allowed[id_] for id_ in ids], "steps": state["steps"] + ["verify"]}

    def run(self, fixture: Fixture) -> Draft:
        state: State = {"fixture": fixture}
        if self.graph is not None:
            state = self.graph.invoke(state)
        else:
            for _, node in self.nodes:
                state.update(node(state))
        return Draft(
            fixture=fixture,
            model_mode=self.selector.mode,
            model_name=self.selector.name,
            engine=self.engine,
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
