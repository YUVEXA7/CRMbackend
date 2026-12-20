import math
import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    require_authenticated_user,
    require_permissions,
    require_roles,
)
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.google_workspace import GoogleWorkspaceClient
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.authorization.permissions import PermissionCode, RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.leaves.repository import SQLAlchemyLeaveRepository
from app.modules.leaves.schemas import (
    BalanceInitIn,
    BalanceInitOut,
    HolidayCreateIn,
    HolidayOut,
    LeaveBalanceOut,
    LeaveCreateIn,
    LeaveDecisionIn,
    LeaveRequestOut,
    LeaveTypeOut,
)
from app.modules.leaves.service import LeaveService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/leaves", tags=["Leave"])


def get_leave_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> LeaveService:
    return LeaveService(
        SQLAlchemyLeaveRepository(db),
        google_workspace=GoogleWorkspaceClient(settings),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.get("/types", response_model=ApiResponse[list[LeaveTypeOut]])
async def list_types(
    _: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[LeaveTypeOut]]:
    return ok_response(await svc.list_types(), request_id=request_id_ctx.get())


@router.get("/holidays", response_model=ApiResponse[list[HolidayOut]])
async def list_holidays(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2020, le=2100),
    _: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[HolidayOut]]:
    return ok_response(await svc.list_holidays(year), request_id=request_id_ctx.get())


@router.post(
    "/holidays",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[HolidayOut],
)
async def create_holiday(
    payload: HolidayCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[HolidayOut]:
    return ok_response(
        await svc.create_holiday(actor, payload),
        request_id=request_id_ctx.get(),
    )


@router.delete("/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_holiday(
    holiday_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> None:
    await svc.delete_holiday(actor, holiday_id)


@router.post("/balances/initialize", response_model=ApiResponse[BalanceInitOut])
async def initialize_year_balances(
    payload: BalanceInitIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[BalanceInitOut]:
    return ok_response(
        await svc.initialize_year_balances(actor, payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/balances/me", response_model=ApiResponse[list[LeaveBalanceOut]])
async def get_my_balances(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2020, le=2100),
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.LEAVE_OWN)),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[LeaveBalanceOut]]:
    return ok_response(await svc.get_my_balances(actor, year), request_id=request_id_ctx.get())


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[LeaveRequestOut],
)
async def submit_leave(
    payload: LeaveCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.LEAVE_OWN)),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[LeaveRequestOut]:
    return ok_response(await svc.submit_request(actor, payload), request_id=request_id_ctx.get())


@router.get("/me", response_model=ApiResponse[list[LeaveRequestOut]])
async def list_my_leaves(
    stage: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.LEAVE_OWN)),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[LeaveRequestOut]]:
    items, total = await svc.list_my_requests(actor, stage=stage, page=page, page_size=page_size)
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


@router.get("/approvals/pending", response_model=ApiResponse[list[LeaveRequestOut]])
async def list_pending_approvals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[LeaveRequestOut]]:
    items, total = await svc.list_pending_approvals(actor, page=page, page_size=page_size)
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


@router.get("/team-calendar", response_model=ApiResponse[list[LeaveRequestOut]])
async def team_calendar(
    start_date: date,
    end_date: date,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[list[LeaveRequestOut]]:
    return ok_response(
        await svc.team_calendar(actor, start_date=start_date, end_date=end_date),
        request_id=request_id_ctx.get(),
    )


@router.get("/{leave_id}", response_model=ApiResponse[LeaveRequestOut])
async def get_leave_detail(
    leave_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.LEAVE_OWN)),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[LeaveRequestOut]:
    return ok_response(await svc.get_detail(actor, leave_id), request_id=request_id_ctx.get())


@router.post("/{leave_id}/manager-approval", response_model=ApiResponse[LeaveRequestOut])
async def manager_approval(
    leave_id: uuid.UUID,
    payload: LeaveDecisionIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.LEAVE_APPROVE_MANAGER)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[LeaveRequestOut]:
    return ok_response(
        await svc.manager_decision(actor, leave_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/{leave_id}/hr-approval", response_model=ApiResponse[LeaveRequestOut])
async def hr_approval(
    leave_id: uuid.UUID,
    payload: LeaveDecisionIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.LEAVE_APPROVE_HR)
    ),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[LeaveRequestOut]:
    return ok_response(
        await svc.hr_decision(actor, leave_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/{leave_id}/cancel", response_model=ApiResponse[LeaveRequestOut])
async def cancel_leave(
    leave_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.LEAVE_OWN)),
    svc: LeaveService = Depends(get_leave_service),
) -> ApiResponse[LeaveRequestOut]:
    return ok_response(await svc.cancel_request(actor, leave_id), request_id=request_id_ctx.get())
