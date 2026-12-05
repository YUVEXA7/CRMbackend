# YUVEXA Employee App — Backend Testing Strategy (Phase 6.1)

**Core Rule:** Automated tests MUST NEVER connect to production Supabase or production Railway services. All tests run against isolated local PostgreSQL (Docker / local Postgres service) and mocked Supabase Auth/Storage clients.

---

## 1. Test Pyramid & Suites (`CRM/backend/tests/`)

| Suite | Scope | Infrastructure |
|---|---|---|
| **Unit Tests** (`tests/unit/`) | Pydantic schema validation, state-machine guard helpers, date/duration formatters, error envelope serialization. | Pure Python (no DB) |
| **Repository Tests** (`tests/repositories/`) | SQLAlchemy 2.x async queries, pagination, filtering, unique constraints, dual-control DB `CHECK` constraints. | Local test PostgreSQL + per-test transaction rollback |
| **API & Contract Tests** (`tests/api/`) | HTTP status codes, `/api/v1` response envelopes, error codes (`401`, `403`, `404`, `409`, `422`), `X-Request-ID` propagation. | `httpx.AsyncClient` + `ASGITransport` |
| **Authorization & RBAC Tests** (`tests/security/`) | Verify every endpoint rejects `Employee` on `/admin/*`, blocks Manager outside assigned team, blocks cross-employee payslip/document reads, rejects disabled/inactive users, and ignores spoofed client role/actor fields. | `httpx.AsyncClient` + test JWT fixtures |
| **Business Workflow Tests** (`tests/workflows/`) | End-to-end state machines: Attendance check-in/out + adjustment audit, Leave 2-stage (`Employee -> Manager -> HR`, no HR bypass), Payroll dual-control (`creator != approver`), Performance 4-stage (`Self -> Manager -> Return -> HR -> Completed`). | `httpx.AsyncClient` + local test PostgreSQL |
| **Migration Tests** (`tests/migrations/`) | Run `alembic upgrade head` -> `alembic downgrade base` -> `alembic upgrade head` on a clean temporary database. | Ephemeral local PostgreSQL DB |
| **Security Regression Tests** (`tests/security/`) | SQL injection payloads, expired/invalid JWTs, oversized pagination, sanitized `500` error responses (no stack traces). | `httpx.AsyncClient` |

---

## 2. Local Test Database Isolation
- Use a dedicated `TEST_DATABASE_URL` (e.g., `postgresql+asyncpg://postgres:postgres@localhost:5432/yuvexa_test`).
- Override `get_db_session` and `verify_supabase_jwt` via FastAPI `app.dependency_overrides` in `conftest.py`.
- Mock `SupabaseAuthClient` and `SupabaseStorageClient` in unit/API tests so no external network calls occur in CI.
