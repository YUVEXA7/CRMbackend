import logging
import uuid
from datetime import date
from decimal import Decimal

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.integrations.google_workspace import GoogleWorkspaceProtocol
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.business import LeaveApprovalHistory, LeaveRequest, OrganizationHoliday
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.leaves.repository import LeaveRepository
from app.modules.leaves.schemas import (
    BalanceInitIn,
    BalanceInitOut,
    HolidayCreateIn,
    HolidayOut,
    LeaveBalanceOut,
    LeaveCreateIn,
    LeaveDecisionIn,
    LeaveHistoryItemOut,
    LeaveRequestOut,
    LeaveTypeOut,
)


def _to_out(req: LeaveRequest) -> LeaveRequestOut:
    return LeaveRequestOut(
        id=req.id,
        request_code=req.request_code,
        employee_id=req.employee_id,
        employee_name=req.employee.full_name,
        leave_type=req.leave_type.name,
        start_date=req.start_date,
        end_date=req.end_date,
        days_count=float(req.days_count),
        day_portion=req.day_portion,
        reason=req.reason,
        stage=req.stage,
        manager_note=req.manager_note,
        hr_note=req.hr_note,
        created_at=req.created_at,
        history=[
            LeaveHistoryItemOut(
                actor_employee_id=h.actor_employee_id,
                from_stage=h.from_stage,
                to_stage=h.to_stage,
                decision=h.decision,
                note=h.note,
                created_at=h.created_at,
            )
            for h in req.history
        ],
    )


class LeaveService:
    def __init__(
        self,
        repo: LeaveRepository,
        *,
        google_workspace: GoogleWorkspaceProtocol | None = None,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._google_workspace = google_workspace
        self._email_notifier = email_notifier
        self._logger = logging.getLogger(__name__)

    async def list_types(self) -> list[LeaveTypeOut]:
        return [
            LeaveTypeOut(
                id=t.id,
                code=t.code,
                name=t.name,
                default_annual_quota=t.default_annual_quota,
                requires_balance=t.requires_balance,
            )
            for t in await self._repo.list_types()
        ]

    async def get_my_balances(
        self, actor: AuthenticatedEmployeeContext, year: int
    ) -> list[LeaveBalanceOut]:
        balances = await self._repo.list_balances(actor.employee_id, year)
        return [
            LeaveBalanceOut(
                leave_type=b.leave_type.name,
                year=b.year,
                total_days=float(b.total_days),
                used_days=float(b.used_days),
                pending_days=float(b.pending_days),
                available_days=float(b.total_days - b.used_days - b.pending_days),
            )
            for b in balances
        ]

    async def submit_request(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: LeaveCreateIn,
    ) -> LeaveRequestOut:
        if payload.end_date < payload.start_date:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="End date cannot precede start date.",
                status_code=422,
            )

        leave_type = await self._repo.get_type_by_id(payload.leave_type_id)
        if leave_type is None:
            raise NotFoundError("Leave type not found.")

        if await self._repo.has_overlapping_request(
            actor.employee_id, payload.start_date, payload.end_date
        ):
            raise ConflictError("An overlapping leave request already exists for these dates.")

        if payload.day_portion == "Half Day":
            if payload.start_date != payload.end_date:
                raise AppError(
                    code="INVALID_HALF_DAY",
                    message="Half Day leave must be for a single calendar date.",
                    status_code=422,
                )
            days_count = Decimal("0.5")
        else:
            days_count = Decimal((payload.end_date - payload.start_date).days + 1)

        balance = await self._repo.get_balance(
            actor.employee_id, leave_type.id, payload.start_date.year
        )
        if leave_type.requires_balance:
            if balance is None:
                raise ConflictError("No leave balance configured for this leave type and year.")
            available = balance.total_days - balance.used_days - balance.pending_days
            if days_count > available:
                raise ConflictError("Insufficient leave balance.")
            balance.pending_days += days_count

        req = LeaveRequest(
            request_code=f"LV-{uuid.uuid4().hex[:6].upper()}",
            employee_id=actor.employee_id,
            leave_type_id=leave_type.id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            days_count=days_count,
            day_portion=payload.day_portion,
            reason=payload.reason.strip(),
            stage="PendingManager",
        )
        created = await self._repo.create_request(req)
        await self._repo.add_history(
            LeaveApprovalHistory(
                leave_request_id=created.id,
                actor_employee_id=actor.employee_id,
                from_stage="Submitted",
                to_stage="PendingManager",
                decision="Submitted",
                note=payload.reason.strip(),
            )
        )
        saved = (await self._repo.get_by_id(created.id)) or created
        if self._email_notifier is not None:
            await self._email_notifier.notify_manager_of_employee(
                employee_id=actor.employee_id,
                category="leave",
                subject=f"Leave Request Pending Approval: {actor.full_name}",
                heading="New Team Leave Request",
                badge_label="Pending Manager",
                summary=f"{actor.full_name} submitted a leave request awaiting your review.",
                details=[
                    ("Request Code", saved.request_code),
                    ("Leave Type", saved.leave_type.name),
                    ("Dates", f"{saved.start_date} to {saved.end_date}"),
                    ("Duration", f"{float(saved.days_count)}d ({saved.day_portion})"),
                    ("Reason", saved.reason),
                ],
            )
        return _to_out(saved)

    async def list_my_requests(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        stage: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequestOut], int]:
        items, total = await self._repo.list_requests(
            employee_id=actor.employee_id,
            manager_id_scope=None,
            stage=stage,
            page=page,
            page_size=page_size,
        )
        return [_to_out(r) for r in items], total

    async def list_pending_approvals(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequestOut], int]:
        if actor.role_code == RoleCode.MANAGER:
            items, total = await self._repo.list_requests(
                employee_id=None,
                manager_id_scope=actor.employee_id,
                stage="PendingManager",
                page=page,
                page_size=page_size,
            )
        elif actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            items, total = await self._repo.list_requests(
                employee_id=None,
                manager_id_scope=None,
                stage="PendingHr",
                page=page,
                page_size=page_size,
            )
        else:
            raise ForbiddenError("Not authorized to view leave approvals.")
        return [_to_out(r) for r in items], total

    async def get_detail(
        self,
        actor: AuthenticatedEmployeeContext,
        leave_id: uuid.UUID,
    ) -> LeaveRequestOut:
        req = await self._repo.get_by_id(leave_id)
        if req is None:
            raise NotFoundError("Leave request not found.")

        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_owner = req.employee_id == actor.employee_id
        is_manager = (
            actor.role_code == RoleCode.MANAGER
            and req.employee.reporting_manager_id == actor.employee_id
        )
        if not (is_admin or is_owner or is_manager):
            raise ForbiddenError("Not authorized to view this leave request.")
        return _to_out(req)

    async def manager_decision(
        self,
        actor: AuthenticatedEmployeeContext,
        leave_id: uuid.UUID,
        payload: LeaveDecisionIn,
    ) -> LeaveRequestOut:
        if actor.role_code != RoleCode.MANAGER and actor.role_code != RoleCode.SUPER_ADMIN:
            raise ForbiddenError("Only the reporting Manager can perform Stage 1 approval.")

        req = await self._repo.get_by_id(leave_id)
        if req is None:
            raise NotFoundError("Leave request not found.")
        if req.employee_id == actor.employee_id:
            raise ForbiddenError("Applicants cannot approve their own leave request.")
        if (
            actor.role_code == RoleCode.MANAGER
            and req.employee.reporting_manager_id != actor.employee_id
        ):
            raise ForbiddenError("You can only review leave requests for your direct team.")
        if req.stage != "PendingManager":
            raise ConflictError("Leave request is not awaiting Manager approval.")

        from_stage = req.stage
        if payload.approve:
            req.stage = "PendingHr"
            req.manager_note = payload.note or "Approved by Manager (Moved to HR final review)"
            decision = "ManagerApproved"
        else:
            req.stage = "Rejected"
            req.manager_note = payload.note or "Rejected by Manager"
            decision = "ManagerRejected"
            await self._release_pending_balance(req)

        await self._repo.add_history(
            LeaveApprovalHistory(
                leave_request_id=req.id,
                actor_employee_id=actor.employee_id,
                from_stage=from_stage,
                to_stage=req.stage,
                decision=decision,
                note=req.manager_note,
            )
        )
        await self._repo.flush()
        saved = (await self._repo.get_by_id(req.id)) or req
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=saved.employee_id,
                category="leave",
                subject=(
                    f"Leave {saved.request_code} Moved to HR Final Review"
                    if payload.approve
                    else f"Leave {saved.request_code} Rejected by Manager"
                ),
                heading=(
                    "Manager Approved Leave Request"
                    if payload.approve
                    else "Leave Request Rejected"
                ),
                badge_label=saved.stage,
                summary=(
                    f"{actor.full_name} approved your request and forwarded it to HR."
                    if payload.approve
                    else f"{actor.full_name} rejected your leave request."
                ),
                details=[
                    ("Request Code", saved.request_code),
                    ("Leave Type", saved.leave_type.name),
                    ("Dates", f"{saved.start_date} to {saved.end_date}"),
                    ("Note", saved.manager_note or "-"),
                ],
            )
        return _to_out(saved)

    async def hr_decision(
        self,
        actor: AuthenticatedEmployeeContext,
        leave_id: uuid.UUID,
        payload: LeaveDecisionIn,
    ) -> LeaveRequestOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can perform final leave approval.")

        req = await self._repo.get_by_id(leave_id)
        if req is None:
            raise NotFoundError("Leave request not found.")
        if req.employee_id == actor.employee_id:
            raise ForbiddenError("Applicants cannot approve their own leave request.")
        if req.stage != "PendingHr":
            raise ConflictError(
                "HR final decision requires prior Manager approval (PendingHr stage)."
            )

        from_stage = req.stage
        if payload.approve:
            req.stage = "Approved"
            req.hr_note = payload.note or "Final Approval by HR"
            decision = "HrApproved"
            await self._consume_pending_balance(req)
        else:
            req.stage = "Rejected"
            req.hr_note = payload.note or "Rejected by HR"
            decision = "HrRejected"
            await self._release_pending_balance(req)

        await self._repo.add_history(
            LeaveApprovalHistory(
                leave_request_id=req.id,
                actor_employee_id=actor.employee_id,
                from_stage=from_stage,
                to_stage=req.stage,
                decision=decision,
                note=req.hr_note,
            )
        )
        await self._repo.flush()
        saved = (await self._repo.get_by_id(req.id)) or req
        if (
            payload.approve
            and self._google_workspace
            and self._google_workspace.is_calendar_configured
        ):
            try:
                await self._google_workspace.sync_leave_event(
                    leave_id=saved.id,
                    employee_name=saved.employee.full_name,
                    leave_type=saved.leave_type.name,
                    start_date=saved.start_date,
                    end_date=saved.end_date,
                    day_portion=saved.day_portion,
                )
            except Exception as exc:  # pragma: no cover - non-blocking Workspace hook
                self._logger.warning(
                    "Google Calendar leave sync failed for leave %s (%s)",
                    saved.id,
                    type(exc).__name__,
                )
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=saved.employee_id,
                category="leave",
                subject=(
                    f"Leave {saved.request_code} Approved by HR"
                    if payload.approve
                    else f"Leave {saved.request_code} Rejected by HR"
                ),
                heading="Leave Approved" if payload.approve else "Leave Rejected",
                badge_label=saved.stage,
                summary=(
                    f"HR ({actor.full_name}) granted final approval for your leave."
                    if payload.approve
                    else f"HR ({actor.full_name}) rejected your leave request."
                ),
                details=[
                    ("Request Code", saved.request_code),
                    ("Leave Type", saved.leave_type.name),
                    ("Dates", f"{saved.start_date} to {saved.end_date}"),
                    ("HR Note", saved.hr_note or "-"),
                ],
            )
        return _to_out(saved)

    async def cancel_request(
        self,
        actor: AuthenticatedEmployeeContext,
        leave_id: uuid.UUID,
    ) -> LeaveRequestOut:
        req = await self._repo.get_by_id(leave_id)
        if req is None:
            raise NotFoundError("Leave request not found.")
        if req.employee_id != actor.employee_id:
            raise ForbiddenError("Only the applicant can cancel their leave request.")
        if req.stage not in ("PendingManager", "PendingHr"):
            raise ConflictError("Only pending leave requests can be cancelled.")

        from_stage = req.stage
        req.stage = "Cancelled"
        await self._release_pending_balance(req)
        await self._repo.add_history(
            LeaveApprovalHistory(
                leave_request_id=req.id,
                actor_employee_id=actor.employee_id,
                from_stage=from_stage,
                to_stage="Cancelled",
                decision="Cancelled",
                note="Cancelled by employee",
            )
        )
        await self._repo.flush()
        return _to_out((await self._repo.get_by_id(req.id)) or req)

    async def team_calendar(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        start_date: date,
        end_date: date,
    ) -> list[LeaveRequestOut]:
        manager_scope: uuid.UUID | None = None
        if actor.role_code == RoleCode.MANAGER:
            manager_scope = actor.employee_id
        elif actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Not authorized to view team leave calendar.")

        items = await self._repo.list_approved_for_calendar(
            manager_id_scope=manager_scope,
            start_date=start_date,
            end_date=end_date,
        )
        return [_to_out(r) for r in items]

    async def list_holidays(self, year: int) -> list[HolidayOut]:
        return [
            HolidayOut(
                id=h.id,
                holiday_date=h.holiday_date,
                name=h.name,
                holiday_type=h.holiday_type,
            )
            for h in await self._repo.list_holidays(year)
        ]

    async def create_holiday(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: HolidayCreateIn,
    ) -> HolidayOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can add organization holidays.")
        existing = await self._repo.get_holiday_by_date(payload.holiday_date)
        if existing is not None:
            raise ConflictError("A holiday already exists on that date.")
        hol = await self._repo.create_holiday(
            OrganizationHoliday(
                holiday_date=payload.holiday_date,
                name=payload.name.strip(),
                holiday_type=payload.holiday_type,
                year=payload.holiday_date.year,
            )
        )
        if self._google_workspace and self._google_workspace.is_calendar_configured:
            try:
                await self._google_workspace.sync_holiday_event(
                    name=hol.name,
                    holiday_date=hol.holiday_date,
                    description=f"{hol.holiday_type} Holiday",
                )
            except Exception as exc:  # pragma: no cover - non-blocking Workspace hook
                self._logger.warning(
                    "Google Calendar holiday sync failed for %s (%s)",
                    hol.id,
                    type(exc).__name__,
                )
        return HolidayOut(
            id=hol.id,
            holiday_date=hol.holiday_date,
            name=hol.name,
            holiday_type=hol.holiday_type,
        )

    async def delete_holiday(
        self,
        actor: AuthenticatedEmployeeContext,
        holiday_id: uuid.UUID,
    ) -> None:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can delete organization holidays.")
        hol = await self._repo.get_holiday_by_id(holiday_id)
        if hol is None:
            raise NotFoundError("Holiday not found.")
        await self._repo.delete_holiday(hol)

    async def initialize_year_balances(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: BalanceInitIn,
    ) -> BalanceInitOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can initialize leave balances.")
        employees_processed, balances_created = await self._repo.initialize_balances_for_year(
            year=payload.year,
            employee_id=payload.employee_id,
        )
        return BalanceInitOut(
            year=payload.year,
            employees_processed=employees_processed,
            balances_created=balances_created,
        )

    async def _release_pending_balance(self, req: LeaveRequest) -> None:
        if not req.leave_type.requires_balance:
            return
        balance = await self._repo.get_balance(
            req.employee_id, req.leave_type_id, req.start_date.year
        )
        if balance is not None:
            balance.pending_days = max(Decimal("0"), balance.pending_days - req.days_count)

    async def _consume_pending_balance(self, req: LeaveRequest) -> None:
        if not req.leave_type.requires_balance:
            return
        balance = await self._repo.get_balance(
            req.employee_id, req.leave_type_id, req.start_date.year
        )
        if balance is not None:
            balance.pending_days = max(Decimal("0"), balance.pending_days - req.days_count)
            balance.used_days += req.days_count
