import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_permissions, require_roles
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.authorization.permissions import PermissionCode, RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.tasks.repository import SQLAlchemyTaskRepository
from app.modules.tasks.schemas import (
    TaskCommentIn,
    TaskCreateIn,
    TaskOut,
    TaskStatusIn,
    TaskUpdateIn,
)
from app.modules.tasks.service import TaskService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def get_task_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> TaskService:
    return TaskService(
        SQLAlchemyTaskRepository(db),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[TaskOut])
async def create_task(
    payload: TaskCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(require_permissions(PermissionCode.TASKS_MANAGE)),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[TaskOut]:
    return ok_response(await svc.create_task(actor, payload), request_id=request_id_ctx.get())


@router.get("", response_model=ApiResponse[list[TaskOut]])
async def list_tasks(
    project_id: uuid.UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    assignee_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[list[TaskOut]]:
    items, total = await svc.list_tasks(
        actor,
        scope="all",
        project_id=project_id,
        status=status_filter,
        priority=priority,
        assignee_id=assignee_id,
        search=search,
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


@router.get("/me", response_model=ApiResponse[list[TaskOut]])
async def list_my_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[list[TaskOut]]:
    items, total = await svc.list_tasks(
        actor,
        scope="me",
        project_id=None,
        status=status_filter,
        priority=priority,
        assignee_id=None,
        search=None,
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


@router.get("/team", response_model=ApiResponse[list[TaskOut]])
async def list_team_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[list[TaskOut]]:
    items, total = await svc.list_tasks(
        actor,
        scope="team",
        project_id=None,
        status=status_filter,
        priority=priority,
        assignee_id=None,
        search=None,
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


@router.get("/{task_id}", response_model=ApiResponse[TaskOut])
async def get_task(
    task_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[TaskOut]:
    return ok_response(await svc.get_task(actor, task_id), request_id=request_id_ctx.get())


@router.patch("/{task_id}", response_model=ApiResponse[TaskOut])
async def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[TaskOut]:
    return ok_response(
        await svc.update_task(actor, task_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.patch("/{task_id}/status", response_model=ApiResponse[TaskOut])
async def update_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[TaskOut]:
    return ok_response(
        await svc.update_status(actor, task_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/{task_id}/comments", response_model=ApiResponse[TaskOut])
async def add_task_comment(
    task_id: uuid.UUID,
    payload: TaskCommentIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.TASKS_PARTICIPATE)
    ),
    svc: TaskService = Depends(get_task_service),
) -> ApiResponse[TaskOut]:
    return ok_response(
        await svc.add_comment(actor, task_id, payload),
        request_id=request_id_ctx.get(),
    )
