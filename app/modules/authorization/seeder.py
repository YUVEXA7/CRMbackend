from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business import LeaveType
from app.models.identity import (
    Department,
    Designation,
    Employee,
    Permission,
    Role,
    RolePermission,
)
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


DEFAULT_DEPARTMENTS: list[tuple[str, str]] = [
    ("Sales", "SLS"),
    ("IT", "IT"),
    ("People & HR", "HR"),
    ("Engineering", "ENG"),
    ("Product Design", "DSN"),
    ("Quality Assurance", "QA"),
    ("Operations", "OPS"),
    ("Executive", "EXEC"),
]

DEFAULT_DESIGNATIONS: list[str] = [
    "Sales Head",
    "Sales Executive",
    "IT Engineer",
    "HR Administrator",
    "Super Admin & Director",
    "Engineer",
    "Backend Engineer",
    "QA Lead",
    "Senior Product Designer",
    "Engineering Manager",
]

DEFAULT_LEAVE_TYPES: list[tuple[str, str, int, bool]] = [
    ("CL", "Casual Leave", 12, True),
    ("SL", "Sick Leave", 10, True),
    ("EL", "Earned Leave", 15, True),
]


async def seed_reference_catalogs(
    session: AsyncSession,
    *,
    admin_email: str | None = None,
    admin_name: str = "YUVEXA Super Admin",
    allowed_email_domain: str = "yuvexa.co.in",
) -> dict[str, int | str]:
    """Idempotently seed production RBAC and master catalogs without demo employee data."""
    rbac_summary = await seed_roles_and_permissions(session)

    await session.execute(
        pg_insert(Department)
        .values([{"name": name, "code": code} for name, code in DEFAULT_DEPARTMENTS])
        .on_conflict_do_nothing(index_elements=["name"])
    )
    await session.execute(
        pg_insert(Designation)
        .values([{"title": title} for title in DEFAULT_DESIGNATIONS])
        .on_conflict_do_nothing(index_elements=["title"])
    )
    await session.execute(
        pg_insert(LeaveType)
        .values(
            [
                {
                    "code": code,
                    "name": name,
                    "default_annual_quota": quota,
                    "requires_balance": req_bal,
                }
                for code, name, quota, req_bal in DEFAULT_LEAVE_TYPES
            ]
        )
        .on_conflict_do_nothing(index_elements=["code"])
    )
    await session.flush()

    admin_provisioned = "none"
    if admin_email:
        normalized_email = admin_email.strip().lower()
        domain = allowed_email_domain.strip().lower()
        if domain and not normalized_email.endswith(f"@{domain}"):
            raise ValueError(f"Admin email must end with @{domain}")

        existing = (
            await session.execute(
                select(Employee).where(func.lower(Employee.work_email) == normalized_email)
            )
        ).scalar_one_or_none()
        if existing is None:
            dept = (
                await session.execute(select(Department).where(Department.name == "Executive"))
            ).scalar_one()
            desig = (
                await session.execute(
                    select(Designation).where(Designation.title == "Super Admin & Director")
                )
            ).scalar_one()
            super_role = (
                await session.execute(select(Role).where(Role.code == RoleCode.SUPER_ADMIN.value))
            ).scalar_one()
            session.add(
                Employee(
                    employee_code="YUV-001",
                    full_name=admin_name.strip(),
                    work_email=normalized_email,
                    phone="+91 00000 00000",
                    department_id=dept.id,
                    designation_id=desig.id,
                    role_id=super_role.id,
                    joining_date=date.today(),
                    employment_type="Full-Time",
                    office_location="YUVEXA HQ",
                    status="Active",
                )
            )
            await session.flush()
            admin_provisioned = normalized_email
        else:
            admin_provisioned = f"existing:{normalized_email}"

    return {
        **rbac_summary,
        "departments": len(DEFAULT_DEPARTMENTS),
        "designations": len(DEFAULT_DESIGNATIONS),
        "leave_types": len(DEFAULT_LEAVE_TYPES),
        "admin_provisioned": admin_provisioned,
    }
