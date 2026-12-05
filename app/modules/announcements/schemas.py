import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AnnouncementCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=3, max_length=4000)
    audience: str = Field(default="Everyone", pattern="^(Everyone|Managers|HR)$")
    priority: str = Field(default="Normal", pattern="^(Normal|High|Urgent)$")


class AnnouncementUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=180)
    body: str | None = Field(default=None, min_length=3, max_length=4000)
    audience: str | None = Field(default=None, pattern="^(Everyone|Managers|HR)$")
    priority: str | None = Field(default=None, pattern="^(Normal|High|Urgent)$")


class AnnouncementOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    audience: str
    author_employee_id: uuid.UUID
    author_name: str
    priority: str
    status: str
    read_count: int
    acknowledged: bool
    published_at: datetime | None = None
    created_at: datetime
