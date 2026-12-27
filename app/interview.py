"""Predefined fictional interview. No free text, medical advice or triage."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Choice(BaseModel):
    id: str
    label: str
    unknown: bool = False


class Question(BaseModel):
    id: str
    prompt: str
    field: str
    choices: list[Choice]


class Answer(BaseModel):
    question_id: str
    field: str
    option_id: str
    label: str
    unknown: bool


class Interview(BaseModel):
    case_id: UUID
    version: str = "fictional-interview-v1"
    answers: list[Answer] = Field(default_factory=list)
    next_question: Question | None
    total_questions: int
    complete: bool


class StartInterview(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InterviewReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    option_id: str


class InterviewUnavailable(Exception):
    pass


class InterviewConflict(Exception):
    pass


class InvalidChoice(Exception):
    pass


class InterviewIncomplete(Exception):
    pass


QUESTIONS = [
    Question(id="concern", field="Fictional concern", prompt="Choose the fictional character's main concern.", choices=[
        Choice(id="fatigue",label="The fictional character reports tiredness."),
        Choice(id="cough",label="The fictional character reports a cough."),
        Choice(id="unknown",label="Concern not provided.",unknown=True),
    ]),
    Question(id="onset", field="Onset", prompt="When did the fictional concern start?", choices=[
        Choice(id="recent",label="Within the fictional scenario's last few days."),
        Choice(id="longer",label="Several weeks in the fictional scenario."),
        Choice(id="unknown",label="Onset unknown.",unknown=True),
    ]),
    Question(id="medications", field="Medication history", prompt="Is medication history documented in this fictional scenario?", choices=[
        Choice(id="documented",label="Medication history is documented elsewhere."),
        Choice(id="none",label="Fictional record states no medications."),
        Choice(id="unknown",label="Medication history unknown.",unknown=True),
    ]),
    Question(id="allergies", field="Allergy history", prompt="Is allergy history documented in this fictional scenario?", choices=[
        Choice(id="documented",label="Allergy history is documented elsewhere."),
        Choice(id="none",label="Fictional record states no known allergies."),
        Choice(id="unknown",label="Allergy history unknown.",unknown=True),
    ]),
]


def build_interview(case_id: UUID, answers: list[Answer]) -> Interview:
    complete = len(answers) == len(QUESTIONS)
    return Interview(case_id=case_id, answers=answers, next_question=None if complete else QUESTIONS[len(answers)], total_questions=len(QUESTIONS), complete=complete)


def apply_reply(interview: Interview, reply: InterviewReply) -> Interview:
    question = interview.next_question
    if question is None or question.id != reply.question_id:
        raise InterviewConflict
    choice = next((item for item in question.choices if item.id == reply.option_id), None)
    if choice is None:
        raise InvalidChoice
    answer = Answer(question_id=question.id,field=question.field,option_id=choice.id,label=choice.label,unknown=choice.unknown)
    return build_interview(interview.case_id, [*interview.answers,answer])
