# YUVEXA Employee App — Frontend-to-Backend API Contract (Phase 6.1)

**Base Path:** `/api/v1`  
**Transport:** HTTPS JSON (`Content-Type: application/json`, `Accept: application/json`)  
**Authentication:** `Authorization: Bearer <supabase_access_token>` (except `/health/*` and public invitation verification)

---

## 1. Standard REST Conventions & Envelopes

### 1.1 Success Response Envelope
```json
{
  "success": true,
  "data": {},
  "meta": {
    "request_id": "req_9f4b2c1a8d",
    "timestamp": "2026-12-05T12:30:00Z",
    "pagination": {
      "page": 1,
      "page_size": 20,
      "total_items": 42,
      "total_pages": 3
    }
  },
  "error": null
}
```
*(For non-paginated endpoints, `meta.pagination` is omitted or `null`.)*

### 1.2 Standard Error Envelope
```json
{
  "success": false,
  "data": null,
  "meta": {
    "request_id": "req_9f4b2c1a8d",
    "timestamp": "2026-12-05T12:30:00Z"
  },
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "One or more fields failed validation.",
    "details": [
      {
        "field": "end_date",
        "reason": "End date cannot precede start date."
      }
    ]
  }
}
```

### 1.3 Standard Error Codes & HTTP Statuses
| HTTP | Error Code | Meaning |
|---|---|---|
| `400` | `BAD_REQUEST` | Malformed request or invalid query parameter |
| `401` | `UNAUTHORIZED` | Missing, expired, or invalid Supabase JWT |
| `403` | `FORBIDDEN` | Authenticated user lacks role/ownership permission, or account is disabled |
| `404` | `NOT_FOUND` | Requested resource UUID does not exist or is outside caller scope |
| `409` | `CONFLICT` | Duplicate employee code/email, overlapping leave, invalid state transition, dual-control violation |
| `422` | `VALIDATION_ERROR` | Pydantic field validation failure (includes `details[]`) |
| `429` | `RATE_LIMITED` | Too many requests |
| `500` | `INTERNAL_ERROR` | Unhandled server error (sanitized; includes `request_id` for log correlation) |

### 1.4 Pagination, Filtering, Sorting & Search
- **Pagination:** `?page=1&page_size=20` (default `20`, max `100`).
- **Search:** `?search=<query>` (case-insensitive `ILIKE` on indexed text columns).
- **Sorting:** `?sort_by=<field>&sort_order=asc|desc`.
- **Conventions:** All IDs are UUID v4 strings; all timestamps are ISO-8601 UTC (`2026-12-05T09:30:00Z`); all calendar dates are `YYYY-MM-DD`.

---

## 2. Frontend Repository-to-API Mapping

### Module 1: Authentication & Session (`SessionNotifier` — *Proposed `AuthRepository`*)
*Audit note: Currently handled in-memory by `SessionNotifier` (`session_provider.dart`) without a repository interface.*

| Source / Proposed Method | Input | Expected Response | Auth & Role | Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| *(Proposed)* `getCurrentSessionProfile()` | Bearer JWT | `AuthenticatedEmployeeDTO` (profile, authoritative role, permission codes) | Required · Any Active | Reject disabled/revoked employees · `employees`, `roles`, `permissions` | `GET /api/v1/auth/me` |
| *(Proposed)* `verifyInvitation(token)` | `token` | Invitation preview (email, department, designation, status) | Public (token-bound) | Must be `Pending` and not expired · `invitations` | `GET /api/v1/auth/invitations/verify` |
| *(Proposed)* `acceptInvitation(token, password)` | `token`, `full_name`, `password` | Supabase session / activation confirmation | Public (token-bound) | Creates/links Supabase Auth user, marks invitation `Accepted`, activates employee · `invitations`, `employees` | `POST /api/v1/auth/invitations/accept` |
| *(Proposed)* `signOut()` | Bearer JWT | `{ "revoked": true }` | Required · Any Active | Optional session audit log | `POST /api/v1/auth/logout` |

---

### Module 2: Employees & Profile (`EmployeeRepository` — `mock_employee_repository.dart`)
*Audit note: `searchEmployees(query)` and `getMyTeam(managerName)` exist on `MockEmployeeRepository` but are missing from `abstract class EmployeeRepository`. They should be added to the interface or unified into `getEmployees(search, scope)`.*

| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getEmployees()` | Optional `?search=&department=&status=&scope=all\|team&page=&page_size=` | `List<EmployeeDTO>` | Required · All (Manager scoped to team unless directory view permitted; HR/Super Admin all) | Scoped visibility · `employees`, `departments`, `designations` | `GET /api/v1/employees` |
| `getEmployeeById(id)` | `id` (UUID) | `EmployeeDTO` | Required · Self, Manager (team member), HR Admin, Super Admin | `404` if missing; `403` if outside manager team · `employees` | `GET /api/v1/employees/{employee_id}` |
| `getMyProfile(employeeId)` | Derived from JWT (ignore untrusted ID) | `EmployeeDTO` | Required · Any Active | Returns caller's own employee record · `employees` | `GET /api/v1/employees/me` |
| `updateMyProfile(updated)` | `full_name`, `personal_email`, `phone`, `date_of_birth`, `address`, `emergency_contact` | Updated `EmployeeDTO` | Required · Any Active | Cannot self-edit `employee_code`, `work_email`, `department`, `designation`, `reporting_manager`, `role`, `status` · `employees` | `PATCH /api/v1/employees/me` |
| `createEmployee(employee)` | Employee payload | Created `EmployeeDTO` | Required · HR Admin, Super Admin | Unique `employee_code` & `work_email` (`409` on duplicate) · `employees` | `POST /api/v1/employees` |
| `updateEmployee(employee)` | `employee_id` + editable admin fields | Updated `EmployeeDTO` | Required · HR Admin, Super Admin | Cannot create circular `reporting_manager_id` · `employees` | `PATCH /api/v1/employees/{employee_id}` |
| `searchEmployees(query)` *(concrete)* | `query` | `List<EmployeeDTO>` | Required · Any Active | Mapped to `?search=` on `/employees` | `GET /api/v1/employees?search={q}` |
| `getMyTeam(managerName)` *(concrete)* | Derived from JWT `employee_id` | `List<EmployeeDTO>` | Required · Manager, HR Admin, Super Admin | Filters `reporting_manager_id == current_employee.id` | `GET /api/v1/employees?scope=team` |
| `getDepartments()` | None | `List<DepartmentDTO>` | Required · Any Active | `departments` | `GET /api/v1/departments` |
| `getDesignations()` | None | `List<DesignationDTO>` | Required · Any Active | `designations` | `GET /api/v1/designations` |

---

### Module 3: Invitations (`InvitationRepository` — `invitations_provider.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getInvitations()` | Optional `?status=&page=&page_size=` | `List<InvitationDTO>` | Required · HR Admin, Super Admin | `invitations` | `GET /api/v1/invitations` |
| `createInvitation(item)` | `email`, `role`, `department_id`, `designation_id`, `reporting_manager_id` | `InvitationDTO` (`Pending`) | Required · HR Admin, Super Admin | Unique active invitation / non-existing work email (`409`); triggers Supabase Auth invite · `invitations` | `POST /api/v1/invitations` |
| `resendInvitation(id)` | `invitation_id` | `InvitationDTO` | Required · HR Admin, Super Admin | Only `Pending` or `Expired` invitations can be resent (`409` if `Accepted`/`Cancelled`) · `invitations` | `POST /api/v1/invitations/{invitation_id}/resend` |
| `cancelInvitation(id)` | `invitation_id` | `InvitationDTO` (`Cancelled`) | Required · HR Admin, Super Admin | Cannot cancel `Accepted` invitation (`409`) · `invitations` | `POST /api/v1/invitations/{invitation_id}/cancel` |

---

### Module 4: Roles & Permissions (`RoleRepository` — `roles_provider.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getRoles()` | None | `List<RolePermissionMatrixDTO>` | Required · HR Admin, Super Admin | `roles`, `permissions`, `role_permissions` | `GET /api/v1/roles` |
| `getPermissionCategories()` | None | `List<PermissionDTO>` | Required · HR Admin, Super Admin | `permissions` | `GET /api/v1/permissions` |
| `updateDemoRoleAssignment(employeeId, role)` | `employee_id`, `role_code` | Updated role assignment | Required · Super Admin only | Super Admin cannot demote last active Super Admin · `employees`, `roles` | `PATCH /api/v1/roles/assignments/{employee_id}` |

---

### Module 5: Attendance (`AttendanceRepository` — `mock_attendance_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getTodayAttendance()` | None (caller from JWT) | `AttendanceRecordDTO \| null` | Required · Any Active | Looks up `(employee_id, current_office_date)` · `attendance_records` | `GET /api/v1/attendance/today` |
| `checkIn()` | Optional `office_location_id` (no GPS) | `AttendanceRecordDTO` (`Checked In`) | Required · Any Active | Reject duplicate check-in or already `Completed` day (`409`); uses server UTC timestamp · `attendance_records`, `attendance_audit_logs` | `POST /api/v1/attendance/check-in` |
| `checkOut()` | None | `AttendanceRecordDTO` (`Completed`) | Required · Any Active | Requires active `Checked In` record (`409`); computes duration server-side · `attendance_records`, `attendance_audit_logs` | `POST /api/v1/attendance/check-out` |
| `getAttendanceHistory()` | Optional `?month=&page=&page_size=` | `List<AttendanceRecordDTO>` | Required · Any Active (own records) | `attendance_records` | `GET /api/v1/attendance/history` |
| `getOrganizationAttendance()` | Optional `?date=&department_id=&status=` | `List<AttendanceRecordDTO>` | Required · Manager (team only), HR Admin & Super Admin (all) | Team scoping enforced server-side · `attendance_records`, `employees` | `GET /api/v1/attendance/organization` |
| `getAdjustmentRequests()` | Optional `?status=` | `List<AttendanceAdjustmentDTO>` | Required · Employee (own), HR Admin / Super Admin (all) | `attendance_adjustment_requests` | `GET /api/v1/attendance/adjustments` |
| `submitAdjustmentRequest(request)` | `attendance_date`, `requested_check_in`, `requested_check_out`, `reason`, `supporting_note` | `AttendanceAdjustmentDTO` (`Pending`) | Required · Any Active | Validate time ordering; prevent duplicate pending adjustment for same date (`409`) · `attendance_adjustment_requests` | `POST /api/v1/attendance/adjustments` |
| `approveAdjustment(id, reviewedBy, comment)` | `adjustment_id`, `comment` (`reviewedBy` from JWT!) | `AttendanceAdjustmentDTO` (`Approved`) | Required · HR Admin, Super Admin | Must be `Pending` (`409`); cannot self-approve own adjustment; updates `attendance_records` + writes `attendance_audit_logs` | `POST /api/v1/attendance/adjustments/{adjustment_id}/approve` |
| `rejectAdjustment(id, reviewedBy, comment)` | `adjustment_id`, `comment` (`reviewedBy` from JWT!) | `AttendanceAdjustmentDTO` (`Rejected`) | Required · HR Admin, Super Admin | Must be `Pending` (`409`); cannot self-reject; writes `attendance_audit_logs` | `POST /api/v1/attendance/adjustments/{adjustment_id}/reject` |

---

### Module 6: Leave (`LeaveRepository` — `mock_leave_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getLeaveBalance()` | Optional `?year=` | `List<LeaveBalanceDTO>` | Required · Any Active (own) | `leave_balances`, `leave_types` | `GET /api/v1/leave/balances` |
| `getLeaveHistory()` | Optional `?scope=mine\|approvals&stage=&page=` | `List<LeaveRequestDTO>` | Required · Employee (own), Manager (own + team), HR/Super Admin (all) | `leave_requests`, `leave_approval_steps` | `GET /api/v1/leave/requests` |
| `getLeaveRequestDetails(id)` | `request_id` | `LeaveRequestDetailDTO` (includes approval history) | Required · Owner, Assigned Manager, HR/Super Admin | `403` if outside scope · `leave_requests`, `leave_approval_history` | `GET /api/v1/leave/requests/{request_id}` |
| `submitLeaveRequest(request)` | `leave_type_id`, `start_date`, `end_date`, `day_portion`, `reason`, `document_id?` | `LeaveRequestDTO` (`PendingManager`) | Required · Any Active | `end_date >= start_date`; no overlapping non-rejected/non-cancelled leave for `employee_id`; sufficient balance (unless Unpaid) · `leave_requests`, `leave_balances` | `POST /api/v1/leave/requests` |
| `cancelLeaveRequest(id)` | `request_id` | `LeaveRequestDTO` (`Cancelled`) | Required · Request Owner only | Only `PendingManager` or `PendingHr` can be cancelled (`409`); restores pending balance | `POST /api/v1/leave/requests/{request_id}/cancel` |
| `managerDecision(id, approve, note)` | `request_id`, `approve`, `note?` | `LeaveRequestDTO` (`PendingHr` or `Rejected`) | Required · Manager (must be requester's `reporting_manager_id`) | Must be in `PendingManager` (`409`); cannot self-approve (`403`); records `leave_approval_steps` & `leave_approval_history` | `POST /api/v1/leave/requests/{request_id}/manager-decision` |
| `hrFinalDecision(id, approve, note)` | `request_id`, `approve`, `note?` | `LeaveRequestDTO` (`Approved` or `Rejected`) | Required · HR Admin, Super Admin | Must be in `PendingHr` (`409` — cannot bypass Manager approval); cannot self-approve; deducts `leave_balances` on approval | `POST /api/v1/leave/requests/{request_id}/hr-decision` |
| `getHolidayCalendar()` | Optional `?year=` | `List<HolidayItemDTO>` | Required · Any Active | `organization_holidays` | `GET /api/v1/leave/holidays` |

---

### Module 7: Payroll (`PayrollRepository` — `mock_payroll_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getPublishedPayslips()` | Optional `?year=&page=` | `List<PayslipDTO>` | Required · Any Active (own published payslips only) | Strictly filters `employee_id == current_employee.id` and `status == 'Published'` · `payslips` | `GET /api/v1/payroll/payslips` |
| *(Proposed)* `getPayslipDetail(id)` | `payslip_id` | `PayslipDetailDTO` | Required · Payslip Owner, HR Admin, Super Admin | `403` if another employee's payslip · `payslips` | `GET /api/v1/payroll/payslips/{payslip_id}` |
| `getPayrollRuns()` | Optional `?status=&page=` | `List<PayrollRunDTO>` | Required · HR Admin, Super Admin | `payroll_runs`, `payroll_periods` | `GET /api/v1/payroll/runs` |
| `createPayrollRun(periodLabel, createdBy)` | `payroll_period_id` (`createdBy` from JWT!) | `PayrollRunDTO` (`Draft`) | Required · HR Admin, Super Admin | One active run per period (`409`) · `payroll_runs` | `POST /api/v1/payroll/runs` |
| `advanceRunStatus(runId, nextStatus, actorName)` | `run_id`, `next_status`, `comment?` (`actor` from JWT!) | `PayrollRunDTO` | Required · HR Admin, Super Admin | Valid forward transitions only (`Draft->Calculated->Reviewed->Approved->Published`); **Dual-control**: `actor_id != created_by_id` on `Approved` (`409`) · `payroll_runs`, `payroll_approvals` | `POST /api/v1/payroll/runs/{run_id}/transition` |

---

### Module 8: Tasks & Projects (`TaskRepository` — `mock_task_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getTasks()` | Optional `?project_id=&status=&priority=&assignee_id=&search=&sort_by=` | `List<TaskDTO>` | Required · Employee (assigned/created), Manager (team/projects), HR/Super Admin (all) | `tasks`, `task_assignees` | `GET /api/v1/tasks` |
| `createTask(task)` | `title`, `description`, `project_id`, `assignee_id`, `priority`, `due_date` | `TaskDTO` | Required · Manager, HR Admin, Super Admin (or project owner) | Project must exist and not be `Cancelled` · `tasks`, `task_activity` | `POST /api/v1/tasks` |
| `updateTaskStatus(taskId, status)` | `task_id`, `status` | `TaskDTO` | Required · Assignee, Assigner, Manager, Admin | `Completed` cannot revert directly to `To Do` (`409`) · `tasks`, `task_activity` | `PATCH /api/v1/tasks/{task_id}/status` |
| `updateTaskProgress(taskId, progress)` | `task_id`, `progress` (`0.0..1.0`) | `TaskDTO` | Required · Assignee, Manager, Admin | Range `[0.0, 1.0]` · `tasks`, `task_activity` | `PATCH /api/v1/tasks/{task_id}/progress` |
| `assignTask(taskId, assignee)` | `task_id`, `assignee_id` | `TaskDTO` | Required · Manager, Project Owner, HR/Super Admin | Assignee must be active employee · `tasks`, `task_assignees`, `task_activity` | `PATCH /api/v1/tasks/{task_id}/assign` |
| `addComment(taskId, comment)` | `task_id`, `body` | `TaskDTO` | Required · Task Assignee, Project Member, Manager, Admin | Non-empty body · `task_comments`, `task_activity` | `POST /api/v1/tasks/{task_id}/comments` |
| `getProjects()` | Optional `?status=&search=` | `List<ProjectDTO>` | Required · Employee (member), Manager/HR/Super Admin (all) | `projects`, `project_members` | `GET /api/v1/projects` |
| `createProject(project)` | `name`, `description`, `owner_id`, `start_date`, `end_date`, `priority`, `member_ids` | `ProjectDTO` | Required · Manager, HR Admin, Super Admin | `end_date >= start_date` · `projects`, `project_members` | `POST /api/v1/projects` |
| `updateProjectStatus(projectId, status)` | `project_id`, `status` | `ProjectDTO` | Required · Project Owner, Manager, HR/Super Admin | Valid status enum · `projects` | `PATCH /api/v1/projects/{project_id}/status` |
| `addProjectMember(projectId, member)` | `project_id`, `employee_id` | `ProjectDTO` | Required · Project Owner, Manager, HR/Super Admin | Idempotent or `409` if already member · `project_members` | `POST /api/v1/projects/{project_id}/members` |
| `removeProjectMember(projectId, member)` | `project_id`, `employee_id` | `ProjectDTO` | Required · Project Owner, Manager, HR/Super Admin | Cannot remove project owner without reassignment · `project_members` | `DELETE /api/v1/projects/{project_id}/members/{employee_id}` |

---

### Module 9: Announcements (`AnnouncementRepository` — `mock_announcement_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getAnnouncements()` | Optional `?status=&priority=` | `List<AnnouncementDTO>` | Required · Any Active (Employee/Manager see only `Published` matching audience; HR/Super Admin see all incl. `Draft`/`Archived`) | `announcements`, `announcement_audiences`, `announcement_acknowledgements` | `GET /api/v1/announcements` |
| `createAnnouncement(item)` | `title`, `body`, `audience`, `priority`, `status` (`Draft`\|`Published`) | `AnnouncementDTO` | Required · HR Admin, Super Admin | `announcements`, `announcement_audiences` | `POST /api/v1/announcements` |
| `publishAnnouncement(id)` | `announcement_id` | `AnnouncementDTO` (`Published`) | Required · HR Admin, Super Admin | Only `Draft` can be published (`409`) · `announcements` | `POST /api/v1/announcements/{announcement_id}/publish` |
| `archiveAnnouncement(id)` | `announcement_id` | `AnnouncementDTO` (`Archived`) | Required · HR Admin, Super Admin | Only `Published` can be archived (`409`) · `announcements` | `POST /api/v1/announcements/{announcement_id}/archive` |
| `acknowledge(id)` | `announcement_id` | `AnnouncementDTO` | Required · Any Active | Must be `Published` and visible to caller; idempotent insert into `announcement_acknowledgements` | `POST /api/v1/announcements/{announcement_id}/acknowledge` |

---

### Module 10: Documents (`DocumentRepository` — `mock_document_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getDocuments()` | Optional `?category=&status=` | `List<DocumentDTO>` | Required · Any Active | Filtered by `access_level` and ownership (`Employee` sees own + company policies; `HR` docs hidden from Employee/Manager) · `documents`, `document_access` | `GET /api/v1/documents` |
| `uploadDocument(doc)` | Metadata + file upload intent (`title`, `category_id`, `access_level`, `owner_employee_id?`, `file_name`, `mime_type`, `size_bytes`) | `DocumentUploadDTO` (metadata + signed Supabase Storage upload URL) | Required · Employee (Personal Docs only), HR Admin & Super Admin (All) | Allowed MIME types & max file size · `documents`, `document_access` | `POST /api/v1/documents` |
| *(Proposed)* `getDocumentDownloadUrl(id)` | `document_id` | `{ "signed_url": "...", "expires_in": 60 }` | Required · Authorized viewer | Short-lived Supabase Storage signed URL (`60s`) · `documents`, `document_access` | `GET /api/v1/documents/{document_id}/download-url` |
| `archiveDocument(id)` | `document_id` | `DocumentDTO` (`Archived`) | Required · HR Admin, Super Admin (or owner for Personal Docs) | `documents` | `POST /api/v1/documents/{document_id}/archive` |

---

### Module 11: Performance (`PerformanceRepository` — `mock_performance_repository.dart`)
| Repository Method | Input Parameters | Expected Response | Auth & Role | Business Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getGoals()` | Optional `?employee_id=&status=` | `List<PerformanceGoalDTO>` | Required · Employee (own), Manager (own + team), HR/Super Admin (all) | `performance_goals` | `GET /api/v1/performance/goals` |
| `createGoal(goal)` | `title`, `description`, `category`, `metric`, `start_date`, `target_date`, `priority`, `owner_employee_id?` | `PerformanceGoalDTO` | Required · Any Active (own) or Manager/HR (for team) | `target_date >= start_date` · `performance_goals` | `POST /api/v1/performance/goals` |
| `updateGoalProgress(id, progress, note)` | `goal_id`, `progress` (`0.0..1.0`), `note` | `PerformanceGoalDTO` | Required · Goal Owner, Manager, HR Admin | `0.0 <= progress <= 1.0` · `performance_goals` | `PATCH /api/v1/performance/goals/{goal_id}/progress` |
| `getCycles()` | None | `List<PerformanceCycleDTO>` | Required · Any Active | `performance_cycles` | `GET /api/v1/performance/cycles` |
| `createCycle(name, period)` | `name`, `start_date`, `end_date` | `PerformanceCycleDTO` | Required · HR Admin, Super Admin | `performance_cycles` | `POST /api/v1/performance/cycles` |
| `getReviews()` | Optional `?cycle_id=&stage=` | `List<PerformanceReviewDTO>` | Required · Employee (own), Manager (team), HR/Super Admin (all) | `performance_reviews` | `GET /api/v1/performance/reviews` |
| `saveSelfReviewDraft(id, summary, rating)` | `review_id`, `self_summary`, `rating` (`1..5`) | `PerformanceReviewDTO` | Required · Review Owner only | Stage must be `PendingSelfReview` (`409`) · `performance_reviews` | `PATCH /api/v1/performance/reviews/{review_id}/self-draft` |
| `submitSelfReview(id, summary, ...)` | `review_id`, `self_summary`, `strengths`, `challenges`, `improvements`, `rating` | `PerformanceReviewDTO` (`PendingManagerReview`) | Required · Review Owner only | Stage must be `PendingSelfReview`; writes `performance_review_history` | `POST /api/v1/performance/reviews/{review_id}/self-submit` |
| `returnReview(id, feedback)` | `review_id`, `feedback` | `PerformanceReviewDTO` (`PendingSelfReview`, `returned_for_changes=true`) | Required · Assigned Manager only | Stage must be `PendingManagerReview` (`409`); writes `performance_review_history` | `POST /api/v1/performance/reviews/{review_id}/return` |
| `submitManagerReview(id, feedback)` | `review_id`, `manager_feedback` | `PerformanceReviewDTO` (`PendingHr`) | Required · Assigned Manager only | Stage must be `PendingManagerReview` (`409`); cannot self-review · `performance_reviews`, `performance_review_history` | `POST /api/v1/performance/reviews/{review_id}/manager-submit` |
| `finalizeHrReview(id, hrComment)` | `review_id`, `hr_comment` | `PerformanceReviewDTO` (`Completed`) | Required · HR Admin, Super Admin | Stage must be `PendingHr` (`409`); writes `performance_review_history` | `POST /api/v1/performance/reviews/{review_id}/hr-finalize` |

---

### Module 12: Notifications (`NotificationsNotifier` — *Proposed `NotificationRepository`*)
*Audit note: Currently backed by hardcoded list + `SharedPreferences` in `notifications_provider.dart`.*

| Proposed Method | Input | Expected Response | Auth & Role | Validation & Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `getNotifications()` | `?filter=all\|unread\|read&type=&page=` | `NotificationsPageDTO` (items + `unread_count`) | Required · Any Active (own) | `notifications` | `GET /api/v1/notifications` |
| `markRead(id)` | `notification_id` | `NotificationDTO` (`read_at != null`) | Required · Owner only | `notifications` | `PATCH /api/v1/notifications/{notification_id}/read` |
| `markAllAsRead()` | None | `{ "updated_count": N }` | Required · Owner only | `notifications` | `POST /api/v1/notifications/read-all` |
| `dismiss(id)` | `notification_id` | `{ "dismissed": true }` | Required · Owner only | Soft delete / `dismissed_at` · `notifications` | `DELETE /api/v1/notifications/{notification_id}` |
| `getPreferences()` | None | `NotificationPreferencesDTO` | Required · Any Active | `notification_preferences` | `GET /api/v1/notifications/preferences` |
| `updatePreferences(prefs)` | 6 boolean toggles | `NotificationPreferencesDTO` | Required · Any Active | `notification_preferences` | `PUT /api/v1/notifications/preferences` |

---

### Module 13: Dashboard & Organization Settings (*Proposed Endpoints*)
| Screen / Consumer | Input | Expected Response | Auth & Role | Entities | Endpoint & Method |
|---|---|---|---|---|---|
| `DashboardScreen` | None | `DashboardSummaryDTO` (role-tailored KPIs, today attendance, unread count) | Required · Any Active | Aggregated read across modules | `GET /api/v1/dashboard/summary` |
| `AdminSettingsScreen` | None / Settings payload | `OrganizationSettingsDTO` | Required · HR/Super Admin (read), Super Admin (write) | `organization_settings` | `GET /api/v1/admin/settings`, `PATCH /api/v1/admin/settings` |
