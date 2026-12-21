import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1.endpoints.health import router as health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import actor_id_ctx, configure_logging, request_id_ctx
from app.db.session import dispose_engine

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    logger.info(
        "Starting YUVEXA backend",
        extra={
            "extra_fields": {
                "environment": settings.APP_ENV,
                "version": settings.APP_VERSION,
            }
        },
    )
    yield
    await dispose_engine()
    logger.info("YUVEXA backend shutdown complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.LOG_LEVEL, cfg.LOG_FORMAT)

    app = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        description="FastAPI backend foundation for the YUVEXA internal Employee App.",
        docs_url="/docs" if cfg.APP_ENV != "production" else None,
        redoc_url="/redoc" if cfg.APP_ENV != "production" else None,
        lifespan=lifespan,
    )
    app.state.settings = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_correlation_middleware(
        request: Request,
        call_next,
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        req_token = request_id_ctx.set(req_id)
        actor_token = actor_id_ctx.set(None)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            log_fn = logger.info if cfg.LOG_FORMAT == "json" else logger.debug
            log_fn(
                "%s %s -> %s (%.2fms)",
                request.method,
                request.url.path,
                status_code,
                duration_ms,
                extra={
                    "extra_fields": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            actor_id_ctx.reset(actor_token)
            request_id_ctx.reset(req_token)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)

    # Expose liveness & readiness at root (/health/live, /health/ready) for Railway
    app.include_router(health_router)
    app.include_router(api_v1_router, prefix=cfg.API_V1_PREFIX)

    logo_path = Path(__file__).resolve().parent / "static" / "yuvexa-logo.png"

    @app.get("/static/yuvexa-logo.png", include_in_schema=False)
    async def brand_logo() -> FileResponse:
        return FileResponse(
            logo_path,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    return app


app = create_app()
