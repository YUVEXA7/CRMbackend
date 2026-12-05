# YUVEXA Employee App — PostgreSQL Database Schema Design (Phase 6.1)

**Database:** PostgreSQL 15+ (Supabase Managed PostgreSQL)  
**Scope:** Single-organization schema for YUVEXA (no multi-tenant `tenant_id` partitioning).  
**Conventions:**
- Primary Keys: `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
- Timestamps: `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Soft Delete / Archive: Explicit `status` or `archived_at TIMESTAMPTZ` where workflows require retention.
- Confirmed vs. Proposed: Tables directly backing Flutter models are marked **[Confirmed]**; normalization/audit/auth tables added for integrity are marked **[Proposed Design]**.

---

## 1. Organization, Identity & RBAC

### 1.1 `organization_settings` **[Confirmed via `AdminSettingsScreen`]**
- **Purpose:** Stores single-row YUVEXA organization configuration (office location, shift hours, attendance mode).
- **Columns:** `id UUID PK`, `organization_name TEXT NOT NULL DEFAULT 'YUVEXA'`, `primary_office_name TEXT NOT NULL`, `default_shift_start TIME NOT NULL`, `default_shift_end TIME NOT NULL`, `attendance_mode TEXT NOT NULL DEFAULT 'OFFICE_ONLY'`, `dual_control_payroll BOOLEAN NOT NULL DEFAULT true`, `updated_by_employee_id UUID FK -> employees.id`, `created_at`, `updated_at`.

### 1.2 `departments` & `designations` **[Confirmed via `EmployeeRepository`]**
- **`departments`**: `id UUID PK`, `name TEXT NOT NULL UNIQUE`, `code TEXT UNIQUE`, `is_active BOOLEAN NOT NULL DEFAULT true`, `created_at`, `updated_at`.
- **`designations`**: `id UUID PK`, `title TEXT NOT NULL UNIQUE`, `is_active BOOLEAN NOT NULL DEFAULT true`, `created_at`, `updated_at`.

### 1.3 `roles`, `permissions`, `role_permissions` **[Confirmed via `RoleRepository`]**
- **`roles`**: `id UUID PK`, `code TEXT NOT NULL UNIQUE` (`employee`, `manager`, `hr_admin`, `super_admin`), `label TEXT NOT NULL`, `description TEXT NOT NULL`, `created_at`.
- **`permissions`**: `id UUID PK`, `code TEXT NOT NULL UNIQUE` (e.g. `employees:write`, `payroll:approve`), `category TEXT NOT NULL`, `description TEXT`.
- **`role_permissions`**: `role_id UUID FK -> roles.id ON DELETE CASCADE`, `permission_id UUID FK -> permissions.id ON DELETE CASCADE`, `PRIMARY KEY (role_id, permission_id)`.

### 1.4 `employees` **[Confirmed via `Employee` & `DemoUser`]**
- **Purpose:** Authoritative employee record mapped 1:1 to Supabase Auth (`auth_user_id`).
- **Columns:**
  - `id UUID PK`
  - `auth_user_id UUID UNIQUE` *(nullable until invitation accepted; maps to Supabase `auth.users.id`)* **[Proposed Design]**
  - `employee_code TEXT NOT NULL UNIQUE` (e.g. `YUV-104`)
  - `full_name TEXT NOT NULL`
  - `work_email TEXT NOT NULL UNIQUE`
  - `personal_email TEXT` *(Sensitive)*
  - `phone TEXT NOT NULL` *(Sensitive)*
  - `date_of_birth DATE` *(Sensitive)*
  - `address TEXT` *(Sensitive)*
  - `emergency_contact TEXT` *(Sensitive)*
  - `department_id UUID NOT NULL FK -> departments.id`
  - `designation_id UUID NOT NULL FK -> designations.id`
  - `reporting_manager_id UUID FK -> employees.id` *(Self-referencing reporting relationship)*
  - `role_id UUID NOT NULL FK -> roles.id`
  - `joining_date DATE NOT NULL`
  - `employment_type TEXT NOT NULL DEFAULT 'Full-Time'`
  - `office_location TEXT NOT NULL DEFAULT 'YUVEXA Bengaluru HQ'`
  - `status TEXT NOT NULL DEFAULT 'Active'` (`Active`, `Inactive`, `Suspended`)
  - `created_at`, `updated_at`
- **Indexes:** `idx_employees_reporting_manager (reporting_manager_id)`, `idx_employees_department (department_id)`, `idx_employees_status (status)`.
- **Constraint:** `CHECK (reporting_manager_id IS NULL OR reporting_manager_id <> id)`.

### 1.5 `invitations` **[Confirmed via `InvitationItem`]**
- **Purpose:** HR onboarding invitations linked to Supabase Auth user creation.
- **Columns:** `id UUID PK`, `email TEXT NOT NULL`, `role_id UUID NOT NULL FK -> roles.id`, `department_id UUID NOT NULL FK -> departments.id`, `designation_id UUID NOT NULL FK -> designations.id`, `reporting_manager_id UUID FK -> employees.id`, `invited_by_employee_id UUID NOT NULL FK -> employees.id`, `token_hash TEXT NOT NULL UNIQUE` **[Proposed Design]**, `status TEXT NOT NULL` (`Draft`, `Pending`, `Accepted`, `Expired`, `Cancelled`), `sent_at TIMESTAMPTZ`, `expires_at TIMESTAMPTZ NOT NULL`, `accepted_at TIMESTAMPTZ`, `created_at`, `updated_at`.
- **Unique Constraint / Index:** Partial unique index on `lower(email)` WHERE `status IN ('Pending', 'Draft')`.

---

## 2. Attendance

### 2.1 `attendance_records` **[Confirmed via `AttendanceRecord`]**
- **Columns:** `id UUID PK`, `employee_id UUID NOT NULL FK -> employees.id`, `attendance_date DATE NOT NULL`, `office_location TEXT NOT NULL`, `check_in_at TIMESTAMPTZ`, `check_out_at TIMESTAMPTZ`, `total_minutes INTEGER NOT NULL DEFAULT 0`, `status TEXT NOT NULL` (`Not Checked In`, `Checked In`, `Completed`, `Present`, `Late`, `Half Day`, `Absent`), `created_at`, `updated_at`.
- **Unique Constraint:** `UNIQUE (employee_id, attendance_date)`.
- **Indexes:** `idx_att_employee_date (employee_id, attendance_date DESC)`, `idx_att_date_status (attendance_date, status)`.
- **No GPS:** Zero latitude/longitude columns.

### 2.2 `attendance_adjustment_requests` **[Confirmed via `AttendanceAdjustment`]**
- **Columns:** `id UUID PK`, `attendance_record_id UUID FK -> attendance_records.id`, `employee_id UUID NOT NULL FK -> employees.id`, `attendance_date DATE NOT NULL`, `original_summary TEXT NOT NULL`, `requested_check_in TIME NOT NULL`, `requested_check_out TIME NOT NULL`, `reason TEXT NOT NULL`, `supporting_note TEXT`, `status TEXT NOT NULL DEFAULT 'Pending'` (`Pending`, `Approved`, `Rejected`), `reviewed_by_employee_id UUID FK -> employees.id`, `reviewed_at TIMESTAMPTZ`, `review_comment TEXT`, `created_at`, `updated_at`.
- **Index:** `idx_att_adj_status (status, created_at DESC)`.

### 2.3 `attendance_audit_logs` **[Proposed Design]**
- **Purpose:** Immutable audit trail for check-ins, check-outs, and HR adjustment approvals/rejections.
- **Columns:** `id UUID PK`, `attendance_record_id UUID FK -> attendance_records.id`, `adjustment_request_id UUID FK -> attendance_adjustment_requests.id`, `actor_employee_id UUID NOT NULL FK -> employees.id`, `action TEXT NOT NULL`, `previous_state JSONB`, `new_state JSONB`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.

### 2.4 `organization_holidays` **[Confirmed via `HolidayItem`]**
- **Columns:** `id UUID PK`, `holiday_date DATE NOT NULL UNIQUE`, `name TEXT NOT NULL`, `holiday_type TEXT NOT NULL` (`Public Holiday`, `Regional Holiday`, `National Holiday`), `year INTEGER NOT NULL`, `created_at`.

---

## 3. Leave Management

### 3.1 `leave_types` & `leave_balances` **[Confirmed via `LeaveBalance`]**
- **`leave_types`**: `id UUID PK`, `code TEXT NOT NULL UNIQUE`, `name TEXT NOT NULL UNIQUE` (`Casual Leave`, `Sick Leave`, `Earned Leave`, `Unpaid Leave`), `default_annual_quota INTEGER NOT NULL DEFAULT 0`, `requires_balance BOOLEAN NOT NULL DEFAULT true`.
- **`leave_balances`**: `id UUID PK`, `employee_id UUID NOT NULL FK -> employees.id`, `leave_type_id UUID NOT NULL FK -> leave_types.id`, `year INTEGER NOT NULL`, `total_days NUMERIC(5,1) NOT NULL`, `used_days NUMERIC(5,1) NOT NULL DEFAULT 0`, `pending_days NUMERIC(5,1) NOT NULL DEFAULT 0`, `created_at`, `updated_at`.
  - **Unique:** `UNIQUE (employee_id, leave_type_id, year)`.

### 3.2 `leave_requests`, `leave_approval_steps`, `leave_approval_history` **[Confirmed + Audit]**
- **`leave_requests`**: `id UUID PK`, `request_code TEXT NOT NULL UNIQUE`, `employee_id UUID NOT NULL FK -> employees.id`, `leave_type_id UUID NOT NULL FK -> leave_types.id`, `start_date DATE NOT NULL`, `end_date DATE NOT NULL`, `days_count NUMERIC(5,1) NOT NULL`, `day_portion TEXT NOT NULL DEFAULT 'Full Day'`, `reason TEXT NOT NULL`, `document_id UUID FK -> documents.id`, `stage TEXT NOT NULL` (`PendingManager`, `PendingHr`, `Approved`, `Rejected`, `Cancelled`), `manager_note TEXT`, `hr_note TEXT`, `created_at`, `updated_at`.
  - **Constraint:** `CHECK (end_date >= start_date)`.
  - **Index:** `idx_leave_emp_dates (employee_id, start_date, end_date)`.
- **`leave_approval_steps`** **[Proposed Design]**: `id UUID PK`, `leave_request_id UUID NOT NULL FK -> leave_requests.id ON DELETE CASCADE`, `step_order SMALLINT NOT NULL`, `step_role TEXT NOT NULL` (`MANAGER`, `HR_ADMIN`), `assigned_approver_id UUID FK -> employees.id`, `status TEXT NOT NULL` (`Pending`, `Approved`, `Rejected`, `Skipped`), `decided_at TIMESTAMPTZ`.
- **`leave_approval_history`** **[Proposed Design]**: `id UUID PK`, `leave_request_id UUID NOT NULL FK -> leave_requests.id ON DELETE CASCADE`, `actor_employee_id UUID NOT NULL FK -> employees.id`, `from_stage TEXT NOT NULL`, `to_stage TEXT NOT NULL`, `decision TEXT NOT NULL`, `note TEXT`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.

---

## 4. Payroll (Sensitive Financial Boundaries)

### 4.1 `payroll_periods`, `payroll_runs`, `payroll_run_items`, `payroll_approvals`, `payslips`
- **`payroll_periods`** **[Proposed Design]**: `id UUID PK`, `period_label TEXT NOT NULL UNIQUE` (e.g. `December 2026`), `start_date DATE NOT NULL`, `end_date DATE NOT NULL`, `created_at`.
- **`payroll_runs`** **[Confirmed via `PayrollRun`]**: `id UUID PK`, `payroll_period_id UUID NOT NULL UNIQUE FK -> payroll_periods.id`, `employee_count INTEGER NOT NULL DEFAULT 0`, `gross_amount_display TEXT NOT NULL`, `deductions_amount_display TEXT NOT NULL`, `total_outlay_display TEXT NOT NULL`, `status TEXT NOT NULL` (`Draft`, `Calculated`, `Reviewed`, `Approved`, `Published`), `created_by_employee_id UUID NOT NULL FK -> employees.id`, `reviewed_by_employee_id UUID FK -> employees.id`, `approved_by_employee_id UUID FK -> employees.id`, `published_at TIMESTAMPTZ`, `created_at`, `updated_at`.
  - **Dual-Control Constraint:** `CHECK (approved_by_employee_id IS NULL OR approved_by_employee_id <> created_by_employee_id)`.
- **`payroll_run_items`** **[Proposed Design]**: `id UUID PK`, `payroll_run_id UUID NOT NULL FK -> payroll_runs.id ON DELETE CASCADE`, `employee_id UUID NOT NULL FK -> employees.id`, `gross_numeric NUMERIC(12,2)`, `deductions_numeric NUMERIC(12,2)`, `net_numeric NUMERIC(12,2)`, `UNIQUE (payroll_run_id, employee_id)`. *(Sensitive financial data — HR/Super Admin only).*
- **`payroll_approvals`** **[Proposed Design]**: `id UUID PK`, `payroll_run_id UUID NOT NULL FK -> payroll_runs.id ON DELETE CASCADE`, `actor_employee_id UUID NOT NULL FK -> employees.id`, `from_status TEXT NOT NULL`, `to_status TEXT NOT NULL`, `comment TEXT`, `created_at`.
- **`payslips`** **[Confirmed via `Payslip`]**: `id UUID PK`, `payroll_run_id UUID NOT NULL FK -> payroll_runs.id`, `employee_id UUID NOT NULL FK -> employees.id`, `month_label TEXT NOT NULL`, `net_pay_display TEXT NOT NULL`, `earnings_summary TEXT NOT NULL`, `deductions_summary TEXT NOT NULL`, `storage_object_path TEXT`, `status TEXT NOT NULL` (`Draft`, `Published`), `published_at TIMESTAMPTZ`, `created_at`. *(Sensitive — accessible only to owning `employee_id` when `Published`, or HR/Super Admin).*
  - **Unique:** `UNIQUE (payroll_run_id, employee_id)`.

---

## 5. Tasks & Projects

- **`projects`** **[Confirmed via `ProjectItem`]**: `id UUID PK`, `name TEXT NOT NULL`, `description TEXT NOT NULL`, `owner_employee_id UUID NOT NULL FK -> employees.id`, `start_date DATE NOT NULL`, `end_date DATE NOT NULL`, `status TEXT NOT NULL` (`Planning`, `Active`, `On Hold`, `Completed`, `Cancelled`), `priority TEXT NOT NULL`, `progress NUMERIC(4,3) NOT NULL DEFAULT 0.0`, `created_at`, `updated_at`.
- **`project_members`** **[Confirmed via `ProjectItem.members`]**: `project_id UUID FK -> projects.id ON DELETE CASCADE`, `employee_id UUID FK -> employees.id ON DELETE CASCADE`, `added_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `PRIMARY KEY (project_id, employee_id)`.
- **`tasks`** **[Confirmed via `TaskItem`]**: `id UUID PK`, `task_code TEXT NOT NULL UNIQUE`, `project_id UUID NOT NULL FK -> projects.id ON DELETE CASCADE`, `title TEXT NOT NULL`, `description TEXT NOT NULL`, `assigned_by_employee_id UUID NOT NULL FK -> employees.id`, `primary_assignee_id UUID NOT NULL FK -> employees.id`, `priority TEXT NOT NULL` (`Low`, `Medium`, `High`, `Urgent`), `status TEXT NOT NULL` (`To Do`, `In Progress`, `In Review`, `Completed`, `Cancelled`), `progress NUMERIC(4,3) NOT NULL DEFAULT 0.0`, `due_date DATE NOT NULL`, `created_at`, `updated_at`.
- **`task_assignees`** **[Proposed Design for multi-assignee extensibility]**: `task_id UUID FK -> tasks.id ON DELETE CASCADE`, `employee_id UUID FK -> employees.id ON DELETE CASCADE`, `PRIMARY KEY (task_id, employee_id)`.
- **`task_comments`** **[Confirmed via `TaskItem.comments`]**: `id UUID PK`, `task_id UUID NOT NULL FK -> tasks.id ON DELETE CASCADE`, `author_employee_id UUID NOT NULL FK -> employees.id`, `body TEXT NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **`task_activity`** **[Confirmed via `TaskActivityItem`]**: `id UUID PK`, `task_id UUID NOT NULL FK -> tasks.id ON DELETE CASCADE`, `actor_employee_id UUID NOT NULL FK -> employees.id`, `title TEXT NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.

---

## 6. Announcements, Documents, Performance & Notifications

### 6.1 Announcements
- **`announcements`** **[Confirmed]**: `id UUID PK`, `title TEXT NOT NULL`, `body TEXT NOT NULL`, `author_employee_id UUID NOT NULL FK -> employees.id`, `priority TEXT NOT NULL DEFAULT 'Normal'`, `status TEXT NOT NULL DEFAULT 'Draft'` (`Draft`, `Published`, `Archived`), `published_at TIMESTAMPTZ`, `created_at`, `updated_at`.
- **`announcement_audiences`** **[Confirmed via `audience`]**: `id UUID PK`, `announcement_id UUID NOT NULL FK -> announcements.id ON DELETE CASCADE`, `audience_type TEXT NOT NULL` (`Everyone`, `Managers`, `Department`), `department_id UUID FK -> departments.id`.
- **`announcement_acknowledgements`** **[Confirmed via `acknowledged` & `readCount`]**: `announcement_id UUID FK -> announcements.id ON DELETE CASCADE`, `employee_id UUID FK -> employees.id ON DELETE CASCADE`, `acknowledged_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `PRIMARY KEY (announcement_id, employee_id)`.

### 6.2 Documents
- **`document_categories`** **[Proposed Design]**: `id UUID PK`, `name TEXT NOT NULL UNIQUE` (`Personal Documents`, `Employment Documents`, `Company Policies`, `HR Documents`, `Payslips`, `Performance Documents`).
- **`documents`** **[Confirmed via `DocumentItem`]**: `id UUID PK`, `title TEXT NOT NULL`, `category_id UUID NOT NULL FK -> document_categories.id`, `description TEXT NOT NULL`, `file_type TEXT NOT NULL`, `file_size_bytes BIGINT NOT NULL`, `storage_bucket TEXT NOT NULL DEFAULT 'yuvexa-private-docs'`, `storage_object_path TEXT NOT NULL UNIQUE`, `uploaded_by_employee_id UUID NOT NULL FK -> employees.id`, `owner_employee_id UUID FK -> employees.id`, `access_level TEXT NOT NULL` (`Employee`, `Manager`, `HR`, `Super Admin`), `expiry_date DATE`, `status TEXT NOT NULL DEFAULT 'Active'` (`Active`, `Archived`), `created_at`, `updated_at`. *(Sensitive: `storage_object_path` must never be exposed publicly; generate short-lived signed URLs only after access check).*
- **`document_access`** **[Proposed Design]**: `id UUID PK`, `document_id UUID NOT NULL FK -> documents.id ON DELETE CASCADE`, `role_id UUID FK -> roles.id`, `employee_id UUID FK -> employees.id`, `can_view BOOLEAN NOT NULL DEFAULT true`.

### 6.3 Performance
- **`performance_cycles`** **[Confirmed]**: `id UUID PK`, `name TEXT NOT NULL`, `period_label TEXT NOT NULL`, `start_date DATE NOT NULL`, `end_date DATE NOT NULL`, `status TEXT NOT NULL` (`Active`, `Closed`), `created_at`.
- **`performance_goals`** **[Confirmed]**: `id UUID PK`, `owner_employee_id UUID NOT NULL FK -> employees.id`, `title TEXT NOT NULL`, `description TEXT NOT NULL`, `category TEXT NOT NULL`, `metric TEXT NOT NULL`, `start_date DATE NOT NULL`, `target_date DATE NOT NULL`, `priority TEXT NOT NULL`, `status TEXT NOT NULL`, `progress NUMERIC(4,3) NOT NULL DEFAULT 0.0`, `notes JSONB NOT NULL DEFAULT '[]'`, `created_at`, `updated_at`.
- **`performance_reviews`** **[Confirmed]**: `id UUID PK`, `cycle_id UUID NOT NULL FK -> performance_cycles.id`, `employee_id UUID NOT NULL FK -> employees.id`, `reviewer_manager_id UUID FK -> employees.id`, `stage TEXT NOT NULL` (`PendingSelfReview`, `PendingManagerReview`, `PendingHr`, `Completed`), `self_summary TEXT NOT NULL DEFAULT ''`, `strengths TEXT NOT NULL DEFAULT ''`, `challenges TEXT NOT NULL DEFAULT ''`, `improvements TEXT NOT NULL DEFAULT ''`, `self_rating SMALLINT CHECK (self_rating BETWEEN 1 AND 5)`, `is_draft BOOLEAN NOT NULL DEFAULT false`, `returned_for_changes BOOLEAN NOT NULL DEFAULT false`, `manager_feedback TEXT NOT NULL DEFAULT ''`, `hr_comment TEXT NOT NULL DEFAULT ''`, `created_at`, `updated_at`, `UNIQUE (cycle_id, employee_id)`.
- **`performance_review_stages`** & **`performance_review_history`** **[Proposed Design]**: Track stage assignments (`Self`, `Manager`, `HR`) and immutable stage transition audit entries (`actor_employee_id`, `from_stage`, `to_stage`, `comment`, `created_at`).

### 6.4 Notifications
- **`notifications`** **[Confirmed via `AppNotification`]**: `id UUID PK`, `recipient_employee_id UUID NOT NULL FK -> employees.id`, `title TEXT NOT NULL`, `body TEXT NOT NULL`, `type TEXT NOT NULL`, `route_destination TEXT NOT NULL`, `read_at TIMESTAMPTZ`, `dismissed_at TIMESTAMPTZ`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
  - **Index:** `idx_notif_recipient_unread (recipient_employee_id, created_at DESC) WHERE dismissed_at IS NULL`.
- **`notification_preferences`** **[Confirmed via `NotificationPreferences`]**: `employee_id UUID PK FK -> employees.id ON DELETE CASCADE`, `attendance_alerts BOOLEAN NOT NULL DEFAULT true`, `leave_updates BOOLEAN NOT NULL DEFAULT true`, `task_updates BOOLEAN NOT NULL DEFAULT true`, `payroll_notifications BOOLEAN NOT NULL DEFAULT true`, `announcement_notifications BOOLEAN NOT NULL DEFAULT true`, `performance_notifications BOOLEAN NOT NULL DEFAULT true`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
