import uuid

from pydantic import BaseModel

from app.modules.authorization.permissions import RoleCode


class TokenVerificationPreview(BaseModel):
    auth_user_id: uuid.UUID
    email: str | None = None


class AuthMeResponse(BaseModel):
    employee_id: uuid.UUID
    auth_user_id: uuid.UUID
    employee_code: str
    full_name: str
    work_email: str
    department: str
    designation: str
    reporting_manager_id: uuid.UUID | None
    role: RoleCode
    role_label: str
    status: str
    permissions: list[str]


class AuthPermissionsResponse(BaseModel):
    role: RoleCode
    role_label: str
    permissions: list[str]
    is_admin_access: bool
