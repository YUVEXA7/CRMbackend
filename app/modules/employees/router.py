import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    require_authenticated_user,
    require_permissions,
    require_roles,
)
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.resend_email import ResendEmailClient
from app.integrations.supabase_auth import SupabaseAuthAdminClient
from app.modules.authorization.permissions import PermissionCode, RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.employees.repository import SQLAlchemyEmployeeRepository
from app.modules.employees.schemas import (
    AuditLogOut,
    DepartmentOut,
    DesignationOut,
    EmployeeAdminUpdateIn,
    EmployeeCreateIn,
    EmployeeDetailOut,
    EmployeeDirectoryOut,
    ReportingInfoOut,
    ResendInviteOut,
    RoleAssignIn,
    RoleOut,
    SelfProfileUpdateIn,
)
from app.modules.employees.service import EmployeeService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(tags=["Employees"])


def get_employee_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> EmployeeService:
    return EmployeeService(
        SQLAlchemyEmployeeRepository(db),
        email_client=ResendEmailClient(settings),
        auth_admin=SupabaseAuthAdminClient(settings),
    )


@router.get("/departments", response_model=ApiResponse[list[DepartmentOut]])
async def list_departments(
    _: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[DepartmentOut]]:
    return ok_response(await svc.list_departments(), request_id=request_id_ctx.get())


@router.get("/designations", response_model=ApiResponse[list[DesignationOut]])
async def list_designations(
    _: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[DesignationOut]]:
    return ok_response(await svc.list_designations(), request_id=request_id_ctx.get())


@router.get("/roles", response_model=ApiResponse[list[RoleOut]])
async def list_roles(
    _: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[RoleOut]]:
    return ok_response(await svc.list_roles(), request_id=request_id_ctx.get())


@router.get("/employees", response_model=ApiResponse[list[EmployeeDirectoryOut]])
async def list_employees(
    search: str | None = Query(default=None, max_length=100),
    department_id: uuid.UUID | None = None,
    designation_id: uuid.UUID | None = None,
    role: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    scope: str = Query(default="all", pattern="^(all|team)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[EmployeeDirectoryOut]]:
    items, total = await svc.list_employees(
        actor,
        search=search,
        department_id=department_id,
        designation_id=designation_id,
        role_code=role,
        status=status_filter,
        scope=scope,
        page=page,
        page_size=page_size,
    )
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return ok_response(
        items,
        request_id=request_id_ctx.get(),
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=total_pages,
        ),
    )


@router.get("/employees/me", response_model=ApiResponse[EmployeeDetailOut])
async def get_my_profile(
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROFILE_READ_OWN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(await svc.get_my_profile(actor), request_id=request_id_ctx.get())


@router.patch("/employees/me", response_model=ApiResponse[EmployeeDetailOut])
async def update_my_profile(
    payload: SelfProfileUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PROFILE_UPDATE_OWN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(
        await svc.update_my_profile(actor, payload),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/employees",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[EmployeeDetailOut],
)
async def create_employee(
    payload: EmployeeCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(
        await svc.create_employee(actor, payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/employees/{employee_id}", response_model=ApiResponse[EmployeeDetailOut])
async def get_employee_detail(
    employee_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(
        await svc.get_employee_detail(actor, employee_id),
        request_id=request_id_ctx.get(),
    )


@router.patch("/employees/{employee_id}", response_model=ApiResponse[EmployeeDetailOut])
async def update_employee(
    employee_id: uuid.UUID,
    payload: EmployeeAdminUpdateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(
        await svc.update_employee(actor, employee_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/employees/{employee_id}/reporting", response_model=ApiResponse[ReportingInfoOut])
async def get_reporting(
    employee_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[ReportingInfoOut]:
    return ok_response(
        await svc.get_reporting(actor, employee_id),
        request_id=request_id_ctx.get(),
    )


@router.get("/employees/{employee_id}/team", response_model=ApiResponse[list[EmployeeDirectoryOut]])
async def get_team(
    employee_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.MANAGER, RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[EmployeeDirectoryOut]]:
    return ok_response(
        await svc.get_team(actor, employee_id),
        request_id=request_id_ctx.get(),
    )


@router.patch("/employees/{employee_id}/role", response_model=ApiResponse[EmployeeDetailOut])
async def assign_employee_role(
    employee_id: uuid.UUID,
    payload: RoleAssignIn,
    actor: AuthenticatedEmployeeContext = Depends(require_roles(RoleCode.SUPER_ADMIN)),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[EmployeeDetailOut]:
    return ok_response(
        await svc.assign_role(actor, employee_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/employees/{employee_id}/resend-invite", response_model=ApiResponse[ResendInviteOut])
async def resend_employee_invite(
    employee_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
    ),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[ResendInviteOut]:
    return ok_response(
        await svc.resend_invite(actor, employee_id),
        request_id=request_id_ctx.get(),
    )


@router.get("/audit-logs", response_model=ApiResponse[list[AuditLogOut]])
async def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(require_roles(RoleCode.SUPER_ADMIN)),
    svc: EmployeeService = Depends(get_employee_service),
) -> ApiResponse[list[AuditLogOut]]:
    items, total = await svc.list_audit_logs(actor, page=page, page_size=page_size)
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
