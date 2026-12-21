"""Idempotent CLI script to provision the initial YUVEXA production team roster.

Usage (requires DATABASE_URL in environment or .env):
  python scripts/seed_yuvexa_team.py
  python scripts/seed_yuvexa_team.py --sync-roles
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.session import dispose_engine, get_session_factory
from app.models.business import LeaveBalance, LeaveType
from app.models.identity import Department, Designation, Employee, Role
from app.modules.authorization.seeder import seed_reference_catalogs


@dataclass(frozen=True)
class TeamMemberSpec:
    employee_code: str
    full_name: str
    work_email: str
    role_code: str
    department_name: str
    designation_title: str
    manager_email: str | None
    status: str = "Active"


YUVEXA_TEAM_ROSTER: tuple[TeamMemberSpec, ...] = (
    TeamMemberSpec(
        employee_code="YUV-001",
        full_name="Aditya Pai",
        work_email="adityapai@yuvexa.co.in",
        role_code="super_admin",
        department_name="Sales",
        designation_title="Sales Head",
        manager_email=None,
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-002",
        full_name="Anagha Prabhu",
        work_email="anagharprabhu@yuvexa.co.in",
        role_code="hr_admin",
        department_name="People & HR",
        designation_title="HR Administrator",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-003",
        full_name="Darshan Urs",
        work_email="darshanurs@yuvexa.co.in",
        role_code="employee",
        department_name="IT",
        designation_title="IT Engineer",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-004",
        full_name="Chirag Shetty",
        work_email="chiragshetty@yuvexa.co.in",
        role_code="employee",
        department_name="IT",
        designation_title="IT Engineer",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-005",
        full_name="Dhanush Urs",
        work_email="dhanushurs@yuvexa.co.in",
        role_code="employee",
        department_name="Sales",
        designation_title="Sales Executive",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-006",
        full_name="Krishn Kumar",
        work_email="krishnkumar@yuvexa.co.in",
        role_code="employee",
        department_name="Sales",
        designation_title="Sales Executive",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-007",
        full_name="Sindhuri Margala",
        work_email="sindhuri@yuvexa.co.in",
        role_code="employee",
        department_name="Sales",
        designation_title="Sales Executive",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
    TeamMemberSpec(
        employee_code="YUV-008",
        full_name="Ganesh Munigonda",
        work_email="ganeshm@yuvexa.co.in",
        role_code="employee",
        department_name="Sales",
        designation_title="Sales Executive",
        manager_email="adityapai@yuvexa.co.in",
        status="Suspended",
    ),
    TeamMemberSpec(
        employee_code="YUV-009",
        full_name="Chandra Mouli",
        work_email="chandramouli@yuvexa.co.in",
        role_code="employee",
        department_name="IT",
        designation_title="IT Engineer",
        manager_email="adityapai@yuvexa.co.in",
        status="Active",
    ),
)


async def _allocate_safe_code(session, preferred: str) -> str:
    taken = {
        row.upper()
        for row in (await session.execute(select(Employee.employee_code))).scalars().all()
    }
    if preferred.upper() not in taken:
        return preferred
    n = 1
    while f"YUV-{n:03d}" in taken:
        n += 1
    return f"YUV-{n:03d}"


async def provision_yuvexa_team(*, sync_existing_roles: bool = True) -> dict[str, int]:
    settings = get_settings()
    domain = (settings.ALLOWED_EMAIL_DOMAIN or "yuvexa.co.in").strip().lower()
    session_factory = get_session_factory()
    created = 0
    updated = 0
    today = date.today()
    years = {today.year, today.year + 1}

    async with session_factory() as session:
        await seed_reference_catalogs(session, allowed_email_domain=domain)

        roles = {r.code: r for r in (await session.execute(select(Role))).scalars().all()}
        depts = {d.name: d for d in (await session.execute(select(Department))).scalars().all()}
        desigs = {
            d.title: d for d in (await session.execute(select(Designation))).scalars().all()
        }
        leave_types = [
            lt
            for lt in (await session.execute(select(LeaveType))).scalars().all()
            if lt.requires_balance
        ]

        employees_by_email: dict[str, Employee] = {}
        for spec in YUVEXA_TEAM_ROSTER:
            email = spec.work_email.strip().lower()
            if domain and not email.endswith(f"@{domain}"):
                raise ValueError(f"Email {email} does not match @{domain}")

            emp = (
                await session.execute(
                    select(Employee).where(func.lower(Employee.work_email) == email)
                )
            ).scalar_one_or_none()

            if emp is None:
                code = await _allocate_safe_code(session, spec.employee_code)
                emp = Employee(
                    employee_code=code,
                    full_name=spec.full_name,
                    work_email=email,
                    phone="+91 00000 00000",
                    department_id=depts[spec.department_name].id,
                    designation_id=desigs[spec.designation_title].id,
                    role_id=roles[spec.role_code].id,
                    joining_date=today,
                    employment_type="Full-Time",
                    office_location="YUVEXA Bengaluru HQ",
                    status=spec.status,
                )
                session.add(emp)
                await session.flush()
                created += 1
            elif sync_existing_roles:
                emp.full_name = spec.full_name
                emp.department_id = depts[spec.department_name].id
                emp.designation_id = desigs[spec.designation_title].id
                emp.role_id = roles[spec.role_code].id
                emp.status = spec.status
                await session.flush()
                updated += 1

            employees_by_email[email] = emp

        for spec in YUVEXA_TEAM_ROSTER:
            if not spec.manager_email:
                continue
            emp = employees_by_email[spec.work_email.lower()]
            mgr = employees_by_email.get(spec.manager_email.lower())
            if mgr and emp.reporting_manager_id != mgr.id and emp.id != mgr.id:
                emp.reporting_manager_id = mgr.id

        balance_rows = [
            {
                "employee_id": emp.id,
                "leave_type_id": lt.id,
                "year": yr,
                "total_days": Decimal(lt.default_annual_quota),
                "used_days": Decimal("0.0"),
                "pending_days": Decimal("0.0"),
            }
            for emp in employees_by_email.values()
            if emp.status == "Active"
            for lt in leave_types
            for yr in years
        ]
        if balance_rows:
            await session.execute(
                pg_insert(LeaveBalance)
                .values(balance_rows)
                .on_conflict_do_nothing(index_elements=["employee_id", "leave_type_id", "year"])
            )

        await session.commit()

    await dispose_engine()
    return {"created": created, "updated": updated, "total": len(YUVEXA_TEAM_ROSTER)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision initial YUVEXA team roster.")
    parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Only create missing employees without updating existing roles/departments.",
    )
    args = parser.parse_args()
    summary = asyncio.run(provision_yuvexa_team(sync_existing_roles=not args.no_overwrite))
    print(f"YUVEXA team provisioning complete: {summary}")


if __name__ == "__main__":
    main()
