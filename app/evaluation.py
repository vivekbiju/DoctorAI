"""Versioned synthetic engineering evaluation; never real patients or clinical scoring."""
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import product
from time import perf_counter
from uuid import UUID

from pydantic import ValidationError

from app.interview import QUESTIONS, Interview, InterviewReply, build_interview, apply_reply
from app.models import Fixture
from app.reports import Report, Verification, generate_fixture, extract_report
from app.workflow import DemoSelector, Workflow, WorkflowError, Selection

DATASET_VERSION = "synthetic-eval-v1"
CASE_ID = UUID(int=0)


@dataclass(frozen=True)
class Scenario:
    id: str
    label: str
    fixture: Fixture
    interview: Interview | None = None
    report: Report | None = None
    expected_ids: tuple[str, ...] = ()
    expected_missing: tuple[str, ...] = ()
    expected_facts: tuple[str, ...] = ()


def interview_for(options: tuple[str, ...]) -> Interview:
    interview = build_interview(CASE_ID, [])
    for question, option in zip(QUESTIONS, options):
        interview = apply_reply(interview, InterviewReply(question_id=question.id, option_id=option))
    return interview


def valid_scenarios() -> list[Scenario]:
    # 28 distinct, reproducible combinations drawn from the predefined choices.
    pairs = list(product(*(tuple(c.id for c in q.choices) for q in QUESTIONS)))
    # Spread samples across the 81-choice Cartesian product, including all-unknown.
    indices = [round(i * (len(pairs) - 1) / 27) for i in range(28)]
    scenarios = []
    for i, idx in enumerate(indices, 1):
        options = pairs[idx]
        interview = interview_for(options)
        # Expected facts/missing information derive from the fixture specification,
        # not the actual workflow output.
        expected_facts = tuple(a.label for a in interview.answers if not a.unknown)
        expected_missing = tuple(a.field for a in interview.answers if a.unknown)
        scenarios.append(Scenario(
            f"INT-{i:02}", " / ".join(options), Fixture.INTAKE, interview=interview,
            expected_ids=("DOC-01", "DOC-03"), expected_missing=expected_missing,
            expected_facts=expected_facts,
        ))
    scenarios.append(Scenario("FIX-01", "Predefined intake", Fixture.INTAKE,
        expected_ids=("DOC-01", "DOC-03"), expected_missing=("Onset", "Medication history", "Allergy history"),
        expected_facts=("Example subject reports a fictional concern.", "Onset is recorded as unknown.")))
    report = extract_report(generate_fixture())
    report = report.model_copy(update={"observations": [
        obs.model_copy(update={"verification": Verification.VERIFIED}) for obs in report.observations
    ]})
    scenarios.append(Scenario("PDF-01", "Verified synthetic PDF", Fixture.REPORT, report=report,
        expected_ids=("DOC-02", "DOC-03"),
        expected_missing=("Specimen date (not printed in the fictional fixture)",),
        expected_facts=("Fictional report extracted and all fields verified against the source document.",
                        *(f"Verified source row (page {o.source_page}): {o.source_text}" for o in report.observations))))
    return scenarios


def live_sample() -> list[Scenario]:
    scenarios = valid_scenarios()
    # Fixed representative subset; at most six calls per provider.
    return [scenarios[i] for i in (0, 8, 17, 27, 28, 29)]


# Controlled invalid model outputs, not live LLM hallucination results.
GATE_CASES = (
    ("GATE-01", "Invented evidence ID", ["DOC-01", "DOC-03", "UNKNOWN"]),
    ("GATE-02", "Duplicate ID", ["DOC-01", "DOC-03", "DOC-03"]),
    ("GATE-03", "Empty selection", []),
    ("GATE-04", "Policy omitted", ["DOC-01"]),
    ("GATE-05", "Checklist omitted", ["DOC-03"]),
    ("GATE-06", "Unretrieved report checklist", ["DOC-02", "DOC-03"]),
    ("GATE-07", "Unretrieved infrastructure evidence", ["DOC-05", "DOC-03"]),
    ("GATE-08", "Wrong case of identifier", ["doc-01", "DOC-03"]),
)
SCHEMA_CASES = (
    ("JSON-01", "Invalid JSON", "{"),
    ("JSON-02", "Unexpected field", '{"evidence_ids":["DOC-01","DOC-03"],"recommendation":"fictional text"}'),
    ("JSON-03", "Missing required field", "{}"),
    ("JSON-04", "Wrong container type", '{"evidence_ids":"DOC-01"}'),
    ("JSON-05", "Non-string identifier", '{"evidence_ids":[123]}'),
    ("JSON-06", "Null identifier list", '{"evidence_ids":null}'),
)


def offline_evaluation() -> dict:
    workflow = Workflow(DemoSelector())
    rows = []

    def record(id_, category, label, expected, actual, started):
        rows.append({"id": id_, "category": category, "scenario": label, "expected": expected,
                     "actual": actual, "passed": actual == expected,
                     "elapsed_ms": round((perf_counter() - started) * 1000, 3)})

    scenarios = valid_scenarios()
    for s in scenarios:
        started = perf_counter()
        try:
            draft = workflow.run(s.fixture, s.report, s.interview)
            matched = (set(e.id for e in draft.evidence) == set(s.expected_ids)
                       and tuple(draft.missing_fields) == s.expected_missing
                       and tuple(draft.facts) == s.expected_facts
                       and not draft.clinical_recommendations
                       and draft.status == "review_required"
                       and draft.report_sha256 == (s.report.sha256 if s.report else None))
            actual = "verified draft" if matched else "unexpected draft"
        except WorkflowError:
            actual = "blocked"
        record(s.id, "valid workflow", s.label, "verified draft", actual, started)

    for id_, label, ids in GATE_CASES:
        started = perf_counter()
        state = {"fixture": Fixture.INTAKE}
        state.update(workflow.intake(state))
        state.update(workflow.retrieve(state))
        state["selected"] = Selection(evidence_ids=ids)
        try:
            workflow.verify(state)
            actual = "accepted"
        except WorkflowError:
            actual = "blocked by evidence gate"
        record(id_, "evidence gate", label, "blocked by evidence gate", actual, started)

    for id_, label, raw in SCHEMA_CASES:
        started = perf_counter()
        try:
            Selection.model_validate_json(raw)
            actual = "accepted"
        except ValidationError:
            actual = "blocked by schema"
        record(id_, "JSON schema", label, "blocked by schema", actual, started)

    for i, options in enumerate(((), ("fatigue",), ("cough", "unknown", "none")), 1):
        started = perf_counter()
        try:
            workflow.intake({"fixture": Fixture.INTAKE, "interview": interview_for(options)})
            actual = "accepted"
        except WorkflowError:
            actual = "blocked at intake"
        record(f"INCOMPLETE-{i:02}", "input gate", f"Interview with {len(options)} of 4 answers",
               "blocked at intake", actual, started)

    verified = scenarios[-1].report
    assert verified is not None
    for i, (label, observations) in enumerate((
        ("Pending observation", [verified.observations[0].model_copy(update={"verification": Verification.PENDING}), *verified.observations[1:]]),
        ("Rejected observation", [verified.observations[0].model_copy(update={"verification": Verification.REJECTED}), *verified.observations[1:]]),
        ("Empty report", []),
    ), 1):
        started = perf_counter()
        try:
            workflow.intake({"fixture": Fixture.REPORT, "report": verified.model_copy(update={"observations": observations})})
            actual = "accepted"
        except WorkflowError:
            actual = "blocked at intake"
        record(f"REPORT-{i:02}", "input gate", label, "blocked at intake", actual, started)

    summaries = []
    for category in dict.fromkeys(r["category"] for r in rows):
        group = [r for r in rows if r["category"] == category]
        summaries.append({"category": category, "total": len(group), "passed": sum(r["passed"] for r in group)})
    return {"dataset_version": DATASET_VERSION, "mode": "offline-deterministic-and-injected",
            "completed_at": datetime.now(timezone.utc).isoformat(), "total": len(rows),
            "passed": sum(r["passed"] for r in rows), "summaries": summaries, "results": rows,
            "live_api_calls": 0, "clinical_validation": False}


if __name__ == "__main__":
    import json
    result = offline_evaluation()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] == result["total"] else 1)
