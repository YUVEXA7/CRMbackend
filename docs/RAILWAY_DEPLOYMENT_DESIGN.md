# YUVEXA Employee App — Railway Deployment Design (Phase 6.1)

*Note: Phase 6.1 is design-only. Do not modify Railway configuration or deploy during this phase.*

---

## 1. Runtime & ASGI Configuration
- **Base Image:** `python:3.12-slim`
- **ASGI Server:** `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2` (or `gunicorn -k uvicorn.workers.UvicornWorker` when scaling CPU workers).
- **Graceful Shutdown:** FastAPI `lifespan` context manager cleanly disposes the SQLAlchemy `AsyncEngine` (`await engine.dispose()`) and closes HTTP clients on `SIGTERM`.

---

## 2. Health & Readiness Endpoints
- **`GET /api/v1/health/live`** (Liveness): Returns `200 OK` immediately if the FastAPI process is responsive (no DB dependency).
- **`GET /api/v1/health/ready`** (Readiness): Executes `SELECT 1` against PostgreSQL via `asyncpg` with a short timeout (`2s`). Returns `200 OK` (`{"status": "ready", "database": "connected"}`) or `503 Service Unavailable`.

---

## 3. Database Connection Pooling (Supabase + Railway)
- **Supabase Session/Direct vs. Transaction Pooler:**
  - When connecting through **Supabase Transaction Pooler (Supavisor, port 6543)**, disable `asyncpg` prepared statement caching (`connect_args={"statement_cache_size": 0}`) and use SQLAlchemy `NullPool` or small pool sizes.
  - When connecting via **Session Pooler / Direct (port 5432)**, use `pool_size=5`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=1800`.

---

## 4. Migration & Rollback Strategy
- **Migrations:** Run `alembic upgrade head` as a **pre-deploy / release command** (`railway.toml` or CI step) against the target database before routing traffic to the new container.
- **Zero-Downtime Discipline:** Additive migrations first (nullable columns / new tables), deploy code, then backfill/tighten constraints.
- **Rollback:**
  1. Re-deploy previous Railway container release.
  2. Only run `alembic downgrade -1` if the migration introduced a breaking schema change; prefer forward-fix migrations in production.

---

## 5. Structured Logging & Environment Variables
- Emit single-line JSON logs to `stdout`/`stderr` (`timestamp`, `level`, `request_id`, `employee_id`, `method`, `path`, `status_code`, `duration_ms`) for Railway log aggregation.
- See `CRM/backend/.env.example` for required environment variable placeholders.
