from typing import Literal

from fastapi import APIRouter, Depends

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_identity_service,
    get_verified_token_claims,
    require_authenticated_user,
)
from app.core.exceptions import AppError
from app.core.logging import request_id_ctx
from app.core.security import SupabaseTokenClaims
from app.integrations.resend_email import EmailClient, ResendEmailClient
from app.integrations.supabase_auth import AuthAdminClient, SupabaseAuthAdminClient
from app.modules.auth.schemas import (
    AuthMeResponse,
    AuthPermissionsResponse,
    OtpAuthorizeIn,
    OtpAuthorizeOut,
    TokenVerificationPreview,
)
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.identity.service import IdentityService
from app.schemas.common import ApiResponse, ok_response

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_auth_admin_client(
    settings: Settings = Depends(get_app_settings),
) -> AuthAdminClient:
    return SupabaseAuthAdminClient(settings)


def get_email_client(
    settings: Settings = Depends(get_app_settings),
) -> EmailClient:
    return ResendEmailClient(settings)


@router.post(
    "/otp/authorize",
    response_model=ApiResponse[OtpAuthorizeOut],
    summary="Verify provisioned @yuvexa.co.in workspace eligibility before OTP or reset email",
)
async def authorize_otp_request(
    payload: OtpAuthorizeIn,
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
    email_client: EmailClient = Depends(get_email_client),
) -> ApiResponse[OtpAuthorizeOut]:
    employee = await identity_service.authorize_prelogin_email(payload.work_email)
    provisioned = False
    if payload.purpose == "activation" and auth_admin.is_configured:
        provisioned = await auth_admin.ensure_user_exists(employee.work_email)

    email_sent = False
    if email_client.is_configured:
        if not auth_admin.is_configured:
            raise AppError(
                code="EMAIL_DELIVERY_UNAVAILABLE",
                message=(
                    "Supabase Admin configuration is required to dispatch OTP emails via Resend."
                ),
                status_code=502,
            )
        if payload.purpose == "recovery" and employee.auth_user_id is None:
            await auth_admin.ensure_user_exists(employee.work_email)
        link_type: Literal["magiclink", "recovery"] = (
            "recovery" if payload.purpose == "recovery" else "magiclink"
        )
        otp_code = await auth_admin.generate_email_otp(
            email=employee.work_email,
            link_type=link_type,
        )
        if not otp_code:
            raise AppError(
                code="OTP_GENERATION_FAILED",
                message="Unable to generate a verification OTP at this time.",
                status_code=502,
            )
        delivered = await email_client.send_otp_email(
            to_email=employee.work_email,
            full_name=employee.full_name,
            otp_code=otp_code,
            purpose=payload.purpose,
        )
        if not delivered:
            raise AppError(
                code="EMAIL_DELIVERY_FAILED",
                message="Unable to send verification email via Resend.",
                status_code=502,
            )
        email_sent = True

    return ok_response(
        OtpAuthorizeOut(
            allowed=True,
            work_email=employee.work_email,
            full_name=employee.full_name,
            purpose=payload.purpose,
            supabase_user_provisioned=provisioned,
            email_sent=email_sent,
        ),
        request_id=request_id_ctx.get(),
    )


@router.get(
    "/verify",
    response_model=ApiResponse[TokenVerificationPreview],
    summary="Verify Supabase access JWT",
)
async def verify_token(
    claims: SupabaseTokenClaims = Depends(get_verified_token_claims),
) -> ApiResponse[TokenVerificationPreview]:
    return ok_response(
        TokenVerificationPreview(
            auth_user_id=claims.auth_user_id,
            email=claims.email,
        ),
        request_id=request_id_ctx.get(),
    )


@router.get(
    "/me",
    response_model=ApiResponse[AuthMeResponse],
    summary="Return authenticated employee identity and authoritative role",
)
async def get_me(
    current_user: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
) -> ApiResponse[AuthMeResponse]:
    return ok_response(
        AuthMeResponse(
            employee_id=current_user.employee_id,
            auth_user_id=current_user.auth_user_id,
            employee_code=current_user.employee_code,
            full_name=current_user.full_name,
            work_email=current_user.work_email,
            department=current_user.department,
            designation=current_user.designation,
            reporting_manager_id=current_user.reporting_manager_id,
            role=current_user.role_code,
            role_label=current_user.role_label,
            status=current_user.status,
            permissions=sorted(current_user.permissions),
        ),
        request_id=request_id_ctx.get(),
    )


@router.get(
    "/permissions",
    response_model=ApiResponse[AuthPermissionsResponse],
    summary="Return resolved server-side permissions for the authenticated employee",
)
async def get_permissions(
    current_user: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
) -> ApiResponse[AuthPermissionsResponse]:
    return ok_response(
        AuthPermissionsResponse(
            role=current_user.role_code,
            role_label=current_user.role_label,
            permissions=sorted(current_user.permissions),
            is_admin_access=current_user.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN),
        ),
        request_id=request_id_ctx.get(),
    )
