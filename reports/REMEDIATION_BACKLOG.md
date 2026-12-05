# YUVEXA Backend — Remediation Backlog (Phase 6.6)

| Finding ID | Severity | Affected Module | Description | Recommended Correction | Status |
|---|---|---|---|---|---|
| **BLK-001** | **High (Verification Blocker)** | Database / Alembic (`tests/integration/test_postgres_integration.py`) | Local PostgreSQL test server is unavailable on `TEST_DATABASE_URL`; migrations `0001`, `0002`, `0003` and 3 Postgres integration tests were skipped. | Provision local PostgreSQL 16+ or Docker Postgres in CI/dev and run `alembic upgrade head`, `downgrade base`, `seed_rbac.py`, and `pytest -q -rs` with 0 skips. | **Open (Env Blocker)** |
| **GAP-001** | **Medium** | `attendance`, `invitations`, `roles`, `admin/settings`, `dashboard` | `GET /attendance/adjustments` and admin/onboarding routers (`invitations`, `roles`, `admin/settings`, `dashboard/summary`) from `FRONTEND_API_CONTRACT.md` are not yet exposed. | Implement remaining admin/onboarding routers before full Phase 7 admin-screen integration. | **Open** |
| **SEC-M01** | **Medium** | `app/main.py` | HTTP rate-limiting middleware is not yet enabled. | Add sliding-window rate limiting (`slowapi` or edge rate limits) before production exposure. | **Open** |
| **SEC-M02** | **Medium** | Dependencies / CI | `pip-audit` CVE scan has not been executed. | Add `pip-audit` to CI pipeline before UAT/production release. | **Open** |
| **SEC-L01** | **Low** | `app/modules/documents/router.py` | `await file.read()` buffers upload before checking `10 MB` limit. | Enforce `10 MB` max request body size at reverse proxy / uvicorn or stream-check `Content-Length`. | **Open** |
