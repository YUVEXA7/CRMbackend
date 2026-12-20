import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import jwt
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import (
    get_identity_service,
    require_permissions,
    require_roles,
)
from app.core.exceptions import AppError
from app.integrations.resend_email import ResendEmailClient
from app.integrations.supabase_auth import SupabaseAuthSession
from app.main import create_app
from app.modules.auth.router import get_auth_admin_client, get_email_client
from app.modules.authorization.permissions import (
    ROLE_PERMISSION_MATRIX,
    PermissionCode,
    RoleCode,
)
from app.modules.identity.service import IdentityService
from tests.unit.authorization.test_rbac import _fake_employee


def _build_token(settings: Settings, auth_user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(auth_user_id),
            "email": "user@yuvexa.co.in",
            "aud": settings.SUPABASE_JWT_AUDIENCE,
            "iss": settings.expected_jwt_issuer,
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )


async def test_auth_me_and_permissions_enforce_auth_and_rbac(
    test_settings: Settings,
) -> None:
    emp_auth_id = uuid.uuid4()
    hr_auth_id = uuid.uuid4()
    inactive_auth_id = uuid.uuid4()

    records = {
        emp_auth_id: _fake_employee(auth_user_id=emp_auth_id, role_code=RoleCode.EMPLOYEE.value),
        hr_auth_id: _fake_employee(auth_user_id=hr_auth_id, role_code=RoleCode.HR_ADMIN.value),
        inactive_auth_id: _fake_employee(
            auth_user_id=inactive_auth_id,
            role_code=RoleCode.EMPLOYEE.value,
            status="Inactive",
        ),
    }

    class _MockRepo:
        async def get_employee_by_auth_user_id(self, uid: uuid.UUID):
            return records.get(uid)

    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_MockRepo())

    protected = APIRouter()

    @protected.get("/_test/hr-only")
    async def hr_only(
        _=Depends(require_roles(RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)),
        __=Depends(require_permissions(PermissionCode.PAYROLL_ADMINISTER)),
    ) -> dict[str, bool]:
        return {"ok": True}

    app.include_router(protected)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Unauthenticated -> 401
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await client.get("/api/v1/auth/permissions")).status_code == 401

        # Unmapped Supabase user -> 403
        unmapped_token = _build_token(test_settings, uuid.uuid4())
        assert (
            await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {unmapped_token}"},
            )
        ).status_code == 403

        # Inactive employee -> 403
        inactive_token = _build_token(test_settings, inactive_auth_id)
        assert (
            await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {inactive_token}"},
            )
        ).status_code == 403

        # Valid employee -> 200 on /me and /permissions, 403 on HR route even with spoofed headers
        emp_token = _build_token(test_settings, emp_auth_id)
        me_resp = await client.get(
            "/api/v1/auth/me",
            headers={
                "Authorization": f"Bearer {emp_token}",
                "X-User-Role": "super_admin",
                "X-Employee-Id": str(uuid.uuid4()),
            },
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["data"]["role"] == "employee"

        perm_resp = await client.get(
            "/api/v1/auth/permissions",
            headers={"Authorization": f"Bearer {emp_token}"},
        )
        assert perm_resp.status_code == 200
        assert perm_resp.json()["data"]["is_admin_access"] is False
        assert len(perm_resp.json()["data"]["permissions"]) == len(
            ROLE_PERMISSION_MATRIX[RoleCode.EMPLOYEE]
        )

        denied_resp = await client.get(
            "/_test/hr-only?role=super_admin",
            headers={
                "Authorization": f"Bearer {emp_token}",
                "X-User-Role": "super_admin",
            },
        )
        assert denied_resp.status_code == 403

        # HR Admin -> 200 on HR route
        hr_token = _build_token(test_settings, hr_auth_id)
        allowed_resp = await client.get(
            "/_test/hr-only",
            headers={"Authorization": f"Bearer {hr_token}"},
        )
        assert allowed_resp.status_code == 200


async def test_otp_authorize_requires_active_provisioned_yuvexa_employee(
    test_settings: Settings,
) -> None:
    active_emp = _fake_employee(
        auth_user_id=uuid.uuid4(),
        role_code=RoleCode.EMPLOYEE.value,
        status="Active",
    )
    active_emp.work_email = "active.user@yuvexa.co.in"
    inactive_emp = _fake_employee(
        auth_user_id=uuid.uuid4(),
        role_code=RoleCode.EMPLOYEE.value,
        status="Inactive",
    )
    inactive_emp.work_email = "inactive.user@yuvexa.co.in"
    by_email = {
        active_emp.work_email: active_emp,
        inactive_emp.work_email: inactive_emp,
    }

    class _PreloginRepo:
        async def get_employee_by_auth_user_id(self, uid: uuid.UUID):
            return None

        async def get_employee_by_work_email(self, work_email: str):
            return by_email.get(work_email.strip().lower())

    ensured_emails: list[str] = []

    class _StubAuthAdmin:
        is_configured = True

        async def ensure_user_exists(self, email: str) -> bool:
            ensured_emails.append(email)
            return True

    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_PreloginRepo())
    app.dependency_overrides[get_auth_admin_client] = lambda: _StubAuthAdmin()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        bad_domain = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "user@gmail.com", "purpose": "activation"},
        )
        assert bad_domain.status_code == 403

        unprovisioned = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "unknown@yuvexa.co.in", "purpose": "activation"},
        )
        assert unprovisioned.status_code == 403

        inactive = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "inactive.user@yuvexa.co.in", "purpose": "recovery"},
        )
        assert inactive.status_code == 403

        activated = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "  Active.User@yuvexa.co.in ", "purpose": "activation"},
        )
        assert activated.status_code == 200
        assert activated.json()["data"]["allowed"] is True
        assert activated.json()["data"]["work_email"] == "active.user@yuvexa.co.in"
        assert activated.json()["data"]["supabase_user_provisioned"] is True
        assert ensured_emails == ["active.user@yuvexa.co.in"]

        recovery = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "active.user@yuvexa.co.in", "purpose": "recovery"},
        )
        assert recovery.status_code == 200
        assert recovery.json()["data"]["purpose"] == "recovery"
        assert recovery.json()["data"]["supabase_user_provisioned"] is False
        assert ensured_emails == ["active.user@yuvexa.co.in"]


async def test_otp_authorize_dispatches_via_resend_when_configured(
    test_settings: Settings,
) -> None:
    emp = _fake_employee(
        auth_user_id=uuid.uuid4(),
        role_code=RoleCode.EMPLOYEE.value,
        status="Active",
    )
    emp.work_email = "aanya@yuvexa.co.in"
    emp.full_name = "Aanya Shah"

    class _Repo:
        async def get_employee_by_auth_user_id(self, uid: uuid.UUID):
            return None

        async def get_employee_by_work_email(self, work_email: str):
            return emp if work_email.strip().lower() == emp.work_email else None

    link_calls: list[tuple[str, str]] = []

    class _AuthAdminStub:
        is_configured = True

        async def ensure_user_exists(self, email: str) -> bool:
            return True

        async def generate_email_otp(self, *, email: str, link_type: str) -> str | None:
            link_calls.append((email, link_type))
            return "482910"

    sent_payloads: list[dict] = []
    next_status = 200

    def _resend_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["Authorization"] == "Bearer re_test_key_123"
        sent_payloads.append(json.loads(request.content.decode("utf-8")))
        if next_status >= 400:
            return httpx.Response(next_status, json={"message": "Forbidden"})
        return httpx.Response(200, json={"id": "email_123"})

    resend_settings = test_settings.model_copy(
        update={
            "RESEND_API_KEY": "re_test_key_123",
            "RESEND_FROM_EMAIL": "YUVEXA Workspace <no-reply@yuvexa.co.in>",
        }
    )
    email_client = ResendEmailClient(
        resend_settings,
        transport=httpx.MockTransport(_resend_handler),
    )

    app = create_app(resend_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_Repo())
    app.dependency_overrides[get_auth_admin_client] = lambda: _AuthAdminStub()
    app.dependency_overrides[get_email_client] = lambda: email_client

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        act = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "aanya@yuvexa.co.in", "purpose": "activation"},
        )
        assert act.status_code == 200
        assert act.json()["data"]["email_sent"] is True

        rec = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "aanya@yuvexa.co.in", "purpose": "recovery"},
        )
        assert rec.status_code == 200
        assert rec.json()["data"]["email_sent"] is True

        assert link_calls == [
            ("aanya@yuvexa.co.in", "magiclink"),
            ("aanya@yuvexa.co.in", "recovery"),
        ]
        assert len(sent_payloads) == 2
        assert sent_payloads[0]["to"] == ["aanya@yuvexa.co.in"]
        assert "YUVEXA Account Activation OTP" in sent_payloads[0]["subject"]
        assert "https://api.yuvexa.co.in/static/yuvexa-logo.png" in sent_payloads[0]["html"]
        assert "482910" in sent_payloads[0]["html"]
        assert "YUVEXA Password Reset OTP" in sent_payloads[1]["subject"]
        assert "482910" in sent_payloads[1]["text"]

        welcome_ok = await email_client.send_welcome_email(
            to_email="aanya@yuvexa.co.in",
            full_name="Aanya Shah",
            employee_code="YUV-104",
            department="Product Design",
            designation="Senior Product Designer",
        )
        assert welcome_ok is True
        assert "Welcome to YUVEXA" in sent_payloads[2]["subject"]

        next_status = 403
        failed = await client.post(
            "/api/v1/auth/otp/authorize",
            json={"work_email": "aanya@yuvexa.co.in", "purpose": "activation"},
        )
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"


async def test_fastapi_supabase_auth_proxy_endpoints(
    test_settings: Settings,
) -> None:
    emp_auth_id = uuid.uuid4()
    emp = _fake_employee(
        auth_user_id=emp_auth_id,
        role_code=RoleCode.HR_ADMIN.value,
        status="Active",
    )
    emp.work_email = "hr.lead@yuvexa.co.in"
    emp.full_name = "Nisha Rao"

    class _Repo:
        async def get_employee_by_auth_user_id(self, uid: uuid.UUID):
            return emp if uid == emp_auth_id else None

        async def get_employee_by_work_email(self, work_email: str):
            return emp if work_email.strip().lower() == emp.work_email else None

    valid_access_token = _build_token(test_settings, emp_auth_id)
    calls: list[str] = []

    class _AuthProxyStub:
        is_configured = True

        async def sign_in_with_password(self, *, email: str, password: str) -> SupabaseAuthSession:
            calls.append(f"password:{email}")
            if password != "Yuvexa@2026":
                raise AppError(
                    code="AUTH_FAILED",
                    message="Invalid login credentials",
                    status_code=401,
                )
            return SupabaseAuthSession(
                access_token=valid_access_token,
                refresh_token="refresh_1",
                expires_in=3600,
                token_type="bearer",
                auth_user_id=emp_auth_id,
                email=email,
            )

        async def sign_in_with_id_token(
            self,
            *,
            provider: str,
            id_token: str,
            access_token: str | None = None,
        ) -> SupabaseAuthSession:
            calls.append(f"google:{provider}")
            if id_token.startswith("external_"):
                return SupabaseAuthSession(
                    access_token=valid_access_token,
                    refresh_token="refresh_ext",
                    expires_in=3600,
                    token_type="bearer",
                    auth_user_id=uuid.uuid4(),
                    email="outsider@gmail.com",
                )
            return SupabaseAuthSession(
                access_token=valid_access_token,
                refresh_token="refresh_google",
                expires_in=3600,
                token_type="bearer",
                auth_user_id=emp_auth_id,
                email=emp.work_email,
            )

        async def verify_email_otp(
            self,
            *,
            email: str,
            token: str,
            purpose: str,
        ) -> SupabaseAuthSession:
            calls.append(f"otp_verify:{purpose}:{email}:{token}")
            if token != "482910":
                raise AppError(
                    code="INVALID_OTP",
                    message="Invalid or expired verification OTP.",
                    status_code=401,
                )
            return SupabaseAuthSession(
                access_token=valid_access_token,
                refresh_token="refresh_otp",
                expires_in=3600,
                token_type="bearer",
                auth_user_id=emp_auth_id,
                email=email,
            )

        async def update_user_password(self, *, access_token: str, new_password: str) -> None:
            calls.append(f"password_update:{len(new_password)}")

        async def refresh_session(self, *, refresh_token: str) -> SupabaseAuthSession:
            calls.append(f"refresh:{refresh_token}")
            return SupabaseAuthSession(
                access_token=valid_access_token,
                refresh_token="refresh_2",
                expires_in=3600,
                token_type="bearer",
                auth_user_id=emp_auth_id,
                email=emp.work_email,
            )

        async def sign_out(self, *, access_token: str) -> None:
            calls.append("sign_out")

    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_Repo())
    app.dependency_overrides[get_auth_admin_client] = lambda: _AuthProxyStub()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Unprovisioned user rejected before calling Supabase
        blocked = await client.post(
            "/api/v1/auth/login",
            json={"work_email": "unknown@yuvexa.co.in", "password": "Yuvexa@2026"},
        )
        assert blocked.status_code == 403
        assert calls == []

        # Wrong password surfaced cleanly as 401
        bad_pw = await client.post(
            "/api/v1/auth/login",
            json={"work_email": "hr.lead@yuvexa.co.in", "password": "WrongPassword1"},
        )
        assert bad_pw.status_code == 401

        # Valid login via FastAPI proxy returns token + identity
        ok_login = await client.post(
            "/api/v1/auth/login",
            json={"work_email": "hr.lead@yuvexa.co.in", "password": "Yuvexa@2026"},
        )
        assert ok_login.status_code == 200
        assert ok_login.json()["data"]["access_token"] == valid_access_token
        assert ok_login.json()["data"]["user"]["role"] == "hr_admin"

        # Non-yuvexa Google user rejected and cleaned up server-side
        bad_google = await client.post(
            "/api/v1/auth/google",
            json={"id_token": "external_google_id_token_value"},
        )
        assert bad_google.status_code == 403
        assert "sign_out" in calls

        # Provisioned Google user succeeds
        ok_google = await client.post(
            "/api/v1/auth/google",
            json={"id_token": "valid_google_id_token_12345"},
        )
        assert ok_google.status_code == 200
        assert ok_google.json()["data"]["refresh_token"] == "refresh_google"

        # OTP verify + authenticated password update + refresh + logout
        otp_ok = await client.post(
            "/api/v1/auth/otp/verify",
            json={"work_email": "hr.lead@yuvexa.co.in", "otp": "482910", "purpose": "activation"},
        )
        assert otp_ok.status_code == 200
        assert otp_ok.json()["data"]["refresh_token"] == "refresh_otp"

        pw_ok = await client.post(
            "/api/v1/auth/password",
            headers={"Authorization": f"Bearer {valid_access_token}"},
            json={"new_password": "NewYuvexa@2026"},
        )
        assert pw_ok.status_code == 200
        assert pw_ok.json()["data"]["updated"] is True

        refreshed = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "refresh_1"},
        )
        assert refreshed.status_code == 200
        assert refreshed.json()["data"]["refresh_token"] == "refresh_2"

        logged_out = await client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {valid_access_token}"},
        )
        assert logged_out.status_code == 200
        assert logged_out.json()["data"]["signed_out"] is True
