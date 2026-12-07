import uuid
from dataclasses import dataclass
from typing import Protocol

import jwt
from jwt import InvalidTokenError, PyJWKClient, PyJWKClientError

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError

ALLOWED_ASYMMETRIC_ALGS = ("ES256", "RS256")
ALLOWED_SYMMETRIC_ALGS = ("HS256",)


@dataclass(frozen=True, slots=True)
class SupabaseTokenClaims:
    """Verified identity claims extracted from a Supabase access JWT."""

    auth_user_id: uuid.UUID
    email: str | None
    audience: str
    issuer: str
    expires_at: int
    role_claim: str | None = None


class TokenVerifier(Protocol):
    def verify_access_token(self, token: str) -> SupabaseTokenClaims: ...


class SupabaseJWTVerifier:
    """Verifies Supabase Access Tokens via JWKS (ES256/RS256) or HS256 secret.

    Validates cryptographic signature, algorithm allowlist, issuer, audience,
    expiration (exp), not-before (nbf when present), and UUID subject (sub).
    Never logs tokens or signing keys, and never trusts client-supplied roles.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        jwks_client: PyJWKClient | None = None,
    ) -> None:
        self._settings = settings
        self._jwks_client: PyJWKClient | None = jwks_client or (
            PyJWKClient(
                settings.effective_jwks_url,
                cache_jwk_set=True,
                lifespan=300,
                timeout=5,
            )
            if settings.SUPABASE_JWKS_URL or not settings.SUPABASE_JWT_SECRET
            else None
        )

    def verify_access_token(self, token: str) -> SupabaseTokenClaims:
        if not token or not token.strip():
            raise UnauthorizedError("Missing bearer token.")

        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as exc:
            raise UnauthorizedError("Malformed access token.") from exc

        alg = header.get("alg")
        if not isinstance(alg, str):
            raise UnauthorizedError("Missing token signing algorithm.")

        if self._jwks_client is not None:
            if alg not in ALLOWED_ASYMMETRIC_ALGS:
                raise UnauthorizedError("Unsupported or disallowed token signing algorithm.")
            payload = self._decode_jwks(token, alg)
        elif self._settings.SUPABASE_JWT_SECRET:
            if alg not in ALLOWED_SYMMETRIC_ALGS:
                raise UnauthorizedError("Unsupported or disallowed token signing algorithm.")
            payload = self._decode_hs256(token)
        else:
            raise UnauthorizedError("JWT verification is not configured.")

        sub = payload.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise UnauthorizedError("Token subject claim is missing.")

        try:
            auth_user_id = uuid.UUID(sub)
        except ValueError as exc:
            raise UnauthorizedError("Invalid token subject format.") from exc

        email = payload.get("email") if isinstance(payload.get("email"), str) else None
        allowed_domain = self._settings.ALLOWED_EMAIL_DOMAIN.strip().lower()
        if (
            email is not None
            and allowed_domain
            and not email.strip().lower().endswith(f"@{allowed_domain}")
        ):
            raise ForbiddenError(
                f"Only @{self._settings.ALLOWED_EMAIL_DOMAIN} user emails are permitted."
            )

        return SupabaseTokenClaims(
            auth_user_id=auth_user_id,
            email=email,
            audience=str(payload.get("aud")),
            issuer=str(payload.get("iss")),
            expires_at=int(payload["exp"]),
            role_claim=payload.get("role") if isinstance(payload.get("role"), str) else None,
        )

    def _decode_hs256(self, token: str) -> dict:
        try:
            return jwt.decode(
                token,
                self._settings.SUPABASE_JWT_SECRET,
                algorithms=list(ALLOWED_SYMMETRIC_ALGS),
                audience=self._settings.SUPABASE_JWT_AUDIENCE,
                issuer=self._settings.expected_jwt_issuer,
                options={
                    "require": ["sub", "exp", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except InvalidTokenError as exc:
            raise UnauthorizedError("Invalid or expired access token.") from exc

    def _decode_jwks(self, token: str, alg: str) -> dict:
        assert self._jwks_client is not None
        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience=self._settings.SUPABASE_JWT_AUDIENCE,
                issuer=self._settings.expected_jwt_issuer,
                options={
                    "require": ["sub", "exp", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except PyJWKClientError as exc:
            raise UnauthorizedError("Unable to verify token signing key.") from exc
        except InvalidTokenError as exc:
            raise UnauthorizedError("Invalid or expired access token.") from exc
