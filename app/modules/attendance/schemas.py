import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field


class AttendanceRecordOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    department: str
    attendance_date: date
    office_location: str
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    total_minutes: int
    status: str


class AttendanceSummaryOut(BaseModel):
    year: int
    month: int
    days_recorded: int
    completed_days: int
    total_minutes: int


class AttendanceCheckInIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    office_location: str = Field(default="YUVEXA Bengaluru HQ", max_length=120)


class AttendanceCorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    status: str | None = Field(
        default=None,
        pattern="^(Not Checked In|Checked In|Completed|Present|Late|Half Day|Absent)$",
    )
    reason: str = Field(min_length=3, max_length=500)


class AdjustmentCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attendance_date: date
    requested_check_in: time
    requested_check_out: time
    reason: str = Field(min_length=3, max_length=500)
    supporting_note: str = Field(default="", max_length=500)


class AdjustmentDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str = Field(default="", max_length=500)


class AdjustmentOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    attendance_date: date
    original_summary: str
    requested_check_in: time
    requested_check_out: time
    reason: str
    supporting_note: str
    status: str
    reviewed_by_employee_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
