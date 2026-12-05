# YUVEXA Backend — Complete API Inventory (Phase 6.6)

**Total Registered OpenAPI Paths:** 77  
**Total HTTP Operations:** 96  
**Envelope:** All endpoints return `ApiResponse[T]` (`success`, `data`, `meta`, `error`).  
**Auth Default:** All `/api/v1/*` endpoints require `Authorization: Bearer <supabase_access_token>` and active `employees` DB mapping.

---

## 1. Health & Observability (`2` operations)
| Method | Route | Auth | Response Schema | Notes |
|---|---|---|---|---|
| `GET` | `/health/live` | Public | `ApiResponse[LiveStatus]` | No DB connection |
| `GET` | `/health/ready` | Public | `ApiResponse[ReadyStatus]` | `SELECT 1` with 2s timeout; `503` on outage |

## 2. Authentication (`3` operations)
| Method | Route | Required Permission | Response Schema | Tested |
|---|---|---|---|---|
| `GET` | `/api/v1/auth/verify` | Bearer JWT | `ApiResponse[TokenVerificationPreview]` | Yes |
| `GET` | `/api/v1/auth/me` | Active Employee | `ApiResponse[AuthMeResponse]` | Yes |
| `GET` | `/api/v1/auth/permissions` | Active Employee | `ApiResponse[AuthPermissionsResponse]` | Yes |

## 3. Employees (`10` operations)
| Method | Route | Role / Permission | Pagination | Tested |
|---|---|---|---|---|
| `GET` | `/api/v1/departments` | Authenticated | No | Yes |
| `GET` | `/api/v1/designations` | Authenticated | No | Yes |
| `GET` | `/api/v1/employees` | Authenticated (role-scoped) | Yes (`page`, `page_size`) | Yes |
| `POST` | `/api/v1/employees` | `HR Admin`, `Super Admin` | No | Yes |
| `GET` | `/api/v1/employees/me` | `profile:read_own` | No | Yes |
| `PATCH` | `/api/v1/employees/me` | `profile:update_own` | No | Yes |
| `GET` | `/api/v1/employees/{employee_id}` | Self / Manager (team) / Admin | No | Yes |
| `PATCH` | `/api/v1/employees/{employee_id}` | `HR Admin`, `Super Admin` | No | Yes |
| `GET` | `/api/v1/employees/{employee_id}/reporting` | Self / Manager / Admin | No | Yes |
| `GET` | `/api/v1/employees/{employee_id}/team` | `Manager`, `HR Admin`, `Super Admin` | No | Yes |

## 4. Attendance (`11` operations)
| Method | Route | Role / Permission | Pagination | Tested |
|---|---|---|---|---|
| `POST` | `/api/v1/attendance/check-in` | `attendance:own` | No | Yes |
| `POST` | `/api/v1/attendance/check-out` | `attendance:own` | No | Yes |
| `GET` | `/api/v1/attendance/me/today` | `attendance:own` | No | Yes |
| `GET` | `/api/v1/attendance/me` | `attendance:own` | Yes | Yes |
| `GET` | `/api/v1/attendance/me/summary` | `attendance:own` | No | Yes |
| `GET` | `/api/v1/attendance` | `Manager` (team), `HR/Super Admin` | Yes | Yes |
| `GET` | `/api/v1/attendance/{attendance_id}` | Owner / Manager / Admin | No | Yes |
| `PATCH` | `/api/v1/attendance/{attendance_id}` | `attendance:adjust_approve` | No | Yes |
| `POST` | `/api/v1/attendance/adjustments` | `attendance:own` | No | Yes |
| `POST` | `/api/v1/attendance/adjustments/{adjustment_id}/approve` | `attendance:adjust_approve` | No | Yes |
| `POST` | `/api/v1/attendance/adjustments/{adjustment_id}/reject` | `attendance:adjust_approve` | No | Yes |

## 5. Leave (`11` operations)
| Method | Route | Role / Permission | Pagination | Tested |
|---|---|---|---|---|
| `GET` | `/api/v1/leaves/types` | Authenticated | No | Yes |
| `GET` | `/api/v1/leaves/holidays` | Authenticated | No | Yes |
| `GET` | `/api/v1/leaves/balances/me` | `leave:own` | No | Yes |
| `POST` | `/api/v1/leaves` | `leave:own` | No | Yes |
| `GET` | `/api/v1/leaves/me` | `leave:own` | Yes | Yes |
| `GET` | `/api/v1/leaves/approvals/pending` | `Manager`, `HR/Super Admin` | Yes | Yes |
| `GET` | `/api/v1/leaves/team-calendar` | `Manager`, `HR/Super Admin` | No | Yes |
| `GET` | `/api/v1/leaves/{leave_id}` | Owner / Manager / Admin | No | Yes |
| `POST` | `/api/v1/leaves/{leave_id}/manager-approval` | `leave:approve_manager` | No | Yes |
| `POST` | `/api/v1/leaves/{leave_id}/hr-approval` | `leave:approve_hr` | No | Yes |
| `POST` | `/api/v1/leaves/{leave_id}/cancel` | `leave:own` (Owner only) | No | Yes |

## 6. Tasks & Projects (`15` operations)
- **Tasks (`8`):** `POST /tasks`, `GET /tasks`, `GET /tasks/me`, `GET /tasks/team`, `GET /tasks/{task_id}`, `PATCH /tasks/{task_id}`, `PATCH /tasks/{task_id}/status`, `POST /tasks/{task_id}/comments`.
- **Projects (`7`):** `POST /projects`, `GET /projects`, `GET /projects/me`, `GET /projects/{project_id}`, `PATCH /projects/{project_id}`, `POST /projects/{project_id}/members`, `DELETE /projects/{project_id}/members/{employee_id}`.

## 7. Payroll (`11` operations)
- `GET/POST /api/v1/payroll/periods`, `GET/POST /api/v1/payroll/runs`, `GET /api/v1/payroll/runs/{run_id}`, `POST /api/v1/payroll/runs/{run_id}/calculate|submit|approve|publish`, `GET /api/v1/payroll/me/payslips`, `GET /api/v1/payroll/me/payslips/{payslip_id}`.

## 8. Documents (`7` operations)
- `POST /api/v1/documents/upload`, `GET /api/v1/documents`, `GET /api/v1/documents/me`, `GET /api/v1/documents/{document_id}`, `GET /api/v1/documents/{document_id}/download`, `PATCH /api/v1/documents/{document_id}`, `DELETE /api/v1/documents/{document_id}`.

## 9. Announcements (`8` operations)
- `POST /api/v1/announcements`, `GET /api/v1/announcements`, `GET /api/v1/announcements/me`, `GET /api/v1/announcements/{announcement_id}`, `PATCH /api/v1/announcements/{announcement_id}`, `POST /api/v1/announcements/{announcement_id}/publish|archive|read`.

## 10. Notifications (`6` operations)
- `GET /api/v1/notifications`, `GET /api/v1/notifications/unread-count`, `PATCH /api/v1/notifications/{notification_id}/read`, `POST /api/v1/notifications/read-all`, `GET/PUT /api/v1/notifications/preferences`.

## 11. Performance (`12` operations)
- `GET/POST /api/v1/performance/cycles`, `GET/POST /api/v1/performance/goals`, `PATCH /api/v1/performance/goals/{goal_id}/progress`, `GET/POST /api/v1/performance/reviews`, `GET /api/v1/performance/me`, `GET/PATCH /api/v1/performance/reviews/{review_id}`, `POST /api/v1/performance/reviews/{review_id}/submit|complete`.

---

## Audit Findings on Inventory
- **Duplicate / Unregistered Routers:** None (all 11 v1 routers + Health are registered in `app/api/v1/router.py` and `app/main.py`).
- **Missing Contract Endpoints (from Phase 6.1 `FRONTEND_API_CONTRACT.md`):**
  - `GET /api/v1/attendance/adjustments` (service/repo exist; HTTP GET route not yet exposed).
  - `invitations` (`/api/v1/invitations/*`), `roles` (`/api/v1/roles/*`), `admin/settings` (`/api/v1/admin/settings`), and `dashboard/summary` (`/api/v1/dashboard/summary`).
