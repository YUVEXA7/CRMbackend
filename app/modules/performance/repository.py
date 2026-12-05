import uuid
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.advanced import (
    PerformanceCycle,
    PerformanceGoal,
    PerformanceReview,
    PerformanceReviewHistory,
)
from app.models.identity import Employee


class PerformanceRepository(Protocol):
    async def list_cycles(self) -> list[PerformanceCycle]: ...
    async def get_cycle(self, cycle_id: uuid.UUID) -> PerformanceCycle | None: ...
    async def create_cycle(self, cycle: PerformanceCycle) -> PerformanceCycle: ...
    async def list_goals(self, owner_employee_id: uuid.UUID | None) -> list[PerformanceGoal]: ...
    async def get_goal(self, goal_id: uuid.UUID) -> PerformanceGoal | None: ...
    async def create_goal(self, goal: PerformanceGoal) -> PerformanceGoal: ...
    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None: ...
    async def get_review(self, review_id: uuid.UUID) -> PerformanceReview | None: ...
    async def get_review_by_cycle_emp(
        self, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformanceReview | None: ...
    async def list_reviews(
        self,
        *,
        employee_id: uuid.UUID | None,
        reviewer_manager_id: uuid.UUID | None,
        page: int,
        page_size: int,
    ) -> tuple[list[PerformanceReview], int]: ...
    async def create_review(self, review: PerformanceReview) -> PerformanceReview: ...
    async def add_history(self, entry: PerformanceReviewHistory) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyPerformanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_cycles(self) -> list[PerformanceCycle]:
        return list(
            (
                await self._session.execute(
                    select(PerformanceCycle).order_by(PerformanceCycle.start_date.desc())
                )
            )
            .scalars()
            .all()
        )

    async def get_cycle(self, cycle_id: uuid.UUID) -> PerformanceCycle | None:
        return (
            await self._session.execute(
                select(PerformanceCycle).where(PerformanceCycle.id == cycle_id)
            )
        ).scalar_one_or_none()

    async def create_cycle(self, cycle: PerformanceCycle) -> PerformanceCycle:
        self._session.add(cycle)
        await self._session.flush()
        return cycle

    async def list_goals(self, owner_employee_id: uuid.UUID | None) -> list[PerformanceGoal]:
        stmt = select(PerformanceGoal)
        if owner_employee_id is not None:
            stmt = stmt.where(PerformanceGoal.owner_employee_id == owner_employee_id)
        return list(
            (await self._session.execute(stmt.order_by(PerformanceGoal.created_at.desc())))
            .scalars()
            .all()
        )

    async def get_goal(self, goal_id: uuid.UUID) -> PerformanceGoal | None:
        return (
            await self._session.execute(
                select(PerformanceGoal).where(PerformanceGoal.id == goal_id)
            )
        ).scalar_one_or_none()

    async def create_goal(self, goal: PerformanceGoal) -> PerformanceGoal:
        self._session.add(goal)
        await self._session.flush()
        return goal

    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None:
        return (
            await self._session.execute(select(Employee).where(Employee.id == employee_id))
        ).scalar_one_or_none()

    async def get_review(self, review_id: uuid.UUID) -> PerformanceReview | None:
        stmt = (
            select(PerformanceReview)
            .where(PerformanceReview.id == review_id)
            .options(
                selectinload(PerformanceReview.cycle), selectinload(PerformanceReview.employee)
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_review_by_cycle_emp(
        self, cycle_id: uuid.UUID, employee_id: uuid.UUID
    ) -> PerformanceReview | None:
        return (
            await self._session.execute(
                select(PerformanceReview).where(
                    PerformanceReview.cycle_id == cycle_id,
                    PerformanceReview.employee_id == employee_id,
                )
            )
        ).scalar_one_or_none()

    async def list_reviews(
        self,
        *,
        employee_id: uuid.UUID | None,
        reviewer_manager_id: uuid.UUID | None,
        page: int,
        page_size: int,
    ) -> tuple[list[PerformanceReview], int]:
        stmt = select(PerformanceReview).options(
            selectinload(PerformanceReview.cycle), selectinload(PerformanceReview.employee)
        )
        count_stmt = select(func.count()).select_from(PerformanceReview)
        filters = []
        if employee_id is not None:
            filters.append(PerformanceReview.employee_id == employee_id)
        if reviewer_manager_id is not None:
            filters.append(PerformanceReview.reviewer_manager_id == reviewer_manager_id)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(PerformanceReview.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def create_review(self, review: PerformanceReview) -> PerformanceReview:
        self._session.add(review)
        await self._session.flush()
        return (await self.get_review(review.id)) or review

    async def add_history(self, entry: PerformanceReviewHistory) -> None:
        self._session.add(entry)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
