import uuid
from decimal import Decimal

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models.business import AuditLog, Project
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.projects.repository import ProjectRepository
from app.modules.projects.schemas import (
    ProjectCreateIn,
    ProjectMemberAddIn,
    ProjectMemberOut,
    ProjectOut,
    ProjectUpdateIn,
)


def _to_out(proj: Project) -> ProjectOut:
    return ProjectOut(
        id=proj.id,
        name=proj.name,
        description=proj.description,
        owner_employee_id=proj.owner_employee_id,
        owner_name=proj.owner.full_name,
        start_date=proj.start_date,
        end_date=proj.end_date,
        status=proj.status,
        priority=proj.priority,
        progress=float(proj.progress),
        members=[
            ProjectMemberOut(
                employee_id=m.employee_id,
                full_name=m.employee.full_name,
                employee_code=m.employee.employee_code,
            )
            for m in proj.members
        ],
    )


class ProjectService:
    def __init__(self, repo: ProjectRepository) -> None:
        self._repo = repo

    async def create_project(
        self,
        actor: AuthenticatedEmployeeContext,
        payload: ProjectCreateIn,
    ) -> ProjectOut:
        if actor.role_code not in (RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Not authorized to create projects.")
        if payload.end_date < payload.start_date:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="End date cannot precede start date.",
                status_code=422,
            )

        owner_id = payload.owner_employee_id or actor.employee_id
        owner = await self._repo.get_employee(owner_id)
        if owner is None or owner.status != "Active":
            raise AppError(
                code="INVALID_PROJECT_OWNER",
                message="Project owner must be an active employee.",
                status_code=422,
            )

        member_ids = {owner_id, *payload.member_ids}
        for uid in member_ids:
            emp = await self._repo.get_employee(uid)
            if emp is None or emp.status != "Active":
                raise AppError(
                    code="INVALID_PROJECT_MEMBER",
                    message="All project members must be active employees.",
                    status_code=422,
                )

        proj = Project(
            name=payload.name.strip(),
            description=payload.description.strip(),
            owner_employee_id=owner_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            status="Active",
            priority=payload.priority,
            progress=Decimal("0"),
        )
        created = await self._repo.create(proj, member_ids)
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="PROJECT_CREATED",
                entity_type="project",
                entity_id=created.id,
                metadata_json={"name": created.name, "owner_id": str(owner_id)},
            )
        )
        return _to_out(created)

    async def list_projects(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        only_mine: bool,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ProjectOut], int]:
        member_scope: uuid.UUID | None = (
            actor.employee_id if (only_mine or actor.role_code == RoleCode.EMPLOYEE) else None
        )
        items, total = await self._repo.list_projects(
            member_employee_id=member_scope,
            status=status,
            page=page,
            page_size=page_size,
        )
        return [_to_out(p) for p in items], total

    async def get_project(
        self,
        actor: AuthenticatedEmployeeContext,
        project_id: uuid.UUID,
    ) -> ProjectOut:
        proj = await self._repo.get_by_id(project_id)
        if proj is None:
            raise NotFoundError("Project not found.")

        is_privileged = actor.role_code in (
            RoleCode.MANAGER,
            RoleCode.HR_ADMIN,
            RoleCode.SUPER_ADMIN,
        )
        is_member = proj.owner_employee_id == actor.employee_id or any(
            m.employee_id == actor.employee_id for m in proj.members
        )
        if not (is_privileged or is_member):
            raise ForbiddenError("Not authorized to view this project.")
        return _to_out(proj)

    async def update_project(
        self,
        actor: AuthenticatedEmployeeContext,
        project_id: uuid.UUID,
        payload: ProjectUpdateIn,
    ) -> ProjectOut:
        proj = await self._repo.get_by_id(project_id)
        if proj is None:
            raise NotFoundError("Project not found.")

        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_owner = proj.owner_employee_id == actor.employee_id
        if not (is_admin or is_owner):
            raise ForbiddenError("Only project owners or HR/Super Admin can update this project.")

        updates = payload.model_dump(exclude_unset=True)
        if "owner_employee_id" in updates and updates["owner_employee_id"] is not None:
            new_owner = await self._repo.get_employee(updates["owner_employee_id"])
            if new_owner is None or new_owner.status != "Active":
                raise AppError(
                    code="INVALID_PROJECT_OWNER",
                    message="New project owner must be an active employee.",
                    status_code=422,
                )
        if "progress" in updates and updates["progress"] is not None:
            updates["progress"] = Decimal(str(round(updates["progress"], 3)))

        for k, v in updates.items():
            setattr(proj, k, v)
        await self._repo.flush()
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="PROJECT_UPDATED",
                entity_type="project",
                entity_id=project_id,
                metadata_json={"updated_fields": sorted(updates.keys())},
            )
        )
        return _to_out((await self._repo.get_by_id(project_id)) or proj)

    async def add_member(
        self,
        actor: AuthenticatedEmployeeContext,
        project_id: uuid.UUID,
        payload: ProjectMemberAddIn,
    ) -> ProjectOut:
        proj = await self._repo.get_by_id(project_id)
        if proj is None:
            raise NotFoundError("Project not found.")
        if not (
            actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            or proj.owner_employee_id == actor.employee_id
        ):
            raise ForbiddenError("Not authorized to modify project membership.")

        emp = await self._repo.get_employee(payload.employee_id)
        if emp is None or emp.status != "Active":
            raise AppError(
                code="INVALID_PROJECT_MEMBER",
                message="Member must be an active employee.",
                status_code=422,
            )
        updated = await self._repo.add_member(project_id, payload.employee_id)
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="PROJECT_MEMBER_ADDED",
                entity_type="project",
                entity_id=project_id,
                metadata_json={"member_id": str(payload.employee_id)},
            )
        )
        return _to_out(updated)

    async def remove_member(
        self,
        actor: AuthenticatedEmployeeContext,
        project_id: uuid.UUID,
        employee_id: uuid.UUID,
    ) -> ProjectOut:
        proj = await self._repo.get_by_id(project_id)
        if proj is None:
            raise NotFoundError("Project not found.")
        if not (
            actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            or proj.owner_employee_id == actor.employee_id
        ):
            raise ForbiddenError("Not authorized to modify project membership.")
        if proj.owner_employee_id == employee_id:
            raise ConflictError("Cannot remove the project owner without reassigning ownership.")

        updated = await self._repo.remove_member(project_id, employee_id)
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="PROJECT_MEMBER_REMOVED",
                entity_type="project",
                entity_id=project_id,
                metadata_json={"member_id": str(employee_id)},
            )
        )
        return _to_out(updated)
