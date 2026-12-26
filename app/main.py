"""Local-only synthetic workflow demo. No real patient intake."""
from enum import StrEnum
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

app = FastAPI(
    title="DoctorAI Research Prototype",
    version="0.2.0",
    description="Fictional fixtures only. No medical advice or real clinical use.",
)


class Fixture(StrEnum):
    INTAKE = "demo-intake"
    REPORT = "demo-report"


class Status(StrEnum):
    PENDING = "pending_review"
    REVIEWED = "reviewed"
    REJECTED = "rejected"


class Decision(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"


class CreateCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fixture: Fixture


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Decision


class Case(BaseModel):
    id: UUID
    fixture: Fixture
    status: Status
    synthetic: bool = True
    summary: str
    review_required: bool
    clinical_recommendations: tuple[()] = ()


FIXTURES = {
    Fixture.INTAKE: "Fictional intake example. No real symptoms collected.",
    Fixture.REPORT: "Fictional document workflow example. No lab values interpreted.",
}
_cases: dict[UUID, Case] = {}
_guard = Lock()


@app.get("/health")
def health():
    return {"status": "ok", "mode": "synthetic-only", "clinical_use": False}


@app.post("/v1/cases", response_model=Case, status_code=201)
def create_case(request: CreateCase):
    case = Case(
        id=uuid4(),
        fixture=request.fixture,
        status=Status.PENDING,
        summary=FIXTURES[request.fixture],
        review_required=True,
    )
    with _guard:
        _cases[case.id] = case
    return case


@app.get("/v1/cases", response_model=list[Case])
def list_cases():
    with _guard:
        return list(_cases.values())


@app.get("/v1/cases/{case_id}", response_model=Case)
def get_case(case_id: UUID):
    with _guard:
        case = _cases.get(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Unknown case")
        return case


@app.post("/v1/cases/{case_id}/review", response_model=Case)
def review_case(case_id: UUID, request: Review):
    with _guard:
        case = _cases.get(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Unknown case")
        if case.status != Status.PENDING:
            raise HTTPException(status_code=409, detail="Case already reviewed")
        status = Status.REVIEWED if request.decision == Decision.ACCEPT else Status.REJECTED
        updated = case.model_copy(update={"status": status, "review_required": False})
        _cases[case_id] = updated
        return updated


WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB_DIR / "index.html")
