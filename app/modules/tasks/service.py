import uuid
from decimal import Decimal

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.business import AuditLog, Task, TaskActivity, TaskComment
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.tasks.repository import TaskRepository
from app.modules.tasks.schemas import (
    TaskActivityOut,
    TaskCommentIn,
    TaskCommentOut,
    TaskCreateIn,
    TaskOut,
    TaskStatusIn,
    TaskUpdateIn,
)


def _to_out(t: Task) -> TaskOut:
    return TaskOut(
        id=t.id,
        task_code=t.task_code,
        project_id=t.project_id,
        project_name=t.project.name,
        title=t.title,
        description=t.description,
        assigned_by_employee_id=t.assigned_by_employee_id,
        assigned_by_name=t.assigned_by.full_name,
        primary_assignee_id=t.primary_assignee_id,
        assignee_name=t.assignee.full_name,
        priority=t.priority,
        status=t.status,
        progress=float(t.progress),
        due_date=t.due_date,
        created_at=t.created_at,
        comments=[
            TaskCommentOut(
                id=c.id,
                author_employee_id=c.author_employee_id,
                body=c.body,
                created_at=c.created_at,
            )
            for c in t.comments
        ],
        activity=[
            TaskActivityOut(
                title=a.title,
                actor_employee_id=a.actor_employee_id,
                created_at=a.created_at,
            )
            for a in t.activity
        ],
    )


class TaskService:
    def __init__(
        self,
        repo: TaskRepository,
        *,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._email_notifier = email_notifier

    async def create_task(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: TaskCreateIn,
    ) -> TaskOut:
        if actor.role_code not in (RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only Manager, HR Admin, or Super Admin can create tasks.")

        project = await self._repo.get_project(payload.project_id)
        if project is None:
            raise NotFoundError("Project not found.")
        if project.status == "Cancelled":
            raise ConflictError("Cannot create tasks under a Cancelled project.")

        assignee = await self._repo.get_employee(payload.assignee_id)
        if assignee is None or assignee.status != "Active":
            raise AppError(
                code="INVALID_ASSIGNEE",
                message="Task assignee must be an active employee.",
                status_code=422,
            )
        if (
            actor.role_code == RoleCode.MANAGER
            and assignee.id != actor.employee_id
            and assignee.reporting_manager_id != actor.employee_id
        ):
            raise ForbiddenError("Managers can assign tasks only within their reporting team.")

        task = Task(
            task_code=f"TSK-{uuid.uuid4().hex[:6].upper()}",
            project_id=project.id,
            title=payload.title.strip(),
            description=payload.description.strip(),
            assigned_by_employee_id=actor.employee_id,
            primary_assignee_id=assignee.id,
            priority=payload.priority,
            status="To Do",
            progress=Decimal("0"),
            due_date=payload.due_date,
        )
        created = await self._repo.create(task)
        await self._repo.add_activity(
            TaskActivity(
                task_id=created.id,
                actor_employee_id=actor.employee_id,
                title=f"Task created and assigned to {assignee.full_name}",
            )
        )
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="TASK_CREATED",
                entity_type="task",
                entity_id=created.id,
                metadata_json={"assignee_id": str(assignee.id), "project_id": str(project.id)},
            )
        )
        saved = (await self._repo.get_by_id(created.id)) or created
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=assignee.id,
                category="task",
                subject=f"New Task Assigned: {saved.title}",
                heading="New Task Assigned",
                badge_label=saved.priority,
                summary=f"{actor.full_name} assigned a task to you under {project.name}.",
                details=[
                    ("Task Code", saved.task_code),
                    ("Project", project.name),
                    ("Priority", saved.priority),
                    ("Due Date", saved.due_date.isoformat() if saved.due_date else "-"),
                ],
            )
        return _to_out(saved)

    async def list_tasks(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        scope: str,
        project_id: uuid.UUID | None,
        status: str | None,
        priority: str | None,
        assignee_id: uuid.UUID | None,
        search: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TaskOut], int]:
        effective_assignee = assignee_id
        manager_scope: uuid.UUID | None = None

        if scope == "me" or actor.role_code == RoleCode.EMPLOYEE:
            effective_assignee = actor.employee_id
        elif scope == "team" or actor.role_code == RoleCode.MANAGER:
            manager_scope = actor.employee_id

        items, total = await self._repo.list_tasks(
            assignee_id=effective_assignee,
            manager_id_scope=manager_scope,
            project_id=project_id,
            status=status,
            priority=priority,
            search=search,
            page=page,
            page_size=page_size,
        )
        return [_to_out(t) for t in items], total

    async def get_task(
        self,
        actor: AuthenticatedEmployeeContext,
        task_id: uuid.UUID,
    ) -> TaskOut:
        task = await self._repo.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Task not found.")

        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_participant = (
            task.primary_assignee_id == actor.employee_id
            or task.assigned_by_employee_id == actor.employee_id
        )
        is_manager = (
            actor.role_code == RoleCode.MANAGER
            and task.assignee.reporting_manager_id == actor.employee_id
        )
        if not (is_admin or is_participant or is_manager):
            raise ForbiddenError("Not authorized to view this task.")
        return _to_out(task)

    async def update_task(
        self,
        actor: AuthenticatedEmployeeContext,
        task_id: uuid.UUID,
        payload: TaskUpdateIn,
    ) -> TaskOut:
        task = await self._repo.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Task not found.")

        is_manager_or_admin = actor.role_code in (
            RoleCode.MANAGER,
            RoleCode.HR_ADMIN,
            RoleCode.SUPER_ADMIN,
        )
        is_assignee = task.primary_assignee_id == actor.employee_id
        if not (is_manager_or_admin or is_assignee):
            raise ForbiddenError("Not authorized to update this task.")

        updates = payload.model_dump(exclude_unset=True)
        restricted_fields = {"title", "description", "assignee_id", "priority", "due_date"}
        if not is_manager_or_admin and any(f in updates for f in restricted_fields):
            raise ForbiddenError("Employees can only update progress or status on assigned tasks.")

        if "assignee_id" in updates and updates["assignee_id"] is not None:
            new_assignee = await self._repo.get_employee(updates["assignee_id"])
            if new_assignee is None or new_assignee.status != "Active":
                raise AppError(
                    code="INVALID_ASSIGNEE",
                    message="New assignee must be an active employee.",
                    status_code=422,
                )
            task.primary_assignee_id = new_assignee.id
            await self._repo.add_activity(
                TaskActivity(
                    task_id=task.id,
                    actor_employee_id=actor.employee_id,
                    title=f"Reassigned to {new_assignee.full_name}",
                )
            )
            await self._repo.add_audit_log(
                AuditLog(
                    actor_employee_id=actor.employee_id,
                    action="TASK_REASSIGNED",
                    entity_type="task",
                    entity_id=task.id,
                    metadata_json={"new_assignee_id": str(new_assignee.id)},
                )
            )
            updates.pop("assignee_id")

        if "progress" in updates and updates["progress"] is not None:
            task.progress = Decimal(str(round(updates.pop("progress"), 3)))
            await self._repo.add_activity(
                TaskActivity(
                    task_id=task.id,
                    actor_employee_id=actor.employee_id,
                    title=f"Progress updated to {round(float(task.progress) * 100)}%",
                )
            )

        for field, value in updates.items():
            setattr(task, field, value)

        reassigned_to = None
        if "assignee_id" in payload.model_dump(exclude_unset=True):
            reassigned_to = payload.assignee_id

        await self._repo.flush()
        saved = (await self._repo.get_by_id(task.id)) or task
        if reassigned_to is not None and self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=reassigned_to,
                category="task",
                subject=f"Task Assigned to You: {saved.title}",
                heading="Task Assignment Updated",
                badge_label=saved.priority,
                summary=f"{actor.full_name} assigned {saved.task_code} to you.",
                details=[
                    ("Task", saved.title),
                    ("Project", saved.project.name),
                    ("Status", saved.status),
                    ("Due Date", saved.due_date.isoformat() if saved.due_date else "-"),
                ],
            )
        return _to_out(saved)

    async def update_status(
        self,
        actor: AuthenticatedEmployeeContext,
        task_id: uuid.UUID,
        payload: TaskStatusIn,
    ) -> TaskOut:
        task = await self._repo.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Task not found.")

        is_allowed = (
            actor.role_code in (RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            or task.primary_assignee_id == actor.employee_id
            or task.assigned_by_employee_id == actor.employee_id
        )
        if not is_allowed:
            raise ForbiddenError("Not authorized to update status on this task.")

        if task.status == "Completed" and payload.status == "To Do":
            raise ConflictError("Completed tasks cannot revert directly to To Do.")

        task.status = payload.status
        if payload.status == "Completed":
            task.progress = Decimal("1.0")
        elif payload.status == "In Review":
            task.progress = Decimal("0.85")
        elif payload.status == "In Progress" and task.progress < Decimal("0.5"):
            task.progress = Decimal("0.5")

        await self._repo.add_activity(
            TaskActivity(
                task_id=task.id,
                actor_employee_id=actor.employee_id,
                title=f"Status changed to {payload.status}",
            )
        )
        await self._repo.flush()
        return _to_out((await self._repo.get_by_id(task.id)) or task)

    async def add_comment(
        self,
        actor: AuthenticatedEmployeeContext,
        task_id: uuid.UUID,
        payload: TaskCommentIn,
    ) -> TaskOut:
        task = await self._repo.get_by_id(task_id)
        if task is None:
            raise NotFoundError("Task not found.")

        is_allowed = (
            actor.role_code in (RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            or task.primary_assignee_id == actor.employee_id
            or task.assigned_by_employee_id == actor.employee_id
        )
        if not is_allowed:
            raise ForbiddenError("Not authorized to comment on this task.")

        await self._repo.add_comment(
            TaskComment(
                task_id=task.id,
                author_employee_id=actor.employee_id,
                body=payload.body.strip(),
            )
        )
        await self._repo.add_activity(
            TaskActivity(
                task_id=task.id,
                actor_employee_id=actor.employee_id,
                title="Comment added",
            )
        )
        return _to_out((await self._repo.get_by_id(task.id)) or task)
