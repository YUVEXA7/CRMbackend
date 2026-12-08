import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import get_settings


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


class EmployeeCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=150)
    work_email: EmailStr
    phone: str = Field(min_length=6, max_length=32)
    department_id: uuid.UUID
    designation_id: uuid.UUID
    reporting_manager_id: uuid.UUID | None = None
    role_code: str = "employee"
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


class EmployeeAdminUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    reporting_manager_id: uuid.UUID | None = None
    status: str | None = Field(default=None, pattern="^(Active|Inactive|Suspended)$")
    office_location: str | None = Field(default=None, max_length=120)
    employment_type: str | None = Field(default=None, max_length=40)


class ReportingInfoOut(BaseModel):
    employee_id: uuid.UUID
    reporting_manager: EmployeeDirectoryOut | None = None
