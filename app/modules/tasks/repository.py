import uuid
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.business import AuditLog, Project, Task, TaskActivity, TaskComment
from app.models.identity import Employee


class TaskRepository(Protocol):
    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None: ...
    async def get_project(self, project_id: uuid.UUID) -> Project | None: ...
    async def get_by_id(self, task_id: uuid.UUID) -> Task | None: ...
    async def list_tasks(
        self,
        *,
        assignee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        project_id: uuid.UUID | None,
        status: str | None,
        priority: str | None,
        search: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Task], int]: ...
    async def create(self, task: Task) -> Task: ...
    async def add_activity(self, activity: TaskActivity) -> None: ...
    async def add_comment(self, comment: TaskComment) -> None: ...
    async def add_audit_log(self, log: AuditLog) -> None: ...
    async def flush(self) -> None: ...


class SQLAlchemyTaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_query(self):
        return select(Task).options(
            selectinload(Task.project),
            selectinload(Task.assigned_by),
            selectinload(Task.assignee),
            selectinload(Task.comments),
            selectinload(Task.activity),
        )

    async def get_employee(self, employee_id: uuid.UUID) -> Employee | None:
        return (
            await self._session.execute(select(Employee).where(Employee.id == employee_id))
        ).scalar_one_or_none()

    async def get_project(self, project_id: uuid.UUID) -> Project | None:
        return (
            await self._session.execute(select(Project).where(Project.id == project_id))
        ).scalar_one_or_none()

    async def get_by_id(self, task_id: uuid.UUID) -> Task | None:
        return (
            await self._session.execute(self._base_query().where(Task.id == task_id))
        ).scalar_one_or_none()

    async def list_tasks(
        self,
        *,
        assignee_id: uuid.UUID | None,
        manager_id_scope: uuid.UUID | None,
        project_id: uuid.UUID | None,
        status: str | None,
        priority: str | None,
        search: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Task], int]:
        stmt = self._base_query()
        count_stmt = select(func.count()).select_from(Task)
        filters = []

        if assignee_id is not None:
            filters.append(Task.primary_assignee_id == assignee_id)
        if project_id is not None:
            filters.append(Task.project_id == project_id)
        if status is not None:
            filters.append(Task.status == status)
        if priority is not None:
            filters.append(Task.priority == priority)
        if search:
            q = f"%{search.strip()}%"
            filters.append(Task.title.ilike(q))
        if manager_id_scope is not None:
            stmt = stmt.join(Task.assignee)
            count_stmt = count_stmt.join(Task.assignee)
            filters.append(Employee.reporting_manager_id == manager_id_scope)

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(await self._session.scalar(count_stmt) or 0)
        stmt = (
            stmt.order_by(Task.due_date.asc(), Task.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def create(self, task: Task) -> Task:
        self._session.add(task)
        await self._session.flush()
        return (await self.get_by_id(task.id)) or task

    async def add_activity(self, activity: TaskActivity) -> None:
        self._session.add(activity)
        await self._session.flush()

    async def add_comment(self, comment: TaskComment) -> None:
        self._session.add(comment)
        await self._session.flush()

    async def add_audit_log(self, log: AuditLog) -> None:
        self._session.add(log)
        await self._session.flush()

    async def flush(self) -> None:
        await self._session.flush()
