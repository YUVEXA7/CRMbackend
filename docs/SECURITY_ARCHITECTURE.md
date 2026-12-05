# YUVEXA Employee App — Security Architecture (Phase 6.1)

## 1. Threat Model & Core Controls

| Control Area | Design Decision |
|---|---|
| **JWT Verification** | FastAPI validates Supabase Access Tokens (`Authorization: Bearer`) on every protected route using Supabase JWKS (`ES256`/`RS256`) or `HS256` secret, checking signature, `exp`, `iss`, and `aud = "authenticated"`. |
| **Server-Side RBAC & Ownership** | Authoritative roles (`roles`, `role_permissions`) and `employees.status` are loaded from PostgreSQL per request. Client-supplied roles or actor IDs are ignored. |
| **Input Validation** | Strict Pydantic v2 schemas (`extra="forbid"` on write DTOs), UUID path validation, bounded pagination (`page_size <= 100`), and enum checks. |
| **SQL Injection Prevention** | 100% parameterized SQLAlchemy 2.x ORM/Core queries via `asyncpg`. Zero string-formatted SQL. |
| **Rate Limiting** | Sliding-window/token-bucket middleware (e.g., `slowapi` / Redis or in-process limiter per worker) with tighter limits on `/auth/*`, `/invitations`, and `/documents/*/download-url`. |
| **CORS Policy** | Explicit allowlist from `CORS_ALLOWED_ORIGINS` (no wildcard `*` with credentials). Mobile Dio clients do not require browser CORS, while web/admin tools use strict origins. |
| **Secret Management** | All secrets (`DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`) injected via Railway environment variables. Never committed to git or logged. |
| **Secure File Access** | Private Supabase Storage bucket (`yuvexa-private-docs`) with `public = false`. FastAPI authorizes every upload/download and issues short-lived (`60s`) signed URLs. |
| **Audit Logging** | Immutable audit tables for attendance (`attendance_audit_logs`), leave (`leave_approval_history`), payroll (`payroll_approvals`), tasks (`task_activity`), and performance (`performance_review_history`). |
| **Correlation IDs & Error Sanitization** | Every request gets/propagates `X-Request-ID`. Logs emit structured JSON (`request_id`, `employee_id`, `method`, `path`, `status_code`, `latency_ms`). Unhandled exceptions return sanitized `INTERNAL_ERROR` with `request_id` — zero stack traces or DB details in responses. |
| **Sensitive Fields** | `personal_email`, `phone`, `date_of_birth`, `address`, `emergency_contact`, `payslips`, `payroll_run_items`, and `documents.storage_object_path` are restricted by role/ownership and excluded from public/directory DTOs and logs. |
| **DB Pooling & Transactions** | SQLAlchemy `AsyncEngine` with `pool_pre_ping=True`, bounded `pool_size` + `max_overflow` (or `NullPool` behind Supabase Transaction Pooler), and unit-of-work transaction commit/rollback per request. |

---

## 2. FastAPI + Supabase Row Level Security (RLS) Strategy

- **Critical Principle:** FastAPI connects to Supabase PostgreSQL using a privileged backend database role (`postgres` or dedicated `yuvexa_api` role), which **bypasses RLS** by default if `BYPASSRLS` is granted. Therefore, **FastAPI MUST NOT rely on RLS to protect API requests** — FastAPI's service-layer RBAC and ownership checks are the primary enforcement boundary.
- **Defense-in-Depth RLS:** Enable RLS (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY`) on all application tables in Supabase PostgreSQL with **deny-by-default** policies for Supabase's `anon` and `authenticated` PostgREST roles (or `auth.uid()`-scoped read policies if direct Supabase client queries are ever introduced). This guarantees no accidental data exposure via Supabase's auto-generated REST API.
