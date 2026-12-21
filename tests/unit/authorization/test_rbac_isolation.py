import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import get_identity_service
from app.integrations.google_workspace import WorkspaceUser
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.main import create_app
from app.models.advanced import Notification, NotificationPreference
from app.models.business import AttendanceRecord, OrganizationHoliday
from app.modules.attendance.router import get_attendance_service
from app.modules.attendance.service import AttendanceService
from app.modules.authorization.permissions import RoleCode
from app.modules.employees.router import get_employee_service
from app.modules.employees.service import EmployeeService
from app.modules.identity.service import IdentityService
from app.modules.integrations.service import WorkspaceIntegrationService
from app.modules.leaves.router import get_leave_service
from app.modules.leaves.service import LeaveService
from app.modules.notifications.router import get_notification_service
from app.modules.notifications.service import NotificationService
from app.modules.payroll.router import get_payroll_service
from app.modules.payroll.service import PayrollService
from app.modules.performance.router import get_performance_service
from app.modules.performance.service import PerformanceService
from app.modules.projects.router import get_project_service
from app.modules.projects.service import ProjectService
from tests.unit.modules.test_advanced_business_apis import (
    _AdvStore,
    _NotifRepo,
    _PayrollRepo,
    _PerfRepo,
)
from tests.unit.modules.test_core_business_apis import (
    _AttendanceRepo,
    _emp_obj,
    _EmployeeRepo,
    _IdentityRepo,
    _LeaveRepo,
    _ProjectRepo,
    _tok,
)
from tests.unit.modules.test_workflow_email_automation import (
    _FakeEmailClient,
    _FakeNotifierSession,
)


class _RbacStore(_AdvStore):
    def __init__(self) -> None:
        super().__init__()
        self.second_mgr_id = uuid.uuid4()
        self.second_mgr_auth = uuid.uuid4()
        self.employees[self.second_mgr_id] = _emp_obj(
            emp_id=self.second_mgr_id,
            auth_uid=self.second_mgr_auth,
            code="YUV-108",
            name="Neha Kapoor",
            email="neha@yuvexa.co.in",
            role_code=RoleCode.MANAGER,
            dept_id=self.dept_id,
            desig_id=self.desig_id,
        )
        self.holidays: list[OrganizationHoliday] = []


class _RbacEmployeeRepo(_EmployeeRepo):
    async def get_role_by_code(self, code: str):
        if code in {"employee", "manager", "hr_admin", "super_admin"}:
            return SimpleNamespace(id=uuid.uuid4(), code=code)
        return None

    async def create(self, employee):
        role_map = {getattr(await self.get_role_by_code(c), "code", c): c for c in (
            "employee", "manager", "hr_admin", "super_admin"
        )}
        employee.id = uuid.uuid4()
        employee.department = SimpleNamespace(name="Engineering")
        employee.designation = SimpleNamespace(title="Engineer")
        code = "employee"
        for cand in role_map:
            if getattr(employee, "role", None) and employee.role.code == cand:
                code = cand
        if getattr(employee, "role", None) is None:
            employee.role = SimpleNamespace(code=code)
        self.s.employees[employee.id] = employee
        return employee

    async def add_audit_log(self, log):
        if getattr(log, "id", None) is None:
            log.id = uuid.uuid4()
        if getattr(log, "created_at", None) is None:
            log.created_at = datetime.now(UTC)
        self.s.audit_logs.append(log)

    async def list_audit_logs(self, *, page: int, page_size: int):
        items = list(self.s.audit_logs)
        return items[(page - 1) * page_size : page * page_size], len(items)


class _RbacLeaveRepo(_LeaveRepo):
    async def list_holidays(self, year: int):
        return [h for h in self.s.holidays if h.holiday_date.year == year]

    async def get_holiday_by_id(self, holiday_id: uuid.UUID):
        return next((h for h in self.s.holidays if h.id == holiday_id), None)

    async def get_holiday_by_date(self, holiday_date: date):
        return next((h for h in self.s.holidays if h.holiday_date == holiday_date), None)

    async def create_holiday(self, holiday: OrganizationHoliday):
        holiday.id = uuid.uuid4()
        self.s.holidays.append(holiday)
        return holiday

    async def delete_holiday(self, holiday: OrganizationHoliday):
        self.s.holidays = [h for h in self.s.holidays if h.id != holiday.id]

    async def initialize_balances_for_year(self, *, year: int, employee_id=None):
        targets = (
            [self.s.employees[employee_id]]
            if employee_id and employee_id in self.s.employees
            else [e for e in self.s.employees.values() if e.status == "Active"]
        )
        created = 0
        for emp in targets:
            for lt in self.s.leave_types.values():
                if not lt.requires_balance:
                    continue
                exists = any(
                    b.employee_id == emp.id and b.leave_type_id == lt.id and b.year == year
                    for b in self.s.balances
                )
                if not exists:
                    created += 1
        return len(targets), created


class _RbacPayrollRepo(_PayrollRepo):
    async def list_active_employees(self):
        return [e for e in self.s.employees.values() if e.status == "Active"]

    async def get_employees_by_ids(self, employee_ids: set[uuid.UUID]):
        return {eid: self.s.employees[eid] for eid in employee_ids if eid in self.s.employees}

    async def list_latest_items_by_employee(self):
        latest: dict = {}
        for run in reversed(self.s.runs):
            for item in self.s.run_items.get(run.id, []):
                if item.employee_id not in latest:
                    latest[item.employee_id] = item
        return latest


class _RbacNotifRepo(_NotifRepo):
    async def list_for_employee(self, employee_id, **kwargs):
        items = [
            n
            for n in self.s.notifications
            if n.recipient_employee_id == employee_id and getattr(n, "dismissed_at", None) is None
        ]
        if kwargs.get("unread_only"):
            items = [n for n in items if n.read_at is None]
        return items, len(items)

    async def create(self, notif):
        obj = await super().create(notif)
        obj.dismissed_at = None
        return obj


class _FakeAuthAdmin:
    is_configured = True

    def __init__(self) -> None:
        self.ban_calls: list[tuple[uuid.UUID, bool]] = []
        self.ensured_emails: list[str] = []

    async def ensure_user_exists(self, email: str) -> bool:
        self.ensured_emails.append(email)
        return True

    async def generate_email_otp(self, *, email: str, link_type: str = "magiclink") -> str | None:
        return "123456"

    async def set_user_banned(self, auth_user_id: uuid.UUID, banned: bool) -> None:
        self.ban_calls.append((auth_user_id, banned))


class _PersistingNotifierSession(_FakeNotifierSession):
    def __init__(self, *, employees, prefs) -> None:
        super().__init__(employees=employees, prefs=prefs)
        self.added: list = []

    def add(self, obj) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return None

    async def execute(self, stmt):
        sql = str(stmt).lower()
        col = stmt.column_descriptions[0]
        if col.get("entity") is None and "from employees" not in sql:
            return await super().execute(stmt)
        if "roles.code in" in sql and "hr_admin" in sql and "manager" not in sql:
            active = [
                e
                for e in self._employees
                if e.status == "Active" and e.role.code in {"hr_admin", "super_admin"}
            ]
            return SimpleNamespace(
                scalars=lambda: SimpleNamespace(all=lambda: active),
                scalar_one_or_none=lambda: active[0] if active else None,
            )
        return await super().execute(stmt)


async def test_rbac_isolation_and_completed_workflows(test_settings: Settings) -> None:
    store = _RbacStore()
    auth_admin = _FakeAuthAdmin()
    email_client = _FakeEmailClient()
    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_IdentityRepo(store))
    app.dependency_overrides[get_employee_service] = lambda: EmployeeService(
        _RbacEmployeeRepo(store),
        email_client=email_client,
        auth_admin=auth_admin,
    )
    app.dependency_overrides[get_project_service] = lambda: ProjectService(_ProjectRepo(store))
    app.dependency_overrides[get_performance_service] = lambda: PerformanceService(_PerfRepo(store))
    app.dependency_overrides[get_attendance_service] = lambda: AttendanceService(
        _AttendanceRepo(store)
    )
    app.dependency_overrides[get_leave_service] = lambda: LeaveService(_RbacLeaveRepo(store))
    app.dependency_overrides[get_notification_service] = lambda: NotificationService(
        _RbacNotifRepo(store)
    )
    app.dependency_overrides[get_payroll_service] = lambda: PayrollService(_RbacPayrollRepo(store))

    emp_h = {"Authorization": f"Bearer {_tok(test_settings, store.emp_auth)}"}
    mgr_h = {"Authorization": f"Bearer {_tok(test_settings, store.mgr_auth)}"}
    mgr2_h = {"Authorization": f"Bearer {_tok(test_settings, store.second_mgr_auth)}"}
    hr_h = {"Authorization": f"Bearer {_tok(test_settings, store.hr_auth)}"}
    super_h = {"Authorization": f"Bearer {_tok(test_settings, store.super_auth)}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1. HR_ADMIN cannot create hr_admin/super_admin, touch super_admin, or read audit logs
        for forbidden_role in ("hr_admin", "super_admin"):
            res = await client.post(
                "/api/v1/employees",
                headers=hr_h,
                json={
                    "employee_code": f"YUV-{forbidden_role[:3].upper()}",
                    "full_name": "Privileged Candidate",
                    "work_email": f"{forbidden_role}.cand@yuvexa.co.in",
                    "phone": "+91 98400 77777",
                    "department_id": str(store.dept_id),
                    "designation_id": str(store.desig_id),
                    "role_code": forbidden_role,
                    "joining_date": "2026-06-01",
                },
            )
            assert res.status_code == 403

        # SUPER_ADMIN can create HR Admin and view /audit-logs; HR_ADMIN gets 403 on /audit-logs
        assert (await client.get("/api/v1/audit-logs", headers=hr_h)).status_code == 403
        assert (await client.get("/api/v1/audit-logs", headers=mgr_h)).status_code == 403
        assert (await client.get("/api/v1/audit-logs", headers=emp_h)).status_code == 403

        # HR_ADMIN cannot modify or resend-invite for SUPER_ADMIN
        assert (
            await client.patch(
                f"/api/v1/employees/{store.super_id}",
                headers=hr_h,
                json={"office_location": "Unauthorized Edit"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/employees/{store.super_id}/resend-invite",
                headers=hr_h,
            )
        ).status_code == 403

        # Self-deactivation / self-suspension blocked (409 Conflict)
        assert (
            await client.patch(
                f"/api/v1/employees/{store.hr_id}",
                headers=hr_h,
                json={"status": "Suspended"},
            )
        ).status_code == 409

        # Suspending & reactivating employee bans/unbans Supabase Auth user + resend-invite works
        susp = await client.patch(
            f"/api/v1/employees/{store.other_emp_id}",
            headers=hr_h,
            json={"status": "Suspended"},
        )
        assert susp.status_code == 200
        assert (store.other_emp_auth, True) in auth_admin.ban_calls
        react = await client.patch(
            f"/api/v1/employees/{store.other_emp_id}",
            headers=hr_h,
            json={"status": "Active"},
        )
        assert react.status_code == 200
        assert (store.other_emp_auth, False) in auth_admin.ban_calls

        resend = await client.post(
            f"/api/v1/employees/{store.emp_id}/resend-invite",
            headers=hr_h,
        )
        assert resend.status_code == 200
        assert resend.json()["data"]["welcome_sent"] is True
        assert (
            await client.post(
                f"/api/v1/employees/{store.emp_id}/resend-invite",
                headers=emp_h,
            )
        ).status_code == 403

        logs_res = await client.get("/api/v1/audit-logs", headers=super_h)
        assert logs_res.status_code == 200
        assert len(logs_res.json()["data"]) >= 1

        # 2. Project ownership isolation: manager2 cannot mutate manager1's project
        proj = await client.post(
            "/api/v1/projects",
            headers=mgr_h,
            json={
                "name": "Owner Scoped Project",
                "description": "Isolated project test",
                "start_date": "2026-12-01",
                "end_date": "2027-01-30",
                "priority": "High",
            },
        )
        assert proj.status_code == 201
        pid = proj.json()["data"]["id"]
        assert (
            await client.patch(
                f"/api/v1/projects/{pid}",
                headers=mgr2_h,
                json={"status": "On Hold"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/projects/{pid}/members",
                headers=mgr2_h,
                json={"employee_id": str(store.emp_id)},
            )
        ).status_code == 403
        assert (
            await client.patch(f"/api/v1/projects/{pid}", headers=mgr_h, json={"status": "On Hold"})
        ).status_code == 200

        # 3. Performance goal assignment isolation
        assert (
            await client.post(
                "/api/v1/performance/goals",
                headers=emp_h,
                json={
                    "title": "Hijacked Goal",
                    "description": "Should fail RBAC check",
                    "category": "Product Delivery",
                    "metric": "None",
                    "start_date": "2026-12-01",
                    "target_date": "2026-12-31",
                    "owner_employee_id": str(store.other_emp_id),
                },
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/performance/goals",
                headers=mgr_h,
                json={
                    "title": "Out-of-team Goal",
                    "description": "Other employee not reporting to mgr",
                    "category": "Product Delivery",
                    "metric": "None",
                    "start_date": "2026-12-01",
                    "target_date": "2026-12-31",
                    "owner_employee_id": str(store.other_emp_id),
                },
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/performance/goals",
                headers=mgr_h,
                json={
                    "title": "Report Goal",
                    "description": "Direct report goal works",
                    "category": "Product Delivery",
                    "metric": "100%",
                    "start_date": "2026-12-01",
                    "target_date": "2026-12-31",
                    "owner_employee_id": str(store.emp_id),
                },
            )
        ).status_code == 201

        # 4. Attendance adjustment approval syncs AttendanceRecord (9h Completed vs <9h Half Day)
        adj1 = await client.post(
            "/api/v1/attendance/adjustments",
            headers=emp_h,
            json={
                "attendance_date": "2026-12-10",
                "requested_check_in": "09:00:00",
                "requested_check_out": "18:30:00",
                "reason": "Forgot badge on Dec 10",
            },
        )
        assert adj1.status_code == 201
        adj1_id = adj1.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/attendance/adjustments/{adj1_id}/approve",
                headers=mgr_h,
                json={"comment": "Denied"},
            )
        ).status_code == 403
        app1 = await client.post(
            f"/api/v1/attendance/adjustments/{adj1_id}/approve",
            headers=hr_h,
            json={"comment": "Verified CCTV"},
        )
        assert app1.status_code == 200
        synced1 = next(
            r for r in store.attendance
            if r.employee_id == store.emp_id and r.attendance_date == date(2026, 12, 10)
        )
        assert synced1.status == "Completed"
        assert synced1.total_minutes == 570
        assert store.adjustments[0].attendance_record_id == synced1.id

        store.attendance.append(
            AttendanceRecord(
                id=uuid.uuid4(),
                employee_id=store.emp_id,
                attendance_date=date(2026, 12, 11),
                office_location="YUVEXA Bengaluru HQ",
                status="Present",
                total_minutes=0,
            )
        )
        adj2 = await client.post(
            "/api/v1/attendance/adjustments",
            headers=emp_h,
            json={
                "attendance_date": "2026-12-11",
                "requested_check_in": "09:00:00",
                "requested_check_out": "14:00:00",
                "reason": "Half day punch issue",
            },
        )
        adj2_id = adj2.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/attendance/adjustments/{adj2_id}/approve",
                headers=hr_h,
                json={"comment": "Approved half day"},
            )
        ).status_code == 200
        synced2 = next(
            r for r in store.attendance
            if r.employee_id == store.emp_id and r.attendance_date == date(2026, 12, 11)
        )
        assert synced2.status == "Half Day"
        assert synced2.total_minutes == 300

        # Under 4h approved adjustment syncs AttendanceRecord to Absent
        adj3 = await client.post(
            "/api/v1/attendance/adjustments",
            headers=emp_h,
            json={
                "attendance_date": "2026-12-12",
                "requested_check_in": "09:00:00",
                "requested_check_out": "12:30:00",
                "reason": "Left early under 4h",
            },
        )
        adj3_id = adj3.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/attendance/adjustments/{adj3_id}/approve",
                headers=hr_h,
                json={"comment": "Approved short punch"},
            )
        ).status_code == 200
        synced3 = next(
            r for r in store.attendance
            if r.employee_id == store.emp_id and r.attendance_date == date(2026, 12, 12)
        )
        assert synced3.status == "Absent"
        assert synced3.total_minutes == 210

        # 5. Leaves holidays CRUD & annual balances init
        deny_hol = await client.post(
            "/api/v1/leaves/holidays",
            headers=emp_h,
            json={
                "holiday_date": "2026-12-25",
                "name": "Christmas",
                "holiday_type": "National",
            },
        )
        assert deny_hol.status_code == 403
        hol = await client.post(
            "/api/v1/leaves/holidays",
            headers=hr_h,
            json={"holiday_date": "2026-12-25", "name": "Christmas", "holiday_type": "National"},
        )
        assert hol.status_code == 201
        hol_id = hol.json()["data"]["id"]
        del_hol = await client.delete(f"/api/v1/leaves/holidays/{hol_id}", headers=hr_h)
        assert del_hol.status_code == 204
        deny_init = await client.post(
            "/api/v1/leaves/balances/initialize",
            headers=emp_h,
            json={"year": 2027},
        )
        assert deny_init.status_code == 403
        init_res = await client.post(
            "/api/v1/leaves/balances/initialize",
            headers=hr_h,
            json={"year": 2027},
        )
        assert init_res.status_code == 200
        assert init_res.json()["data"]["balances_created"] >= 1

        # 6. Notification dismiss ownership isolation
        notif_repo = _RbacNotifRepo(store)
        emp_notif = await notif_repo.create(
            Notification(
                recipient_employee_id=store.emp_id,
                title="Leave Approved",
                body="Approved by HR",
                type="leave",
                route_destination="/app/leave",
                idempotency_key="dismiss-test-1",
            )
        )
        assert (
            await client.delete(f"/api/v1/notifications/{emp_notif.id}", headers=mgr_h)
        ).status_code == 403
        assert (
            await client.delete(f"/api/v1/notifications/{emp_notif.id}", headers=emp_h)
        ).status_code == 200
        assert (await client.get("/api/v1/notifications", headers=emp_h)).json()["data"] == []

        # 7. Payroll prefill & PDF payslip isolation
        per1 = await client.post(
            "/api/v1/payroll/periods",
            headers=hr_h,
            json={
                "period_label": "November 2026",
                "start_date": "2026-11-01",
                "end_date": "2026-11-30",
            },
        )
        run1 = await client.post(
            "/api/v1/payroll/runs",
            headers=hr_h,
            json={"payroll_period_id": per1.json()["data"]["id"]},
        )
        run1_id = run1.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/payroll/runs/{run1_id}/calculate",
                headers=hr_h,
                json={
                    "items": [
                        {
                            "employee_id": str(store.emp_id),
                            "gross_amount": "80000.00",
                            "deductions_amount": "5000.00",
                        }
                    ]
                },
            )
        ).status_code == 200
        assert (
            await client.post(f"/api/v1/payroll/runs/{run1_id}/submit", headers=hr_h, json={})
        ).status_code == 200
        assert (
            await client.post(f"/api/v1/payroll/runs/{run1_id}/approve", headers=super_h, json={})
        ).status_code == 200
        assert (
            await client.post(f"/api/v1/payroll/runs/{run1_id}/publish", headers=hr_h, json={})
        ).status_code == 200

        per2 = await client.post(
            "/api/v1/payroll/periods",
            headers=hr_h,
            json={
                "period_label": "December 2026",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
            },
        )
        run2 = await client.post(
            "/api/v1/payroll/runs",
            headers=hr_h,
            json={"payroll_period_id": per2.json()["data"]["id"]},
        )
        run2_id = run2.json()["data"]["id"]
        assert (
            await client.get(f"/api/v1/payroll/runs/{run2_id}/prefill", headers=emp_h)
        ).status_code == 403
        prefill = await client.get(f"/api/v1/payroll/runs/{run2_id}/prefill", headers=hr_h)
        assert prefill.status_code == 200
        emp_pre = next(
            i for i in prefill.json()["data"] if i["employee_id"] == str(store.emp_id)
        )
        assert Decimal(emp_pre["gross_amount"]) == Decimal("80000.00")

        slips = (await client.get("/api/v1/payroll/me/payslips", headers=emp_h)).json()["data"]
        slip_id = slips[0]["id"]
        pdf_res = await client.get(f"/api/v1/payroll/me/payslips/{slip_id}/pdf", headers=emp_h)
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content.startswith(b"%PDF-1.4")
        assert (
            await client.get(f"/api/v1/payroll/me/payslips/{slip_id}/pdf", headers=mgr_h)
        ).status_code == 404


async def test_google_calendar_holiday_sync_and_in_app_persistence(
    test_settings: Settings,
) -> None:
    holiday = OrganizationHoliday(
        id=uuid.uuid4(),
        holiday_date=date(2026, 12, 25),
        name="Christmas Day",
        holiday_type="Public",
    )
    synced_holidays: list[dict[str, object]] = []

    class _FakeCalendarRepo:
        async def list_holidays(self, year: int):
            return [holiday]

        async def list_approved_leaves(self, start_date: date, end_date: date):
            return []

        async def add_audit_log(self, log):
            return None

        async def flush(self):
            return None

    class _FakeWorkspaceClient:
        is_service_account_configured = True
        is_calendar_configured = True
        is_drive_configured = True

        async def sync_holiday_event(self, **kwargs):
            synced_holidays.append(kwargs)
            return "created"

        async def list_directory_users(self) -> list[WorkspaceUser]:
            return []

    ws_service = WorkspaceIntegrationService(
        _FakeCalendarRepo(),
        _FakeWorkspaceClient(),
        test_settings,
    )
    actor = SimpleNamespace(employee_id=uuid.uuid4())
    result = await ws_service.sync_calendar(actor, year=2026)  # type: ignore[arg-type]
    assert result.holidays_synced == 1
    assert synced_holidays[0]["description"] == "Public Holiday"

    # WorkflowEmailNotifier persists in-app Notification rows + dispatches HR audience
    hr_id = uuid.uuid4()
    sup_id = uuid.uuid4()
    emp_id = uuid.uuid4()
    employees = [
        SimpleNamespace(
            id=hr_id,
            work_email="priya@yuvexa.co.in",
            full_name="Priya Nair",
            status="Active",
            reporting_manager_id=None,
            role=SimpleNamespace(code="hr_admin"),
        ),
        SimpleNamespace(
            id=sup_id,
            work_email="vikram@yuvexa.co.in",
            full_name="Vikram Rao",
            status="Active",
            reporting_manager_id=None,
            role=SimpleNamespace(code="super_admin"),
        ),
        SimpleNamespace(
            id=emp_id,
            work_email="aanya@yuvexa.co.in",
            full_name="Aanya Shah",
            status="Active",
            reporting_manager_id=hr_id,
            role=SimpleNamespace(code="employee"),
        ),
    ]
    prefs = [
        NotificationPreference(
            employee_id=hr_id,
            attendance_alerts=True,
            leave_updates=True,
            task_updates=True,
            payroll_notifications=True,
            announcement_notifications=True,
            performance_notifications=True,
        )
    ]
    session = _PersistingNotifierSession(employees=employees, prefs=prefs)
    email_client = _FakeEmailClient()
    notifier = WorkflowEmailNotifier(session, email_client)  # type: ignore[arg-type]

    sent = await notifier.notify_audience(
        audience="HR",
        category="attendance",
        subject="Regularization Request",
        heading="Adjustment Submitted",
        badge_label="Pending",
        summary="Aanya submitted Dec 10 adjustment",
    )
    assert sent == 2
    assert {row.recipient_employee_id for row in session.added} == {hr_id, sup_id}
    assert all(isinstance(row, Notification) for row in session.added)
