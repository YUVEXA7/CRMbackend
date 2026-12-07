import uuid
from types import SimpleNamespace

import pytest

from app.core.exceptions import ForbiddenError
from app.core.security import SupabaseTokenClaims
from app.modules.authorization.permissions import (
    ROLE_PERMISSION_MATRIX,
    PermissionCode,
    RoleCode,
)
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.identity.service import IdentityService


def _claims(auth_user_id: uuid.UUID) -> SupabaseTokenClaims:
    return SupabaseTokenClaims(
        auth_user_id=auth_user_id,
        email="user@yuvexa.co.in",
        audience="authenticated",
        issuer="https://test-project.supabase.co/auth/v1",
        expires_at=9999999999,
        role_claim="authenticated",
    )


def _fake_employee(*, auth_user_id: uuid.UUID, role_code: str, status: str = "Active"):
    perms = [SimpleNamespace(code=p.value) for p in ROLE_PERMISSION_MATRIX[RoleCode(role_code)]]
    return SimpleNamespace(
        id=uuid.uuid4(),
        auth_user_id=auth_user_id,
        employee_code="YUV-104",
        full_name="Aanya Shah",
        work_email="aanya.shah@yuvexa.co.in",
        department=SimpleNamespace(name="Product Design"),
        designation=SimpleNamespace(title="Senior Product Designer"),
        reporting_manager_id=None,
        role=SimpleNamespace(
            code=role_code, label=role_code.replace("_", " ").title(), permissions=perms
        ),
        status=status,
    )


@pytest.mark.parametrize(
    ("role_code", "allowed", "denied"),
    [
        (
            RoleCode.EMPLOYEE,
            [PermissionCode.ATTENDANCE_OWN, PermissionCode.PAYSLIPS_READ_OWN],
            [
                PermissionCode.EMPLOYEES_WRITE,
                PermissionCode.PAYROLL_ADMINISTER,
                PermissionCode.ROLES_ASSIGN,
            ],
        ),
        (
            RoleCode.MANAGER,
            [PermissionCode.LEAVE_APPROVE_MANAGER, PermissionCode.EMPLOYEES_READ_TEAM],
            [PermissionCode.LEAVE_APPROVE_HR, PermissionCode.PAYROLL_ADMINISTER],
        ),
        (
            RoleCode.HR_ADMIN,
            [
                PermissionCode.EMPLOYEES_WRITE,
                PermissionCode.LEAVE_APPROVE_HR,
                PermissionCode.PAYROLL_ADMINISTER,
            ],
            [PermissionCode.ROLES_ASSIGN, PermissionCode.SETTINGS_WRITE],
        ),
        (
            RoleCode.SUPER_ADMIN,
            [
                PermissionCode.ROLES_ASSIGN,
                PermissionCode.SETTINGS_WRITE,
                PermissionCode.PAYROLL_ADMINISTER,
            ],
            [],
        ),
    ],
)
async def test_all_four_roles_resolve_authoritative_permissions(
    role_code: RoleCode,
    allowed: list[PermissionCode],
    denied: list[PermissionCode],
) -> None:
    auth_id = uuid.uuid4()

    class _Repo:
        async def get_employee_by_auth_user_id(self, _uid: uuid.UUID):
            return _fake_employee(auth_user_id=auth_id, role_code=role_code.value)

    ctx: AuthenticatedEmployeeContext = await IdentityService(
        _Repo()
    ).resolve_authenticated_employee(_claims(auth_id))
    assert ctx.role_code == role_code
    for perm in allowed:
        assert ctx.has_all_permissions(perm)
    for perm in denied:
        assert not ctx.has_all_permissions(perm)


async def test_missing_employee_mapping_rejected() -> None:
    class _EmptyRepo:
        async def get_employee_by_auth_user_id(self, _uid: uuid.UUID):
            return None

    with pytest.raises(ForbiddenError):
        await IdentityService(_EmptyRepo()).resolve_authenticated_employee(_claims(uuid.uuid4()))


@pytest.mark.parametrize("status", ["Inactive", "Suspended"])
async def test_non_active_employee_rejected(status: str) -> None:
    auth_id = uuid.uuid4()

    class _Repo:
        async def get_employee_by_auth_user_id(self, _uid: uuid.UUID):
            return _fake_employee(
                auth_user_id=auth_id,
                role_code=RoleCode.EMPLOYEE.value,
                status=status,
            )

    with pytest.raises(ForbiddenError):
        await IdentityService(_Repo()).resolve_authenticated_employee(_claims(auth_id))
