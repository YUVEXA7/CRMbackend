from datetime import UTC, datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationMeta(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class ResponseMeta(BaseModel):
    request_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    pagination: PaginationMeta | None = None


class ErrorDetail(BaseModel):
    field: str
    reason: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ApiResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    meta: ResponseMeta = Field(default_factory=ResponseMeta)
    error: ErrorInfo | None = None


def ok_response(
    data: T,
    *,
    request_id: str | None = None,
    pagination: PaginationMeta | None = None,
) -> ApiResponse[T]:
    return ApiResponse[T](
        success=True,
        data=data,
        meta=ResponseMeta(request_id=request_id, pagination=pagination),
        error=None,
    )
