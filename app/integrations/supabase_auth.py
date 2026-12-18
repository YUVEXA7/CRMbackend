import logging
from typing import Literal, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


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


class SupabaseAuthAdminClient:
    """Server-side Supabase Auth Admin helper for pre-creating provisioned users."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.SUPABASE_URL.rstrip("/")
        self._service_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._service_key and "example.supabase.co" not in self._base_url)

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
