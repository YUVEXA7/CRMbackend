import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from uvicorn.logging import DefaultFormatter

request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
actor_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("actor_id", default=None)


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON without leaking secrets."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get(),
            "actor_id": actor_id_ctx.get(),
        }
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            payload.update(record.extra_fields)
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO", log_format: str = "uvicorn") -> None:
    level = log_level.upper()
    root = logging.getLogger()
    root.setLevel(level)

    handler = logging.StreamHandler(sys.stdout)
    if log_format.lower() == "json":
        handler.setFormatter(StructuredJsonFormatter())
    else:
        handler.setFormatter(DefaultFormatter(fmt="%(levelprefix)s %(message)s", use_colors=False))

    root.handlers.clear()
    root.addHandler(handler)

    # Keep Uvicorn access logs enabled at the configured log level so every
    # request prints standard `INFO: <ip>:<port> - "METHOD /path HTTP/1.1" 200 OK`.
    logging.getLogger("uvicorn.access").setLevel(level)
    logging.getLogger("uvicorn.error").setLevel(level)

    for noisy in ("sqlalchemy.engine", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
