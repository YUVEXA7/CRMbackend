from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def prepare_asyncpg_url_and_args(database_url: str) -> tuple[str, dict[str, object]]:
    """Strip incompatible asyncpg query flags and set Supabase/PgBouncer options."""
    parts = urlsplit(database_url)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)

    connect_args: dict[str, object] = {}
    filtered_query: list[tuple[str, str]] = []
    is_pgbouncer_param = False

    for key, val in query_pairs:
        lower_key = key.lower()
        if lower_key == "sslmode":
            if val.lower() in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
            continue
        if lower_key == "pgbouncer":
            is_pgbouncer_param = val.lower() in {"1", "true", "yes"}
            continue
        filtered_query.append((key, val))

    clean_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(filtered_query), parts.fragment)
    )

    is_pooler = (
        is_pgbouncer_param
        or ":6543" in database_url
        or "pooler.supabase.com" in database_url
    )
    if is_pooler:
        # Supavisor / PgBouncer transaction pooling rejects reused prepared statement names.
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_cache_size"] = 0
        connect_args["prepared_statement_name_func"] = lambda: f"__asyncpg_{uuid4()}__"

    return clean_url, connect_args


def create_engine_from_settings(
    settings: Settings,
    *,
    use_null_pool: bool = False,
) -> AsyncEngine:
    clean_url, connect_args = prepare_asyncpg_url_and_args(settings.DATABASE_URL)
    engine_kwargs: dict[str, object] = {
        "pool_pre_ping": True,
        "connect_args": connect_args,
        "echo": False,
    }
    if use_null_pool:
        engine_kwargs["poolclass"] = NullPool
    else:
        engine_kwargs["pool_size"] = settings.DATABASE_POOL_SIZE
        engine_kwargs["max_overflow"] = settings.DATABASE_MAX_OVERFLOW
        engine_kwargs["pool_timeout"] = settings.DATABASE_POOL_TIMEOUT
        engine_kwargs["pool_recycle"] = 1800

    return create_async_engine(clean_url, **engine_kwargs)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_engine_from_settings(get_settings())
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yields an async database session with explicit commit/rollback boundaries."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
