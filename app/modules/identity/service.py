from app.core.exceptions import ForbiddenError
from app.core.security import SupabaseTokenClaims
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.identity.repository import IdentityRepository

ACTIVE_EMPLOYEE_STATUS = "Active"


class IdentityService:
    """Resolves verified Supabase auth claims to an active YUVEXA employee."""

    def __init__(
        self,
        repository: IdentityRepository,
        *,
        allowed_email_domain: str = "yuvexa.co.in",
    ) -> None:
        self._repository = repository
        self._allowed_email_domain = allowed_email_domain.strip().lower()

    def _is_allowed_email(self, email: str | None) -> bool:
        if not self._allowed_email_domain:
            return True
        if not email:
            return False
        local, sep, domain = email.strip().lower().partition("@")
        return bool(local and sep and domain == self._allowed_email_domain)

    async def authorize_prelogin_email(self, work_email: str):
        """Verify an email belongs to an active, domain-permitted provisioned employee."""
        normalized_email = work_email.strip().lower()
        if not self._is_allowed_email(normalized_email):
            raise ForbiddenError(f"Only @{self._allowed_email_domain} user emails are permitted.")
        if not hasattr(self._repository, "get_employee_by_work_email"):
            raise ForbiddenError("Account lookup is not configured.")

        employee = await self._repository.get_employee_by_work_email(normalized_email)
        if employee is None:
            raise ForbiddenError("Account is not provisioned for YUVEXA workspace access.")
        if employee.status != ACTIVE_EMPLOYEE_STATUS:
            raise ForbiddenError("Account is inactive or suspended.")
        return employee

    async def resolve_authenticated_employee(
        self,
        claims: SupabaseTokenClaims,
    ) -> AuthenticatedEmployeeContext:
        if claims.email is not None and not self._is_allowed_email(claims.email):
            raise ForbiddenError(f"Only @{self._allowed_email_domain} user emails are permitted.")

        employee = await self._repository.get_employee_by_auth_user_id(claims.auth_user_id)
        if (
            employee is None
            and claims.email
            and hasattr(self._repository, "get_employee_by_work_email")
        ):
            candidate = await self._repository.get_employee_by_work_email(claims.email)
            if candidate is not None and candidate.auth_user_id is None:
                employee = await self._repository.link_auth_user_id(candidate, claims.auth_user_id)

        if employee is None:
            raise ForbiddenError("Account is not provisioned for YUVEXA workspace access.")

        if not self._is_allowed_email(employee.work_email):
            raise ForbiddenError(f"Only @{self._allowed_email_domain} user emails are permitted.")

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
