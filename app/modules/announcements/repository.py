import uuid
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.advanced import Announcement, AnnouncementAcknowledgement
from app.models.business import AuditLog


class AnnouncementRepository(Protocol):
    async def create(self, ann: Announcement) -> Announcement: ...
    async def get_by_id(self, ann_id: uuid.UUID) -> Announcement | None: ...
    async def list_announcements(
        self,
        *,
        allowed_audiences: list[str] | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Announcement], int]: ...
    async def acknowledge(self, ann_id: uuid.UUID, employee_id: uuid.UUID) -> None: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyAnnouncementRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(Announcement).options(
            selectinload(Announcement.author),
            selectinload(Announcement.acknowledgements),
        )

    async def create(self, ann: Announcement) -> Announcement:
        self._session.add(ann)
        await self._session.flush()
        return (await self.get_by_id(ann.id)) or ann

    async def get_by_id(self, ann_id: uuid.UUID) -> Announcement | None:
        return (
            await self._session.execute(self._base_query().where(Announcement.id == ann_id))
        ).scalar_one_or_none()

    async def list_announcements(
        self,
        *,
        allowed_audiences: list[str] | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Announcement], int]:
        stmt = self._base_query()
        count_stmt = select(func.count()).select_from(Announcement)
        filters = []
        if allowed_audiences is not None:
            filters.append(Announcement.audience.in_(allowed_audiences))
        if status is not None:
            filters.append(Announcement.status == status)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(Announcement.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def acknowledge(self, ann_id: uuid.UUID, employee_id: uuid.UUID) -> None:
        await self._session.execute(
            pg_insert(AnnouncementAcknowledgement)
            .values(announcement_id=ann_id, employee_id=employee_id)
            .on_conflict_do_nothing(index_elements=["announcement_id", "employee_id"])
        )
        await self._session.flush()

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
