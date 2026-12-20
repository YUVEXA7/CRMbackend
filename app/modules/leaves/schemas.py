import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class LeaveTypeOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    default_annual_quota: int
    requires_balance: bool


class LeaveBalanceOut(BaseModel):
    leave_type: str
    year: int
    total_days: float
    used_days: float
    pending_days: float
    available_days: float


class LeaveHistoryItemOut(BaseModel):
    actor_employee_id: uuid.UUID
    from_stage: str
    to_stage: str
    decision: str
    note: str | None = None
    created_at: datetime


class LeaveRequestOut(BaseModel):
    id: uuid.UUID
    request_code: str
    employee_id: uuid.UUID
    employee_name: str
    leave_type: str
    start_date: date
    end_date: date
    days_count: float
    day_portion: str
    reason: str
    stage: str
    manager_note: str | None = None
    hr_note: str | None = None
    created_at: datetime
    history: list[LeaveHistoryItemOut] = Field(default_factory=list)


class LeaveCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    day_portion: str = Field(default="Full Day", pattern="^(Full Day|Half Day)$")
    reason: str = Field(min_length=3, max_length=500)


class LeaveDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool
    note: str | None = Field(default=None, max_length=500)


class HolidayOut(BaseModel):
    id: uuid.UUID | None = None
    holiday_date: date
    name: str
    holiday_type: str


class HolidayCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holiday_date: date
    name: str = Field(min_length=2, max_length=120)
    holiday_type: str = Field(
        default="Company",
        pattern="^(National|Regional|Company|Optional)$",
    )


class BalanceInitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2020, le=2100)
    employee_id: uuid.UUID | None = None


class BalanceInitOut(BaseModel):
    year: int
    employees_processed: int
    balances_created: int
