import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_permissions
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.performance.repository import SQLAlchemyPerformanceRepository
from app.modules.performance.schemas import (
    CycleCreateIn,
    CycleOut,
    GoalCreateIn,
    GoalOut,
    GoalProgressIn,
    ReviewCompleteIn,
    ReviewCreateIn,
    ReviewOut,
    ReviewSelfDraftIn,
    ReviewSubmitIn,
)
from app.modules.performance.service import PerformanceService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/performance", tags=["Performance"])


def get_performance_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> PerformanceService:
    return PerformanceService(
        SQLAlchemyPerformanceRepository(db),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.get("/cycles", response_model=ApiResponse[list[CycleOut]])
async def list_cycles(
    _: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.PERFORMANCE_OWN)),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[list[CycleOut]]:
    return ok_response(await svc.list_cycles(), request_id=request_id_ctx.get())


@router.post("/cycles", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[CycleOut])
async def create_cycle(
    payload: CycleCreateIn,
    _: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_MANAGE_CYCLES)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[CycleOut]:
    return ok_response(await svc.create_cycle(payload), request_id=request_id_ctx.get())


@router.get("/goals", response_model=ApiResponse[list[GoalOut]])
async def list_goals(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[list[GoalOut]]:
    return ok_response(await svc.list_goals(actor), request_id=request_id_ctx.get())


@router.post("/goals", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[GoalOut])
async def create_goal(
    payload: GoalCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[GoalOut]:
    return ok_response(await svc.create_goal(actor, payload), request_id=request_id_ctx.get())


@router.patch("/goals/{goal_id}/progress", response_model=ApiResponse[GoalOut])
async def update_goal_progress(
    goal_id: uuid.UUID,
    payload: GoalProgressIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[GoalOut]:
    return ok_response(
        await svc.update_goal_progress(actor, goal_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/reviews", response_model=ApiResponse[list[ReviewOut]])
async def list_reviews(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[list[ReviewOut]]:
    items, total = await svc.list_reviews(actor, only_mine=False, page=page, page_size=page_size)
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


@router.get("/me", response_model=ApiResponse[list[ReviewOut]])
async def list_my_reviews(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[list[ReviewOut]]:
    items, total = await svc.list_reviews(actor, only_mine=True, page=page, page_size=page_size)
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


@router.post("/reviews", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[ReviewOut])
async def create_review(
    payload: ReviewCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_MANAGE_CYCLES)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[ReviewOut]:
    return ok_response(await svc.create_review(actor, payload), request_id=request_id_ctx.get())


@router.get("/reviews/{review_id}", response_model=ApiResponse[ReviewOut])
async def get_review(
    review_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[ReviewOut]:
    return ok_response(await svc.get_review(actor, review_id), request_id=request_id_ctx.get())


@router.patch("/reviews/{review_id}", response_model=ApiResponse[ReviewOut])
async def save_self_draft(
    review_id: uuid.UUID,
    payload: ReviewSelfDraftIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[ReviewOut]:
    return ok_response(
        await svc.save_self_draft(actor, review_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/reviews/{review_id}/submit", response_model=ApiResponse[ReviewOut])
async def submit_review(
    review_id: uuid.UUID,
    payload: ReviewSubmitIn = ReviewSubmitIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_OWN)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[ReviewOut]:
    return ok_response(
        await svc.submit_stage(actor, review_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/reviews/{review_id}/complete", response_model=ApiResponse[ReviewOut])
async def complete_review(
    review_id: uuid.UUID,
    payload: ReviewCompleteIn = ReviewCompleteIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PERFORMANCE_MANAGE_CYCLES)
    ),
    svc: PerformanceService = Depends(get_performance_service),
) -> ApiResponse[ReviewOut]:
    return ok_response(
        await svc.complete_hr_review(actor, review_id, payload),
        request_id=request_id_ctx.get(),
    )
