import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class ProjectMemberOut(BaseModel):
    employee_id: uuid.UUID
    full_name: str
    employee_code: str


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    owner_employee_id: uuid.UUID
    owner_name: str
    start_date: date
    end_date: date
    status: str
    priority: str
    progress: float
    members: list[ProjectMemberOut] = Field(default_factory=list)


class ProjectCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    description: str = Field(min_length=3, max_length=1000)
    owner_employee_id: uuid.UUID | None = None
    start_date: date
    end_date: date
    priority: str = Field(default="High", pattern="^(Low|Medium|High|Urgent)$")
    member_ids: list[uuid.UUID] = Field(default_factory=list)


class ProjectUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, min_length=3, max_length=1000)
    owner_employee_id: uuid.UUID | None = None
    status: str | None = Field(
        default=None,
        pattern="^(Planning|Active|On Hold|Completed|Cancelled)$",
    )
    priority: str | None = Field(default=None, pattern="^(Low|Medium|High|Urgent)$")
    progress: float | None = Field(default=None, ge=0.0, le=1.0)


class ProjectMemberAddIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
