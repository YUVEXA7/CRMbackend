from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_roles
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.google_workspace import GoogleWorkspaceClient
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.integrations.repository import SQLAlchemyWorkspaceSyncRepository
from app.modules.integrations.schemas import (
    CalendarSyncResultOut,
    DirectorySyncResultOut,
    DriveFileOut,
    WorkspaceStatusOut,
)
from app.modules.integrations.service import WorkspaceIntegrationService
from app.schemas.common import ApiResponse, ok_response

router = APIRouter(prefix="/integrations/google-workspace", tags=["Google Workspace"])


def get_workspace_integration_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> WorkspaceIntegrationService:
    return WorkspaceIntegrationService(
        SQLAlchemyWorkspaceSyncRepository(db),
        GoogleWorkspaceClient(settings),
        settings,
    )


@router.get("/status", response_model=ApiResponse[WorkspaceStatusOut])
async def get_google_workspace_status(
    _: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: WorkspaceIntegrationService = Depends(get_workspace_integration_service),
) -> ApiResponse[WorkspaceStatusOut]:
    return ok_response(svc.get_status(), request_id=request_id_ctx.get())


@router.post("/directory/sync", response_model=ApiResponse[DirectorySyncResultOut])
async def sync_google_workspace_directory(
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: WorkspaceIntegrationService = Depends(get_workspace_integration_service),
) -> ApiResponse[DirectorySyncResultOut]:
    return ok_response(await svc.sync_directory(actor), request_id=request_id_ctx.get())


@router.post("/calendar/sync", response_model=ApiResponse[CalendarSyncResultOut])
async def sync_google_workspace_calendar(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2020, le=2100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: WorkspaceIntegrationService = Depends(get_workspace_integration_service),
) -> ApiResponse[CalendarSyncResultOut]:
    return ok_response(await svc.sync_calendar(actor, year=year), request_id=request_id_ctx.get())


@router.get("/drive/files", response_model=ApiResponse[list[DriveFileOut]])
async def list_google_drive_files(
    limit: int = Query(default=25, ge=1, le=100),
    _: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: WorkspaceIntegrationService = Depends(get_workspace_integration_service),
) -> ApiResponse[list[DriveFileOut]]:
    return ok_response(await svc.list_drive_files(limit=limit), request_id=request_id_ctx.get())
