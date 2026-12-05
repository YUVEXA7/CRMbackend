from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.core.security import SupabaseJWTVerifier
from app.db.session import get_db_session
from app.main import create_app


class _SamplePayload(BaseModel):
    count: int


def test_settings_validation_rejects_unsafe_production_config() -> None:
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            DATABASE_URL="postgresql+asyncpg://postgres:pw@localhost:5432/prod",
            SUPABASE_JWT_SECRET="secret",
            SUPABASE_URL="https://valid.supabase.co",
        )

    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            DATABASE_URL="postgresql+asyncpg://postgres:pw@db.internal:5432/prod",
            CORS_ALLOWED_ORIGINS=["*"],
            SUPABASE_JWT_SECRET="secret",
            SUPABASE_URL="https://valid.supabase.co",
        )


async def test_health_live_returns_standard_envelope_and_correlation_id(
    async_client: AsyncClient,
) -> None:
    resp = await async_client.get("/health/live", headers={"X-Request-ID": "req_custom_123"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "req_custom_123"

    body = resp.json()
    assert body["success"] is True
    assert body["error"] is None
    assert body["meta"]["request_id"] == "req_custom_123"
    assert body["data"]["status"] == "alive"


async def test_health_ready_returns_503_when_database_unavailable(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)

    class _BrokenSession:
        async def execute(self, *_args, **_kwargs) -> None:
            raise ConnectionError("Simulated DB outage")

    async def broken_db():
        yield _BrokenSession()

    app.dependency_overrides[get_db_session] = broken_db

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        resp = await client.get("/health/ready")

    assert resp.status_code == 503
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "Simulated DB outage" not in resp.text


async def test_standard_exception_and_validation_envelopes(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    extra = APIRouter()

    @extra.get("/_test/not-found")
    async def trigger_not_found() -> None:
        raise NotFoundError("Employee record missing.")

    @extra.post("/_test/validate")
    async def trigger_validation(payload: _SamplePayload) -> dict[str, int]:
        return {"count": payload.count}

    app.include_router(extra)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        nf = await client.get("/_test/not-found")
        assert nf.status_code == 404
        assert nf.json()["error"]["code"] == "NOT_FOUND"
        assert nf.json()["meta"]["request_id"] is not None

        val = await client.post("/_test/validate", json={"count": "not-an-int"})
        assert val.status_code == 422
        assert val.json()["error"]["code"] == "VALIDATION_ERROR"
        assert val.json()["error"]["details"][0]["field"] == "count"


async def test_auth_verify_foundation_validates_supabase_jwt(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "11111111-1111-1111-1111-111111111111",
            "email": "aanya.shah@yuvexa.com",
            "aud": "authenticated",
            "iss": "https://test-project.supabase.co/auth/v1",
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        test_settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        unauth = await client.get("/api/v1/auth/verify")
        assert unauth.status_code == 401

        ok = await client.get(
            "/api/v1/auth/verify",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ok.status_code == 200
        assert ok.json()["data"]["auth_user_id"] == "11111111-1111-1111-1111-111111111111"

    verifier = SupabaseJWTVerifier(test_settings)
    claims = verifier.verify_access_token(token)
    assert claims.email == "aanya.shah@yuvexa.com"
