import base64
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol
from urllib.parse import quote

import httpx
import jwt

from app.core.config import Settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

DIRECTORY_SCOPE = "https://www.googleapis.com/auth/admin.directory.user.readonly"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"


@dataclass(frozen=True)
class WorkspaceUser:
    email: str
    full_name: str
    department: str
    title: str
    phone: str
    suspended: bool
    is_admin: bool


@dataclass(frozen=True)
class WorkspaceDriveFile:
    id: str
    name: str
    mime_type: str
    web_view_link: str | None = None
    modified_time: str | None = None


class GoogleWorkspaceProtocol(Protocol):
    @property
    def is_service_account_configured(self) -> bool: ...

    @property
    def is_calendar_configured(self) -> bool: ...

    @property
    def is_drive_configured(self) -> bool: ...

    async def list_directory_users(self) -> list[WorkspaceUser]: ...

    async def sync_leave_event(
        self,
        *,
        leave_id: uuid.UUID,
        employee_name: str,
        leave_type: str,
        start_date: date,
        end_date: date,
        day_portion: str,
    ) -> str: ...

    async def sync_holiday_event(
        self,
        *,
        name: str,
        holiday_date: date,
        description: str | None = None,
    ) -> str: ...

    async def upload_document(
        self,
        *,
        file_name: str,
        mime_type: str,
        content: bytes,
        description: str = "",
    ) -> WorkspaceDriveFile: ...

    async def list_drive_files(self, *, limit: int = 25) -> list[WorkspaceDriveFile]: ...


class GoogleWorkspaceClient:
    """Async Google Workspace client signed via RS256 Domain-Wide Delegation."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client_email = (settings.GOOGLE_WORKSPACE_CLIENT_EMAIL or "").strip()
        raw_key = (settings.GOOGLE_WORKSPACE_PRIVATE_KEY or "").strip()
        self._private_key = raw_key.replace("\\n", "\n") if raw_key else ""
        self._admin_email = (settings.GOOGLE_WORKSPACE_ADMIN_EMAIL or "").strip().lower()
        self._domain = (
            settings.GOOGLE_WORKSPACE_DOMAIN or settings.ALLOWED_EMAIL_DOMAIN or "yuvexa.co.in"
        ).strip().lower()
        self._calendar_id = (settings.GOOGLE_WORKSPACE_CALENDAR_ID or "primary").strip()
        self._drive_folder_id = (settings.GOOGLE_WORKSPACE_DRIVE_FOLDER_ID or "").strip() or None
        self._transport = transport
        self._token_cache: dict[tuple[str, ...], tuple[str, float]] = {}

    @property
    def domain(self) -> str:
        return self._domain

    @property
    def calendar_id(self) -> str:
        return self._calendar_id

    @property
    def drive_folder_id(self) -> str | None:
        return self._drive_folder_id

    @property
    def is_service_account_configured(self) -> bool:
        return bool(self._client_email and self._private_key and self._admin_email)

    @property
    def is_calendar_configured(self) -> bool:
        return bool(self.is_service_account_configured and self._calendar_id)

    @property
    def is_drive_configured(self) -> bool:
        return bool(self.is_service_account_configured and self._drive_folder_id)

    def _require_configured(self, *, require_drive: bool = False) -> None:
        if not self.is_service_account_configured:
            raise AppError(
                code="GOOGLE_WORKSPACE_NOT_CONFIGURED",
                message=(
                    "Google Workspace Service Account credentials "
                    "(GOOGLE_WORKSPACE_CLIENT_EMAIL, GOOGLE_WORKSPACE_PRIVATE_KEY, "
                    "GOOGLE_WORKSPACE_ADMIN_EMAIL) are not configured on the server."
                ),
                status_code=503,
            )
        if require_drive and not self._drive_folder_id:
            raise AppError(
                code="GOOGLE_DRIVE_FOLDER_NOT_CONFIGURED",
                message="GOOGLE_WORKSPACE_DRIVE_FOLDER_ID is not configured on the server.",
                status_code=503,
            )

    def _new_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=15.0, transport=self._transport)

    async def _get_access_token(self, scopes: list[str]) -> str:
        self._require_configured()
        key = tuple(sorted(scopes))
        now = time.time()
        cached = self._token_cache.get(key)
        if cached and cached[1] - 60 > now:
            return cached[0]

        iat = int(now)
        assertion = jwt.encode(
            {
                "iss": self._client_email,
                "sub": self._admin_email,
                "scope": " ".join(key),
                "aud": "https://oauth2.googleapis.com/token",
                "iat": iat,
                "exp": iat + 3600,
            },
            self._private_key,
            algorithm="RS256",
        )
        try:
            async with self._new_client() as client:
                resp = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                        "assertion": assertion,
                    },
                )
        except httpx.HTTPError as exc:
            logger.warning("Google OAuth token request failed (%s)", type(exc).__name__)
            raise AppError(
                code="GOOGLE_AUTH_UNAVAILABLE",
                message="Unable to reach Google OAuth token endpoint.",
                status_code=502,
            ) from exc

        if resp.status_code >= 400:
            logger.warning("Google OAuth token rejected with HTTP %s", resp.status_code)
            raise AppError(
                code="GOOGLE_AUTH_REJECTED",
                message=(
                    "Google Workspace rejected Domain-Wide Delegation credentials. "
                    "Verify Service Account key and Admin Console API scopes."
                ),
                status_code=502,
            )

        data = resp.json()
        token = str(data.get("access_token") or "").strip()
        if not token:
            raise AppError(
                code="GOOGLE_AUTH_INVALID",
                message="Google OAuth did not return an access token.",
                status_code=502,
            )
        expires_in = int(data.get("expires_in") or 3600)
        self._token_cache[key] = (token, now + expires_in)
        return token

    async def _request(
        self,
        method: str,
        url: str,
        *,
        scopes: list[str],
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        token = await self._get_access_token(scopes)
        headers = {"Authorization": f"Bearer {token}", **(extra_headers or {})}
        try:
            async with self._new_client() as client:
                return await client.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    json=json_body,
                    content=content,
                )
        except httpx.HTTPError as exc:
            logger.warning("Google Workspace API error (%s)", type(exc).__name__)
            raise AppError(
                code="GOOGLE_WORKSPACE_UNAVAILABLE",
                message="Unable to reach Google Workspace APIs.",
                status_code=502,
            ) from exc

    async def list_directory_users(self) -> list[WorkspaceUser]:
        users: list[WorkspaceUser] = []
        page_token: str | None = None

        while True:
            params: dict[str, Any] = {
                "domain": self._domain,
                "maxResults": 200,
                "projection": "full",
            }
            if page_token:
                params["pageToken"] = page_token

            resp = await self._request(
                "GET",
                "https://admin.googleapis.com/admin/directory/v1/users",
                scopes=[DIRECTORY_SCOPE],
                params=params,
            )
            if resp.status_code >= 400:
                raise AppError(
                    code="GOOGLE_DIRECTORY_FAILED",
                    message=f"Google Directory API returned HTTP {resp.status_code}.",
                    status_code=502,
                )

            payload = resp.json()
            for raw in payload.get("users") or []:
                email = str(raw.get("primaryEmail") or "").strip().lower()
                if not email.endswith(f"@{self._domain}"):
                    continue
                name_obj = raw.get("name") or {}
                full_name = str(
                    name_obj.get("fullName")
                    or f"{name_obj.get('givenName', '')} {name_obj.get('familyName', '')}".strip()
                    or email.split("@", 1)[0].replace(".", " ").title()
                ).strip()
                orgs = raw.get("organizations") or []
                primary_org = orgs[0] if orgs and isinstance(orgs[0], dict) else {}
                org_unit = str(raw.get("orgUnitPath") or "").strip("/").split("/")[-1]
                department = str(
                    primary_org.get("department") or org_unit or "Engineering"
                ).strip()
                title = str(primary_org.get("title") or "Team Member").strip()
                phones = raw.get("phones") or []
                primary_phone = (
                    phones[0].get("value")
                    if phones and isinstance(phones[0], dict)
                    else "+91 90000 00000"
                )
                users.append(
                    WorkspaceUser(
                        email=email,
                        full_name=full_name,
                        department=department or "Engineering",
                        title=title or "Team Member",
                        phone=str(primary_phone or "+91 90000 00000"),
                        suspended=bool(raw.get("suspended", False)),
                        is_admin=bool(raw.get("isAdmin", False)),
                    )
                )

            page_token = payload.get("nextPageToken")
            if not page_token:
                break

        return users

    @staticmethod
    def _calendar_event_id(prefix: str, seed: str) -> str:
        # Google Calendar requires lowercase base32hex characters [a-v0-9] (5..1024 chars).
        digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()
        return f"{prefix}{digest}"

    async def _upsert_all_day_event(
        self,
        *,
        event_id: str,
        summary: str,
        start_date: date,
        end_date_inclusive: date,
        description: str,
    ) -> str:
        cal = quote(self._calendar_id, safe="")
        base_url = f"https://www.googleapis.com/calendar/v3/calendars/{cal}/events"
        body = {
            "id": event_id,
            "summary": summary,
            "description": description,
            "start": {"date": start_date.isoformat()},
            # Google Calendar all-day event end.date is exclusive.
            "end": {"date": (end_date_inclusive + timedelta(days=1)).isoformat()},
            "transparency": "transparent",
        }
        resp = await self._request(
            "POST",
            base_url,
            scopes=[CALENDAR_SCOPE],
            json_body=body,
        )
        if resp.status_code == 409:
            resp = await self._request(
                "PATCH",
                f"{base_url}/{event_id}",
                scopes=[CALENDAR_SCOPE],
                json_body={k: v for k, v in body.items() if k != "id"},
            )
            action = "updated"
        else:
            action = "created"

        if resp.status_code >= 400:
            raise AppError(
                code="GOOGLE_CALENDAR_FAILED",
                message=f"Google Calendar API returned HTTP {resp.status_code}.",
                status_code=502,
            )
        return action

    async def sync_leave_event(
        self,
        *,
        leave_id: uuid.UUID,
        employee_name: str,
        leave_type: str,
        start_date: date,
        end_date: date,
        day_portion: str,
    ) -> str:
        event_id = self._calendar_event_id("crmleave", leave_id.hex)
        return await self._upsert_all_day_event(
            event_id=event_id,
            summary=f"OOO: {employee_name} ({leave_type})",
            start_date=start_date,
            end_date_inclusive=end_date,
            description=f"Approved leave via YUVEXA CRM • Portion: {day_portion}",
        )

    async def sync_holiday_event(
        self,
        *,
        name: str,
        holiday_date: date,
        description: str | None = None,
    ) -> str:
        event_id = self._calendar_event_id("crmhol", f"{holiday_date.isoformat()}:{name}")
        return await self._upsert_all_day_event(
            event_id=event_id,
            summary=f"YUVEXA Holiday: {name}",
            start_date=holiday_date,
            end_date_inclusive=holiday_date,
            description=description or "Official organization holiday synced from YUVEXA CRM.",
        )

    async def upload_document(
        self,
        *,
        file_name: str,
        mime_type: str,
        content: bytes,
        description: str = "",
    ) -> WorkspaceDriveFile:
        self._require_configured(require_drive=True)
        boundary = f"yuvexa_{uuid.uuid4().hex}"
        metadata = json.dumps(
            {
                "name": file_name,
                "parents": [self._drive_folder_id],
                "description": description or "Uploaded from YUVEXA CRM",
            }
        ).encode("utf-8")
        encoded_bytes = base64.b64encode(content)
        body = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode() + metadata + (
            f"\r\n--{boundary}\r\n"
            f"Content-Type: {mime_type}\r\n"
            "Content-Transfer-Encoding: base64\r\n\r\n"
        ).encode() + encoded_bytes + f"\r\n--{boundary}--".encode()

        resp = await self._request(
            "POST",
            "https://www.googleapis.com/upload/drive/v3/files",
            scopes=[DRIVE_SCOPE],
            params={
                "uploadType": "multipart",
                "supportsAllDrives": "true",
                "fields": "id,name,mimeType,webViewLink,modifiedTime",
            },
            content=body,
            extra_headers={
                "Content-Type": f"multipart/related; boundary={boundary}",
            },
        )
        if resp.status_code >= 400:
            raise AppError(
                code="GOOGLE_DRIVE_UPLOAD_FAILED",
                message=f"Google Drive upload returned HTTP {resp.status_code}.",
                status_code=502,
            )
        raw = resp.json()
        return WorkspaceDriveFile(
            id=str(raw.get("id") or ""),
            name=str(raw.get("name") or file_name),
            mime_type=str(raw.get("mimeType") or mime_type),
            web_view_link=raw.get("webViewLink"),
            modified_time=raw.get("modifiedTime"),
        )

    async def list_drive_files(self, *, limit: int = 25) -> list[WorkspaceDriveFile]:
        self._require_configured(require_drive=True)
        resp = await self._request(
            "GET",
            "https://www.googleapis.com/drive/v3/files",
            scopes=[DRIVE_SCOPE],
            params={
                "q": f"'{self._drive_folder_id}' in parents and trashed = false",
                "pageSize": min(max(limit, 1), 100),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
                "fields": "files(id,name,mimeType,webViewLink,modifiedTime)",
                "orderBy": "modifiedTime desc",
            },
        )
        if resp.status_code >= 400:
            raise AppError(
                code="GOOGLE_DRIVE_LIST_FAILED",
                message=f"Google Drive API returned HTTP {resp.status_code}.",
                status_code=502,
            )
        files = resp.json().get("files") or []
        return [
            WorkspaceDriveFile(
                id=str(item.get("id") or ""),
                name=str(item.get("name") or ""),
                mime_type=str(item.get("mimeType") or "application/octet-stream"),
                web_view_link=item.get("webViewLink"),
                modified_time=item.get("modifiedTime"),
            )
            for item in files
        ]
