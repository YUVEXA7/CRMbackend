import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CycleCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    period_label: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date


class CycleOut(BaseModel):
    id: uuid.UUID
    name: str
    period_label: str
    start_date: date
    end_date: date
    status: str


class GoalCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=180)
    description: str = Field(min_length=2, max_length=1000)
    category: str = Field(min_length=2, max_length=64)
    metric: str = Field(min_length=2, max_length=120)
    start_date: date
    target_date: date
    priority: str = Field(default="High", pattern="^(Low|Medium|High|Urgent)$")
    owner_employee_id: uuid.UUID | None = None


class GoalProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    progress: float = Field(ge=0.0, le=1.0)
    note: str = Field(default="", max_length=500)


class GoalOut(BaseModel):
    id: uuid.UUID
    owner_employee_id: uuid.UUID
    title: str
    description: str
    category: str
    metric: str
    start_date: date
    target_date: date
    priority: str
    status: str
    progress: float
    notes: list[str]


class ReviewCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: uuid.UUID
    employee_id: uuid.UUID
    reviewer_manager_id: uuid.UUID


class ReviewSelfDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    self_summary: str = Field(min_length=1, max_length=4000)
    strengths: str = Field(default="", max_length=2000)
    challenges: str = Field(default="", max_length=2000)
    improvements: str = Field(default="", max_length=2000)
    self_rating: int = Field(ge=1, le=5)


class ReviewSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(default="submit", pattern="^(submit|return)$")
    self_summary: str | None = Field(default=None, max_length=4000)
    strengths: str | None = Field(default=None, max_length=2000)
    challenges: str | None = Field(default=None, max_length=2000)
    improvements: str | None = Field(default=None, max_length=2000)
    self_rating: int | None = Field(default=None, ge=1, le=5)
    manager_feedback: str | None = Field(default=None, max_length=4000)


class ReviewCompleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hr_comment: str = Field(default="Completed by HR", max_length=2000)


class ReviewOut(BaseModel):
    id: uuid.UUID
    cycle_id: uuid.UUID
    cycle_name: str
    employee_id: uuid.UUID
    employee_name: str
    reviewer_manager_id: uuid.UUID | None = None
    stage: str
    self_summary: str
    strengths: str
    challenges: str
    improvements: str
    self_rating: int | None = None
    is_draft: bool
    returned_for_changes: bool
    manager_feedback: str
    hr_comment: str
    created_at: datetime
