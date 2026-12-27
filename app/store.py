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


class CaseNotFound(Exception):
    pass


class CaseAlreadyReviewed(Exception):
    pass


class CaseStore(Protocol):
    def create(self, fixture: Fixture) -> Case: ...
    def list(self) -> list[Case]: ...
    def get(self, case_id: UUID) -> Case: ...
    def review(self, case_id: UUID, decision: Decision) -> Case: ...
    def get_draft(self, case_id: UUID) -> Draft | None: ...
    def save_draft(self, case_id: UUID, draft: Draft) -> Draft: ...


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteCaseStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._write() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > 2:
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

    def create(self, fixture: Fixture) -> Case:
        case_id = uuid4()
        with self._write() as conn:
            conn.execute(
                "INSERT INTO cases(id,fixture,status,summary,created_at) VALUES (?,?,?,?,?)",
                (str(case_id), fixture.value, Status.PENDING.value, FIXTURES[fixture], now()),
            )
            self._event(conn, str(case_id), EventType.CREATED, "demo-system")
            return self._get(conn, case_id)

    def list(self) -> list[Case]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM cases ORDER BY created_at,id").fetchall()
            return [self._case(conn, row) for row in rows]

    def get(self, case_id: UUID) -> Case:
        with self._read() as conn:
            return self._get(conn, case_id)

    def review(self, case_id: UUID, decision: Decision) -> Case:
        with self._write() as conn:
            case = self._get(conn, case_id)
            if case.status != Status.PENDING:
                raise CaseAlreadyReviewed
            status = Status.REVIEWED if decision == Decision.ACCEPT else Status.REJECTED
            event = EventType.ACCEPTED if decision == Decision.ACCEPT else EventType.REJECTED
            conn.execute("UPDATE cases SET status=? WHERE id=?", (status.value, str(case_id)))
            self._event(conn, str(case_id), event, "simulated-reviewer")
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
            conn.execute(
                "INSERT INTO case_drafts(case_id,draft_json) VALUES (?,?) ON CONFLICT(case_id) DO NOTHING",
                (str(case_id), draft.model_dump_json()),
            )
            row = conn.execute("SELECT draft_json FROM case_drafts WHERE case_id=?", (str(case_id),)).fetchone()
            return Draft.model_validate_json(row["draft_json"])
