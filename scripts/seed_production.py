"""Idempotent production bootstrap CLI for master catalogs and optional initial Super Admin."""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.session import dispose_engine, get_session_factory
from app.modules.authorization.seeder import seed_reference_catalogs


async def main() -> None:
    parser = argparse.ArgumentParser(description="Seed YUVEXA CRM production reference catalogs.")
    parser.add_argument(
        "--admin-email",
        default=None,
        help="Optional initial Super Admin @yuvexa.co.in email to pre-provision.",
    )
    parser.add_argument(
        "--admin-name",
        default="YUVEXA Super Admin",
        help="Display name for initial Super Admin employee.",
    )
    args = parser.parse_args()

    settings = get_settings()
    session_factory = get_session_factory()
    async with session_factory() as session:
        summary = await seed_reference_catalogs(
            session,
            admin_email=args.admin_email,
            admin_name=args.admin_name,
            allowed_email_domain=settings.ALLOWED_EMAIL_DOMAIN,
        )
        await session.commit()
    await dispose_engine()
    print(f"Production catalog seed complete: {summary}")


if __name__ == "__main__":
    asyncio.run(main())
