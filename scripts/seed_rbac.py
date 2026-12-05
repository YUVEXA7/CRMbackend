"""Idempotent CLI script to seed approved YUVEXA roles and permissions."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import dispose_engine, get_session_factory
from app.modules.authorization.seeder import seed_roles_and_permissions


async def main() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        summary = await seed_roles_and_permissions(session)
        await session.commit()
    await dispose_engine()
    print(f"RBAC seed complete: {summary}")


if __name__ == "__main__":
    asyncio.run(main())
