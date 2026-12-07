import asyncio
import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.schemas.common import ApiResponse, ErrorInfo, ResponseMeta, ok_response
from app.schemas.health import LiveStatus, ReadyStatus

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health/live",
    response_model=ApiResponse[LiveStatus],
    summary="Liveness probe (no database dependency)",
)
async def health_live(
    settings: Settings = Depends(get_app_settings),
) -> ApiResponse[LiveStatus]:
    return ok_response(
        LiveStatus(
            status="alive",
            service=settings.APP_NAME,
            version=settings.APP_VERSION,
            environment=settings.APP_ENV,
        ),
        request_id=request_id_ctx.get(),
    )


@router.get(
    "/health/ready",
    response_model=ApiResponse[ReadyStatus],
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ApiResponse[ReadyStatus]}},
    summary="Readiness probe (verifies PostgreSQL connectivity)",
)
async def health_ready(
    db: AsyncSession = Depends(get_db_session),
) -> ApiResponse[ReadyStatus] | JSONResponse:
    try:
        await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=8.0)
        return ok_response(
            ReadyStatus(status="ready", database="connected"),
            request_id=request_id_ctx.get(),
        )
    except Exception as exc:
        logger.warning(
            "Readiness check failed: database unavailable (%s)",
            type(exc).__name__,
        )
        payload = ApiResponse[ReadyStatus](
            success=False,
            data=ReadyStatus(status="unavailable", database="disconnected"),
            meta=ResponseMeta(request_id=request_id_ctx.get()),
            error=ErrorInfo(
                code="SERVICE_UNAVAILABLE",
                message="Database dependency is currently unavailable.",
            ),
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
