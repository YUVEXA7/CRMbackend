import uuid
from datetime import UTC, datetime

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.advanced import Announcement
from app.models.business import AuditLog
from app.modules.announcements.repository import AnnouncementRepository
from app.modules.announcements.schemas import (
    AnnouncementCreateIn,
    AnnouncementOut,
    AnnouncementUpdateIn,
)
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext


def _allowed_audiences(role: RoleCode) -> list[str] | None:
    if role in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
        return None
    if role == RoleCode.MANAGER:
        return ["Everyone", "Managers"]
    return ["Everyone"]


def _to_out(ann: Announcement, actor_id: uuid.UUID) -> AnnouncementOut:
    ack_ids = {a.employee_id for a in ann.acknowledgements}
    return AnnouncementOut(
        id=ann.id,
        title=ann.title,
        body=ann.body,
        audience=ann.audience,
        author_employee_id=ann.author_employee_id,
        author_name=ann.author.full_name,
        priority=ann.priority,
        status=ann.status,
        read_count=len(ack_ids),
        acknowledged=actor_id in ack_ids,
        published_at=ann.published_at,
        created_at=ann.created_at,
    )


class AnnouncementService:
    def __init__(
        self,
        repo: AnnouncementRepository,
        *,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._email_notifier = email_notifier

    def _can_view(self, actor: AuthenticatedEmployeeContext, ann: Announcement) -> bool:
        if actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            return True
        if ann.status != "Published":
            return False
        allowed = _allowed_audiences(actor.role_code) or []
        return ann.audience in allowed

    async def create(
        self, actor: AuthenticatedEmployeeContext, payload: AnnouncementCreateIn
    ) -> AnnouncementOut:
        ann = await self._repo.create(
            Announcement(
                title=payload.title.strip(),
                body=payload.body.strip(),
                audience=payload.audience,
                author_employee_id=actor.employee_id,
                priority=payload.priority,
                status="Draft",
            )
        )
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="ANNOUNCEMENT_CREATED",
                entity_type="announcement",
                entity_id=ann.id,
                metadata_json={"audience": ann.audience},
            )
        )
        return _to_out(ann, actor.employee_id)

    async def list_announcements(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AnnouncementOut], int]:
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        effective_status = status if is_admin else "Published"
        items, total = await self._repo.list_announcements(
            allowed_audiences=_allowed_audiences(actor.role_code),
            status=effective_status,
            page=page,
            page_size=page_size,
        )
        return [_to_out(a, actor.employee_id) for a in items], total

    async def get_detail(
        self, actor: AuthenticatedEmployeeContext, ann_id: uuid.UUID
    ) -> AnnouncementOut:
        ann = await self._repo.get_by_id(ann_id)
        if ann is None:
            raise NotFoundError("Announcement not found.")
        if not self._can_view(actor, ann):
            raise ForbiddenError("Not authorized to view this announcement.")
        return _to_out(ann, actor.employee_id)

    async def update(
        self,
        actor: AuthenticatedEmployeeContext,
        ann_id: uuid.UUID,
        payload: AnnouncementUpdateIn,
    ) -> AnnouncementOut:
        ann = await self._repo.get_by_id(ann_id)
        if ann is None:
            raise NotFoundError("Announcement not found.")
        updates = payload.model_dump(exclude_unset=True)
        for k, v in updates.items():
            setattr(ann, k, v)
        await self._repo.flush()
        return _to_out((await self._repo.get_by_id(ann.id)) or ann, actor.employee_id)

    async def publish(
        self, actor: AuthenticatedEmployeeContext, ann_id: uuid.UUID
    ) -> AnnouncementOut:
        ann = await self._repo.get_by_id(ann_id)
        if ann is None:
            raise NotFoundError("Announcement not found.")
        if ann.status != "Draft":
            raise ConflictError("Only Draft announcements can be published.")
        ann.status = "Published"
        ann.published_at = datetime.now(UTC)
        await self._repo.flush()
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="ANNOUNCEMENT_PUBLISHED",
                entity_type="announcement",
                entity_id=ann.id,
                metadata_json={"audience": ann.audience},
            )
        )
        saved = (await self._repo.get_by_id(ann.id)) or ann
        if self._email_notifier is not None:
            await self._email_notifier.notify_audience(
                audience=saved.audience,
                category="announcement",
                subject=f"[{saved.priority}] {saved.title}",
                heading=saved.title,
                badge_label=f"{saved.priority} • {saved.audience}",
                summary=saved.body,
                details=[
                    ("Published By", actor.full_name),
                    ("Audience", saved.audience),
                ],
                action_hint="Open the YUVEXA mobile app to acknowledge this announcement.",
            )
        return _to_out(saved, actor.employee_id)

    async def archive(
        self, actor: AuthenticatedEmployeeContext, ann_id: uuid.UUID
    ) -> AnnouncementOut:
        ann = await self._repo.get_by_id(ann_id)
        if ann is None:
            raise NotFoundError("Announcement not found.")
        if ann.status != "Published":
            raise ConflictError("Only Published announcements can be archived.")
        ann.status = "Archived"
        await self._repo.flush()
        return _to_out((await self._repo.get_by_id(ann.id)) or ann, actor.employee_id)

    async def acknowledge(
        self, actor: AuthenticatedEmployeeContext, ann_id: uuid.UUID
    ) -> AnnouncementOut:
        ann = await self._repo.get_by_id(ann_id)
        if ann is None:
            raise NotFoundError("Announcement not found.")
        if not self._can_view(actor, ann) or ann.status != "Published":
            raise ForbiddenError("Cannot acknowledge an unpublished or unauthorized announcement.")
        await self._repo.acknowledge(ann.id, actor.employee_id)
        return _to_out((await self._repo.get_by_id(ann.id)) or ann, actor.employee_id)
