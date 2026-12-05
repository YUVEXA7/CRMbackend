# YUVEXA Employee App — Backend Implementation Roadmap (Phase 6.2+)

## Phase 6.1 Summary (Current — Completed)
- Audited `CRM/mobile/` (all 13 feature modules, 8+ mock repositories, `SessionNotifier`, `NotificationsNotifier`, `RolePermissions`, `ApiClient`).
- Confirmed `CRM/backend/` does not exist yet (greenfield implementation).
- Delivered 9 architecture specifications under `CRM/backend/docs/` and `.env.example`.

---

## Identified Gaps to Address Before / During Phase 6.2
1. **Flutter Interface Alignment:** Add `searchEmployees(String)` and `getMyTeam()` to `abstract class EmployeeRepository`, and introduce `AuthRepository` and `NotificationRepository` interfaces in `CRM/mobile/`.
2. **Flutter JSON Serialization:** Add `fromJson` / `toJson` DTO mappers to Flutter domain models (currently plain Dart constructors without JSON serialization).
3. **Date & ID Normalization:** Flutter mocks use display strings (`'05 Dec 2026'`, `'Arjun Mehta'`). API DTOs will use UUIDs and ISO-8601 UTC timestamps, with Flutter formatting them via `core/utils/formatters.dart`.

---

## Recommended Phase 6.2: Backend Foundation & Auth Vertical Slice
1. **Scaffold `CRM/backend/`**: `pyproject.toml`/`requirements.txt`, `app/main.py`, `core/config.py`, `core/logging.py`, `core/exceptions.py`, `db/base.py`, `db/session.py`, `Dockerfile`.
2. **Health & Observability**: `/api/v1/health/live`, `/api/v1/health/ready`, correlation ID middleware, standard `ApiResponse` envelope.
3. **Core Schema & Alembic**: Initial migration for `organization_settings`, `departments`, `designations`, `roles`, `permissions`, `role_permissions`, `employees`, `invitations` + seed script.
4. **Supabase Auth & RBAC**: `core/security.py` (JWT verification), `core/permissions.py`, `integrations/supabase_auth.py`, `/api/v1/auth/me`, `/api/v1/invitations`, `/api/v1/employees`.
5. **Local Test Suite**: Pytest fixtures with local PostgreSQL, migration round-trip test, and RBAC/JWT security tests.

## Subsequent Phases
- **Phase 6.3:** Attendance, Leave (2-stage), and Notifications modules.
- **Phase 6.4:** Payroll (dual-control), Tasks & Projects, Announcements, Documents (Supabase Storage signed URLs), and Performance (4-stage).
- **Phase 6.5:** Flutter `Dio` repository implementations (`Remote*Repository`), `supabase_flutter` auth integration, and end-to-end integration verification.
