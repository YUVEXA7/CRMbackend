import math
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_permissions
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.notifications.repository import SQLAlchemyNotificationRepository
from app.modules.notifications.schemas import (
    NotificationOut,
    NotificationPreferencesSchema,
    ReadAllOut,
    UnreadCountOut,
)
from app.modules.notifications.service import NotificationService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def get_notification_service(db: AsyncSession = Depends(get_db_session)) -> NotificationService:
    return NotificationService(SQLAlchemyNotificationRepository(db))


@router.get("", response_model=ApiResponse[list[NotificationOut]])
async def list_notifications(
    unread_only: bool = False,
    notif_type: str | None = Query(default=None, alias="type"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[list[NotificationOut]]:
    items, total = await svc.list_notifications(
        actor,
        unread_only=unread_only,
        notif_type=notif_type,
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


@router.get("/unread-count", response_model=ApiResponse[UnreadCountOut])
async def unread_count(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[UnreadCountOut]:
    return ok_response(await svc.unread_count(actor), request_id=request_id_ctx.get())


@router.patch("/{notification_id}/read", response_model=ApiResponse[NotificationOut])
async def mark_read(
    notification_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[NotificationOut]:
    return ok_response(
        await svc.mark_read(actor, notification_id),
        request_id=request_id_ctx.get(),
    )


@router.post("/read-all", response_model=ApiResponse[ReadAllOut])
async def mark_all_read(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[ReadAllOut]:
    return ok_response(await svc.mark_all_read(actor), request_id=request_id_ctx.get())


@router.delete("/{notification_id}", response_model=ApiResponse[NotificationOut])
async def dismiss_notification(
    notification_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[NotificationOut]:
    return ok_response(
        await svc.dismiss(actor, notification_id),
        request_id=request_id_ctx.get(),
    )


@router.get("/preferences", response_model=ApiResponse[NotificationPreferencesSchema])
async def get_preferences(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[NotificationPreferencesSchema]:
    return ok_response(await svc.get_preferences(actor), request_id=request_id_ctx.get())


@router.put("/preferences", response_model=ApiResponse[NotificationPreferencesSchema])
async def update_preferences(
    payload: NotificationPreferencesSchema,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.NOTIFICATIONS_OWN)
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> ApiResponse[NotificationPreferencesSchema]:
    return ok_response(
        await svc.update_preferences(actor, payload),
        request_id=request_id_ctx.get(),
    )
