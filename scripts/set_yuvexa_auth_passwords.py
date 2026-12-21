"""Provision or update confirmed Supabase Auth passwords for YUVEXA employees.

Usage (PowerShell):
  $env:SUPABASE_URL="https://qanppsvzpdixnvlovkra.supabase.co"
  $env:SUPABASE_SERVICE_ROLE_KEY="<your-service-role-key>"
  python scripts/set_yuvexa_auth_passwords.py `
    --user "darshanurs@yuvexa.co.in=<password>" `
    --user "chandramouli@yuvexa.co.in=<password>"

Or omit `=<password>` to auto-generate strong random passwords per user:
  python scripts/set_yuvexa_auth_passwords.py --user darshanurs@yuvexa.co.in
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from scripts.seed_test_roles import (
    _generate_strong_password,
    _list_auth_users_by_email,
    _upsert_supabase_auth_user,
)
from scripts.seed_yuvexa_team import YUVEXA_TEAM_ROSTER

MIN_PASSWORD_LENGTH = 8


def parse_user_spec(raw: str, *, allowed_domain: str = "yuvexa.co.in") -> tuple[str, str]:
    """Parse `email` or `email=password`, enforcing domain and length rules."""
    email_part, sep, password_part = raw.strip().partition("=")
    email = email_part.strip().lower()
    if not email or "@" not in email:
        raise ValueError(f"Invalid email address: {email_part!r}")
    domain = allowed_domain.strip().lower()
    if domain and not email.endswith(f"@{domain}"):
        raise ValueError(f"Work email {email!r} must end with @{domain}")

    password = password_part if sep else _generate_strong_password()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password for {email} must be at least {MIN_PASSWORD_LENGTH} characters.")
    return email, password


def provision_supabase_auth_passwords(
    user_specs: list[tuple[str, str]],
    *,
    supabase_url: str,
    service_role_key: str,
) -> list[tuple[str, str, uuid.UUID]]:
    """Create or update confirmed Supabase Auth accounts for the requested specs."""
    roster_names = {m.work_email.lower(): m.full_name for m in YUVEXA_TEAM_ROSTER}
    existing_by_email = _list_auth_users_by_email(supabase_url, service_role_key)
    results: list[tuple[str, str, uuid.UUID]] = []

    for email, password in user_specs:
        full_name = roster_names.get(email) or email.split("@", 1)[0].replace(".", " ").title()
        uid = _upsert_supabase_auth_user(
            supabase_url,
            service_role_key,
            email=email,
            password=password,
            full_name=full_name,
            existing_by_email=existing_by_email,
        )
        results.append((email, password, uid))
    return results


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Set or generate Supabase Auth login passwords for YUVEXA employees."
    )
    parser.add_argument(
        "--user",
        action="append",
        required=True,
        help="Work email or email=password (repeat flag for multiple users).",
    )
    parser.add_argument(
        "--supabase-url",
        default=os.environ.get("SUPABASE_URL") or settings.SUPABASE_URL,
        help="Supabase project URL (defaults to SUPABASE_URL setting/env).",
    )
    args = parser.parse_args()

    service_role_key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or settings.SUPABASE_SERVICE_ROLE_KEY or ""
    ).strip()
    supabase_url = args.supabase_url.strip()

    if not service_role_key or "example.supabase.co" in supabase_url:
        raise SystemExit(
            "Missing valid SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY in environment."
        )

    parsed = [
        parse_user_spec(spec, allowed_domain=settings.ALLOWED_EMAIL_DOMAIN) for spec in args.user
    ]
    results = provision_supabase_auth_passwords(
        parsed,
        supabase_url=supabase_url,
        service_role_key=service_role_key,
    )
    print("Supabase Auth credentials ready:")
    for email, password, uid in results:
        print(f"  email={email:32s} password={password:22s} auth_user_id={uid}")


if __name__ == "__main__":
    main()
