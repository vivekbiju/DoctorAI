"""Strict schemas for the fictional case workflow."""
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict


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


class EventType(StrEnum):
    CREATED = "created"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class CreateCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fixture: Fixture


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Decision


class AuditEvent(BaseModel):
    id: int
    event_type: EventType
    occurred_at: datetime
    actor: str = "simulated-reviewer"


class Case(BaseModel):
    id: UUID
    fixture: Fixture
    status: Status
    synthetic: bool = True
    summary: str
    review_required: bool
    clinical_recommendations: tuple[()] = ()
    created_at: datetime
    events: list[AuditEvent]


FIXTURES = {
    Fixture.INTAKE: "Fictional intake example. No real symptoms collected.",
    Fixture.REPORT: "Fictional document workflow example. No lab values interpreted.",
}
