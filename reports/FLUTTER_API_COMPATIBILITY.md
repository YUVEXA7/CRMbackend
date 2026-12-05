# YUVEXA — Flutter ↔ Backend API Compatibility Report (Phase 6.6)

**Flutter Source Audited:** `CRM/mobile/lib/` (no Flutter files modified)  
**Backend Source Audited:** `CRM/backend/app/`

---

## 1. Cross-Cutting Compatibility Summary
- **Response Envelope:** Backend wraps all responses in `ApiResponse` (`success`, `data`, `meta`, `error`). Flutter's `ApiClient` (`Dio`) will parse `data` and map `error.code`/`error.message` into `AppException` in Phase 7.
- **UUIDs & ISO-8601 UTC Timestamps:** Backend uses UUID v4 and ISO-8601 UTC timestamps (`Z`); Flutter mock entities currently use string IDs (`emp-104`) and formatted display strings (`'05 Dec 2026'`).
- **Authentication Headers:** Backend requires `Authorization: Bearer <supabase_access_token>` from Supabase Auth (`supabase_flutter` integration planned for Phase 7).

---

## 2. Module-by-Module Method Classification

| Module | Flutter Repository / Provider | Classification | Notes / Integration Requirements |
|---|---|---|---|
| **Auth** | `SessionNotifier` | **Compatible with DTO mapping** | `GET /auth/me` & `/auth/permissions` ready; Flutter needs `AuthRepository` + `supabase_flutter`. |
| **Employees** | `EmployeeRepository` | **Compatible with DTO mapping** | `searchEmployees` & `getMyTeam` exist on `MockEmployeeRepository` only; add to abstract interface in Phase 7. |
| **Invitations / Roles / Settings** | `InvitationRepository`, `RoleRepository`, `AdminSettingsScreen` | **Backend endpoint missing** | Scheduled admin/onboarding endpoints not yet implemented in Phase 6.4/6.5. |
| **Attendance** | `AttendanceRepository` | **Compatible with DTO mapping** (1 missing GET) | `checkIn`, `checkOut`, `getToday`, `history`, `org`, `submitAdjustment`, `approve`, `reject` ready; `GET /attendance/adjustments` missing. |
| **Leave** | `LeaveRepository` | **Compatible with DTO mapping** | All 8 methods (`getLeaveBalance`, `getLeaveHistory`, `details`, `submit`, `cancel`, `managerDecision`, `hrFinalDecision`, `holidays`) mapped. |
| **Tasks & Projects** | `TaskRepository` | **Compatible with DTO mapping** | All 11 methods mapped; `assignTask` maps to `PATCH /tasks/{id}` with `assignee_id`. |
| **Payroll** | `PayrollRepository` | **Compatible with DTO mapping** | Monetary values serialized as Decimal strings (`"68400.30"`); Flutter `Payslip`/`PayrollRun` need `fromJson` DTO mappers. |
| **Documents** | `DocumentRepository` | **Compatible with DTO mapping** | Multipart upload (`POST /documents/upload`) + 60s signed download URL (`GET /documents/{id}/download`). |
| **Announcements** | `AnnouncementRepository` | **Compatible with DTO mapping** | All 5 methods mapped (`get`, `create`, `publish`, `archive`, `acknowledge` -> `POST /read`). |
| **Notifications** | `NotificationsNotifier` | **Compatible with DTO mapping** | `GET /notifications`, `unread-count`, `read`, `read-all`, `preferences` ready; Flutter needs `NotificationRepository`. |
| **Performance** | `PerformanceRepository` | **Compatible with DTO mapping** | Cycles, goals, self-draft, submit/return, HR complete all mapped. |
