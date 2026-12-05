# YUVEXA Employee App — Backend (`CRM/backend/`)

FastAPI + SQLAlchemy 2.x (asyncpg) + Alembic + Supabase Auth/Storage backend for the internal YUVEXA Employee App.

## 1. Local Setup

```powershell
cd CRM/backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your local PostgreSQL credentials. **Never commit `.env` or production secrets.**

## 2. Starting FastAPI

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- OpenAPI Swagger UI (non-production): `http://localhost:8000/docs`
- Liveness: `GET http://localhost:8000/health/live` (no DB required)
- Readiness: `GET http://localhost:8000/health/ready` (verifies PostgreSQL via `SELECT 1`)

## 3. Running Tests & Quality Checks

Set `TEST_DATABASE_URL` to an isolated local PostgreSQL database (never production):

```powershell
$env:TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/yuvexa_test"
pytest -q
ruff check .
ruff format --check .
python -m compileall app
```

## 4. Alembic Migrations

Migrations are **never** run automatically on app startup. Execute explicitly:

```powershell
alembic upgrade head
alembic current
alembic revision --autogenerate -m "describe_change"
```

## 5. Docker Build & Run

```powershell
docker build -t yuvexa-backend:local .
docker run --rm -p 8000:8000 --env-file .env yuvexa-backend:local
```

## 6. Architecture Documentation

See `CRM/backend/docs/` for the full Phase 6.1 specifications (`BACKEND_ARCHITECTURE.md`, `FRONTEND_API_CONTRACT.md`, `DATABASE_SCHEMA_DESIGN.md`, `AUTHENTICATION_AND_RBAC.md`, `BUSINESS_WORKFLOWS.md`, `SECURITY_ARCHITECTURE.md`, `RAILWAY_DEPLOYMENT_DESIGN.md`, `BACKEND_TESTING_STRATEGY.md`, `BACKEND_IMPLEMENTATION_ROADMAP.md`).
