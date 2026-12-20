import logging
import uuid
from collections.abc import Callable
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.resend_email import EmailClient
from app.models.advanced import Notification, NotificationPreference
from app.models.identity import Employee, Role

logger = logging.getLogger(__name__)

_CATEGORY_PREF_MAP: dict[str, str] = {
    "attendance": "attendance_alerts",
    "leave": "leave_updates",
    "task": "task_updates",
    "payroll": "payroll_notifications",
    "announcement": "announcement_notifications",
    "performance": "performance_notifications",
}

_CATEGORY_IN_APP_META: dict[str, tuple[str, str]] = {
    "attendance": ("Attendance", "/app/attendance"),
    "leave": ("Leave", "/app/leave"),
    "task": ("Task", "/app/tasks"),
    "payroll": ("Payroll", "/app/payroll/payslips"),
    "announcement": ("Announcement", "/app/announcements"),
    "performance": ("Performance", "/app/performance/reviews"),
    "document": ("Document", "/app/documents"),
}


class WorkflowEmailNotifierProtocol(Protocol):
    async def notify_employee(
        self,
        *,
        employee_id: uuid.UUID,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review.",
    ) -> int: ...

    async def notify_manager_of_employee(
        self,
        *,
        employee_id: uuid.UUID,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review and respond.",
    ) -> int: ...

    async def notify_many_employees(
        self,
        *,
        employee_ids: list[uuid.UUID],
        category: str,
        build_message: Callable[[uuid.UUID, str], tuple[str, str, str, str, list[tuple[str, str]]]],
        action_hint: str = "Open the YUVEXA mobile app to view details.",
    ) -> int: ...

    async def notify_audience(
        self,
        *,
        audience: str,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to read and acknowledge.",
    ) -> int: ...


class WorkflowEmailNotifier:
    """Preference-aware, non-blocking CRM email + in-app workflow notification dispatcher."""

    def __init__(self, session: AsyncSession, email_client: EmailClient) -> None:
        self._session = session
        self._email_client = email_client

    async def _is_allowed_for_employees(
        self,
        employee_ids: list[uuid.UUID],
        category: str,
    ) -> set[uuid.UUID]:
        if not employee_ids:
            return set()
        pref_field = _CATEGORY_PREF_MAP.get(category)
        if not pref_field:
            return set(employee_ids)

        stmt = select(NotificationPreference).where(
            NotificationPreference.employee_id.in_(employee_ids)
        )
        prefs = {
            p.employee_id: p
            for p in (await self._session.execute(stmt)).scalars().all()
        }
        allowed: set[uuid.UUID] = set()
        for emp_id in employee_ids:
            pref = prefs.get(emp_id)
            if pref is None or bool(getattr(pref, pref_field, True)):
                allowed.add(emp_id)
        return allowed

    async def _load_active_employees(self, employee_ids: list[uuid.UUID]) -> list[Employee]:
        if not employee_ids:
            return []
        stmt = select(Employee).where(
            Employee.id.in_(employee_ids),
            Employee.status == "Active",
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def _persist_in_app(
        self,
        *,
        recipient_id: uuid.UUID,
        category: str,
        title: str,
        body: str,
    ) -> None:
        if not hasattr(self._session, "add") or not hasattr(self._session, "flush"):
            return
        notif_type, route_dest = _CATEGORY_IN_APP_META.get(
            category, ("General", "/app/dashboard")
        )
        try:
            self._session.add(
                Notification(
                    recipient_employee_id=recipient_id,
                    title=title[:150],
                    body=body,
                    type=notif_type,
                    route_destination=route_dest,
                )
            )
            await self._session.flush()
        except Exception as exc:  # pragma: no cover - never block primary workflow
            logger.warning(
                "In-app notification persistence skipped (%s)",
                type(exc).__name__,
            )

    async def _send_safe(
        self,
        *,
        emp: Employee,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None,
        action_hint: str,
    ) -> bool:
        if not self._email_client.is_configured:
            return False
        try:
            ok = await self._email_client.send_notification_email(
                to_email=emp.work_email,
                full_name=emp.full_name,
                subject=subject,
                heading=heading,
                badge_label=badge_label,
                summary=summary,
                details=details,
                action_hint=action_hint,
            )
            if not ok:
                logger.warning("Automated email rejected for employee %s", emp.employee_code)
            return ok
        except Exception as exc:  # pragma: no cover - never block primary workflow
            logger.warning(
                "Automated email failed for employee %s (%s)",
                emp.employee_code,
                type(exc).__name__,
            )
            return False

    async def notify_employee(
        self,
        *,
        employee_id: uuid.UUID,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review.",
    ) -> int:
        allowed = await self._is_allowed_for_employees([employee_id], category)
        if employee_id not in allowed:
            return 0
        employees = await self._load_active_employees([employee_id])
        if not employees:
            return 0
        await self._persist_in_app(
            recipient_id=employees[0].id,
            category=category,
            title=heading,
            body=summary,
        )
        sent = await self._send_safe(
            emp=employees[0],
            subject=subject,
            heading=heading,
            badge_label=badge_label,
            summary=summary,
            details=details,
            action_hint=action_hint,
        )
        return 1 if sent else 0

    async def notify_manager_of_employee(
        self,
        *,
        employee_id: uuid.UUID,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review and respond.",
    ) -> int:
        stmt = select(Employee.reporting_manager_id).where(Employee.id == employee_id)
        manager_id = (await self._session.execute(stmt)).scalar_one_or_none()
        if manager_id is None:
            return 0
        return await self.notify_employee(
            employee_id=manager_id,
            category=category,
            subject=subject,
            heading=heading,
            badge_label=badge_label,
            summary=summary,
            details=details,
            action_hint=action_hint,
        )

    async def notify_many_employees(
        self,
        *,
        employee_ids: list[uuid.UUID],
        category: str,
        build_message: Callable[[uuid.UUID, str], tuple[str, str, str, str, list[tuple[str, str]]]],
        action_hint: str = "Open the YUVEXA mobile app to view details.",
    ) -> int:
        if not employee_ids:
            return 0
        unique_ids = list(dict.fromkeys(employee_ids))
        allowed = await self._is_allowed_for_employees(unique_ids, category)
        employees = await self._load_active_employees(list(allowed))
        sent_count = 0
        for emp in employees:
            subject, heading, badge_label, summary, details = build_message(
                emp.id, emp.full_name
            )
            await self._persist_in_app(
                recipient_id=emp.id,
                category=category,
                title=heading,
                body=summary,
            )
            if await self._send_safe(
                emp=emp,
                subject=subject,
                heading=heading,
                badge_label=badge_label,
                summary=summary,
                details=details,
                action_hint=action_hint,
            ):
                sent_count += 1
        return sent_count

    async def notify_audience(
        self,
        *,
        audience: str,
        category: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to read and acknowledge.",
    ) -> int:
        stmt = select(Employee).where(Employee.status == "Active")
        if audience == "Managers":
            stmt = stmt.join(Employee.role).where(
                Role.code.in_(["manager", "hr_admin", "super_admin"])
            )
        elif audience == "HR":
            stmt = stmt.join(Employee.role).where(
                Role.code.in_(["hr_admin", "super_admin"])
            )

        employees = list((await self._session.execute(stmt)).scalars().all())
        if not employees:
            return 0

        allowed = await self._is_allowed_for_employees([e.id for e in employees], category)
        sent_count = 0
        for emp in employees:
            if emp.id not in allowed:
                continue
            await self._persist_in_app(
                recipient_id=emp.id,
                category=category,
                title=heading,
                body=summary,
            )
            if await self._send_safe(
                emp=emp,
                subject=subject,
                heading=heading,
                badge_label=badge_label,
                summary=summary,
                details=details,
                action_hint=action_hint,
            ):
                sent_count += 1
        return sent_count
