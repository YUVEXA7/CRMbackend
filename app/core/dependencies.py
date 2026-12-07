from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.logging import actor_id_ctx
from app.core.security import SupabaseJWTVerifier, SupabaseTokenClaims, TokenVerifier
from app.db.session import get_db_session
from app.modules.authorization.permissions import PermissionCode, RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.identity.repository import SQLAlchemyIdentityRepository
from app.modules.identity.service import IdentityService

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", get_settings())


def get_token_verifier(
    settings: Settings = Depends(get_app_settings),
) -> TokenVerifier:
    return SupabaseJWTVerifier(settings)


def get_verified_token_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    verifier: TokenVerifier = Depends(get_token_verifier),
) -> SupabaseTokenClaims:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing or malformed Authorization header.")
    return verifier.verify_access_token(credentials.credentials)


def get_identity_service(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> IdentityService:
    return IdentityService(
        SQLAlchemyIdentityRepository(db),
        allowed_email_domain=settings.ALLOWED_EMAIL_DOMAIN,
    )


async def get_current_user(
    claims: SupabaseTokenClaims = Depends(get_verified_token_claims),
    identity_service: IdentityService = Depends(get_identity_service),
) -> AuthenticatedEmployeeContext:
    ctx = await identity_service.resolve_authenticated_employee(claims)
    actor_id_ctx.set(str(ctx.employee_id))
    return ctx


async def require_authenticated_user(
    current_user: AuthenticatedEmployeeContext = Depends(get_current_user),
) -> AuthenticatedEmployeeContext:
    return current_user


def require_roles(
    *allowed_roles: RoleCode,
) -> Callable[[AuthenticatedEmployeeContext], AuthenticatedEmployeeContext]:
    if not allowed_roles:
        raise ValueError("require_roles requires at least one allowed role.")

    async def _dependency(
        current_user: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    ) -> AuthenticatedEmployeeContext:
        if not current_user.has_role(*allowed_roles):
            raise ForbiddenError("Insufficient role privileges for this operation.")
        return current_user

    return _dependency


def require_permissions(
    *required_permissions: PermissionCode | str,
) -> Callable[[AuthenticatedEmployeeContext], AuthenticatedEmployeeContext]:
    if not required_permissions:
        raise ValueError("require_permissions requires at least one required permission.")

    async def _dependency(
        current_user: AuthenticatedEmployeeContext = Depends(require_authenticated_user),
    ) -> AuthenticatedEmployeeContext:
        if not current_user.has_all_permissions(*required_permissions):
            raise ForbiddenError("Insufficient permissions for this operation.")
        return current_user

    return _dependency
