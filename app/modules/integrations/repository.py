import uuid
from datetime import date
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import (
    AuditLog,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    OrganizationHoliday,
)
from app.models.identity import Department, Designation, Employee, Role


class WorkspaceSyncRepository(Protocol):
    async def get_employee_by_work_email(self, work_email: str) -> Employee | None: ...
    async def list_employee_codes(self) -> list[str]: ...
    async def get_role_by_code(self, code: str) -> Role | None: ...
    async def get_or_create_department(self, name: str) -> Department: ...
    async def get_or_create_designation(self, title: str) -> Designation: ...
    async def create_employee(self, employee: Employee) -> Employee: ...
    async def initialize_leave_balances(self, employee_id: uuid.UUID, years: set[int]) -> None: ...
    async def list_holidays(self, year: int) -> list[OrganizationHoliday]: ...
    async def list_approved_leaves(
        self, start_date: date, end_date: date
    ) -> list[LeaveRequest]: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyWorkspaceSyncRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_employee_by_work_email(self, work_email: str) -> Employee | None:
        stmt = (
            select(Employee)
            .where(func.lower(Employee.work_email) == work_email.strip().lower())
            .options(
                selectinload(Employee.department),
                selectinload(Employee.designation),
                selectinload(Employee.role),
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_employee_codes(self) -> list[str]:
        stmt = select(Employee.employee_code)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_role_by_code(self, code: str) -> Role | None:
        return (
            await self._session.execute(select(Role).where(Role.code == code))
        ).scalar_one_or_none()

    async def get_or_create_department(self, name: str) -> Department:
        cleaned = name.strip() or "Engineering"
        existing = (
            await self._session.execute(
                select(Department).where(func.lower(Department.name) == cleaned.lower())
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        dept = Department(name=cleaned[:120], is_active=True)
        self._session.add(dept)
        await self._session.flush()
        return dept

    async def get_or_create_designation(self, title: str) -> Designation:
        cleaned = title.strip() or "Team Member"
        existing = (
            await self._session.execute(
                select(Designation).where(func.lower(Designation.title) == cleaned.lower())
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        desig = Designation(title=cleaned[:120], is_active=True)
        self._session.add(desig)
        await self._session.flush()
        return desig

    async def create_employee(self, employee: Employee) -> Employee:
        self._session.add(employee)
        await self._session.flush()
        return employee

    async def initialize_leave_balances(self, employee_id: uuid.UUID, years: set[int]) -> None:
        if not years:
            return
        leave_types = list((await self._session.execute(select(LeaveType))).scalars().all())
        rows = [
            {
                "employee_id": employee_id,
                "leave_type_id": lt.id,
                "year": year,
                "total_days": Decimal(lt.default_annual_quota),
                "used_days": Decimal("0"),
                "pending_days": Decimal("0"),
            }
            for year in sorted(years)
            for lt in leave_types
            if lt.requires_balance
        ]
        if not rows:
            return
        stmt = (
            pg_insert(LeaveBalance)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["employee_id", "leave_type_id", "year"])
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def list_holidays(self, year: int) -> list[OrganizationHoliday]:
        stmt = (
            select(OrganizationHoliday)
            .where(OrganizationHoliday.year == year)
            .order_by(OrganizationHoliday.holiday_date.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_approved_leaves(self, start_date: date, end_date: date) -> list[LeaveRequest]:
        stmt = (
            select(LeaveRequest)
            .where(
                LeaveRequest.stage == "Approved",
                LeaveRequest.start_date <= end_date,
                LeaveRequest.end_date >= start_date,
            )
            .options(selectinload(LeaveRequest.employee), selectinload(LeaveRequest.leave_type))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
