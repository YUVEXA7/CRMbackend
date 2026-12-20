import uuid
from datetime import UTC, datetime

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.advanced import Notification, NotificationPreference
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import (
    NotificationOut,
    NotificationPreferencesSchema,
    ReadAllOut,
    UnreadCountOut,
)


def _to_out(n: Notification) -> NotificationOut:
    return NotificationOut(
        id=n.id,
        title=n.title,
        body=n.body,
        type=n.type,
        route_destination=n.route_destination,
        read_at=n.read_at,
        created_at=n.created_at,
    )


class NotificationService:
    def __init__(self, repo: NotificationRepository) -> None:
        self._repo = repo

    async def emit_event(
        self,
        *,
        recipient_employee_id: uuid.UUID,
        title: str,
        body: str,
        notif_type: str,
        route_destination: str,
        idempotency_key: str | None = None,
    ) -> NotificationOut:
        if idempotency_key:
            existing = await self._repo.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                return _to_out(existing)
        created = await self._repo.create(
            Notification(
                recipient_employee_id=recipient_employee_id,
                title=title,
                body=body,
                type=notif_type,
                route_destination=route_destination,
                idempotency_key=idempotency_key,
            )
        )
        return _to_out(created)

    async def list_notifications(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        unread_only: bool,
        notif_type: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[NotificationOut], int]:
        items, total = await self._repo.list_for_employee(
            actor.employee_id,
            unread_only=unread_only,
            notif_type=notif_type,
            page=page,
            page_size=page_size,
        )
        return [_to_out(n) for n in items], total

    async def unread_count(self, actor: AuthenticatedEmployeeContext) -> UnreadCountOut:
        return UnreadCountOut(unread_count=await self._repo.unread_count(actor.employee_id))

    async def mark_read(
        self, actor: AuthenticatedEmployeeContext, notification_id: uuid.UUID
    ) -> NotificationOut:
        notif = await self._repo.get_by_id(notification_id)
        if notif is None:
            raise NotFoundError("Notification not found.")
        if notif.recipient_employee_id != actor.employee_id:
            raise ForbiddenError("Cannot access another employee's notification.")
        if notif.read_at is None:
            notif.read_at = datetime.now(UTC)
            await self._repo.flush()
        return _to_out(notif)

    async def mark_all_read(self, actor: AuthenticatedEmployeeContext) -> ReadAllOut:
        count = await self._repo.mark_all_read(actor.employee_id, datetime.now(UTC))
        return ReadAllOut(updated_count=count)

    async def dismiss(
        self, actor: AuthenticatedEmployeeContext, notification_id: uuid.UUID
    ) -> NotificationOut:
        notif = await self._repo.get_by_id(notification_id)
        if notif is None:
            raise NotFoundError("Notification not found.")
        if notif.recipient_employee_id != actor.employee_id:
            raise ForbiddenError("Cannot dismiss another employee's notification.")
        if notif.dismissed_at is None:
            notif.dismissed_at = datetime.now(UTC)
            await self._repo.flush()
        return _to_out(notif)

    async def get_preferences(
        self, actor: AuthenticatedEmployeeContext
    ) -> NotificationPreferencesSchema:
        prefs = await self._repo.get_preferences(actor.employee_id)
        if prefs is None:
            return NotificationPreferencesSchema()
        return NotificationPreferencesSchema(
            attendance_alerts=prefs.attendance_alerts,
            leave_updates=prefs.leave_updates,
            task_updates=prefs.task_updates,
            payroll_notifications=prefs.payroll_notifications,
            announcement_notifications=prefs.announcement_notifications,
            performance_notifications=prefs.performance_notifications,
        )

    async def update_preferences(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: NotificationPreferencesSchema,
    ) -> NotificationPreferencesSchema:
        prefs = await self._repo.get_preferences(actor.employee_id)
        if prefs is None:
            prefs = NotificationPreference(employee_id=actor.employee_id)
        for k, v in payload.model_dump().items():
            setattr(prefs, k, v)
        prefs.updated_at = datetime.now(UTC)
        await self._repo.save_preferences(prefs)
        return payload
