import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PayrollPeriodCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_label: str = Field(min_length=3, max_length=64)
    start_date: date
    end_date: date


class PayrollPeriodOut(BaseModel):
    id: uuid.UUID
    period_label: str
    start_date: date
    end_date: date


class PayrollRunCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payroll_period_id: uuid.UUID


class PayrollComponentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    gross_amount: Decimal = Field(ge=Decimal("0.00"), decimal_places=2)
    deductions_amount: Decimal = Field(ge=Decimal("0.00"), decimal_places=2)


class PayrollCalculateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PayrollComponentInput] = Field(min_length=1)


class PayrollTransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=500)


class PayrollRunItemOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    gross_amount: Decimal
    deductions_amount: Decimal
    net_amount: Decimal


class PayrollPrefillItemOut(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    department: str
    gross_amount: Decimal
    deductions_amount: Decimal


class PayrollRunOut(BaseModel):
    id: uuid.UUID
    payroll_period_id: uuid.UUID
    period_label: str
    employee_count: int
    gross_amount: Decimal
    deductions_amount: Decimal
    total_outlay: Decimal
    status: str
    created_by_employee_id: uuid.UUID
    created_by_name: str
    reviewed_by_employee_id: uuid.UUID | None = None
    approved_by_employee_id: uuid.UUID | None = None
    published_at: datetime | None = None
    items: list[PayrollRunItemOut] = Field(default_factory=list)


class PayslipOut(BaseModel):
    id: uuid.UUID
    payroll_run_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    employee_code: str
    month_label: str
    gross_amount: Decimal
    deductions_amount: Decimal
    net_amount: Decimal
    status: str
    published_at: datetime | None = None
