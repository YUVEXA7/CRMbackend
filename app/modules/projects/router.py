import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_permissions
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.projects.repository import SQLAlchemyProjectRepository
from app.modules.projects.schemas import (
    ProjectCreateIn,
    ProjectMemberAddIn,
    ProjectOut,
    ProjectUpdateIn,
)
from app.modules.projects.service import ProjectService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/projects", tags=["Projects"])


def get_project_service(db: AsyncSession = Depends(get_db_session)) -> ProjectService:
    return ProjectService(SQLAlchemyProjectRepository(db))


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[ProjectOut])
async def create_project(
    payload: ProjectCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_MANAGE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[ProjectOut]:
    return ok_response(await svc.create_project(actor, payload), request_id=request_id_ctx.get())


@router.get("", response_model=ApiResponse[list[ProjectOut]])
async def list_projects(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_PARTICIPATE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[list[ProjectOut]]:
    items, total = await svc.list_projects(
        actor, only_mine=False, status=status_filter, page=page, page_size=page_size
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


@router.get("/me", response_model=ApiResponse[list[ProjectOut]])
async def list_my_projects(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_PARTICIPATE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[list[ProjectOut]]:
    items, total = await svc.list_projects(
        actor, only_mine=True, status=status_filter, page=page, page_size=page_size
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


@router.get("/{project_id}", response_model=ApiResponse[ProjectOut])
async def get_project(
    project_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_PARTICIPATE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[ProjectOut]:
    return ok_response(await svc.get_project(actor, project_id), request_id=request_id_ctx.get())


@router.patch("/{project_id}", response_model=ApiResponse[ProjectOut])
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_PARTICIPATE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[ProjectOut]:
    return ok_response(
        await svc.update_project(actor, project_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/{project_id}/members", response_model=ApiResponse[ProjectOut])
async def add_project_member(
    project_id: uuid.UUID,
    payload: ProjectMemberAddIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_MANAGE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[ProjectOut]:
    return ok_response(
        await svc.add_member(actor, project_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.delete("/{project_id}/members/{employee_id}", response_model=ApiResponse[ProjectOut])
async def remove_project_member(
    project_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROJECTS_MANAGE)
    ),
    svc: ProjectService = Depends(get_project_service),
) -> ApiResponse[ProjectOut]:
    return ok_response(
        await svc.remove_member(actor, project_id, employee_id),
        request_id=request_id_ctx.get(),
    )
