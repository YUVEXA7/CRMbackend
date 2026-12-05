# YUVEXA Employee App — Authentication & RBAC Design (Phase 6.1)

## 1. Supabase Authentication Flow

Supabase Auth is the **sole identity provider** (no custom password hashing or parallel auth table).

### 1.1 Onboarding & Authentication Sequence
1. **HR Creates Invitation:** HR Admin / Super Admin calls `POST /api/v1/invitations`. Backend validates uniqueness, creates an `invitations` row (`status = Pending`, hashed token, expiry), and triggers Supabase Auth invite / email delivery via `supabase_auth.py` (using server-side `SUPABASE_SERVICE_ROLE_KEY`).
2. **Employee Receives Invitation:** Email contains a deep link / token to `InvitationScreen` (`/auth/invitation`).
3. **Employee Accepts Invitation:** Flutter submits token + full name + chosen password to `POST /api/v1/auth/invitations/accept` (or Supabase Auth invite link + backend activation).
4. **Supabase Auth Establishes Identity:** Supabase Auth creates/activates `auth.users` and returns an `access_token` (JWT) and `refresh_token`.
5. **Backend Validates Access Token:** Flutter sends `Authorization: Bearer <access_token>` on all protected requests. FastAPI verifies the JWT signature (via Supabase JWKS `ES256`/`RS256` or `SUPABASE_JWT_SECRET` `HS256`), `iss` (`https://<project>.supabase.co/auth/v1`), `aud` (`authenticated`), and `exp`.
6. **Backend Maps Identity to Employee:** FastAPI extracts `sub` (`auth_user_id`), queries `employees` WHERE `auth_user_id = sub`.
   - If no active employee exists or `employees.status != 'Active'` (`Inactive`/`Suspended`), FastAPI rejects with `403 FORBIDDEN`.
7. **Authoritative Role & Permissions:** FastAPI loads `roles` and `role_permissions` from PostgreSQL — **never** from client headers, query params, or JWT custom claims that could be stale.
8. **Return Profile:** `GET /api/v1/auth/me` returns the employee profile, authoritative `role_code`, and effective `permission_codes`.

### 1.2 Token Refresh & Logout
- **Refresh:** Handled by the Flutter Supabase Auth client (or `supabase_flutter` SDK) using the `refresh_token` before `access_token` expiry, updating the `Dio` `Authorization` header via an interceptor.
- **Logout:** Flutter calls Supabase Auth `signOut()` + `POST /api/v1/auth/logout` (audit log) and clears `LocalSessionStore` / secure token storage.
- **Immediate Revocation:** If HR/Super Admin sets `employees.status = 'Inactive'` or `'Suspended'`, FastAPI immediately blocks every request in `get_current_active_employee()` even before the short-lived JWT expires, and `supabase_auth.py` disables/bans the `auth.users` account via Admin API.

### 1.3 Strict Security Rules
- **Never trust roles sent by Flutter** (the demo `selectedRole` switcher must be disabled in production builds).
- **Never accept `employee_id`, `created_by`, or `reviewed_by` from request bodies** for authorization or audit attribution; always derive the actor from the verified JWT.
- **Never expose `SUPABASE_SERVICE_ROLE_KEY` to Flutter.**

---

## 2. Server-Side RBAC Permission Matrix

| Module / Capability | Employee | Manager | HR Admin | Super Admin | Ownership / Scope Rule |
|---|---|---|---|---|---|
| **Dashboard Summary** | Own | Own + Team | Org HR | Full Org | Scoped per role |
| **Own Profile (`GET/PATCH /employees/me`)** | Yes | Yes | Yes | Yes | Self only; restricted fields read-only |
| **Employee Directory (`GET /employees`)** | Limited / Self | Assigned Team | All | All | Manager restricted to `reporting_manager_id == self.id` unless explicitly permitted |
| **Employee Admin (`POST/PATCH /employees`)** | No | No | Yes | Yes | HR & Super Admin only |
| **Invitations (`GET/POST/resend/cancel`)** | No | No | Yes | Yes | HR & Super Admin only |
| **Roles & Permissions (`GET /roles`)** | No | No | Read | Read/Assign | Only **Super Admin** can assign roles (`PATCH /roles/assignments/{id}`) |
| **Organization Settings (`/admin/settings`)** | No | No | Read | Read/Write | Only **Super Admin** can modify org settings |
| **Own Attendance (Check-In/Out/History/Adj)** | Yes | Yes | Yes | Yes | Self only; server UTC timestamps |
| **Team / Org Attendance** | No | Team Only | All | All | Manager scoped to assigned team |
| **Attendance Adjustment Approval** | No | No | Yes | Yes | Cannot self-approve own adjustment |
| **Leave Request (Submit/Cancel/Balance)** | Own | Own | Own | Own | Self only |
| **Leave Stage 1 (Manager Decision)** | No | Team Only | No* | No* | Must be requester's `reporting_manager_id`; **HR cannot bypass Manager stage** in normal workflow |
| **Leave Stage 2 (HR Final Decision)** | No | No | Yes | Yes | Requires `stage == PendingHr`; cannot self-approve |
| **Own Payslips (`GET /payroll/payslips`)** | Own Published | Own Published | Own Published | Own Published | Never access another employee's payslip via employee endpoint |
| **Payroll Runs & Dual-Control Approval** | No | No | Yes | Yes | **Creator cannot final-approve own run** (`actor_id != created_by_id`) |
| **Tasks & Projects** | Assigned / Member | Team / Owned Projects | All | All | Task comments/status restricted to participants/managers/admins |
| **Announcements (Read / Acknowledge)** | Published (Audience) | Published (Audience) | All | All | Draft/Archived visible only to HR & Super Admin |
| **Announcements (Create/Publish/Archive)** | No | No | Yes | Yes | HR & Super Admin only |
| **Documents (View / Signed Download)** | Own + Policy | Own + Team/Policy | All | All | `HR` / confidential docs blocked for Employee & Manager |
| **Documents (Upload / Archive)** | Personal Only | Personal Only | All | All | Signed upload URL gated by category & role |
| **Performance Goals & Self-Review** | Own | Own + Team | All | All | Self-review editable only by owner in `PendingSelfReview` |
| **Performance Manager Review / Return** | No | Team Only | No | No* | Must be `reviewer_manager_id` in `PendingManagerReview` |
| **Performance Cycles & HR Finalize** | No | No | Yes | Yes | HR Finalize requires `PendingHr` |
| **Notifications & Preferences** | Own | Own | Own | Own | Strictly `recipient_employee_id == self.id` |
