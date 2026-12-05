from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Permission, Role, RolePermission
from app.modules.authorization.permissions import (
    ROLE_PERMISSION_MATRIX,
    PermissionCode,
    RoleCode,
)

ROLE_METADATA: dict[RoleCode, tuple[str, str]] = {
    RoleCode.EMPLOYEE: (
        "Employee",
        "Personal attendance, leave, tasks & payslips",
    ),
    RoleCode.MANAGER: (
        "Manager",
        "Team attendance, approvals, tasks & reviews",
    ),
    RoleCode.HR_ADMIN: (
        "HR Admin",
        "People, invitations, final leave & payroll runs",
    ),
    RoleCode.SUPER_ADMIN: (
        "Super Admin",
        "Organization overview, roles, payroll & settings",
    ),
}


def _permission_category(code: PermissionCode) -> str:
    return code.value.split(":", 1)[0].replace("_", " ").title()


async def seed_roles_and_permissions(session: AsyncSession) -> dict[str, int]:
    """Idempotently seed approved YUVEXA roles, permissions, and mappings.

    Uses ON CONFLICT DO NOTHING so repeated executions never duplicate rows
    or destructively overwrite existing role/permission customizations.
    """
    role_rows = [
        {
            "code": role_code.value,
            "label": ROLE_METADATA[role_code][0],
            "description": ROLE_METADATA[role_code][1],
        }
        for role_code in RoleCode
    ]
    await session.execute(
        pg_insert(Role).values(role_rows).on_conflict_do_nothing(index_elements=["code"])
    )

    perm_rows = [
        {
            "code": perm.value,
            "category": _permission_category(perm),
            "description": f"Approved RBAC permission: {perm.value}",
        }
        for perm in PermissionCode
    ]
    await session.execute(
        pg_insert(Permission).values(perm_rows).on_conflict_do_nothing(index_elements=["code"])
    )

    roles_by_code = {r.code: r.id for r in (await session.execute(select(Role))).scalars().all()}
    perms_by_code = {
        p.code: p.id for p in (await session.execute(select(Permission))).scalars().all()
    }

    assoc_rows = [
        {
            "role_id": roles_by_code[role_code.value],
            "permission_id": perms_by_code[perm.value],
        }
        for role_code, perms in ROLE_PERMISSION_MATRIX.items()
        for perm in perms
    ]
    if assoc_rows:
        await session.execute(
            pg_insert(RolePermission)
            .values(assoc_rows)
            .on_conflict_do_nothing(index_elements=["role_id", "permission_id"])
        )

    await session.flush()
    return {
        "roles_total": len(roles_by_code),
        "permissions_total": len(perms_by_code),
        "associations_seeded": len(assoc_rows),
    }
