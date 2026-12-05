import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    category: str
    description: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    uploaded_by_employee_id: uuid.UUID
    owner_employee_id: uuid.UUID | None = None
    access_level: str
    verification_status: str
    expiry_date: date | None = None
    status: str
    created_at: datetime


class SignedDownloadOut(BaseModel):
    document_id: uuid.UUID
    signed_url: str
    expires_in_seconds: int


class DocumentUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=1000)
    verification_status: str | None = Field(default=None, pattern="^(Pending|Verified|Rejected)$")
    expiry_date: date | None = None
    status: str | None = Field(default=None, pattern="^(Active|Archived)$")
