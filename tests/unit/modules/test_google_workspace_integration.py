import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import get_identity_service
from app.integrations.google_workspace import (
    GoogleWorkspaceClient,
    WorkspaceDriveFile,
    WorkspaceUser,
)
from app.main import create_app
from app.modules.authorization.permissions import RoleCode
from app.modules.identity.service import IdentityService
from app.modules.integrations.router import get_workspace_integration_service
from app.modules.integrations.service import WorkspaceIntegrationService
from tests.unit.authorization.test_rbac import _fake_employee


def _test_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem.decode("utf-8")


def _tok(settings: Settings, auth_uid: uuid.UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(auth_uid),
            "email": "super@yuvexa.co.in",
            "aud": settings.SUPABASE_JWT_AUDIENCE,
            "iss": settings.expected_jwt_issuer,
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )


async def test_google_workspace_client_rs256_directory_calendar_and_drive(
    test_settings: Settings,
) -> None:
    pem = _test_rsa_pem()
    ws_settings = test_settings.model_copy(
        update={
            "GOOGLE_WORKSPACE_DOMAIN": "yuvexa.co.in",
            "GOOGLE_WORKSPACE_CLIENT_EMAIL": "crm@yuvexa-test.iam.gserviceaccount.com",
            "GOOGLE_WORKSPACE_PRIVATE_KEY": pem,
            "GOOGLE_WORKSPACE_ADMIN_EMAIL": "admin@yuvexa.co.in",
            "GOOGLE_WORKSPACE_CALENDAR_ID": "team@group.calendar.google.com",
            "GOOGLE_WORKSPACE_DRIVE_FOLDER_ID": "folder_123",
        }
    )

    seen_urls: list[str] = []
    calendar_posts = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal calendar_posts
        url = str(request.url)
        seen_urls.append(f"{request.method} {url.split('?')[0]}")
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200, json={"access_token": "ya29.mock_token", "expires_in": 3600}
            )
        if url.startswith("https://admin.googleapis.com/admin/directory/v1/users"):
            return httpx.Response(
                200,
                json={
                    "users": [
                        {
                            "primaryEmail": "aanya@yuvexa.co.in",
                            "name": {"fullName": "Aanya Shah"},
                            "organizations": [
                                {"department": "Product Design", "title": "Lead Designer"}
                            ],
                            "phones": [{"value": "+91 98400 12345"}],
                            "suspended": False,
                        },
                        {
                            "primaryEmail": "personal@gmail.com",
                            "name": {"fullName": "External"},
                        },
                    ]
                },
            )
        if url.endswith("/events") and request.method == "POST":
            calendar_posts += 1
            if calendar_posts == 1:
                return httpx.Response(409, json={"error": {"code": 409}})
            return httpx.Response(200, json={"id": "evt_created"})
        if "/events/crmleave" in url and request.method == "PATCH":
            return httpx.Response(200, json={"id": "evt_patched"})
        if url.startswith("https://www.googleapis.com/upload/drive/v3/files"):
            assert request.headers["Content-Type"].startswith("multipart/related; boundary=")
            return httpx.Response(
                200,
                json={
                    "id": "drv_1",
                    "name": "policy.pdf",
                    "mimeType": "application/pdf",
                    "webViewLink": "https://drive.google.com/file/d/drv_1/view",
                },
            )
        if url.startswith("https://www.googleapis.com/drive/v3/files"):
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "drv_1",
                            "name": "policy.pdf",
                            "mimeType": "application/pdf",
                            "webViewLink": "https://drive.google.com/file/d/drv_1/view",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    client = GoogleWorkspaceClient(ws_settings, transport=httpx.MockTransport(_handler))
    assert client.is_service_account_configured is True
    assert client.is_calendar_configured is True
    assert client.is_drive_configured is True

    users = await client.list_directory_users()
    assert len(users) == 1
    assert users[0].email == "aanya@yuvexa.co.in"
    assert users[0].department == "Product Design"

    leave_action = await client.sync_leave_event(
        leave_id=uuid.uuid4(),
        employee_name="Aanya Shah",
        leave_type="Casual Leave",
        start_date=date(2026, 12, 22),
        end_date=date(2026, 12, 23),
        day_portion="Full Day",
    )
    assert leave_action == "updated"

    holiday_action = await client.sync_holiday_event(
        name="Christmas Day",
        holiday_date=date(2026, 12, 25),
    )
    assert holiday_action == "created"

    uploaded = await client.upload_document(
        file_name="policy.pdf",
        mime_type="application/pdf",
        content=b"%PDF-1.4 test",
        description="Handbook",
    )
    assert uploaded.id == "drv_1"

    files = await client.list_drive_files()
    assert len(files) == 1
    assert files[0].name == "policy.pdf"


async def test_google_workspace_endpoints_rbac_and_sync_workflows(
    test_settings: Settings,
) -> None:
    emp_auth = uuid.uuid4()
    admin_auth = uuid.uuid4()
    emp_record = _fake_employee(
        auth_user_id=emp_auth,
        role_code=RoleCode.EMPLOYEE.value,
        status="Active",
    )
    emp_record.work_email = "existing@yuvexa.co.in"
    emp_record.full_name = "Existing Member"
    emp_record.employee_code = "YUV-101"

    admin_record = _fake_employee(
        auth_user_id=admin_auth,
        role_code=RoleCode.SUPER_ADMIN.value,
        status="Active",
    )
    admin_record.work_email = "super@yuvexa.co.in"

    by_email = {
        "existing@yuvexa.co.in": emp_record,
        "super@yuvexa.co.in": admin_record,
    }
    audit_actions: list[str] = []

    class _SyncRepo:
        async def get_employee_by_work_email(self, work_email: str):
            return by_email.get(work_email.strip().lower())

        async def list_employee_codes(self):
            return [e.employee_code for e in by_email.values()]

        async def get_role_by_code(self, code: str):
            return SimpleNamespace(id=uuid.uuid4(), code=code)

        async def get_or_create_department(self, name: str):
            return SimpleNamespace(id=uuid.uuid4(), name=name)

        async def get_or_create_designation(self, title: str):
            return SimpleNamespace(id=uuid.uuid4(), title=title)

        async def create_employee(self, employee):
            employee.id = uuid.uuid4()
            employee.department = SimpleNamespace(name="Product")
            employee.designation = SimpleNamespace(title="PM")
            by_email[employee.work_email] = employee
            return employee

        async def initialize_leave_balances(self, employee_id: uuid.UUID, years: set[int]):
            return None

        async def list_holidays(self, year: int):
            return [
                SimpleNamespace(
                    name="Republic Day",
                    holiday_date=date(year, 1, 26),
                    description="National Holiday",
                )
            ]

        async def list_approved_leaves(self, start_date: date, end_date: date):
            return [
                SimpleNamespace(
                    id=uuid.uuid4(),
                    employee=SimpleNamespace(full_name="Existing Member"),
                    leave_type=SimpleNamespace(name="Casual Leave"),
                    start_date=date(start_date.year, 2, 10),
                    end_date=date(start_date.year, 2, 11),
                    day_portion="Full Day",
                )
            ]

        async def add_audit_log(self, log):
            audit_actions.append(log.action)

        async def flush(self):
            return None

    class _FakeWorkspace:
        is_service_account_configured = True
        is_calendar_configured = True
        is_drive_configured = True

        async def list_directory_users(self):
            return [
                WorkspaceUser(
                    email="existing@yuvexa.co.in",
                    full_name="Existing Member",
                    department="Engineering",
                    title="Engineer",
                    phone="+91 90000 00001",
                    suspended=True,
                    is_admin=False,
                ),
                WorkspaceUser(
                    email="new.hire@yuvexa.co.in",
                    full_name="Karthik Subramanian",
                    department="Product",
                    title="PM",
                    phone="+91 90000 00002",
                    suspended=False,
                    is_admin=False,
                ),
            ]

        async def sync_holiday_event(self, **kwargs):
            return "created"

        async def sync_leave_event(self, **kwargs):
            return "updated"

        async def list_drive_files(self, *, limit: int = 25):
            return [
                WorkspaceDriveFile(
                    id="drive_f1",
                    name="Onboarding_Handbook.pdf",
                    mime_type="application/pdf",
                    web_view_link="https://drive.google.com/file/d/drive_f1/view",
                )
            ]

    class _IdentityRepo:
        async def get_employee_by_auth_user_id(self, uid: uuid.UUID):
            if uid == emp_auth:
                return emp_record
            if uid == admin_auth:
                return admin_record
            return None

    ws_settings = test_settings.model_copy(
        update={
            "GOOGLE_WORKSPACE_DOMAIN": "yuvexa.co.in",
            "GOOGLE_WORKSPACE_ADMIN_EMAIL": "super@yuvexa.co.in",
            "GOOGLE_WORKSPACE_DRIVE_FOLDER_ID": "folder_123",
        }
    )
    app = create_app(ws_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_IdentityRepo())
    app.dependency_overrides[get_workspace_integration_service] = (
        lambda: WorkspaceIntegrationService(_SyncRepo(), _FakeWorkspace(), ws_settings)
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        emp_headers = {"Authorization": f"Bearer {_tok(ws_settings, emp_auth)}"}
        admin_headers = {"Authorization": f"Bearer {_tok(ws_settings, admin_auth)}"}

        # Employee blocked from Workspace Admin endpoints
        assert (
            await client.get("/api/v1/integrations/google-workspace/status", headers=emp_headers)
        ).status_code == 403

        status_resp = await client.get(
            "/api/v1/integrations/google-workspace/status", headers=admin_headers
        )
        assert status_resp.status_code == 200
        assert status_resp.json()["data"]["service_account_configured"] is True

        dir_resp = await client.post(
            "/api/v1/integrations/google-workspace/directory/sync", headers=admin_headers
        )
        assert dir_resp.status_code == 200
        dir_data = dir_resp.json()["data"]
        assert dir_data["created"] == 1
        assert dir_data["updated"] == 1
        assert dir_data["suspended"] == 1
        assert emp_record.status == "Suspended"
        assert by_email["new.hire@yuvexa.co.in"].employee_code == "YUV-105"

        cal_resp = await client.post(
            "/api/v1/integrations/google-workspace/calendar/sync?year=2026",
            headers=admin_headers,
        )
        assert cal_resp.status_code == 200
        assert cal_resp.json()["data"]["holidays_synced"] == 1
        assert cal_resp.json()["data"]["leaves_synced"] == 1
        assert cal_resp.json()["data"]["created"] == 1
        assert cal_resp.json()["data"]["updated"] == 1

        drive_resp = await client.get(
            "/api/v1/integrations/google-workspace/drive/files", headers=admin_headers
        )
        assert drive_resp.status_code == 200
        assert drive_resp.json()["data"][0]["name"] == "Onboarding_Handbook.pdf"
        assert audit_actions == [
            "GOOGLE_WORKSPACE_DIRECTORY_SYNC",
            "GOOGLE_WORKSPACE_CALENDAR_SYNC",
        ]
