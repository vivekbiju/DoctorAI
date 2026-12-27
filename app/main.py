"""Local-only synthetic workflow demo. No real patient intake."""
import os
from threading import Lock
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.models import Case, CreateCase, Review, Status, Fixture
from app.store import CaseAlreadyReviewed, CaseNotFound, CaseStore, SQLiteCaseStore
from app.workflow import Draft, Workflow, WorkflowError, ProviderError, configured_workflow, configured_selectors
from app.benchmark import BenchmarkRequest, comparison, PRICING_AS_OF
from app.evaluation import offline_evaluation, DATASET_VERSION
from app.interview import (Interview, StartInterview, InterviewReply, InterviewUnavailable, InterviewConflict, InvalidChoice, InterviewIncomplete)
from app.reports import (Report, VerifyObservation, ReportUnavailable, ObservationNotFound,
                         ObservationAlreadyReviewed, ReportNotVerified, ExtractionError, Verification)

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "doctorai.db"


def create_app(database_path: Path | None = None, workflow: Workflow | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        path = database_path if database_path is not None else Path(os.environ.get("DOCTORAI_DB_PATH", str(DEFAULT_DB)))
        application.state.store = SQLiteCaseStore(path)
        application.state.workflow = workflow if workflow is not None else configured_workflow()
        application.state.benchmark_lock = Lock()
        yield

    application = FastAPI(
        title="DoctorAI Research Prototype",
        version="0.11.0",
        description="Fictional fixtures only. No medical advice or real clinical use.",
        lifespan=lifespan,
    )

    def store(request: Request) -> CaseStore:
        return request.app.state.store

    @application.get("/health")
    def health(request: Request):
        active = request.app.state.workflow
        return {"status": "ok", "mode": "synthetic-only", "clinical_use": False, "storage": "sqlite",
                "model_mode": active.selector.mode, "model_name": active.selector.name, "workflow_engine": active.engine}

    @application.get("/v1/benchmark/config")
    def benchmark_config():
        selectors = configured_selectors()
        return {"enabled": os.environ.get("DOCTORAI_ENABLE_BENCHMARK") == "1",
                "providers": [{"provider": name, "configured": name in selectors,
                               "model": selectors[name].name if name in selectors else None}
                              for name in ("openai", "gemini")],
                "pricing_as_of": PRICING_AS_OF, "max_repeats": 3, "calls_per_repeat": 4, "max_calls": 12, "dataset_version": DATASET_VERSION}

    @application.post("/v1/benchmark")
    def run_benchmark(payload: BenchmarkRequest, request: Request):
        if os.environ.get("DOCTORAI_ENABLE_BENCHMARK") != "1":
            raise HTTPException(status_code=403, detail="Live benchmarks are disabled. Enable them in the local environment.")
        selectors = configured_selectors()
        if not set(payload.providers).issubset(selectors):
            raise HTTPException(status_code=409, detail="Configure the selected provider API keys in the local environment.")
        guard = request.app.state.benchmark_lock
        if not guard.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="A benchmark is already running.")
        try:
            return comparison(selectors, payload.repeats, payload.providers, payload.suite)
        finally:
            guard.release()

    @application.post("/v1/evaluation/offline")
    def evaluate_offline():
        # Intentionally independent of live provider configuration.
        return offline_evaluation()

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
        except ReportNotVerified:
            raise HTTPException(status_code=409, detail="Verify all extracted observations before accepting this report case.") from None
        except InterviewIncomplete:
            raise HTTPException(status_code=409, detail="Complete the fictional interview before accepting.") from None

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
            report = None
            if case.fixture == Fixture.REPORT:
                report = repository.get_report(case_id)
                if report is None or not report.observations or any(item.verification != Verification.VERIFIED for item in report.observations):
                    raise ReportNotVerified
            interview = repository.get_interview(case_id)
            if interview is not None and not interview.complete:
                raise InterviewIncomplete
            draft = request.app.state.workflow.run(case.fixture, report, interview)
            return repository.save_draft(case_id, draft)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None
        except CaseAlreadyReviewed:
            raise HTTPException(status_code=409, detail="Case already reviewed") from None
        except ReportNotVerified:
            raise HTTPException(status_code=409, detail="Extract the fictional report and verify every field before generating its draft.") from None
        except InterviewIncomplete:
            raise HTTPException(status_code=409, detail="Complete the fictional interview before generating its draft.") from None
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None
        except WorkflowError:
            raise HTTPException(status_code=422, detail="Workflow blocked; no draft saved. Check configuration and try again.") from None

    @application.get("/v1/cases/{case_id}/report", response_model=Report | None)
    def get_report(case_id: UUID, request: Request):
        try:
            return store(request).get_report(case_id)
        except (CaseNotFound, ReportUnavailable):
            raise HTTPException(status_code=404, detail="Report case not found") from None

    @application.post("/v1/cases/{case_id}/report", response_model=Report)
    def extract_report(case_id: UUID, request: Request):
        try:
            return store(request).create_report(case_id)
        except (CaseNotFound, ReportUnavailable):
            raise HTTPException(status_code=404, detail="Report case not found") from None
        except CaseAlreadyReviewed:
            raise HTTPException(status_code=409, detail="Case already reviewed") from None
        except ExtractionError:
            raise HTTPException(status_code=422, detail="Fixture extraction blocked; no report saved") from None

    @application.get("/v1/cases/{case_id}/report/pdf")
    def source_pdf(case_id: UUID, request: Request):
        try:
            pdf = store(request).get_report_pdf(case_id)
            return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": "inline; filename=synthetic-report.pdf", "X-Content-Type-Options": "nosniff"})
        except (CaseNotFound, ReportUnavailable):
            raise HTTPException(status_code=404, detail="Source report not found") from None

    @application.post("/v1/cases/{case_id}/report/observations/{observation_id}/verify", response_model=Report)
    def verify_observation(case_id: UUID, observation_id: str, payload: VerifyObservation, request: Request):
        try:
            return store(request).verify_observation(case_id, observation_id, payload.decision)
        except (CaseNotFound, ReportUnavailable, ObservationNotFound):
            raise HTTPException(status_code=404, detail="Observation not found") from None
        except (CaseAlreadyReviewed, ObservationAlreadyReviewed):
            raise HTTPException(status_code=409, detail="Case or observation already reviewed") from None

    @application.post("/v1/interviews", response_model=Interview, status_code=201)
    def start_interview(payload: StartInterview, request: Request):
        return store(request).create_interview()

    @application.get("/v1/cases/{case_id}/interview", response_model=Interview | None)
    def get_interview(case_id: UUID, request: Request):
        try:
            return store(request).get_interview(case_id)
        except CaseNotFound:
            raise HTTPException(status_code=404, detail="Unknown case") from None

    @application.post("/v1/cases/{case_id}/interview/reply", response_model=Interview)
    def reply_interview(case_id: UUID, payload: InterviewReply, request: Request):
        try:
            return store(request).answer_interview(case_id,payload)
        except (CaseNotFound, InterviewUnavailable):
            raise HTTPException(status_code=404, detail="Interview not found") from None
        except (CaseAlreadyReviewed, InterviewConflict):
            raise HTTPException(status_code=409, detail="Interview step is no longer active") from None
        except InvalidChoice:
            raise HTTPException(status_code=422, detail="Choose a predefined fictional answer") from None

    application.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")

    @application.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(WEB_DIR / "index.html")

    @application.get("/intake", include_in_schema=False)
    def intake_page():
        return FileResponse(WEB_DIR / "intake.html")

    @application.get("/benchmark", include_in_schema=False)
    def benchmark_page():
        return FileResponse(WEB_DIR / "benchmark.html")

    return application


app = create_app()
