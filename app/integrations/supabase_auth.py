import logging
import uuid
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from app.core.config import Settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SupabaseAuthSession:
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str
    auth_user_id: uuid.UUID
    email: str | None


class AuthAdminClient(Protocol):
    @property
    def is_configured(self) -> bool: ...

    async def ensure_user_exists(self, email: str) -> bool: ...

    async def generate_email_otp(
        self,
        *,
        email: str,
        link_type: Literal["magiclink", "recovery"],
    ) -> str | None: ...

    async def send_email_otp(
        self,
        *,
        email: str,
        purpose: Literal["activation", "recovery"],
    ) -> bool: ...

    async def sign_in_with_password(
        self,
        *,
        email: str,
        password: str,
    ) -> SupabaseAuthSession: ...

    async def sign_in_with_id_token(
        self,
        *,
        provider: str,
        id_token: str,
        access_token: str | None = None,
    ) -> SupabaseAuthSession: ...

    async def verify_email_otp(
        self,
        *,
        email: str,
        token: str,
        purpose: Literal["activation", "recovery"],
    ) -> SupabaseAuthSession: ...

    async def update_user_password(
        self,
        *,
        access_token: str,
        new_password: str,
    ) -> None: ...

    async def refresh_session(
        self,
        *,
        refresh_token: str,
    ) -> SupabaseAuthSession: ...

    async def sign_out(self, *, access_token: str) -> None: ...

    async def set_user_banned(self, *, auth_user_id: uuid.UUID, banned: bool) -> bool: ...


class SupabaseAuthAdminClient:
    """Server-side Supabase Auth & Admin gateway routed through FastAPI."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.SUPABASE_URL.rstrip("/")
        self._service_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
        self._api_key = settings.effective_supabase_api_key

    @property
    def is_configured(self) -> bool:
        return bool(self._service_key and "example.supabase.co" not in self._base_url)

    @property
    def is_auth_gateway_configured(self) -> bool:
        return bool(self._api_key and "example.supabase.co" not in self._base_url)

    def _require_gateway_configured(self) -> None:
        if not self.is_auth_gateway_configured:
            raise AppError(
                code="AUTH_UPSTREAM_UNCONFIGURED",
                message="Supabase Auth gateway credentials are not configured on the server.",
                status_code=503,
            )

    @staticmethod
    def _extract_error_message(resp: httpx.Response, fallback: str) -> str:
        try:
            body = resp.json()
        except ValueError:
            return fallback
        if isinstance(body, dict):
            msg = (
                body.get("error_description")
                or body.get("msg")
                or body.get("message")
                or body.get("error")
            )
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
        return fallback

    @staticmethod
    def _parse_session(data: Any) -> SupabaseAuthSession:
        if not isinstance(data, dict):
            raise AppError(
                code="AUTH_UPSTREAM_INVALID",
                message="Invalid authentication payload received from Supabase.",
                status_code=502,
            )
        access_token = str(data.get("access_token") or "").strip()
        refresh_token = str(data.get("refresh_token") or "").strip()
        user = data.get("user")
        if not access_token or not isinstance(user, dict) or not user.get("id"):
            raise AppError(
                code="AUTH_UPSTREAM_INVALID",
                message="Supabase did not return a valid session token.",
                status_code=502,
            )
        try:
            uid = uuid.UUID(str(user["id"]))
        except ValueError as exc:
            raise AppError(
                code="AUTH_UPSTREAM_INVALID",
                message="Supabase returned a malformed user identifier.",
                status_code=502,
            ) from exc

        raw_email = user.get("email")
        email = str(raw_email).strip().lower() if raw_email else None
        raw_exp = data.get("expires_in", 3600)
        expires_in = int(raw_exp) if isinstance(raw_exp, int | float) else 3600
        token_type = str(data.get("token_type") or "bearer").strip() or "bearer"

        return SupabaseAuthSession(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
            token_type=token_type,
            auth_user_id=uid,
            email=email,
        )

    async def _auth_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        bearer_token: str | None = None,
        error_fallback: str = "Authentication failed.",
        error_status_code: int = 401,
    ) -> httpx.Response:
        self._require_gateway_configured()
        url = f"{self._base_url}{path}"
        headers = {
            "apikey": self._api_key,
            "Content-Type": "application/json",
        }
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.request(method, url, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            logger.warning("Supabase Auth request failed (%s)", type(exc).__name__)
            raise AppError(
                code="AUTH_UPSTREAM_UNAVAILABLE",
                message="Unable to reach authentication service. Please try again.",
                status_code=502,
            ) from exc

        if resp.status_code >= 500:
            logger.warning("Supabase Auth returned HTTP %s on %s", resp.status_code, path)
            raise AppError(
                code="AUTH_UPSTREAM_ERROR",
                message="Authentication service returned an upstream error.",
                status_code=502,
            )
        if resp.status_code >= 400:
            msg = self._extract_error_message(resp, error_fallback)
            raise AppError(
                code="AUTH_FAILED",
                message=msg,
                status_code=error_status_code,
            )
        return resp

    async def ensure_user_exists(self, email: str) -> bool:
        """Create a confirmed Supabase Auth user if missing; returns True if ready."""
        if not self.is_configured:
            return False

        url = f"{self._base_url}/auth/v1/admin/users"
        headers = {
            "Authorization": f"Bearer {self._service_key}",
            "apikey": self._service_key,
            "Content-Type": "application/json",
        }
        payload = {"email": email.strip().lower(), "email_confirm": True}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Supabase Auth Admin check failed (%s)", type(exc).__name__)
            return False

        if resp.status_code in (200, 201, 422):
            return True

        logger.warning(
            "Supabase Auth Admin returned unexpected status %s during user provisioning",
            resp.status_code,
        )
        return False

    async def generate_email_otp(
        self,
        *,
        email: str,
        link_type: Literal["magiclink", "recovery"],
    ) -> str | None:
        """Generate a Supabase OTP without Supabase sending an email."""
        if not self.is_configured:
            return None

        url = f"{self._base_url}/auth/v1/admin/generate_link"
        headers = {
            "Authorization": f"Bearer {self._service_key}",
            "apikey": self._service_key,
            "Content-Type": "application/json",
        }
        payload = {
            "type": link_type,
            "email": email.strip().lower(),
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Supabase generate_link failed (%s)", type(exc).__name__)
            return None

        if resp.status_code not in (200, 201):
            logger.warning("Supabase generate_link returned status %s", resp.status_code)
            return None

        data = resp.json()
        otp = data.get("email_otp") or (data.get("properties") or {}).get("email_otp")
        return str(otp) if otp else None

    async def send_email_otp(
        self,
        *,
        email: str,
        purpose: Literal["activation", "recovery"],
    ) -> bool:
        """Trigger Supabase's built-in mailer from FastAPI when Resend is unconfigured."""
        if not self.is_auth_gateway_configured:
            return False

        normalized = email.strip().lower()
        path = "/auth/v1/recover" if purpose == "recovery" else "/auth/v1/otp"
        body = (
            {"email": normalized}
            if purpose == "recovery"
            else {"email": normalized, "create_user": True}
        )
        await self._auth_request(
            "POST",
            path,
            json_body=body,
            error_fallback="Unable to send verification email.",
            error_status_code=502,
        )
        return True

    async def sign_in_with_password(
        self,
        *,
        email: str,
        password: str,
    ) -> SupabaseAuthSession:
        resp = await self._auth_request(
            "POST",
            "/auth/v1/token?grant_type=password",
            json_body={"email": email.strip().lower(), "password": password},
            error_fallback="Invalid work email or password.",
            error_status_code=401,
        )
        return self._parse_session(resp.json())

    async def sign_in_with_id_token(
        self,
        *,
        provider: str,
        id_token: str,
        access_token: str | None = None,
    ) -> SupabaseAuthSession:
        body: dict[str, Any] = {"provider": provider, "id_token": id_token}
        if access_token:
            body["access_token"] = access_token
        resp = await self._auth_request(
            "POST",
            "/auth/v1/token?grant_type=id_token",
            json_body=body,
            error_fallback="Google sign-in verification failed.",
            error_status_code=401,
        )
        return self._parse_session(resp.json())

    async def verify_email_otp(
        self,
        *,
        email: str,
        token: str,
        purpose: Literal["activation", "recovery"],
    ) -> SupabaseAuthSession:
        normalized = email.strip().lower()
        trimmed_token = token.strip()
        candidate_types = (
            ["recovery"] if purpose == "recovery" else ["magiclink", "email", "invite", "signup"]
        )
        last_error: AppError | None = None
        for otp_type in candidate_types:
            try:
                resp = await self._auth_request(
                    "POST",
                    "/auth/v1/verify",
                    json_body={
                        "type": otp_type,
                        "email": normalized,
                        "token": trimmed_token,
                    },
                    error_fallback="Invalid or expired verification OTP.",
                    error_status_code=401,
                )
                return self._parse_session(resp.json())
            except AppError as exc:
                if exc.status_code >= 500:
                    raise
                last_error = exc
        raise last_error or AppError(
            code="INVALID_OTP",
            message="Invalid or expired verification OTP.",
            status_code=401,
        )

    async def update_user_password(
        self,
        *,
        access_token: str,
        new_password: str,
    ) -> None:
        await self._auth_request(
            "PUT",
            "/auth/v1/user",
            json_body={"password": new_password},
            bearer_token=access_token,
            error_fallback="Could not update account password.",
            error_status_code=400,
        )

    async def refresh_session(
        self,
        *,
        refresh_token: str,
    ) -> SupabaseAuthSession:
        resp = await self._auth_request(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            json_body={"refresh_token": refresh_token},
            error_fallback="Session expired. Please sign in again.",
            error_status_code=401,
        )
        return self._parse_session(resp.json())

    async def sign_out(self, *, access_token: str) -> None:
        if not self.is_auth_gateway_configured or not access_token.strip():
            return
        try:
            await self._auth_request(
                "POST",
                "/auth/v1/logout",
                bearer_token=access_token,
                error_fallback="Sign out failed.",
                error_status_code=400,
            )
        except AppError:
            # Local session cleanup should still proceed if token is already expired.
            return

    async def set_user_banned(self, *, auth_user_id: uuid.UUID, banned: bool) -> bool:
        """Ban or unban an existing Supabase Auth user to revoke/restore access."""
        if not self.is_configured:
            return False
        url = f"{self._base_url}/auth/v1/admin/users/{auth_user_id}"
        headers = {
            "Authorization": f"Bearer {self._service_key}",
            "apikey": self._service_key,
            "Content-Type": "application/json",
        }
        payload = {"ban_duration": "876000h" if banned else "none"}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.put(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Supabase Admin ban update failed (%s)", type(exc).__name__)
            return False
        if resp.status_code not in (200, 201):
            logger.warning(
                "Supabase Admin returned status %s updating ban state",
                resp.status_code,
            )
            return False
        return True
