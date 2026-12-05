import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class TaskActivityOut(BaseModel):
    title: str
    actor_employee_id: uuid.UUID
    created_at: datetime


class TaskCommentOut(BaseModel):
    id: uuid.UUID
    author_employee_id: uuid.UUID
    body: str
    created_at: datetime


class TaskOut(BaseModel):
    id: uuid.UUID
    task_code: str
    project_id: uuid.UUID
    project_name: str
    title: str
    description: str
    assigned_by_employee_id: uuid.UUID
    assigned_by_name: str
    primary_assignee_id: uuid.UUID
    assignee_name: str
    priority: str
    status: str
    progress: float
    due_date: date
    created_at: datetime
    comments: list[TaskCommentOut] = Field(default_factory=list)
    activity: list[TaskActivityOut] = Field(default_factory=list)


class TaskCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: uuid.UUID
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(min_length=2, max_length=1000)
    assignee_id: uuid.UUID
    priority: str = Field(default="Medium", pattern="^(Low|Medium|High|Urgent)$")
    due_date: date


class TaskUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, min_length=2, max_length=1000)
    assignee_id: uuid.UUID | None = None
    priority: str | None = Field(default=None, pattern="^(Low|Medium|High|Urgent)$")
    due_date: date | None = None
    progress: float | None = Field(default=None, ge=0.0, le=1.0)


class TaskStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^(To Do|In Progress|In Review|Completed|Cancelled)$")


class TaskCommentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=1000)
