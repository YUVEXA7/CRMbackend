import re
from datetime import UTC, date, datetime

from app.core.config import Settings
from app.core.exceptions import AppError
from app.integrations.google_workspace import (
    CALENDAR_SCOPE,
    DIRECTORY_SCOPE,
    DRIVE_SCOPE,
    GoogleWorkspaceProtocol,
)
from app.models.business import AuditLog
from app.models.identity import Employee
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.integrations.repository import WorkspaceSyncRepository
from app.modules.integrations.schemas import (
    CalendarSyncResultOut,
    DirectorySyncedUserOut,
    DirectorySyncResultOut,
    DriveFileOut,
    WorkspaceStatusOut,
)


def _next_employee_number(existing_codes: list[str]) -> int:
    max_num = 100
    for code in existing_codes:
        match = re.search(r"(\d+)$", code.strip())
        if match:
            max_num = max(max_num, int(match.group(1)))
    return max_num


class WorkspaceIntegrationService:
    def __init__(
        self,
        repo: WorkspaceSyncRepository,
        workspace: GoogleWorkspaceProtocol,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._workspace = workspace
        self._settings = settings

    def get_status(self) -> WorkspaceStatusOut:
        return WorkspaceStatusOut(
            domain=(
                self._settings.GOOGLE_WORKSPACE_DOMAIN
                or self._settings.ALLOWED_EMAIL_DOMAIN
                or "yuvexa.co.in"
            ).strip().lower(),
            sso_client_id=self._settings.GOOGLE_OAUTH_CLIENT_ID,
            sso_configured=bool(self._settings.GOOGLE_OAUTH_CLIENT_ID.strip()),
            service_account_configured=self._workspace.is_service_account_configured,
            calendar_configured=self._workspace.is_calendar_configured,
            drive_configured=self._workspace.is_drive_configured,
            admin_email=self._settings.GOOGLE_WORKSPACE_ADMIN_EMAIL,
            calendar_id=self._settings.GOOGLE_WORKSPACE_CALENDAR_ID or "primary",
            drive_folder_id=(
                (self._settings.GOOGLE_WORKSPACE_DRIVE_FOLDER_ID or "").strip() or None
            ),
            required_scopes=[DIRECTORY_SCOPE, CALENDAR_SCOPE, DRIVE_SCOPE],
        )

    async def sync_directory(
        self,
        actor: AuthenticatedEmployeeContext,
    ) -> DirectorySyncResultOut:
        users = await self._workspace.list_directory_users()
        existing_codes = await self._repo.list_employee_codes()
        next_num = _next_employee_number(existing_codes)

        default_role = await self._repo.get_role_by_code(RoleCode.EMPLOYEE.value)
        if default_role is None:
            raise AppError(
                code="ROLE_MISSING",
                message="Default employee role is not seeded in the database.",
                status_code=500,
            )

        created = 0
        updated = 0
        suspended = 0
        skipped = 0
        synced_rows: list[DirectorySyncedUserOut] = []
        today = datetime.now(UTC).date()

        for ws_user in users:
            existing = await self._repo.get_employee_by_work_email(ws_user.email)
            if existing is not None:
                target_status = "Suspended" if ws_user.suspended else "Active"
                changed = False
                if existing.full_name != ws_user.full_name and ws_user.full_name:
                    existing.full_name = ws_user.full_name
                    changed = True
                if existing.status != target_status:
                    existing.status = target_status
                    changed = True
                    if target_status == "Suspended":
                        suspended += 1
                if changed:
                    await self._repo.flush()
                    updated += 1
                    action = "updated"
                else:
                    skipped += 1
                    action = "skipped"

                synced_rows.append(
                    DirectorySyncedUserOut(
                        employee_code=existing.employee_code,
                        full_name=existing.full_name,
                        work_email=existing.work_email,
                        department=existing.department.name
                        if existing.department
                        else ws_user.department,
                        designation=existing.designation.title
                        if existing.designation
                        else ws_user.title,
                        status=existing.status,
                        action=action,
                    )
                )
                continue

            dept = await self._repo.get_or_create_department(ws_user.department)
            desig = await self._repo.get_or_create_designation(ws_user.title)
            next_num += 1
            emp_code = f"YUV-{next_num}"
            target_status = "Suspended" if ws_user.suspended else "Active"
            if target_status == "Suspended":
                suspended += 1

            emp = Employee(
                employee_code=emp_code,
                full_name=ws_user.full_name,
                work_email=ws_user.email,
                phone=ws_user.phone,
                department_id=dept.id,
                designation_id=desig.id,
                role_id=default_role.id,
                joining_date=today,
                employment_type="Full-Time",
                office_location="YUVEXA Bengaluru HQ",
                status=target_status,
            )
            created_emp = await self._repo.create_employee(emp)
            await self._repo.initialize_leave_balances(created_emp.id, {today.year})
            created += 1
            synced_rows.append(
                DirectorySyncedUserOut(
                    employee_code=emp_code,
                    full_name=ws_user.full_name,
                    work_email=ws_user.email,
                    department=dept.name,
                    designation=desig.title,
                    status=target_status,
                    action="created",
                )
            )

        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="GOOGLE_WORKSPACE_DIRECTORY_SYNC",
                entity_type="integration",
                entity_id=actor.employee_id,
                metadata_json={
                    "total": len(users),
                    "created": created,
                    "updated": updated,
                    "suspended": suspended,
                    "skipped": skipped,
                },
            )
        )

        return DirectorySyncResultOut(
            domain=(
                self._settings.GOOGLE_WORKSPACE_DOMAIN
                or self._settings.ALLOWED_EMAIL_DOMAIN
                or "yuvexa.co.in"
            ).strip().lower(),
            total_workspace_users=len(users),
            created=created,
            updated=updated,
            suspended=suspended,
            skipped=skipped,
            users=synced_rows,
        )

    async def sync_calendar(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        year: int,
    ) -> CalendarSyncResultOut:
        holidays = await self._repo.list_holidays(year)
        leaves = await self._repo.list_approved_leaves(date(year, 1, 1), date(year, 12, 31))

        created = 0
        updated = 0

        for hol in holidays:
            res = await self._workspace.sync_holiday_event(
                name=hol.name,
                holiday_date=hol.holiday_date,
                description=getattr(hol, "description", None) or f"{hol.holiday_type} Holiday",
            )
            if res == "created":
                created += 1
            else:
                updated += 1

        for lv in leaves:
            res = await self._workspace.sync_leave_event(
                leave_id=lv.id,
                employee_name=lv.employee.full_name,
                leave_type=lv.leave_type.name,
                start_date=lv.start_date,
                end_date=lv.end_date,
                day_portion=lv.day_portion,
            )
            if res == "created":
                created += 1
            else:
                updated += 1

        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="GOOGLE_WORKSPACE_CALENDAR_SYNC",
                entity_type="integration",
                entity_id=actor.employee_id,
                metadata_json={
                    "year": year,
                    "holidays_synced": len(holidays),
                    "leaves_synced": len(leaves),
                    "created": created,
                    "updated": updated,
                },
            )
        )

        return CalendarSyncResultOut(
            calendar_id=self._settings.GOOGLE_WORKSPACE_CALENDAR_ID or "primary",
            year=year,
            holidays_synced=len(holidays),
            leaves_synced=len(leaves),
            created=created,
            updated=updated,
        )

    async def list_drive_files(self, *, limit: int = 25) -> list[DriveFileOut]:
        items = await self._workspace.list_drive_files(limit=limit)
        return [
            DriveFileOut(
                id=f.id,
                name=f.name,
                mime_type=f.mime_type,
                web_view_link=f.web_view_link,
                modified_time=f.modified_time,
            )
            for f in items
        ]
