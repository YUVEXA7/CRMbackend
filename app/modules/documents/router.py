import math
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_permissions
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.google_workspace import GoogleWorkspaceClient
from app.integrations.resend_email import ResendEmailClient
from app.integrations.supabase_storage import SupabaseStorageClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.documents.repository import SQLAlchemyDocumentRepository
from app.modules.documents.schemas import DocumentOut, DocumentUpdateIn, SignedDownloadOut
from app.modules.documents.service import DocumentService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_document_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> DocumentService:
    return DocumentService(
        SQLAlchemyDocumentRepository(db),
        SupabaseStorageClient(settings),
        google_workspace=GoogleWorkspaceClient(settings),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.post(
    "/upload", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[DocumentOut]
)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=2, max_length=180),
    category: str = Form(default="Personal Documents"),
    description: str = Form(default=""),
    access_level: str = Form(default="Employee"),
    owner_employee_id: uuid.UUID | None = Form(default=None),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_UPLOAD_PERSONAL)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[DocumentOut]:
    content = await file.read()
    doc = await svc.upload_document(
        actor,
        title=title,
        category=category,
        description=description,
        file_name=file.filename or "upload.pdf",
        mime_type=file.content_type or "application/octet-stream",
        content=content,
        owner_employee_id=owner_employee_id,
        access_level=access_level,
    )
    return ok_response(doc, request_id=request_id_ctx.get())


@router.get("", response_model=ApiResponse[list[DocumentOut]])
async def list_documents(
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_READ_AUTHORIZED)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[list[DocumentOut]]:
    items, total = await svc.list_documents(
        actor,
        only_mine=False,
        category=category,
        status=status_filter,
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


@router.get("/me", response_model=ApiResponse[list[DocumentOut]])
async def list_my_documents(
    category: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_READ_AUTHORIZED)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[list[DocumentOut]]:
    items, total = await svc.list_documents(
        actor, only_mine=True, category=category, status="Active", page=page, page_size=page_size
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


@router.get("/{document_id}", response_model=ApiResponse[DocumentOut])
async def get_document(
    document_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_READ_AUTHORIZED)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[DocumentOut]:
    return ok_response(await svc.get_document(actor, document_id), request_id=request_id_ctx.get())


@router.get("/{document_id}/download", response_model=ApiResponse[SignedDownloadOut])
async def download_document(
    document_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_READ_AUTHORIZED)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[SignedDownloadOut]:
    return ok_response(
        await svc.get_signed_download(actor, document_id),
        request_id=request_id_ctx.get(),
    )


@router.patch("/{document_id}", response_model=ApiResponse[DocumentOut])
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_MANAGE_ALL)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[DocumentOut]:
    return ok_response(
        await svc.update_document(actor, document_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.delete("/{document_id}", response_model=ApiResponse[DocumentOut])
async def archive_document(
    document_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.DOCUMENTS_READ_AUTHORIZED)
    ),
    svc: DocumentService = Depends(get_document_service),
) -> ApiResponse[DocumentOut]:
    return ok_response(
        await svc.archive_document(actor, document_id),
        request_id=request_id_ctx.get(),
    )
