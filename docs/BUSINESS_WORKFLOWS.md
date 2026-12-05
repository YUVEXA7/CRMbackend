# YUVEXA Employee App — Critical Business Workflows & State Machines (Phase 6.1)

All state transitions execute inside explicit SQLAlchemy async database transactions with row-level locking (`SELECT ... FOR UPDATE`) where concurrent updates are possible.

---

## 1. Attendance Workflow (Office-Only, No GPS)

```text
[Not Checked In] --(POST /check-in, server UTC)--> [Checked In]
[Checked In]     --(POST /check-out, server UTC)-> [Completed]
```
- **Rules:**
  - Server UTC timestamp (`now(timezone.utc)`) is authoritative.
  - Duplicate check-in when `Checked In` or `Completed` -> `409 CONFLICT`.
  - Check-out without an active `Checked In` record -> `409 CONFLICT`.
  - **Adjustment Requests:** `Pending` -> `Approved` | `Rejected` (HR Admin / Super Admin only; cannot self-approve). Approval updates `attendance_records` and appends an immutable `attendance_audit_logs` entry.

---

## 2. Two-Stage Leave Approval Workflow

```text
                  +--(Cancel by Owner)--> [Cancelled]
                  |
[PendingManager] -+--(Manager Approve)--> [PendingHr] --(HR Approve)--> [Approved]
                  |                           |
                  +--(Manager Reject)---------+--(HR Reject)--> [Rejected]
```
- **Rules:**
  - Submission validates `end_date >= start_date`, checks for overlapping non-rejected/non-cancelled requests for the same `employee_id`, and validates available `leave_balances` (except `Unpaid Leave`).
  - **No Bypass:** HR cannot execute `hr-decision` while `stage == PendingManager` (`409 CONFLICT`).
  - **No Self-Approval:** `actor_employee_id != request.employee_id` enforced on both Manager and HR decisions (`403 FORBIDDEN`).
  - **Balance Accounting:** `pending_days` incremented on submit, converted to `used_days` on HR `Approved`, and released on `Rejected` or `Cancelled`.
  - Every transition persists a `leave_approval_history` record.

---

## 3. Payroll Dual-Control Workflow

```text
[Draft] -> [Calculated] -> [Reviewed] -> [Approved] -> [Published]
```
- **Rules:**
  - Only forward sequential transitions are permitted (invalid jumps -> `409 CONFLICT`).
  - **Dual-Control Enforcement:** Transitioning to `Approved` requires `actor_employee_id != run.created_by_employee_id` (`409 CONFLICT` + DB `CHECK` constraint).
  - Transitioning to `Published` marks associated `payslips` as `Published`, making them visible exclusively to each owning employee (and HR/Super Admin).
  - **No Invented Formulas:** Backend stores run totals and employee payslip summaries without fabricating statutory tax/PF calculation engines.

---

## 4. Performance 4-Stage Review Workflow

```text
[PendingSelfReview] --(self-submit)--> [PendingManagerReview] --(manager-submit)--> [PendingHr] --(hr-finalize)--> [Completed]
        ^                                       |
        +---------(manager return)--------------+
```
- **Rules:**
  - `saveSelfReviewDraft` and `submitSelfReview` allowed only by review owner when `stage == PendingSelfReview`.
  - `returnReview` sets `stage = PendingSelfReview` and `returned_for_changes = true` with manager feedback.
  - `submitManagerReview` allowed only by assigned manager when `stage == PendingManagerReview`.
  - `finalizeHrReview` allowed only by HR Admin / Super Admin when `stage == PendingHr`.
  - Every transition logs to `performance_review_history`.

---

## 5. Tasks & Projects Workflows
- **Tasks (`To Do`, `In Progress`, `In Review`, `Completed`, `Cancelled`):**
  - `Completed` tasks cannot revert directly to `To Do` (`409 CONFLICT`, matching `MockTaskRepository`).
  - Status, progress (`0.0..1.0`), assignment, and comments append immutable entries to `task_activity`.
- **Projects (`Planning`, `Active`, `On Hold`, `Completed`, `Cancelled`):**
  - Project owner/manager/admin controls status and `project_members` membership.

---

## 6. Announcements, Documents & Notifications
- **Announcements (`Draft -> Published -> Archived`):** Employees/Managers only see `Published` items matching their audience; acknowledgements insert idempotently into `announcement_acknowledgements`.
- **Documents (`Active -> Archived`):** Files reside in a **private** Supabase Storage bucket (`yuvexa-private-docs`). FastAPI verifies role + ownership (`access_level`, `owner_employee_id`) before issuing a 60-second signed URL.
- **Notifications:** Service layer emits `notifications` rows on leave decisions, task assignments, payroll publication, announcements, and review stage changes, respecting `notification_preferences`.
