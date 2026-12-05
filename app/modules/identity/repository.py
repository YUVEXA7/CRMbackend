import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.identity import Employee, Role


class IdentityRepository(Protocol):
    async def get_employee_by_auth_user_id(
        self,
        auth_user_id: uuid.UUID,
    ) -> Employee | None: ...


class SQLAlchemyIdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_employee_by_auth_user_id(
        self,
        auth_user_id: uuid.UUID,
    ) -> Employee | None:
        stmt = (
            select(Employee)
            .where(Employee.auth_user_id == auth_user_id)
            .options(
                selectinload(Employee.department),
                selectinload(Employee.designation),
                selectinload(Employee.role).selectinload(Role.permissions),
            )
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()
