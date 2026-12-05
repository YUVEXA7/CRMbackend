from app.core.exceptions import ForbiddenError
from app.core.security import SupabaseTokenClaims
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.identity.repository import IdentityRepository

ACTIVE_EMPLOYEE_STATUS = "Active"


class IdentityService:
    """Resolves verified Supabase auth claims to an active YUVEXA employee."""

    def __init__(self, repository: IdentityRepository) -> None:
        self._repository = repository

    async def resolve_authenticated_employee(
        self,
        claims: SupabaseTokenClaims,
    ) -> AuthenticatedEmployeeContext:
        employee = await self._repository.get_employee_by_auth_user_id(claims.auth_user_id)
        if employee is None:
            raise ForbiddenError("Account is not provisioned for YUVEXA workspace access.")

        if employee.status != ACTIVE_EMPLOYEE_STATUS:
            raise ForbiddenError("Account is inactive or suspended.")

        try:
            role_code = RoleCode(employee.role.code)
        except ValueError as exc:
            raise ForbiddenError("Assigned employee role is invalid.") from exc

        permissions = frozenset(perm.code for perm in employee.role.permissions)

        return AuthenticatedEmployeeContext(
            employee_id=employee.id,
            auth_user_id=claims.auth_user_id,
            employee_code=employee.employee_code,
            full_name=employee.full_name,
            work_email=employee.work_email,
            department=employee.department.name,
            designation=employee.designation.title,
            reporting_manager_id=employee.reporting_manager_id,
            role_code=role_code,
            role_label=employee.role.label,
            status=employee.status,
            permissions=permissions,
        )
