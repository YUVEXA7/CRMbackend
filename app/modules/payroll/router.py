import math
import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import get_app_settings, require_permissions
from app.core.logging import request_id_ctx
from app.db.session import get_db_session
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.modules.authorization.permissions import PermissionCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.payroll.repository import SQLAlchemyPayrollRepository
from app.modules.payroll.schemas import (
    PayrollCalculateIn,
    PayrollPeriodCreateIn,
    PayrollPeriodOut,
    PayrollPrefillItemOut,
    PayrollRunCreateIn,
    PayrollRunOut,
    PayrollTransitionIn,
    PayslipOut,
)
from app.modules.payroll.service import PayrollService
from app.schemas.common import ApiResponse, PaginationMeta, ok_response

router = APIRouter(prefix="/payroll", tags=["Payroll"])


def get_payroll_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> PayrollService:
    return PayrollService(
        SQLAlchemyPayrollRepository(db),
        email_notifier=WorkflowEmailNotifier(db, ResendEmailClient(settings)),
    )


@router.get("/periods", response_model=ApiResponse[list[PayrollPeriodOut]])
async def list_periods(
    _: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[list[PayrollPeriodOut]]:
    return ok_response(await svc.list_periods(), request_id=request_id_ctx.get())


@router.post(
    "/periods",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[PayrollPeriodOut],
)
async def create_period(
    payload: PayrollPeriodCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollPeriodOut]:
    return ok_response(await svc.create_period(actor, payload), request_id=request_id_ctx.get())


@router.get("/runs", response_model=ApiResponse[list[PayrollRunOut]])
async def list_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[list[PayrollRunOut]]:
    items, total = await svc.list_runs(page, page_size)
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


@router.post(
    "/runs", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[PayrollRunOut]
)
async def create_run(
    payload: PayrollRunCreateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(await svc.create_run(actor, payload), request_id=request_id_ctx.get())


@router.get("/runs/{run_id}", response_model=ApiResponse[PayrollRunOut])
async def get_run(
    run_id: uuid.UUID,
    _: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(await svc.get_run(run_id), request_id=request_id_ctx.get())


@router.get("/runs/{run_id}/prefill", response_model=ApiResponse[list[PayrollPrefillItemOut]])
async def get_run_prefill(
    run_id: uuid.UUID,
    _: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[list[PayrollPrefillItemOut]]:
    return ok_response(await svc.get_run_prefill(run_id), request_id=request_id_ctx.get())


@router.post("/runs/{run_id}/calculate", response_model=ApiResponse[PayrollRunOut])
async def calculate_run(
    run_id: uuid.UUID,
    payload: PayrollCalculateIn,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(
        await svc.calculate_run(actor, run_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/runs/{run_id}/submit", response_model=ApiResponse[PayrollRunOut])
async def submit_run(
    run_id: uuid.UUID,
    payload: PayrollTransitionIn = PayrollTransitionIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(
        await svc.submit_for_review(actor, run_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/runs/{run_id}/approve", response_model=ApiResponse[PayrollRunOut])
async def approve_run(
    run_id: uuid.UUID,
    payload: PayrollTransitionIn = PayrollTransitionIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(
        await svc.approve_run(actor, run_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.post("/runs/{run_id}/publish", response_model=ApiResponse[PayrollRunOut])
async def publish_run(
    run_id: uuid.UUID,
    payload: PayrollTransitionIn = PayrollTransitionIn(),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYROLL_ADMINISTER)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayrollRunOut]:
    return ok_response(
        await svc.publish_run(actor, run_id, payload),
        request_id=request_id_ctx.get(),
    )


@router.get("/me/payslips", response_model=ApiResponse[list[PayslipOut]])
async def list_my_payslips(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYSLIPS_READ_OWN)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[list[PayslipOut]]:
    items, total = await svc.list_my_payslips(actor, page, page_size)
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


@router.get("/me/payslips/{payslip_id}", response_model=ApiResponse[PayslipOut])
async def get_my_payslip(
    payslip_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYSLIPS_READ_OWN)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> ApiResponse[PayslipOut]:
    return ok_response(
        await svc.get_my_payslip(actor, payslip_id),
        request_id=request_id_ctx.get(),
    )


@router.get("/me/payslips/{payslip_id}/pdf")
async def download_my_payslip_pdf(
    payslip_id: uuid.UUID,
    actor: AuthenticatedEmployeeContext = Depends(
        require_permissions(PermissionCode.PAYSLIPS_READ_OWN)
    ),
    svc: PayrollService = Depends(get_payroll_service),
) -> Response:
    pdf_bytes, filename = await svc.get_my_payslip_pdf(actor, payslip_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
