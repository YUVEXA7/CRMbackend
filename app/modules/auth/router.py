from fastapi import APIRouter, Depends

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_identity_service,
    get_verified_token_claims,
    require_authenticated_user,
)
from app.core.logging import request_id_ctx
from app.core.security import SupabaseTokenClaims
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


@router.post(
    "/otp/authorize",
    response_model=ApiResponse[OtpAuthorizeOut],
    summary="Verify provisioned @yuvexa.co.in workspace eligibility before OTP or reset email",
)
async def authorize_otp_request(
    payload: OtpAuthorizeIn,
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[OtpAuthorizeOut]:
    employee = await identity_service.authorize_prelogin_email(payload.work_email)
    provisioned = False
    if payload.purpose == "activation" and auth_admin.is_configured:
        provisioned = await auth_admin.ensure_user_exists(employee.work_email)
    return ok_response(
        OtpAuthorizeOut(
            allowed=True,
            work_email=employee.work_email,
            full_name=employee.full_name,
            purpose=payload.purpose,
            supabase_user_provisioned=provisioned,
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
