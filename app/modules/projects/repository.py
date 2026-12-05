import uuid
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import AuditLog, Project, ProjectMember
from app.models.identity import Employee


class ProjectRepository(Protocol):
    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None: ...
    async def get_by_id(self, project_id: uuid.UUID) -> Project | None: ...
    async def list_projects(
        self,
        *,
        member_employee_id: uuid.UUID | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Project], int]: ...
    async def create(self, project: Project, member_ids: set[uuid.UUID]) -> Project: ...
    async def add_member(self, project_id: uuid.UUID, employee_id: uuid.UUID) -> Project: ...
    async def remove_member(self, project_id: uuid.UUID, employee_id: uuid.UUID) -> Project: ...
    async def flush(self) -> None: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...


class SQLAlchemyProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(Project).options(
            selectinload(Project.owner),
            selectinload(Project.members).selectinload(ProjectMember.employee),
        )

    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None:
        return (
            await self._session.execute(select(Employee).where(Employee.id == employee_id))
        ).scalar_one_or_none()

    async def get_by_id(self, project_id: uuid.UUID) -> Project | None:
        return (
            await self._session.execute(self._base_query().where(Project.id == project_id))
        ).scalar_one_or_none()

    async def list_projects(
        self,
        *,
        member_employee_id: uuid.UUID | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Project], int]:
        stmt = self._base_query()
        count_stmt = select(func.count(func.distinct(Project.id))).select_from(Project)

        if member_employee_id is not None:
            stmt = stmt.outerjoin(ProjectMember, ProjectMember.project_id == Project.id).where(
                or_(
                    Project.owner_employee_id == member_employee_id,
                    ProjectMember.employee_id == member_employee_id,
                )
            )
            count_stmt = count_stmt.outerjoin(
                ProjectMember, ProjectMember.project_id == Project.id
            ).where(
                or_(
                    Project.owner_employee_id == member_employee_id,
                    ProjectMember.employee_id == member_employee_id,
                )
            )

        if status is not None:
            stmt = stmt.where(Project.status == status)
            count_stmt = count_stmt.where(Project.status == status)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.distinct()
            .order_by(Project.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def create(self, project: Project, member_ids: set[uuid.UUID]) -> Project:
        self._session.add(project)
        await self._session.flush()
        for uid in member_ids:
            self._session.add(ProjectMember(project_id=project.id, employee_id=uid))
        await self._session.flush()
        return (await self.get_by_id(project.id)) or project

    async def add_member(self, project_id: uuid.UUID, employee_id: uuid.UUID) -> Project:
        existing = (
            await self._session.execute(
                select(ProjectMember).where(
                    ProjectMember.project_id == project_id,
                    ProjectMember.employee_id == employee_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self._session.add(ProjectMember(project_id=project_id, employee_id=employee_id))
            await self._session.flush()
        return await self.get_by_id(project_id)  # type: ignore[return-value]

    async def remove_member(self, project_id: uuid.UUID, employee_id: uuid.UUID) -> Project:
        existing = (
            await self._session.execute(
                select(ProjectMember).where(
                    ProjectMember.project_id == project_id,
                    ProjectMember.employee_id == employee_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            await self._session.delete(existing)
            await self._session.flush()
        return await self.get_by_id(project_id)  # type: ignore[return-value]

    async def flush(self) -> None:
        await self._session.flush()

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()
