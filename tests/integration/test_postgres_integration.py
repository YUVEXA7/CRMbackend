import os
import uuid
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.core.exceptions import ForbiddenError
from app.core.security import SupabaseTokenClaims
from app.db.session import create_engine_from_settings, get_db_session
from app.main import create_app
from app.models.identity import Department, Designation, Employee, Permission, Role, RolePermission
from app.modules.authorization.permissions import (
    ROLE_PERMISSION_MATRIX,
    PermissionCode,
    RoleCode,
)
from app.modules.authorization.seeder import seed_roles_and_permissions
from app.modules.identity.repository import SQLAlchemyIdentityRepository
from app.modules.identity.service import IdentityService


async def _get_reachable_pg_url() -> str | None:
    url = os.getenv(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/yuvexa_test",
    )
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return url
    except Exception:
        return None
    finally:
        await engine.dispose()


async def test_postgres_async_connection_and_health_ready() -> None:
    pg_url = await _get_reachable_pg_url()
    if pg_url is None:
        pytest.skip("Isolated local PostgreSQL test server is not reachable on TEST_DATABASE_URL")

    settings = Settings(APP_ENV="test", DATABASE_URL=pg_url)
    app = create_app(settings)
    engine = create_engine_from_settings(settings)

    async def override_db():
        async with engine.connect() as conn:
            yield conn

    app.dependency_overrides[get_db_session] = override_db

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            resp = await client.get("/health/ready")
            assert resp.status_code == 200
            assert resp.json()["data"] == {"status": "ready", "database": "connected"}
    finally:
        await engine.dispose()


async def test_alembic_upgrade_downgrade_and_schema_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pg_url = await _get_reachable_pg_url()
    if pg_url is None:
        pytest.skip("Isolated local PostgreSQL test server is not reachable on TEST_DATABASE_URL")

    monkeypatch.setenv("DATABASE_URL", pg_url)
    alembic_cfg = Config("alembic.ini")
    expected_tables = {
        "departments",
        "designations",
        "roles",
        "permissions",
        "role_permissions",
        "employees",
    }

    command.upgrade(alembic_cfg, "head")
    engine = create_async_engine(pg_url)
    try:
        async with engine.connect() as conn:
            tables_after_up = set(
                await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
            )
            assert expected_tables.issubset(tables_after_up)

            emp_indexes = {
                idx["name"]
                for idx in await conn.run_sync(
                    lambda sync_conn: inspect(sync_conn).get_indexes("employees")
                )
            }
            assert {
                "ix_employees_department_id",
                "ix_employees_reporting_manager_id",
                "ix_employees_status",
            }.issubset(emp_indexes)

        command.downgrade(alembic_cfg, "base")
        async with engine.connect() as conn:
            tables_after_down = set(
                await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
            )
            assert expected_tables.isdisjoint(tables_after_down)

        command.upgrade(alembic_cfg, "head")
        async with engine.connect() as conn:
            rev = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
            assert rev == "0001_identity_rbac_baseline"
    finally:
        await engine.dispose()


async def test_rbac_seeder_idempotency_and_four_role_db_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pg_url = await _get_reachable_pg_url()
    if pg_url is None:
        pytest.skip("Isolated local PostgreSQL test server is not reachable on TEST_DATABASE_URL")

    monkeypatch.setenv("DATABASE_URL", pg_url)
    command.upgrade(Config("alembic.ini"), "head")

    engine = create_async_engine(pg_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with session_factory() as session:
            first_run = await seed_roles_and_permissions(session)
            await session.commit()

            second_run = await seed_roles_and_permissions(session)
            await session.commit()

            assert first_run == second_run
            role_count = await session.scalar(select(func.count()).select_from(Role))
            perm_count = await session.scalar(select(func.count()).select_from(Permission))
            assoc_count = await session.scalar(select(func.count()).select_from(RolePermission))
            expected_assoc = sum(len(v) for v in ROLE_PERMISSION_MATRIX.values())
            assert role_count == 4
            assert perm_count == len(PermissionCode)
            assert assoc_count == expected_assoc

            # Clean any prior test employees before inserting 4-role fixtures
            await session.execute(text("DELETE FROM employees"))
            await session.execute(text("DELETE FROM departments"))
            await session.execute(text("DELETE FROM designations"))

            dept = Department(name="Engineering", code="ENG")
            desig = Designation(title="Software Engineer")
            session.add_all([dept, desig])
            await session.flush()

            roles = {r.code: r for r in (await session.execute(select(Role))).scalars().all()}

            auth_ids: dict[RoleCode, uuid.UUID] = {}
            for idx, role_code in enumerate(RoleCode, start=1):
                uid = uuid.uuid4()
                auth_ids[role_code] = uid
                session.add(
                    Employee(
                        auth_user_id=uid,
                        employee_code=f"YUV-T{idx:03d}",
                        full_name=f"Test {role_code.value}",
                        work_email=f"test.{role_code.value}@yuvexa.co.in",
                        phone="+91 90000 00000",
                        department_id=dept.id,
                        designation_id=desig.id,
                        role_id=roles[role_code.value].id,
                        joining_date=date(2025, 1, 1),
                        status="Active",
                    )
                )

            inactive_uid = uuid.uuid4()
            session.add(
                Employee(
                    auth_user_id=inactive_uid,
                    employee_code="YUV-T999",
                    full_name="Inactive User",
                    work_email="inactive@yuvexa.co.in",
                    phone="+91 90000 00009",
                    department_id=dept.id,
                    designation_id=desig.id,
                    role_id=roles[RoleCode.EMPLOYEE.value].id,
                    joining_date=date(2025, 1, 1),
                    status="Inactive",
                )
            )
            await session.commit()

            # Verify duplicate auth_user_id is blocked by unique constraint
            session.add(
                Employee(
                    auth_user_id=auth_ids[RoleCode.EMPLOYEE],
                    employee_code="YUV-TDUP",
                    full_name="Duplicate Mapping",
                    work_email="dup@yuvexa.co.in",
                    phone="+91 90000 00099",
                    department_id=dept.id,
                    designation_id=desig.id,
                    role_id=roles[RoleCode.EMPLOYEE.value].id,
                    joining_date=date(2025, 1, 1),
                    status="Active",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            identity_svc = IdentityService(SQLAlchemyIdentityRepository(session))
            for role_code, uid in auth_ids.items():
                ctx = await identity_svc.resolve_authenticated_employee(
                    SupabaseTokenClaims(
                        auth_user_id=uid,
                        email=f"test.{role_code.value}@yuvexa.co.in",
                        audience="authenticated",
                        issuer="https://test-project.supabase.co/auth/v1",
                        expires_at=9999999999,
                    )
                )
                assert ctx.role_code == role_code
                assert ctx.permissions == frozenset(
                    p.value for p in ROLE_PERMISSION_MATRIX[role_code]
                )

            # Inactive employee rejected
            with pytest.raises(ForbiddenError):
                await identity_svc.resolve_authenticated_employee(
                    SupabaseTokenClaims(
                        auth_user_id=inactive_uid,
                        email="inactive@yuvexa.co.in",
                        audience="authenticated",
                        issuer="https://test-project.supabase.co/auth/v1",
                        expires_at=9999999999,
                    )
                )

            # Unmapped employee rejected
            with pytest.raises(ForbiddenError):
                await identity_svc.resolve_authenticated_employee(
                    SupabaseTokenClaims(
                        auth_user_id=uuid.uuid4(),
                        email="missing@yuvexa.co.in",
                        audience="authenticated",
                        issuer="https://test-project.supabase.co/auth/v1",
                        expires_at=9999999999,
                    )
                )
    finally:
        await engine.dispose()
