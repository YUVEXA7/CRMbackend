import math
import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_permissions, require_roles
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.attendance.repository import SQLAlchemyAttendanceRepository
from app.modules.attendance.schemas import (
    AdjustmentCreateIn,
    AdjustmentDecisionIn,
    AdjustmentOut,
    AttendanceCheckInIn,
    AttendanceCorrectionIn,
    AttendanceRecordOut,
    AttendanceSummaryOut,
)
from app.modules.attendance.service import AttendanceService
from app.modules.authorization.permissions import PermissionCode, RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/attendance", tags=["Attendance"])


def get_attendance_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AttendanceService:
    return AttendanceService(
        SQLAlchemyAttendanceRepository(db),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.post("/check-in", response_model=ApiResponse[AttendanceRecordOut])
async def check_in(
    payload: AttendanceCheckInIn = AttendanceCheckInIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceRecordOut]:
    return ok_response(await svc.check_in(actor, payload), request_id=request_id_ctx.get())


@router.post("/check-out", response_model=ApiResponse[AttendanceRecordOut])
async def check_out(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceRecordOut]:
    return ok_response(await svc.check_out(actor), request_id=request_id_ctx.get())


@router.get("/me/today", response_model=ApiResponse[AttendanceRecordOut | None])
async def get_today(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceRecordOut | None]:
    return ok_response(await svc.get_today(actor), request_id=request_id_ctx.get())


@router.get("/me", response_model=ApiResponse[list[AttendanceRecordOut]])
async def list_my_attendance(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[list[AttendanceRecordOut]]:
    items, total = await svc.list_my_history(actor, page=page, page_size=page_size)
    return ok_response(
        items,
        request_id=request_id_ctx.get(),
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=math.ceil(total / page_size) if total > 0 else 0,
        ),
    )


@router.get("/me/summary", response_model=ApiResponse[AttendanceSummaryOut])
async def get_my_summary(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2020, le=2100),
    month: int = Query(default_factory=lambda: datetime.now(UTC).month, ge=1, le=12),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceSummaryOut]:
    return ok_response(
        await svc.get_my_summary(actor, year=year, month=month),
        request_id=request_id_ctx.get(),
    )


@router.get("", response_model=ApiResponse[list[AttendanceRecordOut]])
async def list_organization_attendance(
    attendance_date: date | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[list[AttendanceRecordOut]]:
    items, total = await svc.list_org_attendance(
        actor,
        attendance_date=attendance_date,
        status=status_filter,
        page=page,
        page_size=page_size,
    )
    return ok_response(
        items,
        request_id=request_id_ctx.get(),
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=math.ceil(total / page_size) if total > 0 else 0,
        ),
    )


@router.get("/adjustments", response_model=ApiResponse[list[AdjustmentOut]])
async def list_adjustments(
    status_filter: str | None = Query(default=None, alias="status"),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[list[AdjustmentOut]]:
    return ok_response(
        await svc.list_adjustments(actor, status=status_filter),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/adjustments",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[AdjustmentOut],
)
async def submit_adjustment(
    payload: AdjustmentCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AdjustmentOut]:
    return ok_response(
        await svc.submit_adjustment(actor, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/adjustments/{adjustment_id}/approve", response_model=ApiResponse[AdjustmentOut])
async def approve_adjustment(
    adjustment_id: uuid.UUID,
    payload: AdjustmentDecisionIn = AdjustmentDecisionIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_ADJUST_APPROVE)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AdjustmentOut]:
    return ok_response(
        await svc.decide_adjustment(actor, adjustment_id, approve=True, payload=payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/adjustments/{adjustment_id}/reject", response_model=ApiResponse[AdjustmentOut])
async def reject_adjustment(
    adjustment_id: uuid.UUID,
    payload: AdjustmentDecisionIn = AdjustmentDecisionIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_ADJUST_APPROVE)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AdjustmentOut]:
    return ok_response(
        await svc.decide_adjustment(actor, adjustment_id, approve=False, payload=payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/{attendance_id}", response_model=ApiResponse[AttendanceRecordOut])
async def get_attendance_detail(
    attendance_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_OWN)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceRecordOut]:
    return ok_response(
        await svc.get_attendance_detail(actor, attendance_id),
        request_id=request_id_ctx.get(),
    )


@router.patch("/{attendance_id}", response_model=ApiResponse[AttendanceRecordOut])
async def correct_attendance(
    attendance_id: uuid.UUID,
    payload: AttendanceCorrectionIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ATTENDANCE_ADJUST_APPROVE)
    ),
    svc: AttendanceService = Depends(get_attendance_service),
) -> ApiResponse[AttendanceRecordOut]:
    return ok_response(
        await svc.correct_attendance(actor, attendance_id, payload),
        request_id=request_id_ctx.get(),
    )
