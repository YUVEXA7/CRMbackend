from typing import Protocol

import httpx

from app.core.config import Settings
from app.core.exceptions import AppError


class StorageClient(Protocol):
    async def upload_object(
        self, *, bucket: str, object_path: str, content: bytes, content_type: str
    ) -> None: ...
    async def create_signed_download_url(
        self, *, bucket: str, object_path: str, expires_in: int = 60
    ) -> str: ...
    async def delete_object(self, *, bucket: str, object_path: str) -> None: ...


class SupabaseStorageClient:
    """Private Supabase Storage client using server-side service role key."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.SUPABASE_URL.rstrip("/")
        self._service_key = settings.SUPABASE_SERVICE_ROLE_KEY or ""

    def _headers(self) -> dict[str, str]:
        if not self._service_key:
            raise AppError(
                code="STORAGE_NOT_CONFIGURED",
                message="Document storage service is not configured.",
                status_code=503,
            )
        return {
            "Authorization": f"Bearer {self._service_key}",
            "apikey": self._service_key,
        }

    async def upload_object(
        self, *, bucket: str, object_path: str, content: bytes, content_type: str
    ) -> None:
        url = f"{self._base_url}/storage/v1/object/{bucket}/{object_path}"
        headers = {**self._headers(), "Content-Type": content_type, "x-upsert": "false"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, content=content)
        if resp.status_code >= 400:
            raise AppError(
                code="STORAGE_UPLOAD_FAILED",
                message="Failed to upload document to private storage.",
                status_code=502,
            )

    async def create_signed_download_url(
        self, *, bucket: str, object_path: str, expires_in: int = 60
    ) -> str:
        url = f"{self._base_url}/storage/v1/object/sign/{bucket}/{object_path}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers=self._headers(), json={"expiresIn": expires_in})
        if resp.status_code >= 400:
            raise AppError(
                code="STORAGE_SIGN_FAILED",
                message="Failed to generate signed document URL.",
                status_code=502,
            )
        signed_path = resp.json().get("signedURL") or ""
        return f"{self._base_url}/storage/v1{signed_path}"

    async def delete_object(self, *, bucket: str, object_path: str) -> None:
        url = f"{self._base_url}/storage/v1/object/{bucket}/{object_path}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.delete(url, headers=self._headers())
