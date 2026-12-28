"""SQLite implementation of a narrow case repository contract.

Changes to a case and its event history are atomic. This is a local demo
database, not a tamper-proof or clinically validated audit system.
"""
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol
from uuid import UUID, uuid4

from app.models import AuditEvent, Case, Decision, EventType, FIXTURES, Fixture, Status
from app.workflow import Draft
from app.interview import Interview, InterviewReply, InterviewUnavailable, InterviewIncomplete, build_interview, apply_reply
from app.reports import (Report, Verification, ReportUnavailable, ObservationNotFound,
                         ObservationAlreadyReviewed, ReportNotVerified, generate_fixture, extract_report)


class CaseNotFound(Exception):
    pass


class CaseAlreadyReviewed(Exception):
    pass


class CaseStore(Protocol):
    def create(self, fixture: Fixture, actor: str = 'demo-system') -> Case: ...
    def list(self) -> list[Case]: ...
    def get(self, case_id: UUID) -> Case: ...
    def review(self, case_id: UUID, decision: Decision, actor: str = 'simulated-reviewer') -> Case: ...
    def get_draft(self, case_id: UUID) -> Draft | None: ...
    def save_draft(self, case_id: UUID, draft: Draft) -> Draft: ...
    def get_report(self, case_id: UUID) -> Report | None: ...
    def create_report(self, case_id: UUID) -> Report: ...
    def get_report_pdf(self, case_id: UUID) -> bytes: ...
    def verify_observation(self, case_id: UUID, observation_id: str, decision: str) -> Report: ...
    def create_interview(self, actor: str = 'demo-interview') -> Interview: ...
    def get_interview(self, case_id: UUID) -> Interview | None: ...
    def answer_interview(self, case_id: UUID, reply: InterviewReply) -> Interview: ...


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RelationalCaseStore:
    """Shared parameterized repository operations; subclasses supply transactions."""
    def _event(self, conn, case_id: str, event_type: EventType, actor: str) -> None:
        conn.execute(
            "INSERT INTO case_events(case_id,event_type,occurred_at,actor) VALUES (?,?,?,?)",
            (case_id, event_type.value, now(), actor),
        )

    def _case(self, conn, row: sqlite3.Row) -> Case:
        history = conn.execute(
            "SELECT id,event_type,occurred_at,actor FROM case_events WHERE case_id=? ORDER BY id",
            (row["id"],),
        )
        return Case(
            id=row["id"],
            fixture=row["fixture"],
            status=row["status"],
            summary=row["summary"],
            review_required=row["status"] == Status.PENDING.value,
            created_at=row["created_at"],
            events=[AuditEvent.model_validate(dict(event)) for event in history],
        )

    def _get(self, conn, case_id: UUID) -> Case:
        row = conn.execute("SELECT * FROM cases WHERE id=?", (str(case_id),)).fetchone()
        if row is None:
            raise CaseNotFound
        return self._case(conn, row)

    def create(self, fixture: Fixture, actor: str = 'demo-system') -> Case:
        case_id = uuid4()
        with self._write() as conn:
            conn.execute(
                "INSERT INTO cases(id,fixture,status,summary,created_at) VALUES (?,?,?,?,?)",
                (str(case_id), fixture.value, Status.PENDING.value, FIXTURES[fixture], now()),
            )
            self._event(conn, str(case_id), EventType.CREATED, actor)
            return self._get(conn, case_id)

    def list(self) -> list[Case]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM cases ORDER BY created_at,id").fetchall()
            return [self._case(conn, row) for row in rows]

    def get(self, case_id: UUID) -> Case:
        with self._read() as conn:
            return self._get(conn, case_id)

    def review(self, case_id: UUID, decision: Decision, actor: str = 'simulated-reviewer') -> Case:
        with self._write() as conn:
            case = self._get(conn, case_id)
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            if decision == Decision.ACCEPT:
                interview = self._interview(conn, case_id)
                if interview is not None and not interview.complete:
                    raise InterviewIncomplete
                row = conn.execute("SELECT report_json FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
                if row is not None:
                    report = Report.model_validate_json(row["report_json"])
                    if any(item.verification != Verification.VERIFIED for item in report.observations):
                        raise ReportNotVerified
            status = Status.REVIEWED if decision == Decision.ACCEPT else Status.REJECTED
            event = EventType.ACCEPTED if decision == Decision.ACCEPT else EventType.REJECTED
            conn.execute("UPDATE cases SET status=? WHERE id=?", (status.value, str(case_id)))
            self._event(conn, str(case_id), event, actor)
            return self._get(conn, case_id)

    def get_draft(self, case_id: UUID) -> Draft | None:
        with self._read() as conn:
            self._get(conn, case_id)
            row = conn.execute("SELECT draft_json FROM case_drafts WHERE case_id=?", (str(case_id),)).fetchone()
            return Draft.model_validate_json(row["draft_json"]) if row else None

    def save_draft(self, case_id: UUID, draft: Draft) -> Draft:
        with self._write() as conn:
            case = self._get(conn, case_id)
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            if draft.fixture != case.fixture:
                raise ValueError("Draft fixture does not match case.")
            interview = self._interview(conn, case_id)
            if interview is not None and (not interview.complete or draft.intake_answers != interview.answers):
                raise InterviewIncomplete
            if case.fixture == Fixture.REPORT:
                row = conn.execute("SELECT report_json FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
                if row is None:
                    raise ReportNotVerified
                report = Report.model_validate_json(row["report_json"])
                if (not report.observations or any(item.verification != Verification.VERIFIED for item in report.observations)
                    or draft.report_sha256 != report.sha256 or draft.verified_observations != report.observations):
                    raise ReportNotVerified
            conn.execute(
                "INSERT INTO case_drafts(case_id,draft_json) VALUES (?,?) ON CONFLICT(case_id) DO NOTHING",
                (str(case_id), draft.model_dump_json()),
            )
            row = conn.execute("SELECT draft_json FROM case_drafts WHERE case_id=?", (str(case_id),)).fetchone()
            return Draft.model_validate_json(row["draft_json"])

    def get_report(self, case_id: UUID) -> Report | None:
        with self._read() as conn:
            case = self._get(conn, case_id)
            if case.fixture != Fixture.REPORT:
                raise ReportUnavailable
            row = conn.execute("SELECT report_json FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
            return Report.model_validate_json(row["report_json"]) if row else None

    def create_report(self, case_id: UUID) -> Report:
        with self._write() as conn:
            case = self._get(conn, case_id)
            if case.fixture != Fixture.REPORT:
                raise ReportUnavailable
            row = conn.execute("SELECT report_json FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
            if row:
                return Report.model_validate_json(row["report_json"])
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            pdf = generate_fixture()
            report = extract_report(pdf)
            conn.execute("INSERT INTO case_reports(case_id,source_pdf,report_json) VALUES (?,?,?)",
                         (str(case_id), pdf, report.model_dump_json()))
            return report

    def get_report_pdf(self, case_id: UUID) -> bytes:
        with self._read() as conn:
            self._get(conn, case_id)
            row = conn.execute("SELECT source_pdf FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
            if row is None:
                raise ReportUnavailable
            return row["source_pdf"]

    def verify_observation(self, case_id: UUID, observation_id: str, decision: str) -> Report:
        with self._write() as conn:
            case = self._get(conn, case_id)
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            row = conn.execute("SELECT report_json FROM case_reports WHERE case_id=?", (str(case_id),)).fetchone()
            if row is None:
                raise ReportUnavailable
            report = Report.model_validate_json(row["report_json"])
            item = next((item for item in report.observations if item.id == observation_id), None)
            if item is None:
                raise ObservationNotFound
            if item.verification != Verification.PENDING:
                raise ObservationAlreadyReviewed
            item.verification = Verification.VERIFIED if decision == "verify" else Verification.REJECTED
            item.verified_at = datetime.now(timezone.utc)
            conn.execute("UPDATE case_reports SET report_json=? WHERE case_id=?", (report.model_dump_json(), str(case_id)))
            return report

    def _interview(self, conn, case_id: UUID) -> Interview | None:
        row = conn.execute("SELECT interview_json FROM case_interviews WHERE case_id=?", (str(case_id),)).fetchone()
        return Interview.model_validate_json(row["interview_json"]) if row else None

    def create_interview(self, actor: str = 'demo-interview') -> Interview:
        case_id = uuid4()
        interview = build_interview(case_id, [])
        with self._write() as conn:
            conn.execute("INSERT INTO cases(id,fixture,status,summary,created_at) VALUES (?,?,?,?,?)",
                         (str(case_id),Fixture.INTAKE.value,Status.PENDING.value,"Fictional guided interview. Only predefined selections are recorded.",now()))
            self._event(conn,str(case_id),EventType.CREATED,actor)
            conn.execute("INSERT INTO case_interviews(case_id,interview_json) VALUES (?,?)",
                         (str(case_id),interview.model_dump_json()))
            return interview

    def get_interview(self, case_id: UUID) -> Interview | None:
        with self._read() as conn:
            self._get(conn,case_id)
            return self._interview(conn,case_id)

    def answer_interview(self, case_id: UUID, reply: InterviewReply) -> Interview:
        with self._write() as conn:
            case = self._get(conn,case_id)
            interview = self._interview(conn,case_id)
            if interview is None:
                raise InterviewUnavailable
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            updated = apply_reply(interview,reply)
            conn.execute("UPDATE case_interviews SET interview_json=? WHERE case_id=?",
                         (updated.model_dump_json(),str(case_id)))
            return updated


class SQLiteCaseStore(RelationalCaseStore):
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._write() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > 4:
                raise RuntimeError("Database schema is newer than this application.")
            if version == 0:
                conn.execute("""
                    CREATE TABLE cases (
                        id TEXT PRIMARY KEY,
                        fixture TEXT NOT NULL CHECK (fixture IN ('demo-intake', 'demo-report')),
                        status TEXT NOT NULL CHECK (status IN ('pending_review','reviewed','rejected')),
                        summary TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        synthetic INTEGER NOT NULL DEFAULT 1 CHECK (synthetic = 1)
                    )
                """)
                conn.execute("""
                    CREATE TABLE case_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE RESTRICT,
                        event_type TEXT NOT NULL CHECK (event_type IN ('created','accepted','rejected')),
                        occurred_at TEXT NOT NULL,
                        actor TEXT NOT NULL
                    )
                """)
                conn.execute("CREATE INDEX idx_case_events_case ON case_events(case_id, id)")
                conn.execute("CREATE INDEX idx_cases_created ON cases(created_at, id)")
                conn.execute("PRAGMA user_version = 1")
            if version < 2:
                conn.execute("""
                    CREATE TABLE case_drafts (
                        case_id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE RESTRICT,
                        draft_json TEXT NOT NULL
                    )
                """)
                conn.execute("PRAGMA user_version = 2")
            if version < 3:
                conn.execute("""
                    CREATE TABLE case_reports (
                        case_id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE RESTRICT,
                        source_pdf BLOB NOT NULL,
                        report_json TEXT NOT NULL
                    )
                """)
                conn.execute("PRAGMA user_version = 3")
            if version < 4:
                conn.execute("""
                    CREATE TABLE case_interviews (
                        case_id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE RESTRICT,
                        interview_json TEXT NOT NULL
                    )
                """)
                conn.execute("PRAGMA user_version = 4")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            try:
                yield conn
            finally:
                conn.rollback()

