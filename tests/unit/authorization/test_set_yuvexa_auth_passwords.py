import uuid

import pytest

from scripts import set_yuvexa_auth_passwords as mod


def test_parse_user_spec_generates_and_validates() -> None:
    email, generated = mod.parse_user_spec("darshanurs@yuvexa.co.in")
    assert email == "darshanurs@yuvexa.co.in"
    assert len(generated) >= 8

    email2, explicit = mod.parse_user_spec("ChandraMouli@yuvexa.co.in=DummyTestPass!2026")
    assert email2 == "chandramouli@yuvexa.co.in"
    assert explicit == "DummyTestPass!2026"

    with pytest.raises(ValueError, match="@yuvexa.co.in"):
        mod.parse_user_spec("someone@gmail.com=ValidPass123!")

    with pytest.raises(ValueError, match="at least 8"):
        mod.parse_user_spec("darshanurs@yuvexa.co.in=short")


def test_provision_supabase_auth_passwords_upserts_users(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    existing_uid = uuid.UUID("11111111-1111-1111-1111-111111111111")
    created_uid = uuid.UUID("22222222-2222-2222-2222-222222222222")

    monkeypatch.setattr(
        mod,
        "_list_auth_users_by_email",
        lambda url, key: {"darshanurs@yuvexa.co.in": existing_uid},
    )

    def fake_upsert(url, key, *, email, password, full_name, existing_by_email):
        calls.append({"email": email, "password": password, "full_name": full_name})
        return existing_by_email.get(email, created_uid)

    monkeypatch.setattr(mod, "_upsert_supabase_auth_user", fake_upsert)

    results = mod.provision_supabase_auth_passwords(
        [
            ("darshanurs@yuvexa.co.in", "PassOne@123"),
            ("chandramouli@yuvexa.co.in", "PassTwo@123"),
        ],
        supabase_url="https://example.supabase.co",
        service_role_key="service-role-key",
    )

    assert len(results) == 2
    assert calls[0] == {
        "email": "darshanurs@yuvexa.co.in",
        "password": "PassOne@123",
        "full_name": "Darshan Urs",
    }
    assert calls[1] == {
        "email": "chandramouli@yuvexa.co.in",
        "password": "PassTwo@123",
        "full_name": "Chandra Mouli",
    }
