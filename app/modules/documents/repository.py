import uuid
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advanced import DocumentItemRecord
from app.models.business import AuditLog


class DocumentRepository(Protocol):
    async def create(self, doc: DocumentItemRecord) -> DocumentItemRecord: ...
    async def get_by_id(self, doc_id: uuid.UUID) -> DocumentItemRecord | None: ...
    async def list_documents(
        self,
        *,
        owner_employee_id: uuid.UUID | None,
        allowed_access_levels: list[str] | None,
        category: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[DocumentItemRecord], int]: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, doc: DocumentItemRecord) -> DocumentItemRecord:
        self._session.add(doc)
        await self._session.flush()
        return doc

    async def get_by_id(self, doc_id: uuid.UUID) -> DocumentItemRecord | None:
        return (
            await self._session.execute(
                select(DocumentItemRecord).where(DocumentItemRecord.id == doc_id)
            )
        ).scalar_one_or_none()

    async def list_documents(
        self,
        *,
        owner_employee_id: uuid.UUID | None,
        allowed_access_levels: list[str] | None,
        category: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[DocumentItemRecord], int]:
        stmt = select(DocumentItemRecord)
        count_stmt = select(func.count()).select_from(DocumentItemRecord)
        filters = []

        if owner_employee_id is not None and allowed_access_levels is not None:
            filters.append(
                or_(
                    DocumentItemRecord.owner_employee_id == owner_employee_id,
                    (
                        DocumentItemRecord.owner_employee_id.is_(None)
                        & DocumentItemRecord.access_level.in_(allowed_access_levels)
                    ),
                )
            )
        if category is not None:
            filters.append(DocumentItemRecord.category == category)
        if status is not None:
            filters.append(DocumentItemRecord.status == status)

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(DocumentItemRecord.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
