import uuid
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advanced import Notification, NotificationPreference


class NotificationRepository(Protocol):
    async def list_for_employee(
        self,
        employee_id: uuid.UUID,
        *,
        unread_only: bool,
        notif_type: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Notification], int]: ...
    async def unread_count(self, employee_id: uuid.UUID) -> int: ...
    async def get_by_id(self, notification_id: uuid.UUID) -> Notification | None: ...
    async def get_by_idempotency_key(self, key: str) -> Notification | None: ...
    async def create(self, notif: Notification) -> Notification: ...
    async def mark_all_read(self, employee_id: uuid.UUID, now_utc: datetime) -> int: ...
    async def get_preferences(self, employee_id: uuid.UUID) -> NotificationPreference | None: ...
    async def save_preferences(self, prefs: NotificationPreference) -> NotificationPreference: ...
    async def flush(self) -> None: ...


class SQLAlchemyNotificationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_employee(
        self,
        employee_id: uuid.UUID,
        *,
        unread_only: bool,
        notif_type: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Notification], int]:
        filters = [
            Notification.recipient_employee_id == employee_id,
            Notification.dismissed_at.is_(None),
        ]
        if unread_only:
            filters.append(Notification.read_at.is_(None))
        if notif_type:
            filters.append(Notification.type == notif_type)

        total = int(
            await self._session.scalar(
                select(func.count()).select_from(Notification).where(*filters)
            )
            or 0
        )
        stmt = (
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def unread_count(self, employee_id: uuid.UUID) -> int:
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.recipient_employee_id == employee_id,
                    Notification.dismissed_at.is_(None),
                    Notification.read_at.is_(None),
                )
            )
            or 0
        )

    async def get_by_id(self, notification_id: uuid.UUID) -> Notification | None:
        return (
            await self._session.execute(
                select(Notification).where(Notification.id == notification_id)
            )
        ).scalar_one_or_none()

    async def get_by_idempotency_key(self, key: str) -> Notification | None:
        return (
            await self._session.execute(
                select(Notification).where(Notification.idempotency_key == key)
            )
        ).scalar_one_or_none()

    async def create(self, notif: Notification) -> Notification:
        self._session.add(notif)
        await self._session.flush()
        return notif

    async def mark_all_read(self, employee_id: uuid.UUID, now_utc: datetime) -> int:
        res = await self._session.execute(
            update(Notification)
            .where(
                Notification.recipient_employee_id == employee_id,
                Notification.read_at.is_(None),
                Notification.dismissed_at.is_(None),
            )
            .values(read_at=now_utc)
        )
        await self._session.flush()
        return int(res.rowcount or 0)

    async def get_preferences(self, employee_id: uuid.UUID) -> NotificationPreference | None:
        return (
            await self._session.execute(
                select(NotificationPreference).where(
                    NotificationPreference.employee_id == employee_id
                )
            )
        ).scalar_one_or_none()

    async def save_preferences(self, prefs: NotificationPreference) -> NotificationPreference:
        self._session.add(prefs)
        await self._session.flush()
        return prefs

    async def flush(self) -> None:
        await self._session.flush()
