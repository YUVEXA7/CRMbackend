import uuid
from datetime import date
from typing import Protocol

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import (
    AttendanceAdjustmentRequest,
    AttendanceAuditLog,
    AttendanceRecord,
)
from app.models.identity import Employee


class AttendanceRepository(Protocol):
    async def get_by_employee_and_date(
        self, employee_id: uuid.UUID, attendance_date: date
    ) -> AttendanceRecord | None: ...
    async def get_by_id(self, attendance_id: uuid.UUID) -> AttendanceRecord | None: ...
    async def list_records(
        self,
        *,
        employee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        attendance_date: date | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AttendanceRecord], int]: ...
    async def get_monthly_records(
        self, employee_id: uuid.UUID, year: int, month: int
    ) -> list[AttendanceRecord]: ...
    async def save_record(self, record: AttendanceRecord) -> AttendanceRecord: ...
    async def add_audit(self, log: AttendanceAuditLog) -> None: ...
    async def list_adjustments(
        self, *, employee_id: uuid.UUID | None, status: str | None
    ) -> list[AttendanceAdjustmentRequest]: ...
    async def get_adjustment_by_id(
        self, adj_id: uuid.UUID
    ) -> AttendanceAdjustmentRequest | None: ...
    async def get_pending_adjustment_for_date(
        self, employee_id: uuid.UUID, attendance_date: date
    ) -> AttendanceAdjustmentRequest | None: ...
    async def save_adjustment(
        self, adj: AttendanceAdjustmentRequest
    ) -> AttendanceAdjustmentRequest: ...


class SQLAlchemyAttendanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(AttendanceRecord).options(
            selectinload(AttendanceRecord.employee).selectinload(Employee.department)
        )

    async def get_by_employee_and_date(
        self, employee_id: uuid.UUID, attendance_date: date
    ) -> AttendanceRecord | None:
        stmt = self._base_query().where(
            AttendanceRecord.employee_id == employee_id,
            AttendanceRecord.attendance_date == attendance_date,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, attendance_id: uuid.UUID) -> AttendanceRecord | None:
        stmt = self._base_query().where(AttendanceRecord.id == attendance_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_records(
        self,
        *,
        employee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        attendance_date: date | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AttendanceRecord], int]:
        stmt = self._base_query()
        count_stmt = select(func.count()).select_from(AttendanceRecord)
        filters = []
        if employee_id is not None:
            filters.append(AttendanceRecord.employee_id == employee_id)
        if attendance_date is not None:
            filters.append(AttendanceRecord.attendance_date == attendance_date)
        if status is not None:
            filters.append(AttendanceRecord.status == status)
        if manager_id_scope is not None:
            stmt = stmt.join(AttendanceRecord.employee)
            count_stmt = count_stmt.join(AttendanceRecord.employee)
            filters.append(Employee.reporting_manager_id == manager_id_scope)

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(AttendanceRecord.attendance_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def get_monthly_records(
        self, employee_id: uuid.UUID, year: int, month: int
    ) -> list[AttendanceRecord]:
        stmt = self._base_query().where(
            AttendanceRecord.employee_id == employee_id,
            extract("year", AttendanceRecord.attendance_date) == year,
            extract("month", AttendanceRecord.attendance_date) == month,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def save_record(self, record: AttendanceRecord) -> AttendanceRecord:
        self._session.add(record)
        await self._session.flush()
        return (await self.get_by_id(record.id)) or record

    async def add_audit(self, log: AttendanceAuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def list_adjustments(
        self, *, employee_id: uuid.UUID | None, status: str | None
    ) -> list[AttendanceAdjustmentRequest]:
        stmt = select(AttendanceAdjustmentRequest).options(
            selectinload(AttendanceAdjustmentRequest.employee)
        )
        if employee_id is not None:
            stmt = stmt.where(AttendanceAdjustmentRequest.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(AttendanceAdjustmentRequest.status == status)
        stmt = stmt.order_by(AttendanceAdjustmentRequest.created_at.desc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_adjustment_by_id(self, adj_id: uuid.UUID) -> AttendanceAdjustmentRequest | None:
        stmt = (
            select(AttendanceAdjustmentRequest)
            .where(AttendanceAdjustmentRequest.id == adj_id)
            .options(selectinload(AttendanceAdjustmentRequest.employee))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_pending_adjustment_for_date(
        self, employee_id: uuid.UUID, attendance_date: date
    ) -> AttendanceAdjustmentRequest | None:
        stmt = select(AttendanceAdjustmentRequest).where(
            AttendanceAdjustmentRequest.employee_id == employee_id,
            AttendanceAdjustmentRequest.attendance_date == attendance_date,
            AttendanceAdjustmentRequest.status == "Pending",
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def save_adjustment(
        self, adj: AttendanceAdjustmentRequest
    ) -> AttendanceAdjustmentRequest:
        self._session.add(adj)
        await self._session.flush()
        return (await self.get_adjustment_by_id(adj.id)) or adj
