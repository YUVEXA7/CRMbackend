import json
import uuid
from types import SimpleNamespace

import httpx
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import get_identity_service
from app.integrations.resend_email import ResendEmailClient
from app.integrations.workflow_email import WorkflowEmailNotifier
from app.main import create_app
from app.models.advanced import NotificationPreference
from app.models.identity import Employee
from app.modules.announcements.router import get_announcement_service
from app.modules.announcements.service import AnnouncementService
from app.modules.attendance.router import get_attendance_service
from app.modules.attendance.service import AttendanceService
from app.modules.documents.router import get_document_service
from app.modules.documents.service import DocumentService
from app.modules.identity.service import IdentityService
from app.modules.leaves.router import get_leave_service
from app.modules.leaves.service import LeaveService
from app.modules.payroll.router import get_payroll_service
from app.modules.payroll.service import PayrollService
from app.modules.performance.router import get_performance_service
from app.modules.performance.service import PerformanceService
from app.modules.projects.router import get_project_service
from app.modules.projects.service import ProjectService
from app.modules.tasks.router import get_task_service
from app.modules.tasks.service import TaskService
from tests.unit.modules.test_advanced_business_apis import (
    _AdvStore,
    _AnnRepo,
    _DocRepo,
    _FakeStorage,
    _PayrollRepo,
    _PerfRepo,
)
from tests.unit.modules.test_core_business_apis import (
    _AttendanceRepo,
    _IdentityRepo,
    _LeaveRepo,
    _ProjectRepo,
    _TaskRepo,
    _tok,
)


class _FakeScalars:
    def __init__(self, items: list) -> None:
        self._items = items

    def all(self) -> list:
        return self._items


class _FakeExecuteResult:
    def __init__(self, items: list) -> None:
        self._items = items

    def scalars(self) -> _FakeScalars:
        return _FakeScalars(self._items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None


def _extract_uuids(stmt) -> set[uuid.UUID]:
    found: set[uuid.UUID] = set()
    for val in stmt.compile().params.values():
        if isinstance(val, uuid.UUID):
            found.add(val)
        elif isinstance(val, list | tuple | set):
            for item in val:
                if isinstance(item, uuid.UUID):
                    found.add(item)
    return found


class _FakeNotifierSession:
    def __init__(
        self,
        *,
        employees: list[SimpleNamespace],
        prefs: list[SimpleNamespace],
    ) -> None:
        self._employees = employees
        self._prefs = prefs

    async def execute(self, stmt) -> _FakeExecuteResult:
        col = stmt.column_descriptions[0]
        if col.get("entity") is NotificationPreference:
            wanted = _extract_uuids(stmt)
            rows = [p for p in self._prefs if p.employee_id in wanted]
            return _FakeExecuteResult(rows)

        if col.get("name") == "reporting_manager_id":
            wanted = _extract_uuids(stmt)
            emp = next((e for e in self._employees if e.id in wanted), None)
            if emp is None:
                return _FakeExecuteResult([])
            return _FakeExecuteResult([emp.reporting_manager_id])

        if col.get("entity") is Employee:
            active = [e for e in self._employees if e.status == "Active"]
            sql = str(stmt).lower()
            if "roles.code in" in sql:
                active = [
                    e
                    for e in active
                    if e.role.code in {"manager", "hr_admin", "super_admin"}
                ]
            wanted = _extract_uuids(stmt)
            if wanted:
                active = [e for e in active if e.id in wanted]
            return _FakeExecuteResult(active)

        return _FakeExecuteResult([])


class _FakeEmailClient:
    def __init__(self, *, configured: bool = True, fail_emails: set[str] | None = None) -> None:
        self._configured = configured
        self._fail_emails = fail_emails or set()
        self.sent: list[dict[str, object]] = []

    @property
    def is_configured(self) -> bool:
        return self._configured

    async def send_otp_email(self, **kwargs) -> bool:
        return True

    async def send_welcome_email(self, **kwargs) -> bool:
        return True

    async def send_notification_email(self, **kwargs) -> bool:
        email = str(kwargs["to_email"])
        if email in self._fail_emails:
            raise RuntimeError("Simulated Resend network error")
        self.sent.append(kwargs)
        return True


class _StubNotifier:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def notify_employee(self, **kwargs) -> int:
        self.calls.append({"method": "notify_employee", **kwargs})
        return 1

    async def notify_manager_of_employee(self, **kwargs) -> int:
        self.calls.append({"method": "notify_manager_of_employee", **kwargs})
        return 1

    async def notify_many_employees(self, **kwargs) -> int:
        self.calls.append({"method": "notify_many_employees", **kwargs})
        return len(kwargs.get("employee_ids", []))

    async def notify_audience(self, **kwargs) -> int:
        self.calls.append({"method": "notify_audience", **kwargs})
        return 1


async def test_resend_client_send_notification_email_and_resilience(
    test_settings: Settings,
) -> None:
    unconfigured = ResendEmailClient(
        test_settings.model_copy(update={"RESEND_API_KEY": ""})
    )
    assert (
        await unconfigured.send_notification_email(
            to_email="aanya@yuvexa.co.in",
            full_name="Aanya Shah",
            subject="Test",
            heading="Test",
            badge_label="INFO",
            summary="Should skip when Resend API key is absent",
        )
        is False
    )

    captured: list[dict[str, object]] = []

    def _ok_transport(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(200, json={"id": "email_123"})

    configured = ResendEmailClient(
        test_settings.model_copy(
            update={
                "RESEND_API_KEY": "re_test_key",
                "RESEND_FROM_EMAIL": "YUVEXA <noreply@yuvexa.co.in>",
                "BRAND_LOGO_URL": "https://yuvexa.co.in/logo.png",
            }
        ),
        transport=httpx.MockTransport(_ok_transport),
    )
    ok = await configured.send_notification_email(
        to_email="Aanya@yuvexa.co.in ",
        full_name="Aanya <Shah>",
        subject="Leave Request Approved",
        heading="Leave Approved",
        badge_label="APPROVED",
        summary="Approved <100%> for annual trip",
        details=[("Dates", "2026-12-22 -> 2026-12-23"), ("Blank", "   ")],
        action_hint="Open YUVEXA CRM",
    )
    assert ok is True
    assert len(captured) == 1
    assert captured[0]["url"] == "https://api.resend.com/emails"
    assert captured[0]["auth"] == "Bearer re_test_key"
    body = captured[0]["body"]
    assert isinstance(body, dict)
    assert body["to"] == ["aanya@yuvexa.co.in"]
    assert body["from"] == "YUVEXA <noreply@yuvexa.co.in>"
    assert "Aanya &lt;Shah&gt;" in body["html"]
    assert "Approved &lt;100%&gt;" in body["html"]
    assert "Blank" not in body["html"]
    assert "2026-12-22 -&gt; 2026-12-23" in body["html"]
    assert "https://yuvexa.co.in/logo.png" in body["html"]
    assert "[APPROVED] Leave Approved" in body["text"]

    failing = ResendEmailClient(
        test_settings.model_copy(
            update={
                "RESEND_API_KEY": "re_test_key",
                "RESEND_FROM_EMAIL": "noreply@yuvexa.co.in",
            }
        ),
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(500, json={"message": "server error"})
        ),
    )
    assert (
        await failing.send_notification_email(
            to_email="aanya@yuvexa.co.in",
            full_name="Aanya",
            subject="Test",
            heading="Test",
            badge_label="INFO",
            summary="Should swallow 500 error cleanly",
        )
        is False
    )


async def test_workflow_email_notifier_preferences_status_and_audience() -> None:
    mgr_id = uuid.uuid4()
    hr_id = uuid.uuid4()
    emp_opt_out_id = uuid.uuid4()
    emp_default_id = uuid.uuid4()
    emp_inactive_id = uuid.uuid4()

    employees = [
        SimpleNamespace(
            id=mgr_id,
            employee_code="YUV-101",
            full_name="Arjun Mehta",
            work_email="arjun@yuvexa.co.in",
            status="Active",
            reporting_manager_id=None,
            role=SimpleNamespace(code="manager"),
        ),
        SimpleNamespace(
            id=hr_id,
            employee_code="YUV-102",
            full_name="Priya Nair",
            work_email="priya@yuvexa.co.in",
            status="Active",
            reporting_manager_id=None,
            role=SimpleNamespace(code="hr_admin"),
        ),
        SimpleNamespace(
            id=emp_opt_out_id,
            employee_code="YUV-104",
            full_name="Aanya Shah",
            work_email="aanya@yuvexa.co.in",
            status="Active",
            reporting_manager_id=mgr_id,
            role=SimpleNamespace(code="employee"),
        ),
        SimpleNamespace(
            id=emp_default_id,
            employee_code="YUV-105",
            full_name="Rohan Das",
            work_email="rohan@yuvexa.co.in",
            status="Active",
            reporting_manager_id=mgr_id,
            role=SimpleNamespace(code="employee"),
        ),
        SimpleNamespace(
            id=emp_inactive_id,
            employee_code="YUV-106",
            full_name="Former User",
            work_email="former@yuvexa.co.in",
            status="Inactive",
            reporting_manager_id=mgr_id,
            role=SimpleNamespace(code="employee"),
        ),
    ]
    prefs = [
        SimpleNamespace(
            employee_id=emp_opt_out_id,
            attendance_alerts=True,
            leave_updates=False,
            task_updates=True,
            payroll_notifications=True,
            announcement_notifications=False,
            performance_notifications=True,
        ),
        SimpleNamespace(
            employee_id=hr_id,
            attendance_alerts=True,
            leave_updates=True,
            task_updates=True,
            payroll_notifications=False,
            announcement_notifications=True,
            performance_notifications=True,
        ),
    ]
    session = _FakeNotifierSession(employees=employees, prefs=prefs)
    client = _FakeEmailClient()
    notifier = WorkflowEmailNotifier(session, client)  # type: ignore[arg-type]

    # Opted out of leave_updates -> 0 sent
    assert (
        await notifier.notify_employee(
            employee_id=emp_opt_out_id,
            category="leave",
            subject="Leave Approved",
            heading="Leave Approved",
            badge_label="Approved",
            summary="Should skip due to preference",
        )
        == 0
    )
    # Inactive user -> 0 sent
    assert (
        await notifier.notify_employee(
            employee_id=emp_inactive_id,
            category="leave",
            subject="Leave Approved",
            heading="Leave Approved",
            badge_label="Approved",
            summary="Should skip inactive employee",
        )
        == 0
    )
    # Missing preference row defaults to enabled -> 1 sent
    assert (
        await notifier.notify_employee(
            employee_id=emp_default_id,
            category="leave",
            subject="Leave Approved",
            heading="Leave Approved",
            badge_label="Approved",
            summary="Default preferences send email",
        )
        == 1
    )
    assert client.sent[-1]["to_email"] == "rohan@yuvexa.co.in"

    # Manager lookup succeeds for emp_default_id and skips when manager missing
    assert (
        await notifier.notify_manager_of_employee(
            employee_id=emp_default_id,
            category="leave",
            subject="Leave Requested",
            heading="Approval Needed",
            badge_label="Pending",
            summary="Rohan requested leave",
        )
        == 1
    )
    assert client.sent[-1]["to_email"] == "arjun@yuvexa.co.in"
    assert (
        await notifier.notify_manager_of_employee(
            employee_id=mgr_id,
            category="leave",
            subject="Leave Requested",
            heading="Approval Needed",
            badge_label="Pending",
            summary="No reporting manager",
        )
        == 0
    )

    # Batch send deduplicates, checks category preference, skips inactive
    batch_count = await notifier.notify_many_employees(
        employee_ids=[emp_opt_out_id, emp_opt_out_id, hr_id, emp_inactive_id],
        category="payroll",
        build_message=lambda _eid, name: (
            f"Payslip for {name}",
            "Payslip Ready",
            "Payslip",
            "Published",
            [("Net", "68400.30")],
        ),
    )
    assert batch_count == 1
    assert client.sent[-1]["to_email"] == "aanya@yuvexa.co.in"

    # Audience targeting: Managers only vs Everyone with announcement_notifications opt-out
    mgr_count = await notifier.notify_audience(
        audience="Managers",
        category="announcement",
        subject="Managers Brief",
        heading="Managers Brief",
        badge_label="Managers",
        summary="Quarterly sync",
    )
    assert mgr_count == 2
    assert {m["to_email"] for m in client.sent[-2:]} == {
        "arjun@yuvexa.co.in",
        "priya@yuvexa.co.in",
    }

    everyone_count = await notifier.notify_audience(
        audience="Everyone",
        category="announcement",
        subject="Town Hall",
        heading="Town Hall",
        badge_label="Everyone",
        summary="Friday at 4 PM",
    )
    # 4 active users minus emp_opt_out_id (announcement_notifications=False) = 3
    assert everyone_count == 3
    assert {m["to_email"] for m in client.sent[-3:]} == {
        "arjun@yuvexa.co.in",
        "priya@yuvexa.co.in",
        "rohan@yuvexa.co.in",
    }

    # Failing send for one user must not interrupt delivery to remaining users
    resilient_client = _FakeEmailClient(fail_emails={"arjun@yuvexa.co.in"})
    resilient_notifier = WorkflowEmailNotifier(
        session, resilient_client  # type: ignore[arg-type]
    )
    delivered = await resilient_notifier.notify_audience(
        audience="Managers",
        category="announcement",
        subject="Outage Test",
        heading="Outage Test",
        badge_label="Managers",
        summary="Second recipient still gets email",
    )
    assert delivered == 1
    assert resilient_client.sent[0]["to_email"] == "priya@yuvexa.co.in"


async def test_all_crm_workflow_services_trigger_automated_emails(
    test_settings: Settings,
) -> None:
    store = _AdvStore()
    notifier = _StubNotifier()

    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_IdentityRepo(store))
    app.dependency_overrides[get_leave_service] = lambda: LeaveService(
        _LeaveRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_attendance_service] = lambda: AttendanceService(
        _AttendanceRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_payroll_service] = lambda: PayrollService(
        _PayrollRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_project_service] = lambda: ProjectService(_ProjectRepo(store))
    app.dependency_overrides[get_task_service] = lambda: TaskService(
        _TaskRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_announcement_service] = lambda: AnnouncementService(
        _AnnRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_performance_service] = lambda: PerformanceService(
        _PerfRepo(store), email_notifier=notifier
    )
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        _DocRepo(store), _FakeStorage(store), email_notifier=notifier
    )

    emp_h = {"Authorization": f"Bearer {_tok(test_settings, store.emp_auth)}"}
    mgr_h = {"Authorization": f"Bearer {_tok(test_settings, store.mgr_auth)}"}
    hr_h = {"Authorization": f"Bearer {_tok(test_settings, store.hr_auth)}"}
    super_h = {"Authorization": f"Bearer {_tok(test_settings, store.super_auth)}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1. Leaves: submit -> manager approve -> HR approve
        lv = await client.post(
            "/api/v1/leaves",
            headers=emp_h,
            json={
                "leave_type_id": str(store.leave_type_id),
                "start_date": "2026-12-22",
                "end_date": "2026-12-23",
                "reason": "Family trip",
            },
        )
        assert lv.status_code == 201
        lv_id = lv.json()["data"]["id"]
        assert notifier.calls[-1]["method"] == "notify_manager_of_employee"
        assert notifier.calls[-1]["category"] == "leave"

        assert (
            await client.post(
                f"/api/v1/leaves/{lv_id}/manager-approval",
                headers=mgr_h,
                json={"approve": True, "note": "Cover arranged"},
            )
        ).status_code == 200
        assert notifier.calls[-1]["employee_id"] == store.emp_id
        assert notifier.calls[-1]["badge_label"] == "PendingHr"

        assert (
            await client.post(
                f"/api/v1/leaves/{lv_id}/hr-approval",
                headers=hr_h,
                json={"approve": True, "note": "Approved"},
            )
        ).status_code == 200
        assert notifier.calls[-1]["employee_id"] == store.emp_id
        assert notifier.calls[-1]["badge_label"] == "Approved"

        # 2. Attendance adjustment decision -> employee email
        adj = await client.post(
            "/api/v1/attendance/adjustments",
            headers=emp_h,
            json={
                "attendance_date": "2026-12-10",
                "requested_check_in": "09:15:00",
                "requested_check_out": "18:30:00",
                "reason": "Biometric scanner offline",
                "supporting_note": "Front desk log",
            },
        )
        assert adj.status_code == 201
        adj_id = adj.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/attendance/adjustments/{adj_id}/approve",
                headers=hr_h,
                json={"comment": "Confirmed"},
            )
        ).status_code == 200
        assert notifier.calls[-1]["category"] == "attendance"
        assert notifier.calls[-1]["employee_id"] == store.emp_id
        assert notifier.calls[-1]["badge_label"] == "Approved"

        # 3. Tasks: create -> reassign
        proj = await client.post(
            "/api/v1/projects",
            headers=mgr_h,
            json={
                "name": "YUVEXA Mobile",
                "description": "Core app",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "member_ids": [str(store.emp_id)],
            },
        )
        assert proj.status_code == 201
        proj_id = proj.json()["data"]["id"]
        tsk = await client.post(
            "/api/v1/tasks",
            headers=mgr_h,
            json={
                "project_id": proj_id,
                "title": "Polish Login UI",
                "description": "Match brand palette",
                "assignee_id": str(store.emp_id),
                "due_date": "2026-12-24",
            },
        )
        assert tsk.status_code == 201
        tsk_id = tsk.json()["data"]["id"]
        assert notifier.calls[-1]["category"] == "task"
        assert notifier.calls[-1]["employee_id"] == store.emp_id

        assert (
            await client.patch(
                f"/api/v1/tasks/{tsk_id}",
                headers=hr_h,
                json={"assignee_id": str(store.other_emp_id)},
            )
        ).status_code == 200
        assert notifier.calls[-1]["category"] == "task"
        assert notifier.calls[-1]["employee_id"] == store.other_emp_id

        # 4. Payroll: email triggers ONLY on publish
        per = await client.post(
            "/api/v1/payroll/periods",
            headers=hr_h,
            json={
                "period_label": "December 2026",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
            },
        )
        period_id = per.json()["data"]["id"]
        run = await client.post(
            "/api/v1/payroll/runs",
            headers=hr_h,
            json={"payroll_period_id": period_id},
        )
        run_id = run.json()["data"]["id"]
        calls_before_publish = len(notifier.calls)
        await client.post(
            f"/api/v1/payroll/runs/{run_id}/calculate",
            headers=hr_h,
            json={
                "items": [
                    {
                        "employee_id": str(store.emp_id),
                        "gross_amount": "76800.55",
                        "deductions_amount": "8400.25",
                    }
                ]
            },
        )
        await client.post(f"/api/v1/payroll/runs/{run_id}/submit", headers=hr_h, json={})
        await client.post(f"/api/v1/payroll/runs/{run_id}/approve", headers=super_h, json={})
        assert len(notifier.calls) == calls_before_publish

        pub_pay = await client.post(
            f"/api/v1/payroll/runs/{run_id}/publish", headers=hr_h, json={}
        )
        assert pub_pay.status_code == 200
        assert notifier.calls[-1]["method"] == "notify_many_employees"
        assert notifier.calls[-1]["category"] == "payroll"
        assert notifier.calls[-1]["employee_ids"] == [store.emp_id]
        build_msg = notifier.calls[-1]["build_message"]
        subj, heading, badge, _summary, details = build_msg(store.emp_id, "Aanya Shah")
        assert badge == "Payroll Published"
        assert "December 2026" in subj
        assert dict(details)["Net Pay"] == "INR 68,400.30"

        # 5. Announcements: draft sends nothing; publish notifies audience
        ann = await client.post(
            "/api/v1/announcements",
            headers=hr_h,
            json={"title": "Year-End Holiday", "body": "Closed Dec 31", "audience": "Everyone"},
        )
        assert ann.status_code == 201
        ann_id = ann.json()["data"]["id"]
        calls_before_ann_pub = len(notifier.calls)
        assert (
            await client.post(f"/api/v1/announcements/{ann_id}/publish", headers=hr_h)
        ).status_code == 200
        assert len(notifier.calls) == calls_before_ann_pub + 1
        assert notifier.calls[-1]["method"] == "notify_audience"
        assert notifier.calls[-1]["audience"] == "Everyone"
        assert notifier.calls[-1]["category"] == "announcement"

        # 6. Performance: self submit -> manager review -> HR completion
        cyc = await client.post(
            "/api/v1/performance/cycles",
            headers=hr_h,
            json={
                "name": "Q4 2026 Appraisal",
                "period_label": "Oct - Dec 2026",
                "start_date": "2026-10-01",
                "end_date": "2026-12-31",
            },
        )
        rev = await client.post(
            "/api/v1/performance/reviews",
            headers=hr_h,
            json={
                "cycle_id": cyc.json()["data"]["id"],
                "employee_id": str(store.emp_id),
                "reviewer_manager_id": str(store.mgr_id),
            },
        )
        rev_id = rev.json()["data"]["id"]
        assert (
            await client.post(
                f"/api/v1/performance/reviews/{rev_id}/submit",
                headers=emp_h,
                json={"self_summary": "Shipped mobile UX", "self_rating": 5},
            )
        ).status_code == 200
        assert notifier.calls[-1]["category"] == "performance"
        assert notifier.calls[-1]["employee_id"] == store.mgr_id

        assert (
            await client.post(
                f"/api/v1/performance/reviews/{rev_id}/submit",
                headers=mgr_h,
                json={"action": "submit", "manager_feedback": "Consistent execution"},
            )
        ).status_code == 200
        assert notifier.calls[-1]["employee_id"] == store.emp_id
        assert notifier.calls[-1]["badge_label"] == "PendingHr"

        assert (
            await client.post(
                f"/api/v1/performance/reviews/{rev_id}/complete",
                headers=hr_h,
                json={"hr_comment": "Finalized"},
            )
        ).status_code == 200
        assert notifier.calls[-1]["employee_id"] == store.emp_id
        assert notifier.calls[-1]["badge_label"] == "Completed"

        # 7. Documents: self upload sends nothing; HR upload to employee profile emails owner
        calls_before_self_doc = len(notifier.calls)
        assert (
            await client.post(
                "/api/v1/documents/upload",
                headers=emp_h,
                files={"file": ("id.pdf", b"%PDF-1.4", "application/pdf")},
                data={
                    "title": "My ID",
                    "category": "Personal Documents",
                    "access_level": "Employee",
                },
            )
        ).status_code == 201
        assert len(notifier.calls) == calls_before_self_doc

        assert (
            await client.post(
                "/api/v1/documents/upload",
                headers=hr_h,
                files={"file": ("offer.pdf", b"%PDF-1.4", "application/pdf")},
                data={
                    "title": "Increment Letter",
                    "category": "Letters",
                    "access_level": "Employee",
                    "owner_employee_id": str(store.emp_id),
                },
            )
        ).status_code == 201
        assert notifier.calls[-1]["category"] == "document"
        assert notifier.calls[-1]["employee_id"] == store.emp_id
