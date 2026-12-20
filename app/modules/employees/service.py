import logging
import uuid
from datetime import UTC, datetime

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.integrations.resend_email import EmailClient
from app.integrations.supabase_auth import AuthAdminClient
from app.models.business import AuditLog
from app.models.identity import Employee
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.employees.repository import EmployeeRepository
from app.modules.employees.schemas import (
    AuditLogOut,
    DepartmentOut,
    DesignationOut,
    EmployeeAdminUpdateIn,
    EmployeeCreateIn,
    EmployeeDetailOut,
    EmployeeDirectoryOut,
    ReportingInfoOut,
    ResendInviteOut,
    RoleAssignIn,
    RoleOut,
    SelfProfileUpdateIn,
)


def _to_directory(
    emp: Employee,
    *,
    reporting_manager_name: str | None = None,
) -> EmployeeDirectoryOut:
    return EmployeeDirectoryOut(
        id=emp.id,
        employee_code=emp.employee_code,
        full_name=emp.full_name,
        work_email=emp.work_email,
        department=emp.department.name,
        designation=emp.designation.title,
        reporting_manager_id=emp.reporting_manager_id,
        reporting_manager_name=reporting_manager_name,
        role=emp.role.code,
        office_location=emp.office_location,
        status=emp.status,
    )


def _to_detail(
    emp: Employee,
    *,
    reporting_manager_name: str | None = None,
) -> EmployeeDetailOut:
    return EmployeeDetailOut(
        id=emp.id,
        employee_code=emp.employee_code,
        full_name=emp.full_name,
        work_email=emp.work_email,
        personal_email=emp.personal_email,
        phone=emp.phone,
        date_of_birth=emp.date_of_birth,
        address=emp.address,
        emergency_contact=emp.emergency_contact,
        department=emp.department.name,
        designation=emp.designation.title,
        reporting_manager_id=emp.reporting_manager_id,
        reporting_manager_name=reporting_manager_name,
        role=emp.role.code,
        joining_date=emp.joining_date,
        employment_type=emp.employment_type,
        office_location=emp.office_location,
        status=emp.status,
    )


class EmployeeService:
    def __init__(
        self,
        repo: EmployeeRepository,
        email_client: EmailClient | None = None,
        *,
        auth_admin: AuthAdminClient | None = None,
    ) -> None:
        self._repo = repo
        self._email_client = email_client
        self._auth_admin = auth_admin
        self._logger = logging.getLogger(__name__)

    async def _resolve_manager_names(self, employees: list[Employee]) -> dict[uuid.UUID, str]:
        manager_ids = {e.reporting_manager_id for e in employees if e.reporting_manager_id}
        if not manager_ids:
            return {}
        return await self._repo.get_names_by_ids(manager_ids)

    async def _detail_with_manager(self, emp: Employee) -> EmployeeDetailOut:
        mgr_name: str | None = None
        if emp.reporting_manager_id:
            mgr = await self._repo.get_by_id(emp.reporting_manager_id)
            mgr_name = mgr.full_name if mgr else None
        return _to_detail(emp, reporting_manager_name=mgr_name)

    async def list_employees(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        search: str | None,
        department_id: uuid.UUID | None,
        designation_id: uuid.UUID | None,
        role_code: str | None,
        status: str | None,
        scope: str,
        page: int,
        page_size: int,
    ) -> tuple[list[EmployeeDirectoryOut], int]:
        manager_scope: uuid.UUID | None = None
        employee_scope: uuid.UUID | None = None

        if actor.role_code == RoleCode.EMPLOYEE:
            employee_scope = actor.employee_id
        elif actor.role_code == RoleCode.MANAGER or scope == "team":
            manager_scope = actor.employee_id

        items, total = await self._repo.list_employees(
            search=search,
            department_id=department_id,
            designation_id=designation_id,
            role_code=role_code,
            status=status,
            manager_id_scope=manager_scope,
            employee_id_scope=employee_scope,
            page=page,
            page_size=page_size,
        )
        mgr_names = await self._resolve_manager_names(items)
        return [
            _to_directory(e, reporting_manager_name=mgr_names.get(e.reporting_manager_id))
            if e.reporting_manager_id
            else _to_directory(e)
            for e in items
        ], total

    async def get_my_profile(self, actor: AuthenticatedEmployeeContext) -> EmployeeDetailOut:
        emp = await self._repo.get_by_id(actor.employee_id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")
        return await self._detail_with_manager(emp)

    async def update_my_profile(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: SelfProfileUpdateIn,
    ) -> EmployeeDetailOut:
        emp = await self._repo.get_by_id(actor.employee_id)
        if emp is None:
            raise NotFoundError("Employee profile not found.")

        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(emp, field, value)

        updated = await self._repo.update(emp)
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="EMPLOYEE_SELF_PROFILE_UPDATED",
                entity_type="employee",
                entity_id=emp.id,
                metadata_json={"updated_fields": sorted(updates.keys())},
            )
        )
        return await self._detail_with_manager(updated)

    async def get_employee_detail(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
    ) -> EmployeeDetailOut:
        emp = await self._repo.get_by_id(employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")

        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_self = actor.employee_id == emp.id
        is_manager_of_emp = (
            actor.role_code == RoleCode.MANAGER and emp.reporting_manager_id == actor.employee_id
        )
        if not (is_admin or is_self or is_manager_of_emp):
            raise ForbiddenError("You are not authorized to view this employee.")
        return await self._detail_with_manager(emp)

    async def create_employee(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: EmployeeCreateIn,
    ) -> EmployeeDetailOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can create employees.")

        if actor.role_code != RoleCode.SUPER_ADMIN and payload.role_code in (
            RoleCode.HR_ADMIN.value,
            RoleCode.SUPER_ADMIN.value,
        ):
            raise ForbiddenError(
                "Only Super Admin can create HR Admin or Super Admin accounts."
            )

        existing = await self._repo.get_by_code_or_email(
            payload.employee_code, str(payload.work_email)
        )
        if existing is not None:
            raise ConflictError("Employee code or work email already exists.")

        role = await self._repo.get_role_by_code(payload.role_code)
        if role is None:
            raise AppError(code="INVALID_ROLE", message="Unknown role code.", status_code=422)

        if payload.reporting_manager_id is not None:
            mgr = await self._repo.get_by_id(payload.reporting_manager_id)
            if mgr is None:
                raise NotFoundError("Reporting manager not found.")

        emp = Employee(
            employee_code=payload.employee_code.strip(),
            full_name=payload.full_name.strip(),
            work_email=str(payload.work_email).lower(),
            phone=payload.phone.strip(),
            department_id=payload.department_id,
            designation_id=payload.designation_id,
            reporting_manager_id=payload.reporting_manager_id,
            role_id=role.id,
            joining_date=payload.joining_date,
            employment_type=payload.employment_type,
            office_location=payload.office_location,
            status="Active",
        )
        created = await self._repo.create(emp)
        await self._repo.initialize_leave_balances(
            created.id, {datetime.now(UTC).year, payload.joining_date.year}
        )
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="EMPLOYEE_CREATED",
                entity_type="employee",
                entity_id=created.id,
                metadata_json={"employee_code": created.employee_code, "role": role.code},
            )
        )
        if self._email_client and self._email_client.is_configured:
            try:
                sent = await self._email_client.send_welcome_email(
                    to_email=created.work_email,
                    full_name=created.full_name,
                    employee_code=created.employee_code,
                    department=created.department.name if created.department else "YUVEXA",
                    designation=created.designation.title if created.designation else "Team Member",
                )
                if not sent:
                    self._logger.warning(
                        "Welcome email was not accepted by Resend for employee %s",
                        created.employee_code,
                    )
            except Exception as exc:  # pragma: no cover - defensive best-effort mail hook
                self._logger.warning(
                    "Welcome email delivery failed for employee %s (%s)",
                    created.employee_code,
                    type(exc).__name__,
                )
        return await self._detail_with_manager(created)

    async def update_employee(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
        payload: EmployeeAdminUpdateIn,
    ) -> EmployeeDetailOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can update employees.")

        emp = await self._repo.get_by_id(employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")

        if (
            emp.role
            and emp.role.code == RoleCode.SUPER_ADMIN.value
            and actor.role_code != RoleCode.SUPER_ADMIN
        ):
            raise ForbiddenError("Only Super Admin can modify a Super Admin account.")

        if emp.id == actor.employee_id and payload.status in ("Inactive", "Suspended"):
            raise ConflictError("You cannot deactivate or suspend your own active account.")

        if payload.reporting_manager_id == employee_id:
            raise ConflictError("An employee cannot report to themselves.")
        if payload.reporting_manager_id is not None:
            mgr = await self._repo.get_by_id(payload.reporting_manager_id)
            if mgr is None:
                raise NotFoundError("Reporting manager not found.")

        updates = payload.model_dump(exclude_unset=True)
        previous_status = emp.status
        for field, value in updates.items():
            setattr(emp, field, value)

        updated = await self._repo.update(emp)
        if (
            "status" in updates
            and updates["status"] != previous_status
            and emp.auth_user_id is not None
            and self._auth_admin is not None
            and self._auth_admin.is_configured
        ):
            await self._auth_admin.set_user_banned(
                auth_user_id=emp.auth_user_id,
                banned=updates["status"] != "Active",
            )
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="EMPLOYEE_STATUS_CHANGED"
                if "status" in updates and updates["status"] != previous_status
                else "EMPLOYEE_UPDATED",
                entity_type="employee",
                entity_id=emp.id,
                metadata_json={"updated_fields": sorted(updates.keys())},
            )
        )
        return await self._detail_with_manager(updated)

    async def get_reporting(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
    ) -> ReportingInfoOut:
        detail = await self.get_employee_detail(actor, employee_id)
        mgr = (
            await self._repo.get_by_id(detail.reporting_manager_id)
            if detail.reporting_manager_id
            else None
        )
        return ReportingInfoOut(
            employee_id=employee_id,
            reporting_manager=_to_directory(mgr) if mgr else None,
        )

    async def get_team(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
    ) -> list[EmployeeDirectoryOut]:
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_self_manager = actor.role_code == RoleCode.MANAGER and actor.employee_id == employee_id
        if not (is_admin or is_self_manager):
            raise ForbiddenError("Not authorized to view this team.")
        team = await self._repo.get_team(employee_id)
        mgr_names = await self._resolve_manager_names(team)
        return [
            _to_directory(e, reporting_manager_name=mgr_names.get(e.reporting_manager_id))
            if e.reporting_manager_id
            else _to_directory(e)
            for e in team
        ]

    async def list_departments(self) -> list[DepartmentOut]:
        depts = await self._repo.list_departments()
        return [DepartmentOut(id=d.id, name=d.name, code=d.code) for d in depts]

    async def list_designations(self) -> list[DesignationOut]:
        desigs = await self._repo.list_designations()
        return [DesignationOut(id=d.id, title=d.title) for d in desigs]

    async def list_roles(self) -> list[RoleOut]:
        roles = await self._repo.list_roles()
        return [
            RoleOut(
                code=r.code,
                label=r.label,
                description=r.description,
                permissions=sorted(p.code for p in getattr(r, "permissions", [])),
            )
            for r in roles
        ]

    async def assign_role(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
        payload: RoleAssignIn,
    ) -> EmployeeDetailOut:
        if actor.role_code != RoleCode.SUPER_ADMIN:
            raise ForbiddenError("Only Super Admin can change employee role assignments.")
        emp = await self._repo.get_by_id(employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        if actor.employee_id == employee_id and payload.role_code != RoleCode.SUPER_ADMIN.value:
            raise ConflictError("Super Admin cannot demote their own active role.")

        role = await self._repo.get_role_by_code(payload.role_code)
        if role is None:
            raise AppError(code="INVALID_ROLE", message="Unknown role code.", status_code=422)

        previous_role = emp.role.code if emp.role else None
        emp.role_id = role.id
        emp.role = role
        updated = await self._repo.update(emp)
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="EMPLOYEE_ROLE_CHANGED",
                entity_type="employee",
                entity_id=emp.id,
                metadata_json={"previous_role": previous_role, "new_role": role.code},
            )
        )
        return await self._detail_with_manager(updated)

    async def resend_invite(
        self,
        actor: AuthenticatedEmployeeContext,
        employee_id: uuid.UUID,
    ) -> ResendInviteOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can resend invitations.")
        emp = await self._repo.get_by_id(employee_id)
        if emp is None:
            raise NotFoundError("Employee not found.")
        if (
            emp.role
            and emp.role.code == RoleCode.SUPER_ADMIN.value
            and actor.role_code != RoleCode.SUPER_ADMIN
        ):
            raise ForbiddenError("Only Super Admin can manage Super Admin invitations.")
        if emp.status != "Active":
            raise ConflictError("Only Active employees can receive an activation invitation.")

        welcome_sent = False
        otp_sent = False
        if self._email_client and self._email_client.is_configured:
            try:
                welcome_sent = await self._email_client.send_welcome_email(
                    to_email=emp.work_email,
                    full_name=emp.full_name,
                    employee_code=emp.employee_code,
                    department=emp.department.name if emp.department else "YUVEXA",
                    designation=emp.designation.title if emp.designation else "Team Member",
                )
            except Exception as exc:  # pragma: no cover - defensive best-effort
                self._logger.warning(
                    "Resend welcome email failed for %s (%s)",
                    emp.employee_code,
                    type(exc).__name__,
                )

            if self._auth_admin and self._auth_admin.is_configured:
                await self._auth_admin.ensure_user_exists(emp.work_email)
                otp_code = await self._auth_admin.generate_email_otp(
                    email=emp.work_email,
                    link_type="magiclink",
                )
                if otp_code:
                    otp_sent = await self._email_client.send_otp_email(
                        to_email=emp.work_email,
                        full_name=emp.full_name,
                        otp_code=otp_code,
                        purpose="activation",
                    )

        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="EMPLOYEE_INVITE_RESENT",
                entity_type="employee",
                entity_id=emp.id,
                metadata_json={"welcome_sent": welcome_sent, "otp_sent": otp_sent},
            )
        )
        return ResendInviteOut(
            employee_id=emp.id,
            work_email=emp.work_email,
            welcome_sent=welcome_sent,
            otp_sent=otp_sent,
        )

    async def list_audit_logs(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[AuditLogOut], int]:
        if actor.role_code != RoleCode.SUPER_ADMIN:
            raise ForbiddenError("Only Super Admin can inspect organization audit logs.")
        items, total = await self._repo.list_audit_logs(page=page, page_size=page_size)
        actor_ids = {item.actor_employee_id for item in items}
        names = await self._repo.get_names_by_ids(actor_ids) if actor_ids else {}
        return [
            AuditLogOut(
                id=item.id,
                actor_employee_id=item.actor_employee_id,
                actor_name=names.get(item.actor_employee_id, "System"),
                action=item.action,
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                metadata_json=dict(item.metadata_json or {}),
                created_at=item.created_at,
            )
            for item in items
        ], total
