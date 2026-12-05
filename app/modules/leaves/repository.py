import uuid
from datetime import date
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import (
    LeaveApprovalHistory,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    OrganizationHoliday,
)
from app.models.identity import Employee


class LeaveRepository(Protocol):
    async def list_types(self) -> list[LeaveType]: ...
    async def get_type_by_id(self, leave_type_id: uuid.UUID) -> LeaveType | None: ...
    async def list_balances(self, employee_id: uuid.UUID, year: int) -> list[LeaveBalance]: ...
    async def get_balance(
        self, employee_id: uuid.UUID, leave_type_id: uuid.UUID, year: int
    ) -> LeaveBalance | None: ...
    async def has_overlapping_request(
        self, employee_id: uuid.UUID, start_date: date, end_date: date
    ) -> bool: ...
    async def create_request(self, req: LeaveRequest) -> LeaveRequest: ...
    async def get_by_id(self, leave_id: uuid.UUID) -> LeaveRequest | None: ...
    async def list_requests(
        self,
        *,
        employee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        stage: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequest], int]: ...
    async def list_approved_for_calendar(
        self,
        *,
        manager_id_scope: uuid.UUID | None,
        start_date: date,
        end_date: date,
    ) -> list[LeaveRequest]: ...
    async def add_history(self, entry: LeaveApprovalHistory) -> None: ...
    async def list_holidays(self, year: int) -> list[OrganizationHoliday]: ...
    async def flush(self) -> None: ...


class SQLAlchemyLeaveRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(LeaveRequest).options(
            selectinload(LeaveRequest.employee),
            selectinload(LeaveRequest.leave_type),
            selectinload(LeaveRequest.history),
        )

    async def list_types(self) -> list[LeaveType]:
        return list(
            (await self._session.execute(select(LeaveType).order_by(LeaveType.name)))
            .scalars()
            .all()
        )

    async def get_type_by_id(self, leave_type_id: uuid.UUID) -> LeaveType | None:
        return (
            await self._session.execute(select(LeaveType).where(LeaveType.id == leave_type_id))
        ).scalar_one_or_none()

    async def list_balances(self, employee_id: uuid.UUID, year: int) -> list[LeaveBalance]:
        stmt = (
            select(LeaveBalance)
            .where(LeaveBalance.employee_id == employee_id, LeaveBalance.year == year)
            .options(selectinload(LeaveBalance.leave_type))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_balance(
        self, employee_id: uuid.UUID, leave_type_id: uuid.UUID, year: int
    ) -> LeaveBalance | None:
        stmt = select(LeaveBalance).where(
            LeaveBalance.employee_id == employee_id,
            LeaveBalance.leave_type_id == leave_type_id,
            LeaveBalance.year == year,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def has_overlapping_request(
        self, employee_id: uuid.UUID, start_date: date, end_date: date
    ) -> bool:
        stmt = (
            select(func.count())
            .select_from(LeaveRequest)
            .where(
                LeaveRequest.employee_id == employee_id,
                LeaveRequest.stage.notin_(["Rejected", "Cancelled"]),
                LeaveRequest.start_date <= end_date,
                LeaveRequest.end_date >= start_date,
            )
        )
        return int(await self._session.scalar(stmt) or 0) > 0

    async def create_request(self, req: LeaveRequest) -> LeaveRequest:
        self._session.add(req)
        await self._session.flush()
        return (await self.get_by_id(req.id)) or req

    async def get_by_id(self, leave_id: uuid.UUID) -> LeaveRequest | None:
        stmt = self._base_query().where(LeaveRequest.id == leave_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_requests(
        self,
        *,
        employee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        stage: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequest], int]:
        stmt = self._base_query()
        count_stmt = select(func.count()).select_from(LeaveRequest)
        filters = []
        if employee_id is not None:
            filters.append(LeaveRequest.employee_id == employee_id)
        if stage is not None:
            filters.append(LeaveRequest.stage == stage)
        if manager_id_scope is not None:
            stmt = stmt.join(LeaveRequest.employee)
            count_stmt = count_stmt.join(LeaveRequest.employee)
            filters.append(Employee.reporting_manager_id == manager_id_scope)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(LeaveRequest.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def list_approved_for_calendar(
        self,
        *,
        manager_id_scope: uuid.UUID | None,
        start_date: date,
        end_date: date,
    ) -> list[LeaveRequest]:
        stmt = self._base_query().where(
            LeaveRequest.stage == "Approved",
            LeaveRequest.start_date <= end_date,
            LeaveRequest.end_date >= start_date,
        )
        if manager_id_scope is not None:
            stmt = stmt.join(LeaveRequest.employee).where(
                Employee.reporting_manager_id == manager_id_scope
            )
        return list((await self._session.execute(stmt)).scalars().all())

    async def add_history(self, entry: LeaveApprovalHistory) -> None:
        self._session.add(entry)
        await self._session.flush()

    async def list_holidays(self, year: int) -> list[OrganizationHoliday]:
        stmt = (
            select(OrganizationHoliday)
            .where(OrganizationHoliday.year == year)
            .order_by(OrganizationHoliday.holiday_date.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def flush(self) -> None:
        await self._session.flush()
