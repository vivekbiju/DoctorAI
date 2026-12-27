"""Local-only synthetic workflow demo. No real patient intake."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.models import Case, CreateCase, Review, Status
from app.store import CaseAlreadyReviewed, CaseNotFound, CaseStore, SQLiteCaseStore
from app.workflow import Draft, Workflow, WorkflowError, configured_workflow

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "doctorai.db"


def create_app(database_path: Path | None = None, workflow: Workflow | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        path = database_path if database_path is not None else Path(os.environ.get("DOCTORAI_DB_PATH", str(DEFAULT_DB)))
        application.state.store = SQLiteCaseStore(path)
        application.state.workflow = workflow if workflow is not None else configured_workflow()
        yield

    application = FastAPI(
        title="DoctorAI Research Prototype",
        version="0.4.0",
        description="Fictional fixtures only. No medical advice or real clinical use.",
        lifespan=lifespan,
    )

    def store(request: Request) -> CaseStore:
        return request.app.state.store

    @application.get("/health")
    def health():
        return {"status": "ok", "mode": "synthetic-only", "clinical_use": False, "storage": "sqlite"}

    @application.post("/v1/cases", response_model=Case, status_code=201)
    def create_case(payload: CreateCase, request: Request):
        return store(request).create(payload.fixture)

    @application.get("/v1/cases", response_model=list[Case])
    def list_cases(request: Request):
        return store(request).list()

    @application.get("/v1/cases/{case_id}", response_model=Case)
    def get_case(case_id: UUID, request: Request):
        try:
            return store(request).get(case_id)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None

    @application.post("/v1/cases/{case_id}/review", response_model=Case)
    def review_case(case_id: UUID, payload: Review, request: Request):
        try:
            return store(request).review(case_id, payload.decision)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None
        except CaseAlreadyReviewed:
            raise HTTPException(status_code=409, detail="Case already reviewed") from None

    @application.get("/v1/cases/{case_id}/draft", response_model=Draft | None)
    def get_draft(case_id: UUID, request: Request):
        try:
            return store(request).get_draft(case_id)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None

    @application.post("/v1/cases/{case_id}/draft", response_model=Draft)
    def generate_draft(case_id: UUID, request: Request):
        repository = store(request)
        try:
            case = repository.get(case_id)
            existing = repository.get_draft(case_id)
            if existing is not None:
                return existing
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            draft = request.app.state.workflow.run(case.fixture)
            return repository.save_draft(case_id, draft)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None
        except CaseAlreadyReviewed:
            raise HTTPException(status_code=409, detail="Case already reviewed") from None
        except WorkflowError:
            raise HTTPException(status_code=422, detail="Workflow blocked; no draft saved. Check configuration and try again.") from None

    application.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")

    @application.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(WEB_DIR / "index.html")

    return application


app = create_app()
