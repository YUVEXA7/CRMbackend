import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWKClientConnectionError

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import SupabaseJWTVerifier

TEST_SECRET = "test-secret-key-for-unit-tests-only-32bytes"
TEST_ISSUER = "https://test-project.supabase.co/auth/v1"


def _settings(*, secret: str | None = TEST_SECRET) -> Settings:
    return Settings(
        APP_ENV="test",
        SUPABASE_URL="https://test-project.supabase.co",
        SUPABASE_JWT_SECRET=secret,
        SUPABASE_JWT_AUDIENCE="authenticated",
    )


def _make_hs256_token(claims_override: dict | None = None, *, secret: str = TEST_SECRET) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(uuid.uuid4()),
        "email": "aanya.shah@yuvexa.co.in",
        "aud": "authenticated",
        "iss": TEST_ISSUER,
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }
    if claims_override:
        payload.update(claims_override)
    return jwt.encode(payload, secret, algorithm="HS256")


def test_valid_hs256_token_succeeds() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    sub = str(uuid.uuid4())
    token = _make_hs256_token({"sub": sub})
    claims = verifier.verify_access_token(token)
    assert str(claims.auth_user_id) == sub
    assert claims.email == "aanya.shah@yuvexa.co.in"


def test_invalid_signature_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    token = _make_hs256_token(secret="wrong-secret-key-at-least-32-bytes-long")
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_expired_token_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    expired = int((datetime.now(UTC) - timedelta(minutes=5)).timestamp())
    token = _make_hs256_token({"exp": expired})
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_future_nbf_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    future = int((datetime.now(UTC) + timedelta(minutes=10)).timestamp())
    token = _make_hs256_token({"nbf": future})
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_invalid_issuer_and_audience_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(_make_hs256_token({"iss": "https://evil.supabase.co/auth/v1"}))
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(_make_hs256_token({"aud": "wrong-audience"}))


def test_missing_or_non_uuid_subject_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(_make_hs256_token({"sub": ""}))
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(_make_hs256_token({"sub": "not-a-uuid"}))


def test_alg_none_and_unsupported_algorithm_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": TEST_ISSUER,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
        },
        "",
        algorithm="none",
    )
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(unsigned)

    hs512 = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": TEST_ISSUER,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
        },
        TEST_SECRET,
        algorithm="HS512",
    )
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(hs512)


def test_jwks_retrieval_failure_handled_safely() -> None:
    class _FailingJWKSClient:
        def get_signing_key_from_jwt(self, _token: str):
            raise PyJWKClientConnectionError("https://internal-secret-url/jwks unreachable")

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": TEST_ISSUER,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "key-1"},
    )
    verifier = SupabaseJWTVerifier(_settings(secret=None), jwks_client=_FailingJWKSClient())
    with pytest.raises(UnauthorizedError) as exc_info:
        verifier.verify_access_token(token)
    assert "internal-secret-url" not in exc_info.value.message


def test_jwks_key_rotation_succeeds() -> None:
    key1 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key2 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    keys = {"kid-1": key1.public_key(), "kid-2": key2.public_key()}

    class _RotatingJWKSClient:
        def get_signing_key_from_jwt(self, token: str):
            kid = jwt.get_unverified_header(token)["kid"]
            return SimpleNamespace(key=keys[kid])

    verifier = SupabaseJWTVerifier(_settings(secret=None), jwks_client=_RotatingJWKSClient())
    for kid, priv in (("kid-1", key1), ("kid-2", key2)):
        sub = str(uuid.uuid4())
        tok = jwt.encode(
            {
                "sub": sub,
                "aud": "authenticated",
                "iss": TEST_ISSUER,
                "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            },
            priv,
            algorithm="RS256",
            headers={"kid": kid},
        )
        claims = verifier.verify_access_token(tok)
        assert str(claims.auth_user_id) == sub


def test_configured_mode_cannot_be_switched_by_untrusted_header() -> None:
    # HS256-only config must reject RS256 header
    hs_verifier = SupabaseJWTVerifier(_settings(secret=TEST_SECRET))
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rs_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": TEST_ISSUER,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(UnauthorizedError):
        hs_verifier.verify_access_token(rs_token)

    # JWKS-only config must reject HS256 header even if secret were somehow set
    class _DummyJWKS:
        def get_signing_key_from_jwt(self, _token: str):
            raise AssertionError("JWKS client should not be called for HS256")

    jwks_verifier = SupabaseJWTVerifier(_settings(secret=TEST_SECRET), jwks_client=_DummyJWKS())
    hs_token = _make_hs256_token()
    with pytest.raises(UnauthorizedError):
        jwks_verifier.verify_access_token(hs_token)


def test_non_yuvexa_co_in_email_rejected() -> None:
    verifier = SupabaseJWTVerifier(_settings())
    with pytest.raises(ForbiddenError):
        verifier.verify_access_token(_make_hs256_token({"email": "user@gmail.com"}))
    with pytest.raises(ForbiddenError):
        verifier.verify_access_token(_make_hs256_token({"email": "aanya@yuvexa.com"}))
