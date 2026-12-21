import uuid
from datetime import UTC, date, datetime, timedelta, timezone

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.business import (
    AttendanceAdjustmentRequest,
    AttendanceAuditLog,
    AttendanceRecord,
)
from app.modules.attendance.repository import AttendanceRepository
from app.modules.attendance.schemas import (
    AdjustmentCreateIn,
    AdjustmentDecisionIn,
    AdjustmentOut,
    AttendanceCheckInIn,
    AttendanceCorrectionIn,
    AttendanceRecordOut,
    AttendanceSummaryOut,
)
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext

# Bengaluru HQ Office Timezone (IST = UTC+05:30) for determining office calendar date.
OFFICE_TIMEZONE = timezone(timedelta(hours=5, minutes=30))
MINIMUM_HALF_DAY_MINUTES = 4 * 60
MINIMUM_SHIFT_MINUTES = 9 * 60
ATTENDED_SUMMARY_STATUSES = ("Completed", "Present", "Half Day")
FINALIZED_ATTENDANCE_STATUSES = ("Completed", "Present", "Half Day", "Absent")


def _classify_attendance_status(total_minutes: int) -> str:
    """Classify worked duration: <4h Absent, 4h..<9h Half Day, >=9h Completed."""
    if total_minutes >= MINIMUM_SHIFT_MINUTES:
        return "Completed"
    if total_minutes >= MINIMUM_HALF_DAY_MINUTES:
        return "Half Day"
    return "Absent"


def _office_today(now_utc: datetime) -> date:
    return now_utc.astimezone(OFFICE_TIMEZONE).date()


def _to_record_out(rec: AttendanceRecord) -> AttendanceRecordOut:
    return AttendanceRecordOut(
        id=rec.id,
        employee_id=rec.employee_id,
        employee_name=rec.employee.full_name,
        department=rec.employee.department.name,
        attendance_date=rec.attendance_date,
        office_location=rec.office_location,
        check_in_at=rec.check_in_at,
        check_out_at=rec.check_out_at,
        total_minutes=rec.total_minutes,
        status=rec.status,
    )


def _to_adj_out(adj: AttendanceAdjustmentRequest) -> AdjustmentOut:
    return AdjustmentOut(
        id=adj.id,
        employee_id=adj.employee_id,
        employee_name=adj.employee.full_name,
        attendance_date=adj.attendance_date,
        original_summary=adj.original_summary,
        requested_check_in=adj.requested_check_in,
        requested_check_out=adj.requested_check_out,
        reason=adj.reason,
        supporting_note=adj.supporting_note,
        status=adj.status,
        reviewed_by_employee_id=adj.reviewed_by_employee_id,
        reviewed_at=adj.reviewed_at,
        review_comment=adj.review_comment,
    )


class AttendanceService:
    def __init__(
        self,
        repo: AttendanceRepository,
        *,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._email_notifier = email_notifier

    async def get_today(self, actor: AuthenticatedEmployeeContext) -> AttendanceRecordOut | None:
        today = _office_today(datetime.now(UTC))
        rec = await self._repo.get_by_employee_and_date(actor.employee_id, today)
        return _to_record_out(rec) if rec else None

    async def check_in(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: AttendanceCheckInIn,
    ) -> AttendanceRecordOut:
        now_utc = datetime.now(UTC)
        today = _office_today(now_utc)
        existing = await self._repo.get_by_employee_and_date(actor.employee_id, today)

        if existing is not None:
            if existing.status == "Checked In":
                raise ConflictError("You have already checked in for today.")
            if existing.status in FINALIZED_ATTENDANCE_STATUSES:
                raise ConflictError("Today's attendance is already completed.")

        rec = existing or AttendanceRecord(
            employee_id=actor.employee_id,
            attendance_date=today,
            office_location=payload.office_location,
        )
        rec.check_in_at = now_utc
        rec.status = "Checked In"
        rec.total_minutes = 0
        saved = await self._repo.save_record(rec)
        await self._repo.add_audit(
            AttendanceAuditLog(
                attendance_record_id=saved.id,
                actor_employee_id=actor.employee_id,
                action="ATTENDANCE_CHECK_IN",
                new_state={"check_in_at": now_utc.isoformat(), "status": saved.status},
            )
        )
        return _to_record_out(saved)

    async def check_out(self, actor: AuthenticatedEmployeeContext) -> AttendanceRecordOut:
        now_utc = datetime.now(UTC)
        today = _office_today(now_utc)
        existing = await self._repo.get_by_employee_and_date(actor.employee_id, today)

        if existing is None or existing.status != "Checked In" or existing.check_in_at is None:
            raise ConflictError("Check-out requires an active check-in first.")
        if now_utc < existing.check_in_at:
            raise ConflictError("Check-out time cannot precede check-in time.")

        total_minutes = max(0, int((now_utc - existing.check_in_at).total_seconds() // 60))
        existing.check_out_at = now_utc
        existing.total_minutes = total_minutes
        existing.status = _classify_attendance_status(total_minutes)
        saved = await self._repo.save_record(existing)
        await self._repo.add_audit(
            AttendanceAuditLog(
                attendance_record_id=saved.id,
                actor_employee_id=actor.employee_id,
                action="ATTENDANCE_CHECK_OUT",
                new_state={
                    "check_out_at": now_utc.isoformat(),
                    "total_minutes": total_minutes,
                    "minimum_half_day_minutes": MINIMUM_HALF_DAY_MINUTES,
                    "minimum_shift_minutes": MINIMUM_SHIFT_MINUTES,
                    "status": saved.status,
                },
            )
        )
        return _to_record_out(saved)

    async def list_my_history(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[AttendanceRecordOut], int]:
        items, total = await self._repo.list_records(
            employee_id=actor.employee_id,
            manager_id_scope=None,
            attendance_date=None,
            status=None,
            page=page,
            page_size=page_size,
        )
        return [_to_record_out(r) for r in items], total

    async def get_my_summary(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        year: int,
        month: int,
    ) -> AttendanceSummaryOut:
        records = await self._repo.get_monthly_records(actor.employee_id, year, month)
        completed = sum(1 for r in records if r.status in ATTENDED_SUMMARY_STATUSES)
        total_minutes = sum(r.total_minutes for r in records)
        return AttendanceSummaryOut(
            year=year,
            month=month,
            days_recorded=len(records),
            completed_days=completed,
            total_minutes=total_minutes,
        )

    async def list_org_attendance(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        attendance_date: date | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AttendanceRecordOut], int]:
        manager_scope: uuid.UUID | None = None
        if actor.role_code == RoleCode.MANAGER:
            manager_scope = actor.employee_id
        elif actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Not authorized to view organization attendance.")

        items, total = await self._repo.list_records(
            employee_id=None,
            manager_id_scope=manager_scope,
            attendance_date=attendance_date,
            status=status,
            page=page,
            page_size=page_size,
        )
        return [_to_record_out(r) for r in items], total

    async def get_attendance_detail(
        self,
        actor: AuthenticatedEmployeeContext,
        attendance_id: uuid.UUID,
    ) -> AttendanceRecordOut:
        rec = await self._repo.get_by_id(attendance_id)
        if rec is None:
            raise NotFoundError("Attendance record not found.")

        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_self = rec.employee_id == actor.employee_id
        is_manager = (
            actor.role_code == RoleCode.MANAGER
            and rec.employee.reporting_manager_id == actor.employee_id
        )
        if not (is_admin or is_self or is_manager):
            raise ForbiddenError("Not authorized to view this attendance record.")
        return _to_record_out(rec)

    async def correct_attendance(
        self,
        actor: AuthenticatedEmployeeContext,
        attendance_id: uuid.UUID,
        payload: AttendanceCorrectionIn,
    ) -> AttendanceRecordOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can correct attendance.")

        rec = await self._repo.get_by_id(attendance_id)
        if rec is None:
            raise NotFoundError("Attendance record not found.")
        if rec.employee_id == actor.employee_id:
            raise ForbiddenError("You cannot administratively correct your own attendance.")

        prev_state = {
            "check_in_at": rec.check_in_at.isoformat() if rec.check_in_at else None,
            "check_out_at": rec.check_out_at.isoformat() if rec.check_out_at else None,
            "status": rec.status,
            "total_minutes": rec.total_minutes,
        }

        if payload.check_in_at is not None:
            rec.check_in_at = payload.check_in_at
        if payload.check_out_at is not None:
            rec.check_out_at = payload.check_out_at
        if rec.check_in_at and rec.check_out_at:
            if rec.check_out_at < rec.check_in_at:
                raise ConflictError("Check-out time cannot precede check-in time.")
            rec.total_minutes = int((rec.check_out_at - rec.check_in_at).total_seconds() // 60)
        if payload.status is not None:
            rec.status = payload.status

        saved = await self._repo.save_record(rec)
        await self._repo.add_audit(
            AttendanceAuditLog(
                attendance_record_id=saved.id,
                actor_employee_id=actor.employee_id,
                action="ATTENDANCE_ADMIN_CORRECTION",
                previous_state=prev_state,
                new_state={
                    "check_in_at": saved.check_in_at.isoformat() if saved.check_in_at else None,
                    "check_out_at": saved.check_out_at.isoformat() if saved.check_out_at else None,
                    "status": saved.status,
                    "reason": payload.reason,
                },
            )
        )
        return _to_record_out(saved)

    async def list_adjustments(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        status: str | None = None,
    ) -> list[AdjustmentOut]:
        employee_id_scope = (
            None
            if actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            else actor.employee_id
        )
        rows = await self._repo.list_adjustments(
            employee_id=employee_id_scope,
            status=status,
        )
        return [_to_adj_out(row) for row in rows]

    async def submit_adjustment(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: AdjustmentCreateIn,
    ) -> AdjustmentOut:
        if payload.requested_check_out <= payload.requested_check_in:
            raise ConflictError("Requested check-out must be after requested check-in.")
        dup = await self._repo.get_pending_adjustment_for_date(
            actor.employee_id, payload.attendance_date
        )
        if dup is not None:
            raise ConflictError("A pending adjustment request already exists for this date.")

        rec = await self._repo.get_by_employee_and_date(actor.employee_id, payload.attendance_date)
        adj = AttendanceAdjustmentRequest(
            attendance_record_id=rec.id if rec else None,
            employee_id=actor.employee_id,
            attendance_date=payload.attendance_date,
            original_summary=rec.status if rec else "No Record",
            requested_check_in=payload.requested_check_in,
            requested_check_out=payload.requested_check_out,
            reason=payload.reason,
            supporting_note=payload.supporting_note,
            status="Pending",
        )
        saved = await self._repo.save_adjustment(adj)
        if self._email_notifier is not None:
            await self._email_notifier.notify_audience(
                audience="HR",
                category="attendance",
                subject=f"Attendance Adjustment Submitted: {actor.full_name}",
                heading="Attendance Adjustment Pending Review",
                badge_label="Pending",
                summary=f"{actor.full_name} requested an adjustment for {saved.attendance_date}.",
                details=[
                    ("Employee", actor.full_name),
                    ("Date", saved.attendance_date.isoformat()),
                    (
                        "Requested",
                        f"{saved.requested_check_in} - {saved.requested_check_out}",
                    ),
                    ("Reason", saved.reason),
                ],
            )
        return _to_adj_out(saved)

    async def decide_adjustment(
        self,
        actor: AuthenticatedEmployeeContext,
        adjustment_id: uuid.UUID,
        *,
        approve: bool,
        payload: AdjustmentDecisionIn,
    ) -> AdjustmentOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can decide attendance adjustments.")

        adj = await self._repo.get_adjustment_by_id(adjustment_id)
        if adj is None:
            raise NotFoundError("Adjustment request not found.")
        if adj.employee_id == actor.employee_id:
            raise ForbiddenError("You cannot decide your own attendance adjustment.")
        if adj.status != "Pending":
            raise ConflictError("Adjustment request has already been decided.")

        adj.status = "Approved" if approve else "Rejected"
        adj.reviewed_by_employee_id = actor.employee_id
        adj.reviewed_at = datetime.now(UTC)
        adj.review_comment = payload.comment or ("Approved by HR" if approve else "Rejected by HR")

        prev_rec_state: dict | None = None
        new_rec_state: dict[str, object] = {
            "status": adj.status,
            "comment": adj.review_comment,
        }
        if approve:
            check_in_utc = datetime.combine(
                adj.attendance_date, adj.requested_check_in, tzinfo=OFFICE_TIMEZONE
            ).astimezone(UTC)
            check_out_utc = datetime.combine(
                adj.attendance_date, adj.requested_check_out, tzinfo=OFFICE_TIMEZONE
            ).astimezone(UTC)
            total_minutes = max(0, int((check_out_utc - check_in_utc).total_seconds() // 60))
            rec_status = _classify_attendance_status(total_minutes)
            existing_rec = await self._repo.get_by_employee_and_date(
                adj.employee_id, adj.attendance_date
            )
            if existing_rec is not None:
                prev_rec_state = {
                    "check_in_at": (
                        existing_rec.check_in_at.isoformat() if existing_rec.check_in_at else None
                    ),
                    "check_out_at": (
                        existing_rec.check_out_at.isoformat()
                        if existing_rec.check_out_at
                        else None
                    ),
                    "total_minutes": existing_rec.total_minutes,
                    "status": existing_rec.status,
                }
                rec = existing_rec
            else:
                office = getattr(adj.employee, "office_location", None) or "YUVEXA Bengaluru HQ"
                rec = AttendanceRecord(
                    employee_id=adj.employee_id,
                    attendance_date=adj.attendance_date,
                    office_location=office,
                )
            rec.check_in_at = check_in_utc
            rec.check_out_at = check_out_utc
            rec.total_minutes = total_minutes
            rec.status = rec_status
            saved_rec = await self._repo.save_record(rec)
            adj.attendance_record_id = saved_rec.id
            new_rec_state.update(
                {
                    "attendance_record_id": str(saved_rec.id),
                    "check_in_at": check_in_utc.isoformat(),
                    "check_out_at": check_out_utc.isoformat(),
                    "total_minutes": total_minutes,
                    "attendance_status": rec_status,
                }
            )

        saved = await self._repo.save_adjustment(adj)
        await self._repo.add_audit(
            AttendanceAuditLog(
                attendance_record_id=saved.attendance_record_id,
                adjustment_request_id=saved.id,
                actor_employee_id=actor.employee_id,
                action="ADJUSTMENT_APPROVED" if approve else "ADJUSTMENT_REJECTED",
                previous_state=prev_rec_state,
                new_state=new_rec_state,
            )
        )
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=saved.employee_id,
                category="attendance",
                subject=f"Attendance Adjustment {saved.status}",
                heading=f"Adjustment Request {saved.status}",
                badge_label=saved.status,
                summary=(
                    f"HR reviewed your attendance adjustment request for {saved.attendance_date}."
                ),
                details=[
                    ("Date", saved.attendance_date.isoformat()),
                    ("Reason", saved.reason),
                    ("HR Comment", saved.review_comment or "-"),
                ],
            )
        return _to_adj_out(saved)
