import uuid
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import AuditLog, LeaveBalance, LeaveType
from app.models.identity import Department, Designation, Employee, Role


class EmployeeRepository(Protocol):
    async def list_employees(
        self,
        *,
        search: str | None,
        department_id: uuid.UUID | None,
        designation_id: uuid.UUID | None,
        role_code: str | None,
        status: str | None,
        manager_id_scope: uuid.UUID | None,
        employee_id_scope: uuid.UUID | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Employee], int]: ...

    async def get_by_id(self, employee_id: uuid.UUID) -> Employee | None: ...
    async def get_names_by_ids(self, employee_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]: ...
    async def get_by_code_or_email(self, code: str, email: str) -> Employee | None: ...
    async def get_role_by_code(self, code: str) -> Role | None: ...
    async def get_team(self, manager_id: uuid.UUID) -> list[Employee]: ...
    async def create(self, employee: Employee) -> Employee: ...
    async def initialize_leave_balances(self, employee_id: uuid.UUID, years: set[int]) -> None: ...
    async def update(self, employee: Employee) -> Employee: ...
    async def list_departments(self) -> list[Department]: ...
    async def list_designations(self) -> list[Designation]: ...
    async def list_roles(self) -> list[Role]: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def list_audit_logs(
        self, *, page: int, page_size: int
    ) -> tuple[list[AuditLog], int]: ...


class SQLAlchemyEmployeeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(Employee).options(
            selectinload(Employee.department),
            selectinload(Employee.designation),
            selectinload(Employee.role),
        )

    async def list_employees(
        self,
        *,
        search: str | None,
        department_id: uuid.UUID | None,
        designation_id: uuid.UUID | None,
        role_code: str | None,
        status: str | None,
        manager_id_scope: uuid.UUID | None,
        employee_id_scope: uuid.UUID | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Employee], int]:
        stmt = self._base_query()
        count_stmt = select(func.count()).select_from(Employee)

        filters = []
        if search:
            q = f"%{search.strip()}%"
            filters.append(
                or_(
                    Employee.full_name.ilike(q),
                    Employee.employee_code.ilike(q),
                    Employee.work_email.ilike(q),
                )
            )
        if department_id is not None:
            filters.append(Employee.department_id == department_id)
        if designation_id is not None:
            filters.append(Employee.designation_id == designation_id)
        if status is not None:
            filters.append(Employee.status == status)
        if manager_id_scope is not None:
            filters.append(Employee.reporting_manager_id == manager_id_scope)
        if employee_id_scope is not None:
            filters.append(Employee.id == employee_id_scope)
        if role_code is not None:
            stmt = stmt.join(Employee.role)
            count_stmt = count_stmt.join(Employee.role)
            filters.append(Role.code == role_code)

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(Employee.full_name.asc()).offset((page - 1) * page_size).limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def get_by_id(self, employee_id: uuid.UUID) -> Employee | None:
        stmt = self._base_query().where(Employee.id == employee_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_names_by_ids(self, employee_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not employee_ids:
            return {}
        stmt = select(Employee.id, Employee.full_name).where(Employee.id.in_(employee_ids))
        rows = (await self._session.execute(stmt)).all()
        return {row[0]: row[1] for row in rows}

    async def get_by_code_or_email(self, code: str, email: str) -> Employee | None:
        stmt = select(Employee).where(
            or_(
                func.lower(Employee.employee_code) == code.lower(),
                func.lower(Employee.work_email) == email.lower(),
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_role_by_code(self, code: str) -> Role | None:
        return (
            await self._session.execute(select(Role).where(Role.code == code))
        ).scalar_one_or_none()

    async def get_team(self, manager_id: uuid.UUID) -> list[Employee]:
        stmt = (
            self._base_query()
            .where(Employee.reporting_manager_id == manager_id)
            .order_by(Employee.full_name.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(self, employee: Employee) -> Employee:
        self._session.add(employee)
        await self._session.flush()
        return (await self.get_by_id(employee.id)) or employee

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

    async def update(self, employee: Employee) -> Employee:
        await self._session.flush()
        return (await self.get_by_id(employee.id)) or employee

    async def list_departments(self) -> list[Department]:
        stmt = select(Department).where(Department.is_active.is_(True)).order_by(Department.name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_designations(self) -> list[Designation]:
        stmt = (
            select(Designation).where(Designation.is_active.is_(True)).order_by(Designation.title)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_roles(self) -> list[Role]:
        stmt = select(Role).options(selectinload(Role.permissions)).order_by(Role.code)
        return list((await self._session.execute(stmt)).scalars().all())

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def list_audit_logs(
        self, *, page: int, page_size: int
    ) -> tuple[list[AuditLog], int]:
        total = int(await self._session.scalar(select(func.count()).select_from(AuditLog)) or 0)
        stmt = (
            select(AuditLog)
            .order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total
