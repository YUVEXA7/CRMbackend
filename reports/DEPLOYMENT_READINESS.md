# YUVEXA Backend — Railway Deployment Readiness Audit (Phase 6.6)

*No Railway configuration or production deployment was executed during Phase 6.6.*

---

## 1. Container & Startup Verification
- **`Dockerfile` (`CRM/backend/Dockerfile`):**
  - Base image: `python:3.12-slim`
  - Non-root user: `appuser` (`addgroup --system appgroup && adduser --system --ingroup appgroup appuser`)
  - Healthcheck: `HEALTHCHECK` probes `/health/live` via `$PORT`
  - Startup command: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`
  - Docker build status: **Not executed locally** (`docker` CLI not installed on `PATH`).
- **`.dockerignore`:** Excludes `.venv`, `.env`, `.env.*` (except `.env.example`), `tests`, `docs`, caches.
- **Dependencies:** All 15 packages in `requirements.txt` are version-pinned (`fastapi==0.115.6`, `python-multipart==0.0.20`, `email-validator==2.2.0`, `pydantic==2.10.4`, `sqlalchemy==2.0.36`, `asyncpg==0.30.0`, `alembic==1.14.0`, `PyJWT[crypto]==2.10.1`, etc.).

## 2. Environment & Secret Hygiene (`.env.example`)
- Verified `.env.example` contains **placeholders only** (`YOUR_DB_PASSWORD`, `YOUR_PROJECT_REF`, `YOUR_SUPABASE_SERVICE_ROLE_KEY`, `YOUR_SUPABASE_JWT_SECRET`). Zero real secrets committed.
- **Required Railway Environment Variables:**
  - `APP_ENV=production`, `DEBUG=false`, `API_V1_PREFIX=/api/v1`, `LOG_LEVEL=INFO`
  - `DATABASE_URL=postgresql+asyncpg://...` (Supabase Pooler or Direct Postgres; non-localhost)
  - `SUPABASE_URL`, `SUPABASE_JWT_AUDIENCE=authenticated`, `SUPABASE_JWKS_URL` (or `SUPABASE_JWT_SECRET`), `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=yuvexa-private-docs`
  - `CORS_ALLOWED_ORIGINS=["https://<approved-domain>"]`

## 3. Health, Pooling, Logging & Migrations
- `/health/live` (zero DB) & `/health/ready` (`SELECT 1` with 2s timeout) verified.
- `lifespan` calls `await dispose_engine()` on graceful shutdown.
- Structured single-line JSON logs emit `request_id` and `actor_id` without logging tokens or DB URLs.
- Migrations are **never** run on app startup; configure Railway pre-deploy command: `alembic upgrade head`.
- **Supavisor Note:** If using Supabase Transaction Pooler (port `6543`), configure `statement_cache_size=0` in `asyncpg` `connect_args` before production launch.
