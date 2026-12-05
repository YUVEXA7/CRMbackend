# YUVEXA Employee App — Backend Architecture Design (Phase 6.1)

**Organization:** YUVEXA (Single-Organization Internal Platform — Not Multi-Tenant SaaS)  
**Target Stack:** Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2.x (Async) · asyncpg · PostgreSQL (Supabase) · Alembic · Supabase Auth · Supabase Storage · Railway  
**Frontend Target:** `CRM/mobile/` (Flutter, Material 3, Riverpod, GoRouter, Dio)

---

## 1. Existing Project Audit Summary

### 1.1 `CRM/backend/` Status
- **Status:** Does not exist yet. No legacy backend code, migrations, or Railway config exist inside `CRM/backend/`.
- **Action:** Design a clean greenfield FastAPI architecture in `CRM/backend/` tailored directly to `CRM/mobile/` without creating duplicate or multi-tenant abstractions.

### 1.2 `CRM/mobile/` Audit Summary
- **Networking Layer:** `lib/core/network/api_client.dart` initializes a `Dio` client (`connectTimeout: 15s`, `receiveTimeout: 15s`, JSON headers) pointing to `AppConstants.placeholderApiBaseUrl`.
- **Error Contract:** `lib/core/errors/app_exception.dart` defines `AppException(message, {code})`.
- **Session & Local Storage:** `lib/core/storage/local_session_store.dart` wraps `SharedPreferences` for non-sensitive preferences (`demo_role`, `demo_remember`, notification toggles). `lib/app/providers/session_provider.dart` holds `SessionState` (`isAuthenticated`, `rememberSession`, `user: DemoUser`, `selectedRole: UserRole`).
- **RBAC UI Helpers:** `lib/core/permissions/role_permissions.dart` explicitly notes that client-side checks are UI-only visibility helpers and must be enforced server-side.
- **Serialization Gap:** Domain entities (`Employee`, `AttendanceRecord`, `LeaveRequest`, `Payslip`, `PayrollRun`, `TaskItem`, `ProjectItem`, `AnnouncementItem`, `DocumentItem`, `PerformanceGoal`, `PerformanceReview`, `AppNotification`) currently do not implement `fromJson`/`toJson`. These DTO mappers will be added in the Flutter integration phase (Phase 6.x) against `/api/v1` schemas.

---

## 2. Layered FastAPI Architecture

```text
CRM/backend/
├── app/
│   ├── main.py                      # FastAPI app factory, lifespan, CORS, correlation ID, exception handlers
│   ├── core/
│   │   ├── config.py                # Pydantic BaseSettings (env-driven, zero hardcoded secrets)
│   │   ├── security.py              # Supabase JWT verification (JWKS/ES256 or HS256), token claims parsing
│   │   ├── permissions.py           # Server-side RBAC permission catalog & ownership/team guards
│   │   ├── logging.py               # Structured JSON logging with request_id & actor_id context
│   │   ├── exceptions.py            # AppError hierarchy & standard error envelope handlers
│   │   └── dependencies.py          # FastAPI Depends(): DB session, current_employee, role/permission checks
│   ├── api/
│   │   └── v1/
│   │       ├── router.py            # Aggregates all /api/v1 endpoint routers
│   │       └── endpoints/
│   │           ├── health.py        # /health/live, /health/ready
│   │           ├── auth.py          # /auth/me, /auth/invitation/accept, /auth/logout
│   │           ├── dashboard.py     # /dashboard/summary
│   │           ├── employees.py     # /employees, /employees/me, /departments, /designations
│   │           ├── invitations.py   # /invitations
│   │           ├── roles.py         # /roles, /roles/assignments
│   │           ├── attendance.py    # /attendance/today, /check-in, /check-out, /adjustments
│   │           ├── leave.py         # /leave/balances, /requests, /holidays, decisions
│   │           ├── payroll.py       # /payroll/payslips, /payroll/runs, dual-control transitions
│   │           ├── tasks.py         # /tasks, status, progress, assign, comments
│   │           ├── projects.py      # /projects, members, status
│   │           ├── announcements.py # /announcements, publish, archive, acknowledge
│   │           ├── documents.py     # /documents, signed download/upload URLs, archive
│   │           ├── performance.py   # /performance/cycles, /goals, /reviews
│   │           ├── notifications.py # /notifications, /preferences
│   │           └── settings.py      # /admin/settings
│   ├── models/                      # SQLAlchemy 2.x mapped ORM classes
│   ├── schemas/                     # Pydantic v2 request/response DTOs & envelope wrappers
│   ├── repositories/                # Async SQLAlchemy persistence layer (no HTTP/business logic)
│   ├── services/                    # Business rules, state machines, audit & notification triggers
│   ├── integrations/
│   │   ├── supabase_auth.py         # Server-side Supabase Auth Admin client (invite/disable user)
│   │   └── supabase_storage.py      # Private bucket signed upload/download URLs
│   └── db/
│       ├── session.py               # AsyncEngine + async_sessionmaker (NullPool/QueuePool config)
│       └── base.py                  # DeclarativeBase + UUID/Timestamp mixins
├── alembic/                         # Versioned async database migrations
├── tests/                           # Unit, repository, API, RBAC, workflow, and migration tests
├── scripts/                         # Seed scripts for local dev (roles, permissions, leave types)
├── requirements.txt
├── alembic.ini
├── .env.example
├── Dockerfile
└── README.md
```

---

## 3. Layer Responsibilities & Dependency Rules

| Layer | Responsibility | Prohibited |
|---|---|---|
| **API (`api/v1/endpoints/`)** | HTTP routing, query/path/body parsing via Pydantic, calling `Depends()` for auth/RBAC, returning `ApiResponse[T]`. | Direct SQL queries, business state transitions, calling `supabase_auth` directly. |
| **Service (`services/`)** | Workflow state machines (Leave, Payroll dual-control, Performance 4-stage), ownership/team checks, audit logging, notification dispatch. | Accessing FastAPI `Request`/`Response` objects or HTTP status codes directly (raise `AppError` instead). |
| **Repository (`repositories/`)** | Parameterized SQLAlchemy 2.x async queries, eager loading (`selectinload`), pagination, sorting. | Business rule validation or HTTP formatting. |
| **Models (`models/`)** | PostgreSQL table mapping, relationships, constraints, indexes. | I/O or business logic. |
| **Schemas (`schemas/`)** | Input validation, output serialization, OpenAPI examples. | Database sessions or side effects. |
| **Integrations (`integrations/`)** | External SDK/HTTP calls to Supabase Auth Admin API & Supabase Storage private buckets. | Exposing `SERVICE_ROLE_KEY` in logs or responses. |

---

## 4. Architectural Decisions

1. **Single-Organization Scope (No Multi-Tenancy):** No `tenant_id` or `organization_id` foreign keys on every table. A single `organization_settings` table stores YUVEXA-wide configuration (office name, default shift, attendance mode, leave/payroll policy flags).
2. **Server-Authoritative Timestamps & IDs:** All primary keys are `UUID` (`uuid4`). All timestamps are UTC `TIMESTAMPTZ`. Attendance check-in/check-out times are recorded from `now(timezone.utc)` on the server — never from client clocks or GPS.
3. **Database Access via FastAPI Service Connection:** FastAPI connects to Supabase PostgreSQL via `asyncpg` using a dedicated backend database role, enforcing RBAC and row-ownership in Python services, complemented by defense-in-depth Supabase RLS policies for direct client/PostgREST protection.
4. **DTO Compatibility:** Backend responses return canonical ISO-8601 dates/timestamps and UUIDs alongside display fields (`employee_code`, `full_name`, `department_name`, `designation_name`) so Flutter Dio repositories can map directly to domain entities.
