import uuid
from typing import Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.advanced import (
    PayrollApproval,
    PayrollPeriod,
    PayrollRun,
    PayrollRunItem,
    Payslip,
)
from app.models.business import AuditLog
from app.models.identity import Employee


class PayrollRepository(Protocol):
    async def list_periods(self) -> list[PayrollPeriod]: ...
    async def get_period(self, period_id: uuid.UUID) -> PayrollPeriod | None: ...
    async def get_period_by_label(self, label: str) -> PayrollPeriod | None: ...
    async def create_period(self, period: PayrollPeriod) -> PayrollPeriod: ...
    async def list_runs(self, page: int, page_size: int) -> tuple[list[PayrollRun], int]: ...
    async def get_run(self, run_id: uuid.UUID) -> PayrollRun | None: ...
    async def get_run_by_period(self, period_id: uuid.UUID) -> PayrollRun | None: ...
    async def create_run(self, run: PayrollRun) -> PayrollRun: ...
    async def replace_run_items(self, run_id: uuid.UUID, items: list[PayrollRunItem]) -> None: ...
    async def list_run_items(self, run_id: uuid.UUID) -> list[PayrollRunItem]: ...
    async def list_active_employees(self) -> list[Employee]: ...
    async def get_employees_by_ids(
        self, employee_ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]: ...
    async def list_latest_items_by_employee(self) -> dict[uuid.UUID, PayrollRunItem]: ...
    async def add_approval(self, approval: PayrollApproval) -> None: ...
    async def create_payslips(self, payslips: list[Payslip]) -> None: ...
    async def list_my_published_payslips(
        self, employee_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[Payslip], int]: ...
    async def get_my_published_payslip(
        self, employee_id: uuid.UUID, payslip_id: uuid.UUID
    ) -> Payslip | None: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyPayrollRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_periods(self) -> list[PayrollPeriod]:
        return list(
            (
                await self._session.execute(
                    select(PayrollPeriod).order_by(PayrollPeriod.start_date.desc())
                )
            )
            .scalars()
            .all()
        )

    async def get_period(self, period_id: uuid.UUID) -> PayrollPeriod | None:
        return (
            await self._session.execute(select(PayrollPeriod).where(PayrollPeriod.id == period_id))
        ).scalar_one_or_none()

    async def get_period_by_label(self, label: str) -> PayrollPeriod | None:
        return (
            await self._session.execute(
                select(PayrollPeriod).where(func.lower(PayrollPeriod.period_label) == label.lower())
            )
        ).scalar_one_or_none()

    async def create_period(self, period: PayrollPeriod) -> PayrollPeriod:
        self._session.add(period)
        await self._session.flush()
        return period

    async def list_runs(self, page: int, page_size: int) -> tuple[list[PayrollRun], int]:
        total = int(await self._session.scalar(select(func.count()).select_from(PayrollRun)) or 0)
        stmt = (
            select(PayrollRun)
            .options(selectinload(PayrollRun.period), selectinload(PayrollRun.created_by))
            .order_by(PayrollRun.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def get_run(self, run_id: uuid.UUID) -> PayrollRun | None:
        stmt = (
            select(PayrollRun)
            .where(PayrollRun.id == run_id)
            .options(selectinload(PayrollRun.period), selectinload(PayrollRun.created_by))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_run_by_period(self, period_id: uuid.UUID) -> PayrollRun | None:
        return (
            await self._session.execute(
                select(PayrollRun).where(PayrollRun.payroll_period_id == period_id)
            )
        ).scalar_one_or_none()

    async def create_run(self, run: PayrollRun) -> PayrollRun:
        self._session.add(run)
        await self._session.flush()
        return (await self.get_run(run.id)) or run

    async def replace_run_items(self, run_id: uuid.UUID, items: list[PayrollRunItem]) -> None:
        await self._session.execute(
            delete(PayrollRunItem).where(PayrollRunItem.payroll_run_id == run_id)
        )
        self._session.add_all(items)
        await self._session.flush()

    async def list_run_items(self, run_id: uuid.UUID) -> list[PayrollRunItem]:
        return list(
            (
                await self._session.execute(
                    select(PayrollRunItem).where(PayrollRunItem.payroll_run_id == run_id)
                )
            )
            .scalars()
            .all()
        )

    async def list_active_employees(self) -> list[Employee]:
        stmt = (
            select(Employee)
            .where(Employee.status == "Active")
            .options(selectinload(Employee.department))
            .order_by(Employee.full_name.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_employees_by_ids(
        self, employee_ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, Employee]:
        if not employee_ids:
            return {}
        stmt = (
            select(Employee)
            .where(Employee.id.in_(employee_ids))
            .options(selectinload(Employee.department))
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return {emp.id: emp for emp in rows}

    async def list_latest_items_by_employee(self) -> dict[uuid.UUID, PayrollRunItem]:
        stmt = (
            select(PayrollRunItem)
            .join(PayrollRun, PayrollRunItem.payroll_run_id == PayrollRun.id)
            .order_by(PayrollRun.created_at.desc())
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        latest: dict[uuid.UUID, PayrollRunItem] = {}
        for row in rows:
            if row.employee_id not in latest:
                latest[row.employee_id] = row
        return latest

    async def add_approval(self, approval: PayrollApproval) -> None:
        self._session.add(approval)
        await self._session.flush()

    async def create_payslips(self, payslips: list[Payslip]) -> None:
        self._session.add_all(payslips)
        await self._session.flush()

    async def list_my_published_payslips(
        self, employee_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[Payslip], int]:
        count_stmt = (
            select(func.count())
            .select_from(Payslip)
            .where(
                Payslip.employee_id == employee_id,
                Payslip.status == "Published",
            )
        )
        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            select(Payslip)
            .where(Payslip.employee_id == employee_id, Payslip.status == "Published")
            .options(selectinload(Payslip.employee))
            .order_by(Payslip.published_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def get_my_published_payslip(
        self, employee_id: uuid.UUID, payslip_id: uuid.UUID
    ) -> Payslip | None:
        stmt = (
            select(Payslip)
            .where(
                Payslip.id == payslip_id,
                Payslip.employee_id == employee_id,
                Payslip.status == "Published",
            )
            .options(selectinload(Payslip.employee))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
