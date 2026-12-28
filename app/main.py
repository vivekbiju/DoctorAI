"""Local-only synthetic workflow demo. No real patient intake."""
import os
import hmac
from time import perf_counter
from threading import Lock
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, JSONResponse, RedirectResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app.accounts import AccountError, Login, CreateAccount, ChangePassword, ResetPassword, AccountStatus, LoginLimiter, COOKIE, SESSION_SECONDS
from fastapi.staticfiles import StaticFiles

from app.models import Case, CreateCase, Review, Status, Fixture
from app.store import CaseAlreadyReviewed, CaseNotFound, CaseStore
from app.database import configured_repositories
from app.postgres import PostgresConfig
from app.workflow import Draft, Workflow, WorkflowError, ProviderError, configured_workflow, configured_selectors
from app.benchmark import BenchmarkRequest, comparison, PRICING_AS_OF
from app.observability import Metrics, ObservedSelector
from app.evaluation import offline_evaluation, DATASET_VERSION
from app.interview import (Interview, StartInterview, InterviewReply, InterviewUnavailable, InterviewConflict, InvalidChoice, InterviewIncomplete)
from app.reports import (Report, VerifyObservation, ReportUnavailable, ObservationNotFound,
                         ObservationAlreadyReviewed, ReportNotVerified, ExtractionError, Verification)

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "doctorai.db"


def create_app(database_path: Path | None = None, workflow: Workflow | None = None, *, auth_required: bool = True, postgres_config: PostgresConfig | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        path = database_path if database_path is not None else Path(os.environ.get("DOCTORAI_DB_PATH", str(DEFAULT_DB)))
        if database_path is not None and postgres_config is not None:
            raise RuntimeError("Choose only one explicit database backend.")
        backend, store, accounts = configured_repositories(path, explicit_sqlite=database_path is not None, postgres_config=postgres_config)
        application.state.store = store
        application.state.storage = backend
        application.state.accounts = accounts
        active = workflow if workflow is not None else configured_workflow()
        application.state.metrics = Metrics()
        application.state.workflow = (Workflow(ObservedSelector(active.selector, application.state.metrics, "draft"), active.engine)
                                      if active.selector.mode in ("openai", "gemini") else active)
        application.state.benchmark_lock = Lock()
        application.state.login_limiter = LoginLimiter()
        yield

    application = FastAPI(
        title="DoctorAI Research Prototype",
        version="0.15.0",
        description="Fictional fixtures only. No medical advice or real clinical use.",
        lifespan=lifespan,
    )

    if auth_required:
        application.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @application.middleware("http")
    async def access_control(request: Request, call_next):
        path = request.url.path
        api = path.startswith("/v1/")
        public = path in ("/health", "/login", "/v1/auth/login") or path.startswith("/assets/")
        if auth_required:
            # Fail closed for protected routes, including the PDF and API docs.
            session = await run_in_threadpool(request.app.state.accounts.session, request.cookies.get(COOKIE)) if not public else None
            request.state.user = session
            if not public and not session:
                return JSONResponse({"detail":"Sign in required."}, status_code=401, headers={"Cache-Control":"no-store"}) if api else RedirectResponse("/login", status_code=303)
            admin = (path in ("/admin", "/benchmark", "/observability") or path.startswith(("/v1/admin/", "/v1/benchmark", "/v1/evaluation", "/v1/observability")))
            if admin and not public and session["role"] != "admin":
                return JSONResponse({"detail":"Administrator access required."}, status_code=403, headers={"Cache-Control":"no-store"}) if api else RedirectResponse("/", status_code=303)
            if request.method not in ("GET", "HEAD", "OPTIONS") and (not public or path == "/v1/auth/login"):
                origin = request.headers.get("origin")
                expected = f"{request.url.scheme}://{request.url.netloc}"
                if origin and origin != expected:
                    return JSONResponse({"detail":"Request origin does not match DoctorAI. Open the app at its local address and reload."}, status_code=403)
                if request.headers.get("x-doctorai-request") != "1":
                    return JSONResponse({"detail":"Security request header missing. Hard-refresh DoctorAI (Ctrl+F5) and try again."}, status_code=403)
                if session and not hmac.compare_digest(request.headers.get("x-doctorai-csrf", "").encode(), session["csrf"].encode()):
                    return JSONResponse({"detail":"Invalid session CSRF token."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if auth_required or path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        if path not in ("/docs", "/redoc", "/docs/oauth2-redirect"):
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    @application.middleware("http")
    async def observe_requests(request: Request, call_next):
        # Monitor API calls only, excluding dashboard polling and health probes.
        if not request.url.path.startswith("/v1/") or request.url.path.startswith("/v1/observability"):
            return await call_next(request)
        start = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # Use the registered route template, never raw path/query/parameters.
            route = getattr(request.scope.get("route"), "path", None) or "unmatched_or_blocked"
            request.app.state.metrics.api(request.method, route, status, round((perf_counter() - start) * 1000))

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith(("/v1/auth/", "/v1/admin/")):
            return JSONResponse({"detail":"Invalid account request."}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    def actor(request: Request, fallback: str) -> str:
        user = getattr(request.state, "user", None)
        return "account:" + user["username"] if user else fallback

    @application.get("/login", include_in_schema=False)
    def login_page():
        return FileResponse(WEB_DIR / "login.html")

    @application.post("/v1/auth/login")
    def login(payload: Login, request: Request, response: Response):
        if not request.app.state.login_limiter.allow():
            raise HTTPException(429, "Too many login attempts. Wait one minute.", headers={"Retry-After":"60"})
        result = request.app.state.accounts.login(payload.username, payload.password.get_secret_value(), request.cookies.get(COOKIE))
        if result is None:
            raise HTTPException(401, "Invalid username or passphrase.")
        token, user = result
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")
        return user

    @application.get("/v1/auth/me")
    def me(request: Request):
        return getattr(request.state, "user", None) or {"username":"test-only","role":"admin","csrf":""}

    @application.post("/v1/auth/logout")
    def logout(request: Request, response: Response):
        user = getattr(request.state, "user", None)
        if user:
            request.app.state.accounts.logout(request.cookies[COOKIE], user["username"])
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
        return {"status":"signed out"}

    @application.get("/account", include_in_schema=False)
    def account_page():
        return FileResponse(WEB_DIR / "account.html")

    @application.post("/v1/auth/password")
    def change_password(payload: ChangePassword, request: Request, response: Response):
        user = getattr(request.state, "user", None)
        if not user or not request.cookies.get(COOKIE):
            raise HTTPException(401, "Sign in required.")
        if not request.app.state.login_limiter.allow():
            raise HTTPException(429, "Too many attempts. Wait one minute.")
        try:
            result = request.app.state.accounts.change_password(user["username"], payload.current_password.get_secret_value(),
                payload.new_password.get_secret_value(), request.cookies[COOKIE])
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from None
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
        return result

    @application.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(WEB_DIR / "admin.html")

    @application.get("/v1/admin/users")
    def list_accounts(request: Request):
        return request.app.state.accounts.users()

    @application.post("/v1/admin/users", status_code=201)
    def create_account(payload: CreateAccount, request: Request):
        try:
            return request.app.state.accounts.create(payload.username, payload.password.get_secret_value(), payload.role, actor(request, "test-only"))
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from None

    @application.post("/v1/admin/users/{username}/status")
    def account_status(username: str, payload: AccountStatus, request: Request):
        try:
            return request.app.state.accounts.set_active(username, payload.active, actor(request, "test-only"))
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from None

    @application.post("/v1/admin/users/{username}/revoke")
    def revoke_sessions(username: str, request: Request):
        try:
            return request.app.state.accounts.revoke(username, actor(request, "test-only"))
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from None

    @application.post("/v1/admin/users/{username}/password")
    def reset_password(username: str, payload: ResetPassword, request: Request):
        try:
            return request.app.state.accounts.reset_password(username, payload.new_password.get_secret_value(), actor(request, "test-only"))
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from None

    @application.get("/v1/admin/audit")
    def auth_audit(request: Request):
        return request.app.state.accounts.events()

    def store(request: Request) -> CaseStore:
        return request.app.state.store

    @application.get("/observability", include_in_schema=False)
    def observability_page():
        return FileResponse(WEB_DIR / "observability.html")

    @application.get("/v1/observability")
    def observability(request: Request):
        metrics = request.app.state.metrics.snapshot()
        active = request.app.state.workflow
        return {**metrics, "system": {"status": "ok", "version": application.version,
                    "storage": request.app.state.storage, "workflow_engine": active.engine, "model_mode": active.selector.mode,
                    "synthetic_only": True}}

    @application.get("/health")
    def health(request: Request):
        active = request.app.state.workflow
        return {"status": "ok", "mode": "synthetic-only", "clinical_use": False, "storage": request.app.state.storage,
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
            observed = {name: ObservedSelector(selector, request.app.state.metrics, "benchmark")
                        for name, selector in selectors.items()}
            return comparison(observed, payload.repeats, payload.providers, payload.suite)
        finally:
            guard.release()

    @application.post("/v1/evaluation/offline")
    def evaluate_offline():
        # Intentionally independent of live provider configuration.
        return offline_evaluation()

    @application.post("/v1/cases", response_model=Case, status_code=201)
    def create_case(payload: CreateCase, request: Request):
        return store(request).create(payload.fixture, actor(request, "demo-system"))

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
            return store(request).review(case_id, payload.decision, actor(request, "simulated-reviewer"))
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
        return store(request).create_interview(actor(request, "demo-interview"))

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
