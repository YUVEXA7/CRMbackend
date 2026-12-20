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
from app.modules.announcements.repository import SQLAlchemyAnnouncementRepository
from app.modules.announcements.schemas import (
    AnnouncementCreateIn,
    AnnouncementOut,
    AnnouncementUpdateIn,
)
from app.modules.announcements.service import AnnouncementService
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/announcements", tags=["Announcements"])


def get_announcement_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AnnouncementService:
    return AnnouncementService(
        SQLAlchemyAnnouncementRepository(db),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[AnnouncementOut])
async def create_announcement(
    payload: AnnouncementCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_MANAGE)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(await svc.create(actor, payload), request_id=request_id_ctx.get())


@router.get("", response_model=ApiResponse[list[AnnouncementOut]])
async def list_announcements(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_READ)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[list[AnnouncementOut]]:
    items, total = await svc.list_announcements(
        actor, status=status_filter, page=page, page_size=page_size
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


@router.get("/me", response_model=ApiResponse[list[AnnouncementOut]])
async def list_my_announcements(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_READ)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[list[AnnouncementOut]]:
    items, total = await svc.list_announcements(
        actor, status="Published", page=page, page_size=page_size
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


@router.get("/{announcement_id}", response_model=ApiResponse[AnnouncementOut])
async def get_announcement(
    announcement_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_READ)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(
        await svc.get_detail(actor, announcement_id),
        request_id=request_id_ctx.get(),
    )


@router.patch("/{announcement_id}", response_model=ApiResponse[AnnouncementOut])
async def update_announcement(
    announcement_id: uuid.UUID,
    payload: AnnouncementUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_MANAGE)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(
        await svc.update(actor, announcement_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/{announcement_id}/publish", response_model=ApiResponse[AnnouncementOut])
async def publish_announcement(
    announcement_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_MANAGE)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(await svc.publish(actor, announcement_id), request_id=request_id_ctx.get())


@router.post("/{announcement_id}/archive", response_model=ApiResponse[AnnouncementOut])
async def archive_announcement(
    announcement_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_MANAGE)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(await svc.archive(actor, announcement_id), request_id=request_id_ctx.get())


@router.post("/{announcement_id}/read", response_model=ApiResponse[AnnouncementOut])
async def acknowledge_announcement(
    announcement_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.ANNOUNCEMENTS_READ)
    ),
    svc: AnnouncementService = Depends(get_announcement_service),
) -> ApiResponse[AnnouncementOut]:
    return ok_response(
        await svc.acknowledge(actor, announcement_id),
        request_id=request_id_ctx.get(),
    )
