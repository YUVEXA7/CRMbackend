import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.authorization.permissions import RoleCode


class OtpAuthorizeIn(BaseModel):
    work_email: str = Field(..., min_length=5, max_length=254)
    purpose: Literal["activation", "recovery"] = "activation"

    @field_validator("work_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class EmailPasswordLoginIn(BaseModel):
    work_email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=6, max_length=256)

    @field_validator("work_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class GoogleLoginIn(BaseModel):
    id_token: str = Field(..., min_length=20)
    access_token: str | None = None


class OtpVerifyIn(BaseModel):
    work_email: str = Field(..., min_length=5, max_length=254)
    otp: str = Field(..., min_length=4, max_length=12)
    purpose: Literal["activation", "recovery"] = "activation"

    @field_validator("work_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class PasswordUpdateIn(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=256)


class RefreshSessionIn(BaseModel):
    refresh_token: str = Field(..., min_length=1)


class OtpAuthorizeOut(BaseModel):
    allowed: bool
    work_email: str
    full_name: str
    purpose: Literal["activation", "recovery"]
    supabase_user_provisioned: bool = False
    email_sent: bool = False


class AuthTokensOut(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "bearer"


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


class AuthSessionOut(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "bearer"
    user: AuthMeResponse


class PasswordUpdateOut(BaseModel):
    updated: bool = True
    work_email: str


class LogoutOut(BaseModel):
    signed_out: bool = True


class AuthPermissionsResponse(BaseModel):
    role: RoleCode
    role_label: str
    permissions: list[str]
    is_admin_access: bool
