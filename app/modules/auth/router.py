import time
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import Settings
from app.core.dependencies import (
    bearer_scheme,
    get_app_settings,
    get_identity_service,
    get_verified_token_claims,
    require_authenticated_user,
)
from app.core.exceptions import AppError
from app.core.logging import actor_id_ctx, request_id_ctx
from app.core.security import SupabaseTokenClaims
from app.integrations.resend_email import EmailClient, ResendEmailClient
from app.integrations.supabase_auth import AuthAdminClient, SupabaseAuthAdminClient
from app.modules.auth.schemas import (
    AuthMeResponse,
    AuthPermissionsResponse,
    AuthSessionOut,
    AuthTokensOut,
    EmailPasswordLoginIn,
    GoogleLoginIn,
    LogoutOut,
    OtpAuthorizeIn,
    OtpAuthorizeOut,
    OtpVerifyIn,
    PasswordUpdateIn,
    PasswordUpdateOut,
    RefreshSessionIn,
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


def _claims_from_session(
    session,
    settings: Settings,
    *,
    fallback_email: str | None = None,
) -> SupabaseTokenClaims:
    return SupabaseTokenClaims(
        auth_user_id=session.auth_user_id,
        email=session.email or fallback_email,
        audience=settings.SUPABASE_JWT_AUDIENCE,
        issuer=settings.expected_jwt_issuer,
        expires_at=int(time.time()) + max(1, int(session.expires_in)),
    )


def _to_auth_me_response(current_user: AuthenticatedEmployeeContext) -> AuthMeResponse:
    return AuthMeResponse(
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
    )


@router.post(
    "/login",
    response_model=ApiResponse[AuthSessionOut],
    summary="Sign in with work email and password through FastAPI Supabase proxy",
)
async def login_with_password(
    payload: EmailPasswordLoginIn,
    settings: Settings = Depends(get_app_settings),
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[AuthSessionOut]:
    await identity_service.authorize_prelogin_email(payload.work_email)
    session = await auth_admin.sign_in_with_password(
        email=payload.work_email,
        password=payload.password,
    )
    ctx = await identity_service.resolve_authenticated_employee(
        _claims_from_session(session, settings, fallback_email=payload.work_email)
    )
    actor_id_ctx.set(str(ctx.employee_id))
    return ok_response(
        AuthSessionOut(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            expires_in=session.expires_in,
            token_type=session.token_type,
            user=_to_auth_me_response(ctx),
        ),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/google",
    response_model=ApiResponse[AuthSessionOut],
    summary="Sign in with Google ID token through FastAPI Supabase proxy",
)
async def login_with_google(
    payload: GoogleLoginIn,
    settings: Settings = Depends(get_app_settings),
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[AuthSessionOut]:
    session = await auth_admin.sign_in_with_id_token(
        provider="google",
        id_token=payload.id_token,
        access_token=payload.access_token,
    )
    try:
        ctx = await identity_service.resolve_authenticated_employee(
            _claims_from_session(session, settings)
        )
    except AppError:
        sign_out = getattr(auth_admin, "sign_out", None)
        if sign_out is not None:
            await sign_out(access_token=session.access_token)
        raise

    actor_id_ctx.set(str(ctx.employee_id))
    return ok_response(
        AuthSessionOut(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            expires_in=session.expires_in,
            token_type=session.token_type,
            user=_to_auth_me_response(ctx),
        ),
        request_id=request_id_ctx.get(),
    )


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
    if (
        (payload.purpose == "activation" or employee.auth_user_id is None)
        and auth_admin.is_configured
    ):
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
    else:
        send_otp = getattr(auth_admin, "send_email_otp", None)
        if send_otp is not None and getattr(auth_admin, "is_auth_gateway_configured", False):
            email_sent = await send_otp(email=employee.work_email, purpose=payload.purpose)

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


@router.post(
    "/otp/verify",
    response_model=ApiResponse[AuthTokensOut],
    summary="Verify activation or password recovery OTP via FastAPI Supabase proxy",
)
async def verify_otp_code(
    payload: OtpVerifyIn,
    settings: Settings = Depends(get_app_settings),
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[AuthTokensOut]:
    await identity_service.authorize_prelogin_email(payload.work_email)
    session = await auth_admin.verify_email_otp(
        email=payload.work_email,
        token=payload.otp,
        purpose=payload.purpose,
    )
    ctx = await identity_service.resolve_authenticated_employee(
        _claims_from_session(session, settings, fallback_email=payload.work_email)
    )
    actor_id_ctx.set(str(ctx.employee_id))
    return ok_response(
        AuthTokensOut(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            expires_in=session.expires_in,
            token_type=session.token_type,
        ),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/password",
    response_model=ApiResponse[PasswordUpdateOut],
    summary="Update password for authenticated OTP/recovery session via FastAPI",
)
async def update_password(
    payload: PasswordUpdateIn,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[PasswordUpdateOut]:
    token = credentials.credentials if credentials else ""
    await auth_admin.update_user_password(
        access_token=token,
        new_password=payload.new_password,
    )
    return ok_response(
        PasswordUpdateOut(updated=True, work_email=current_user.work_email),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/refresh",
    response_model=ApiResponse[AuthTokensOut],
    summary="Refresh Supabase access session via FastAPI",
)
async def refresh_auth_session(
    payload: RefreshSessionIn,
    settings: Settings = Depends(get_app_settings),
    identity_service: IdentityService = Depends(get_identity_service),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[AuthTokensOut]:
    session = await auth_admin.refresh_session(refresh_token=payload.refresh_token)
    ctx = await identity_service.resolve_authenticated_employee(
        _claims_from_session(session, settings)
    )
    actor_id_ctx.set(str(ctx.employee_id))
    return ok_response(
        AuthTokensOut(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            expires_in=session.expires_in,
            token_type=session.token_type,
        ),
        request_id=request_id_ctx.get(),
    )


@router.post(
    "/logout",
    response_model=ApiResponse[LogoutOut],
    summary="Sign out active Supabase session via FastAPI",
)
async def logout_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    auth_admin: AuthAdminClient = Depends(get_auth_admin_client),
) -> ApiResponse[LogoutOut]:
    token = credentials.credentials if credentials else ""
    if token:
        sign_out = getattr(auth_admin, "sign_out", None)
        if sign_out is not None:
            await sign_out(access_token=token)
    return ok_response(LogoutOut(signed_out=True), request_id=request_id_ctx.get())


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
        _to_auth_me_response(current_user),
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
