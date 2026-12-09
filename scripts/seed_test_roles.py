"""Provision idempotent test accounts across all 4 YUVEXA CRM roles.

Usage:
  1) Provision DB rows + Supabase Auth users (recommended for full login testing):
       $env:DATABASE_URL="postgresql+asyncpg://..."
       $env:SUPABASE_URL="https://qanppsvzpdixnvlovkra.supabase.co"
       $env:SUPABASE_SERVICE_ROLE_KEY="<your-service-role-key>"
       python scripts/seed_test_roles.py

  2) Provision/verify PostgreSQL employee & leave balance rows only:
       $env:DATABASE_URL="postgresql+asyncpg://..."
       python scripts/seed_test_roles.py --db-only

  3) Remove the 4 test employees (and Auth users if SUPABASE_SERVICE_ROLE_KEY is set):
       python scripts/seed_test_roles.py --cleanup
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.session import dispose_engine, get_session_factory
from app.models.business import LeaveBalance, LeaveType
from app.models.identity import Department, Designation, Employee, Role
from app.modules.authorization.seeder import seed_reference_catalogs


@dataclass(frozen=True)
class TestRoleAccountSpec:
    employee_code: str
    full_name: str
    work_email: str
    role_code: str
    department_name: str
    designation_title: str
    manager_code: str | None


TEST_ROLE_ACCOUNTS: tuple[TestRoleAccountSpec, ...] = (
    TestRoleAccountSpec(
        employee_code="YUV-T01",
        full_name="YUVEXA Test Super Admin",
        work_email="superadmin.test@yuvexa.co.in",
        role_code="super_admin",
        department_name="Executive",
        designation_title="Super Admin & Director",
        manager_code=None,
    ),
    TestRoleAccountSpec(
        employee_code="YUV-T02",
        full_name="YUVEXA Test HR Admin",
        work_email="hr.test@yuvexa.co.in",
        role_code="hr_admin",
        department_name="People & HR",
        designation_title="HR Administrator",
        manager_code="YUV-T01",
    ),
    TestRoleAccountSpec(
        employee_code="YUV-T03",
        full_name="YUVEXA Test Manager",
        work_email="manager.test@yuvexa.co.in",
        role_code="manager",
        department_name="Engineering",
        designation_title="Engineering Manager",
        manager_code="YUV-T01",
    ),
    TestRoleAccountSpec(
        employee_code="YUV-T04",
        full_name="YUVEXA Test Employee",
        work_email="employee.test@yuvexa.co.in",
        role_code="employee",
        department_name="Engineering",
        designation_title="Backend Engineer",
        manager_code="YUV-T03",
    ),
)


def _generate_strong_password() -> str:
    return f"Yvx!{secrets.token_urlsafe(10)}9a"


def _supabase_admin_request(
    supabase_url: str,
    service_role_key: str,
    method: str,
    path: str,
    payload: dict | None = None,
) -> dict:
    url = f"{supabase_url.rstrip('/')}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8").strip()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        msg = f"Supabase Admin API {method} {path} failed ({exc.code}): {body}"
        raise RuntimeError(msg) from exc


def _list_auth_users_by_email(supabase_url: str, service_role_key: str) -> dict[str, uuid.UUID]:
    mapping: dict[str, uuid.UUID] = {}
    page = 1
    while True:
        res = _supabase_admin_request(
            supabase_url,
            service_role_key,
            "GET",
            f"/auth/v1/admin/users?page={page}&per_page=100",
        )
        users = res.get("users") or []
        for user in users:
            email = str(user.get("email") or "").strip().lower()
            uid = user.get("id")
            if email and uid:
                mapping[email] = uuid.UUID(str(uid))
        if len(users) < 100:
            break
        page += 1
    return mapping


def _upsert_supabase_auth_user(
    supabase_url: str,
    service_role_key: str,
    *,
    email: str,
    password: str,
    full_name: str,
    existing_by_email: dict[str, uuid.UUID],
) -> uuid.UUID:
    normalized = email.strip().lower()
    existing_id = existing_by_email.get(normalized)
    if existing_id is not None:
        _supabase_admin_request(
            supabase_url,
            service_role_key,
            "PUT",
            f"/auth/v1/admin/users/{existing_id}",
            {
                "password": password,
                "email_confirm": True,
                "user_metadata": {"full_name": full_name},
            },
        )
        return existing_id

    created = _supabase_admin_request(
        supabase_url,
        service_role_key,
        "POST",
        "/auth/v1/admin/users",
        {
            "email": normalized,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"full_name": full_name},
        },
    )
    return uuid.UUID(str(created["id"]))


async def _provision_db_accounts(auth_ids: dict[str, uuid.UUID]) -> dict[str, str]:
    settings = get_settings()
    session_factory = get_session_factory()
    provisioned_codes: dict[str, str] = {}

    async with session_factory() as session:
        await seed_reference_catalogs(
            session,
            allowed_email_domain=settings.ALLOWED_EMAIL_DOMAIN,
        )

        depts = {d.name: d.id for d in (await session.execute(select(Department))).scalars().all()}
        desigs = {
            d.title: d.id for d in (await session.execute(select(Designation))).scalars().all()
        }
        roles = {r.code: r.id for r in (await session.execute(select(Role))).scalars().all()}
        leave_types = (await session.execute(select(LeaveType))).scalars().all()

        employees_by_code: dict[str, Employee] = {}
        for spec in TEST_ROLE_ACCOUNTS:
            emp = (
                await session.execute(
                    select(Employee).where(
                        (Employee.employee_code == spec.employee_code)
                        | (func.lower(Employee.work_email) == spec.work_email)
                    )
                )
            ).scalar_one_or_none()
            auth_id = auth_ids.get(spec.work_email)
            if emp is None:
                emp = Employee(
                    auth_user_id=auth_id,
                    employee_code=spec.employee_code,
                    full_name=spec.full_name,
                    work_email=spec.work_email,
                    phone="+91 90000 00000",
                    department_id=depts[spec.department_name],
                    designation_id=desigs[spec.designation_title],
                    role_id=roles[spec.role_code],
                    joining_date=date.today(),
                    employment_type="Full-Time",
                    office_location="YUVEXA HQ",
                    status="Active",
                )
                session.add(emp)
                await session.flush()
            else:
                emp.role_id = roles[spec.role_code]
                emp.department_id = depts[spec.department_name]
                emp.designation_id = desigs[spec.designation_title]
                emp.status = "Active"
                if auth_id is not None:
                    emp.auth_user_id = auth_id
                await session.flush()
            employees_by_code[spec.employee_code] = emp
            provisioned_codes[spec.role_code] = spec.work_email

        for spec in TEST_ROLE_ACCOUNTS:
            if spec.manager_code and spec.manager_code in employees_by_code:
                employees_by_code[spec.employee_code].reporting_manager_id = employees_by_code[
                    spec.manager_code
                ].id

        current_year = date.today().year
        balance_rows = [
            {
                "employee_id": emp.id,
                "leave_type_id": lt.id,
                "year": current_year,
                "total_days": Decimal(lt.default_annual_quota),
                "used_days": Decimal("0.0"),
                "pending_days": Decimal("0.0"),
            }
            for emp in employees_by_code.values()
            for lt in leave_types
            if lt.requires_balance
        ]
        if balance_rows:
            await session.execute(
                pg_insert(LeaveBalance)
                .values(balance_rows)
                .on_conflict_do_nothing(
                    index_elements=["employee_id", "leave_type_id", "year"]
                )
            )

        await session.commit()

    await dispose_engine()
    return provisioned_codes


async def _cleanup_accounts(supabase_url: str, service_role_key: str | None) -> None:
    session_factory = get_session_factory()
    emails = [spec.work_email for spec in TEST_ROLE_ACCOUNTS]
    codes = [spec.employee_code for spec in TEST_ROLE_ACCOUNTS]

    async with session_factory() as session:
        emps = (
            await session.execute(
                select(Employee).where(
                    Employee.employee_code.in_(codes) | func.lower(Employee.work_email).in_(emails)
                )
            )
        ).scalars().all()
        emp_ids = [e.id for e in emps]
        if emp_ids:
            await session.execute(
                delete(LeaveBalance).where(LeaveBalance.employee_id.in_(emp_ids))
            )
            for emp in emps:
                emp.reporting_manager_id = None
            await session.flush()
            await session.execute(delete(Employee).where(Employee.id.in_(emp_ids)))
        await session.commit()

    await dispose_engine()

    if service_role_key:
        auth_by_email = _list_auth_users_by_email(supabase_url, service_role_key)
        for email in emails:
            uid = auth_by_email.get(email)
            if uid is not None:
                _supabase_admin_request(
                    supabase_url,
                    service_role_key,
                    "DELETE",
                    f"/auth/v1/admin/users/{uid}",
                )
    suffix = " and Supabase Auth." if service_role_key else "."
    print("Cleaned up test role accounts from database" + suffix)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Manage YUVEXA CRM role testing credentials.")
    parser.add_argument(
        "--db-only",
        action="store_true",
        help="Only provision/update PostgreSQL employees & leave balances (no Auth API call).",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("TEST_USERS_PASSWORD"),
        help="Shared password for test accounts (random per role if omitted).",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Delete the 4 test role accounts.",
    )
    args = parser.parse_args()

    settings = get_settings()
    service_role_key = settings.SUPABASE_SERVICE_ROLE_KEY or os.environ.get(
        "SUPABASE_SERVICE_ROLE_KEY"
    )

    if args.cleanup:
        await _cleanup_accounts(settings.SUPABASE_URL, service_role_key)
        return

    auth_ids: dict[str, uuid.UUID] = {}
    credentials: list[tuple[str, str, str]] = []

    if not args.db_only:
        if not service_role_key or "example.supabase.co" in settings.SUPABASE_URL:
            raise SystemExit(
                "Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY. "
                "Set them in environment or run with --db-only."
            )
        existing_by_email = _list_auth_users_by_email(settings.SUPABASE_URL, service_role_key)
        for spec in TEST_ROLE_ACCOUNTS:
            pw = args.password or _generate_strong_password()
            uid = _upsert_supabase_auth_user(
                settings.SUPABASE_URL,
                service_role_key,
                email=spec.work_email,
                password=pw,
                full_name=spec.full_name,
                existing_by_email=existing_by_email,
            )
            auth_ids[spec.work_email] = uid
            credentials.append((spec.role_code, spec.work_email, pw))
    else:
        for spec in TEST_ROLE_ACCOUNTS:
            pw = args.password or _generate_strong_password()
            credentials.append((spec.role_code, spec.work_email, pw))

    await _provision_db_accounts(auth_ids)

    print("Test role DB accounts provisioned successfully:")
    for role_code, email, pw in credentials:
        print(f"  role={role_code:11s} email={email:30s} password={pw}")


if __name__ == "__main__":
    asyncio.run(main())
