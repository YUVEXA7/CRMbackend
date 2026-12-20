import logging
import uuid
from pathlib import PurePosixPath

from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.integrations.google_workspace import GoogleWorkspaceProtocol
from app.integrations.supabase_storage import StorageClient
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.advanced import DocumentItemRecord
from app.models.business import AuditLog
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.documents.repository import DocumentRepository
from app.modules.documents.schemas import DocumentOut, DocumentUpdateIn, SignedDownloadOut

ALLOWED_MIME_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg"})
ALLOWED_EXTENSIONS = frozenset({".pdf", ".png", ".jpg", ".jpeg"})
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
PRIVATE_BUCKET = "yuvexa-private-docs"
SIGNED_URL_EXPIRY_SECONDS = 60


def _to_out(d: DocumentItemRecord) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        title=d.title,
        category=d.category,
        description=d.description,
        file_name=d.file_name,
        mime_type=d.mime_type,
        file_size_bytes=d.file_size_bytes,
        uploaded_by_employee_id=d.uploaded_by_employee_id,
        owner_employee_id=d.owner_employee_id,
        access_level=d.access_level,
        verification_status=d.verification_status,
        expiry_date=d.expiry_date,
        status=d.status,
        created_at=d.created_at,
    )


def _safe_extension(filename: str) -> str:
    if ".." in filename or "/" in filename or "\\" in filename:
        raise AppError(
            code="INVALID_FILENAME",
            message="Filename contains unsafe path characters.",
            status_code=422,
        )
    ext = PurePosixPath(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise AppError(
            code="INVALID_FILE_TYPE",
            message="Unsupported file extension. Allowed: .pdf, .png, .jpg, .jpeg.",
            status_code=422,
        )
    return ext


class DocumentService:
    def __init__(
        self,
        repo: DocumentRepository,
        storage: StorageClient,
        *,
        google_workspace: GoogleWorkspaceProtocol | None = None,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._storage = storage
        self._google_workspace = google_workspace
        self._email_notifier = email_notifier
        self._logger = logging.getLogger(__name__)

    def _can_view(self, actor: AuthenticatedEmployeeContext, doc: DocumentItemRecord) -> bool:
        if actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            return True
        if doc.owner_employee_id == actor.employee_id:
            return True
        if doc.owner_employee_id is None and doc.access_level in ("Employee", "Everyone"):
            return True
        return (
            actor.role_code == RoleCode.MANAGER
            and doc.owner_employee_id is None
            and doc.access_level == "Manager"
        )

    async def upload_document(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        title: str,
        category: str,
        description: str,
        file_name: str,
        mime_type: str,
        content: bytes,
        owner_employee_id: uuid.UUID | None,
        access_level: str,
    ) -> DocumentOut:
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        if not is_admin:
            if category != "Personal Documents" or access_level != "Employee":
                raise ForbiddenError(
                    "Employees may only upload Personal Documents with Employee access level."
                )
            target_owner: uuid.UUID | None = actor.employee_id
        else:
            target_owner = owner_employee_id

        if mime_type not in ALLOWED_MIME_TYPES:
            raise AppError(
                code="INVALID_MIME_TYPE",
                message="Unsupported MIME type.",
                status_code=422,
            )
        ext = _safe_extension(file_name)
        if len(content) == 0 or len(content) > MAX_UPLOAD_BYTES:
            raise AppError(
                code="INVALID_FILE_SIZE",
                message="File size must be between 1 byte and 10 MB.",
                status_code=422,
            )

        owner_segment = str(target_owner) if target_owner else "org"
        object_path = f"{owner_segment}/{uuid.uuid4()}{ext}"

        await self._storage.upload_object(
            bucket=PRIVATE_BUCKET,
            object_path=object_path,
            content=content,
            content_type=mime_type,
        )
        try:
            doc = await self._repo.create(
                DocumentItemRecord(
                    title=title.strip(),
                    category=category,
                    description=description.strip(),
                    file_name=PurePosixPath(file_name).name,
                    mime_type=mime_type,
                    file_size_bytes=len(content),
                    storage_bucket=PRIVATE_BUCKET,
                    storage_object_path=object_path,
                    uploaded_by_employee_id=actor.employee_id,
                    owner_employee_id=target_owner,
                    access_level=access_level,
                    verification_status="Pending",
                    status="Active",
                )
            )
            await self._repo.add_audit_log(
                AuditLog(
                    actor_employee_id=actor.employee_id,
                    action="DOCUMENT_UPLOADED",
                    entity_type="document",
                    entity_id=doc.id,
                    metadata_json={"category": category, "access_level": access_level},
                )
            )
        except Exception:
            await self._storage.delete_object(bucket=PRIVATE_BUCKET, object_path=object_path)
            raise

        if self._google_workspace and self._google_workspace.is_drive_configured:
            try:
                drive_file = await self._google_workspace.upload_document(
                    file_name=PurePosixPath(file_name).name,
                    mime_type=mime_type,
                    content=content,
                    description=f"{title.strip()} ({category}) • Uploaded by {actor.full_name}",
                )
                await self._repo.add_audit_log(
                    AuditLog(
                        actor_employee_id=actor.employee_id,
                        action="DOCUMENT_MIRRORED_TO_DRIVE",
                        entity_type="document",
                        entity_id=doc.id,
                        metadata_json={
                            "drive_file_id": drive_file.id,
                            "web_view_link": drive_file.web_view_link,
                        },
                    )
                )
            except Exception as exc:  # pragma: no cover - non-blocking Workspace hook
                self._logger.warning(
                    "Google Drive mirror failed for document %s (%s)",
                    doc.id,
                    type(exc).__name__,
                )
        if (
            self._email_notifier is not None
            and target_owner is not None
            and target_owner != actor.employee_id
        ):
            await self._email_notifier.notify_employee(
                employee_id=target_owner,
                category="document",
                subject=f"New Document Shared: {doc.title}",
                heading="New Document Available",
                badge_label=doc.category,
                summary=(
                    f"HR ({actor.full_name}) uploaded a document to your YUVEXA profile."
                ),
                details=[
                    ("Document", doc.title),
                    ("Category", doc.category),
                    ("File", doc.file_name),
                ],
                action_hint="Open Documents in YUVEXA CRM to view or download this file.",
            )
        return _to_out(doc)

    async def list_documents(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        only_mine: bool,
        category: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[DocumentOut], int]:
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        owner_filter: uuid.UUID | None = None
        allowed_levels: list[str] | None = None

        if only_mine:
            owner_filter = actor.employee_id
            allowed_levels = []
        elif not is_admin:
            owner_filter = actor.employee_id
            allowed_levels = (
                ["Employee", "Everyone", "Manager"]
                if actor.role_code == RoleCode.MANAGER
                else ["Employee", "Everyone"]
            )

        items, total = await self._repo.list_documents(
            owner_employee_id=owner_filter,
            allowed_access_levels=allowed_levels,
            category=category,
            status=status,
            page=page,
            page_size=page_size,
        )
        return [_to_out(d) for d in items], total

    async def get_document(
        self, actor: AuthenticatedEmployeeContext, document_id: uuid.UUID
    ) -> DocumentOut:
        doc = await self._repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        if not self._can_view(actor, doc):
            raise ForbiddenError("Not authorized to view this document.")
        return _to_out(doc)

    async def get_signed_download(
        self, actor: AuthenticatedEmployeeContext, document_id: uuid.UUID
    ) -> SignedDownloadOut:
        doc = await self._repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        if not self._can_view(actor, doc):
            raise ForbiddenError("Not authorized to download this document.")

        signed_url = await self._storage.create_signed_download_url(
            bucket=doc.storage_bucket,
            object_path=doc.storage_object_path,
            expires_in=SIGNED_URL_EXPIRY_SECONDS,
        )
        return SignedDownloadOut(
            document_id=doc.id,
            signed_url=signed_url,
            expires_in_seconds=SIGNED_URL_EXPIRY_SECONDS,
        )

    async def update_document(
        self,
        actor: AuthenticatedEmployeeContext,
        document_id: uuid.UUID,
        payload: DocumentUpdateIn,
    ) -> DocumentOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can update document metadata.")
        doc = await self._repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        prev_verification = doc.verification_status
        updates = payload.model_dump(exclude_unset=True)
        for k, v in updates.items():
            setattr(doc, k, v)
        await self._repo.flush()
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="DOCUMENT_UPDATED",
                entity_type="document",
                entity_id=doc.id,
                metadata_json={"updated_fields": sorted(updates.keys())},
            )
        )
        if (
            self._email_notifier is not None
            and doc.owner_employee_id is not None
            and "verification_status" in updates
            and doc.verification_status != prev_verification
            and doc.verification_status in ("Verified", "Rejected")
        ):
            await self._email_notifier.notify_employee(
                employee_id=doc.owner_employee_id,
                category="document",
                subject=f"Document {doc.verification_status}: {doc.title}",
                heading=f"Document {doc.verification_status}",
                badge_label=doc.verification_status,
                summary=(
                    f"HR ({actor.full_name}) marked '{doc.title}' as {doc.verification_status}."
                ),
                details=[
                    ("Document", doc.title),
                    ("Category", doc.category),
                    ("Status", doc.verification_status),
                ],
            )
        return _to_out(doc)

    async def archive_document(
        self, actor: AuthenticatedEmployeeContext, document_id: uuid.UUID
    ) -> DocumentOut:
        doc = await self._repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_owner_personal = (
            doc.owner_employee_id == actor.employee_id and doc.category == "Personal Documents"
        )
        if not (is_admin or is_owner_personal):
            raise ForbiddenError("Not authorized to archive this document.")
        doc.status = "Archived"
        await self._repo.flush()
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="DOCUMENT_ARCHIVED",
                entity_type="document",
                entity_id=doc.id,
                metadata_json={"category": doc.category},
            )
        )
        return _to_out(doc)
