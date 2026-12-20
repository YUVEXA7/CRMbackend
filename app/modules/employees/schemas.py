import re
import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import get_settings

_PHONE_ALLOWED_RE = re.compile(r"^\+?[\d\s\-()]+$")


def _validate_phone_number(value: str) -> str:
    cleaned = value.strip()
    if not _PHONE_ALLOWED_RE.match(cleaned):
        raise ValueError("Phone number can only contain digits, +, spaces, -, and ()")
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 10 or len(digits) > 15:
        raise ValueError("Phone number must contain between 10 and 15 digits")
    return cleaned


class DepartmentOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str | None = None


class DesignationOut(BaseModel):
    id: uuid.UUID
    title: str


class RoleOut(BaseModel):
    code: str
    label: str
    description: str
    permissions: list[str]


class RoleAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_code: str = Field(pattern="^(employee|manager|hr_admin|super_admin)$")


class EmployeeDirectoryOut(BaseModel):
    id: uuid.UUID
    employee_code: str
    full_name: str
    work_email: str
    department: str
    designation: str
    reporting_manager_id: uuid.UUID | None = None
    reporting_manager_name: str | None = None
    role: str
    office_location: str
    status: str


class EmployeeDetailOut(EmployeeDirectoryOut):
    personal_email: str | None = None
    phone: str
    date_of_birth: date | None = None
    address: str | None = None
    emergency_contact: str | None = None
    joining_date: date
    employment_type: str


class SelfProfileUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    personal_email: EmailStr | None = None
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    date_of_birth: date | None = None
    address: str | None = Field(default=None, max_length=500)
    emergency_contact: str | None = Field(default=None, max_length=255)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_phone_number(value)


class EmployeeCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=150)
    work_email: EmailStr
    phone: str = Field(min_length=6, max_length=32)
    department_id: uuid.UUID
    designation_id: uuid.UUID
    reporting_manager_id: uuid.UUID | None = None
    role_code: str = Field(
        default="employee",
        pattern="^(employee|manager|hr_admin|super_admin)$",
    )
    joining_date: date
    employment_type: str = "Full-Time"
    office_location: str = "YUVEXA Bengaluru HQ"

    @field_validator("work_email")
    @classmethod
    def validate_work_email_domain(cls, value: EmailStr) -> EmailStr:
        domain = get_settings().ALLOWED_EMAIL_DOMAIN.strip().lower()
        if domain and not str(value).strip().lower().endswith(f"@{domain}"):
            raise ValueError(f"Work email must end with @{domain}")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return _validate_phone_number(value)


class EmployeeAdminUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    reporting_manager_id: uuid.UUID | None = None
    status: str | None = Field(default=None, pattern="^(Active|Inactive|Suspended)$")
    office_location: str | None = Field(default=None, max_length=120)
    employment_type: str | None = Field(default=None, max_length=40)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_phone_number(value)


class ReportingInfoOut(BaseModel):
    employee_id: uuid.UUID
    reporting_manager: EmployeeDirectoryOut | None = None


class ResendInviteOut(BaseModel):
    employee_id: uuid.UUID
    work_email: str
    welcome_sent: bool
    otp_sent: bool


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_employee_id: uuid.UUID
    actor_name: str
    action: str
    entity_type: str
    entity_id: uuid.UUID | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
