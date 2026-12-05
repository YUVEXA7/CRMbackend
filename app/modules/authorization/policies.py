import uuid
from dataclasses import dataclass

from app.modules.authorization.permissions import PermissionCode, RoleCode


@dataclass(frozen=True, slots=True)
class AuthenticatedEmployeeContext:
    """Backend-authoritative identity, role, and permission context."""

    employee_id: uuid.UUID
    auth_user_id: uuid.UUID
    employee_code: str
    full_name: str
    work_email: str
    department: str
    designation: str
    reporting_manager_id: uuid.UUID | None
    role_code: RoleCode
    role_label: str
    status: str
    permissions: frozenset[str]

    def has_role(self, *allowed_roles: RoleCode) -> bool:
        return self.role_code in allowed_roles

    def has_all_permissions(self, *required_permissions: PermissionCode | str) -> bool:
        required = {p.value if isinstance(p, PermissionCode) else p for p in required_permissions}
        return required.issubset(self.permissions)
