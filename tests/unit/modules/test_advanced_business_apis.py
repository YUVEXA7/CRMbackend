import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import get_identity_service
from app.main import create_app
from app.modules.announcements.router import get_announcement_service
from app.modules.announcements.service import AnnouncementService
from app.modules.authorization.permissions import RoleCode
from app.modules.documents.router import get_document_service
from app.modules.documents.service import DocumentService
from app.modules.employees.router import get_employee_service
from app.modules.employees.service import EmployeeService
from app.modules.identity.service import IdentityService
from app.modules.notifications.router import get_notification_service
from app.modules.notifications.service import NotificationService
from app.modules.payroll.router import get_payroll_service
from app.modules.payroll.service import PayrollService
from app.modules.performance.router import get_performance_service
from app.modules.performance.service import PerformanceService
from tests.unit.modules.test_core_business_apis import (
    _emp_obj,
    _EmployeeRepo,
    _IdentityRepo,
    _InMemoryStore,
    _tok,
)


class _AdvStore(_InMemoryStore):
    def __init__(self) -> None:
        super().__init__()
        self.super_id = uuid.uuid4()
        self.super_auth = uuid.uuid4()
        self.employees[self.super_id] = _emp_obj(
            emp_id=self.super_id,
            auth_uid=self.super_auth,
            code="YUV-100",
            name="Vikram Rao",
            email="vikram@yuvexa.co.in",
            role_code=RoleCode.SUPER_ADMIN,
            dept_id=self.dept_id,
            desig_id=self.desig_id,
        )
        self.periods: list = []
        self.runs: list = []
        self.run_items: dict[uuid.UUID, list] = {}
        self.payslips: list = []
        self.docs: list = []
        self.storage_objects: dict[str, bytes] = {}
        self.announcements: list = []
        self.notifications: list = []
        self.prefs: dict = {}
        self.cycles: list = []
        self.goals: list = []
        self.reviews: list = []


class _PayrollRepo:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def list_periods(self):
        return self.s.periods

    async def get_period(self, pid):
        return next((p for p in self.s.periods if p.id == pid), None)

    async def get_period_by_label(self, label: str):
        return next((p for p in self.s.periods if p.period_label.lower() == label.lower()), None)

    async def create_period(self, period):
        period.id = uuid.uuid4()
        self.s.periods.append(period)
        return period

    async def list_runs(self, page, page_size):
        return self.s.runs, len(self.s.runs)

    async def get_run(self, rid):
        return next((r for r in self.s.runs if r.id == rid), None)

    async def get_run_by_period(self, pid):
        return next((r for r in self.s.runs if r.payroll_period_id == pid), None)

    async def create_run(self, run):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            payroll_period_id=run.payroll_period_id,
            period=await self.get_period(run.payroll_period_id),
            employee_count=0,
            gross_amount=Decimal("0.00"),
            deductions_amount=Decimal("0.00"),
            total_outlay=Decimal("0.00"),
            status="Draft",
            created_by_employee_id=run.created_by_employee_id,
            created_by=self.s.employees[run.created_by_employee_id],
            reviewed_by_employee_id=None,
            approved_by_employee_id=None,
            published_at=None,
        )
        self.s.runs.append(obj)
        return obj

    async def replace_run_items(self, run_id, items):
        self.s.run_items[run_id] = items

    async def list_run_items(self, run_id):
        return self.s.run_items.get(run_id, [])

    async def add_approval(self, approval):
        return None

    async def create_payslips(self, payslips):
        for p in payslips:
            self.s.payslips.append(
                SimpleNamespace(
                    id=uuid.uuid4(),
                    payroll_run_id=p.payroll_run_id,
                    employee_id=p.employee_id,
                    employee=self.s.employees[p.employee_id],
                    month_label=p.month_label,
                    gross_amount=p.gross_amount,
                    deductions_amount=p.deductions_amount,
                    net_amount=p.net_amount,
                    status=p.status,
                    published_at=p.published_at,
                )
            )

    async def list_my_published_payslips(self, employee_id, page, page_size):
        items = [
            p for p in self.s.payslips if p.employee_id == employee_id and p.status == "Published"
        ]
        return items, len(items)

    async def get_my_published_payslip(self, employee_id, payslip_id):
        return next(
            (
                p
                for p in self.s.payslips
                if p.id == payslip_id and p.employee_id == employee_id and p.status == "Published"
            ),
            None,
        )

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)

    async def flush(self):
        return None


class _FakeStorage:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def upload_object(self, *, bucket, object_path, content, content_type):
        self.s.storage_objects[f"{bucket}/{object_path}"] = content

    async def create_signed_download_url(self, *, bucket, object_path, expires_in=60):
        return f"https://signed.example/{bucket}/{object_path}?exp={expires_in}"

    async def delete_object(self, *, bucket, object_path):
        self.s.storage_objects.pop(f"{bucket}/{object_path}", None)


class _DocRepo:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def create(self, doc):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            title=doc.title,
            category=doc.category,
            description=doc.description,
            file_name=doc.file_name,
            mime_type=doc.mime_type,
            file_size_bytes=doc.file_size_bytes,
            storage_bucket=doc.storage_bucket,
            storage_object_path=doc.storage_object_path,
            uploaded_by_employee_id=doc.uploaded_by_employee_id,
            owner_employee_id=doc.owner_employee_id,
            access_level=doc.access_level,
            verification_status=doc.verification_status,
            expiry_date=None,
            status=doc.status,
            created_at=datetime.now(UTC),
        )
        self.s.docs.append(obj)
        return obj

    async def get_by_id(self, doc_id):
        return next((d for d in self.s.docs if d.id == doc_id), None)

    async def list_documents(self, **kwargs):
        items = self.s.docs
        if kwargs.get("owner_employee_id") is not None:
            uid = kwargs["owner_employee_id"]
            levels = kwargs.get("allowed_access_levels") or []
            items = [
                d
                for d in items
                if d.owner_employee_id == uid
                or (d.owner_employee_id is None and d.access_level in levels)
            ]
        return items, len(items)

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)

    async def flush(self):
        return None


class _AnnRepo:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def create(self, ann):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            title=ann.title,
            body=ann.body,
            audience=ann.audience,
            author_employee_id=ann.author_employee_id,
            author=self.s.employees[ann.author_employee_id],
            priority=ann.priority,
            status=ann.status,
            acknowledgements=[],
            published_at=None,
            created_at=datetime.now(UTC),
        )
        self.s.announcements.append(obj)
        return obj

    async def get_by_id(self, ann_id):
        return next((a for a in self.s.announcements if a.id == ann_id), None)

    async def list_announcements(self, **kwargs):
        items = self.s.announcements
        if kwargs.get("allowed_audiences") is not None:
            items = [a for a in items if a.audience in kwargs["allowed_audiences"]]
        if kwargs.get("status") is not None:
            items = [a for a in items if a.status == kwargs["status"]]
        return items, len(items)

    async def acknowledge(self, ann_id, emp_id):
        ann = await self.get_by_id(ann_id)
        if not any(a.employee_id == emp_id for a in ann.acknowledgements):
            ann.acknowledgements.append(SimpleNamespace(employee_id=emp_id))

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)

    async def flush(self):
        return None


class _NotifRepo:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def list_for_employee(self, employee_id, **kwargs):
        items = [n for n in self.s.notifications if n.recipient_employee_id == employee_id]
        if kwargs.get("unread_only"):
            items = [n for n in items if n.read_at is None]
        return items, len(items)

    async def unread_count(self, employee_id):
        return sum(
            1
            for n in self.s.notifications
            if n.recipient_employee_id == employee_id and n.read_at is None
        )

    async def get_by_id(self, nid):
        return next((n for n in self.s.notifications if n.id == nid), None)

    async def get_by_idempotency_key(self, key):
        return next((n for n in self.s.notifications if n.idempotency_key == key), None)

    async def create(self, notif):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            recipient_employee_id=notif.recipient_employee_id,
            title=notif.title,
            body=notif.body,
            type=notif.type,
            route_destination=notif.route_destination,
            idempotency_key=notif.idempotency_key,
            read_at=None,
            created_at=datetime.now(UTC),
        )
        self.s.notifications.append(obj)
        return obj

    async def mark_all_read(self, employee_id, now_utc):
        count = 0
        for n in self.s.notifications:
            if n.recipient_employee_id == employee_id and n.read_at is None:
                n.read_at = now_utc
                count += 1
        return count

    async def get_preferences(self, emp_id):
        return self.s.prefs.get(emp_id)

    async def save_preferences(self, prefs):
        self.s.prefs[prefs.employee_id] = prefs
        return prefs

    async def flush(self):
        return None


class _PerfRepo:
    def __init__(self, s: _AdvStore) -> None:
        self.s = s

    async def list_cycles(self):
        return self.s.cycles

    async def get_cycle(self, cid):
        return next((c for c in self.s.cycles if c.id == cid), None)

    async def create_cycle(self, c):
        c.id = uuid.uuid4()
        self.s.cycles.append(c)
        return c

    async def list_goals(self, owner_id):
        return [g for g in self.s.goals if owner_id is None or g.owner_employee_id == owner_id]

    async def get_goal(self, gid):
        return next((g for g in self.s.goals if g.id == gid), None)

    async def create_goal(self, g):
        g.id = uuid.uuid4()
        self.s.goals.append(g)
        return g

    async def get_employee(self, eid):
        return self.s.employees.get(eid)

    async def get_review(self, rid):
        return next((r for r in self.s.reviews if r.id == rid), None)

    async def get_review_by_cycle_emp(self, cid, eid):
        return next((r for r in self.s.reviews if r.cycle_id == cid and r.employee_id == eid), None)

    async def list_reviews(self, **kwargs):
        items = self.s.reviews
        if kwargs.get("employee_id"):
            items = [r for r in items if r.employee_id == kwargs["employee_id"]]
        if kwargs.get("reviewer_manager_id"):
            items = [r for r in items if r.reviewer_manager_id == kwargs["reviewer_manager_id"]]
        return items, len(items)

    async def create_review(self, rev):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            cycle_id=rev.cycle_id,
            cycle=await self.get_cycle(rev.cycle_id),
            employee_id=rev.employee_id,
            employee=self.s.employees[rev.employee_id],
            reviewer_manager_id=rev.reviewer_manager_id,
            stage="PendingSelfReview",
            self_summary="",
            strengths="",
            challenges="",
            improvements="",
            self_rating=None,
            is_draft=False,
            returned_for_changes=False,
            manager_feedback="",
            hr_comment="",
            created_at=datetime.now(UTC),
        )
        self.s.reviews.append(obj)
        return obj

    async def add_history(self, entry):
        return None

    async def flush(self):
        return None


async def test_advanced_business_apis_security_and_workflows(test_settings: Settings) -> None:
    store = _AdvStore()
    notif_repo = _NotifRepo(store)
    app = create_app(test_settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_IdentityRepo(store))
    app.dependency_overrides[get_payroll_service] = lambda: PayrollService(_PayrollRepo(store))
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        _DocRepo(store), _FakeStorage(store)
    )
    app.dependency_overrides[get_announcement_service] = lambda: AnnouncementService(
        _AnnRepo(store)
    )
    app.dependency_overrides[get_notification_service] = lambda: NotificationService(notif_repo)
    app.dependency_overrides[get_performance_service] = lambda: PerformanceService(_PerfRepo(store))
    app.dependency_overrides[get_employee_service] = lambda: EmployeeService(_EmployeeRepo(store))

    emp_h = {"Authorization": f"Bearer {_tok(test_settings, store.emp_auth)}"}
    other_h = {"Authorization": f"Bearer {_tok(test_settings, store.other_emp_auth)}"}
    mgr_h = {"Authorization": f"Bearer {_tok(test_settings, store.mgr_auth)}"}
    hr_h = {"Authorization": f"Bearer {_tok(test_settings, store.hr_auth)}"}
    super_h = {"Authorization": f"Bearer {_tok(test_settings, store.super_auth)}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1. PAYROLL: Decimal precision, duplicate run block, dual-control, payslips
        per = await client.post(
            "/api/v1/payroll/periods",
            headers=hr_h,
            json={
                "period_label": "December 2026",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
            },
        )
        assert per.status_code == 201
        period_id = per.json()["data"]["id"]

        run = await client.post(
            "/api/v1/payroll/runs",
            headers=hr_h,
            json={"payroll_period_id": period_id},
        )
        assert run.status_code == 201
        run_id = run.json()["data"]["id"]
        assert (
            await client.post(
                "/api/v1/payroll/runs",
                headers=hr_h,
                json={"payroll_period_id": period_id},
            )
        ).status_code == 409

        calc = await client.post(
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
        assert calc.status_code == 200
        assert calc.json()["data"]["total_outlay"] == "68400.30"

        assert (
            await client.post(f"/api/v1/payroll/runs/{run_id}/submit", headers=hr_h, json={})
        ).status_code == 200
        # Dual-control: creator (HR) cannot approve own run -> 409
        assert (
            await client.post(f"/api/v1/payroll/runs/{run_id}/approve", headers=hr_h, json={})
        ).status_code == 409
        # Super Admin approves -> 200, then publishes
        assert (
            await client.post(f"/api/v1/payroll/runs/{run_id}/approve", headers=super_h, json={})
        ).status_code == 200
        assert (
            await client.post(f"/api/v1/payroll/runs/{run_id}/publish", headers=hr_h, json={})
        ).status_code == 200

        # Employee sees own published payslip; other employee does not
        my_ps = await client.get("/api/v1/payroll/me/payslips", headers=emp_h)
        assert my_ps.status_code == 200
        assert len(my_ps.json()["data"]) == 1
        ps_id = my_ps.json()["data"][0]["id"]
        assert (
            await client.get(f"/api/v1/payroll/me/payslips/{ps_id}", headers=other_h)
        ).status_code == 404

        # 2. DOCUMENTS: upload, invalid extension rejected, cross-employee rejected, signed download
        bad_doc = await client.post(
            "/api/v1/documents/upload",
            headers=emp_h,
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
            data={"title": "Bad", "category": "Personal Documents", "access_level": "Employee"},
        )
        assert bad_doc.status_code == 422
        good_doc = await client.post(
            "/api/v1/documents/upload",
            headers=emp_h,
            files={"file": ("pan.pdf", b"%PDF-1.4", "application/pdf")},
            data={
                "title": "PAN Card",
                "category": "Personal Documents",
                "access_level": "Employee",
            },
        )
        assert good_doc.status_code == 201
        doc_id = good_doc.json()["data"]["id"]
        assert (await client.get(f"/api/v1/documents/{doc_id}", headers=other_h)).status_code == 403
        dl = await client.get(f"/api/v1/documents/{doc_id}/download", headers=emp_h)
        assert dl.status_code == 200
        assert "https://signed.example/" in dl.json()["data"]["signed_url"]

        # 3. ANNOUNCEMENTS: draft hidden from Employee, targeting enforced, acknowledge idempotent
        ann = await client.post(
            "/api/v1/announcements",
            headers=hr_h,
            json={"title": "Town Hall", "body": "All hands at 4 PM", "audience": "Everyone"},
        )
        assert ann.status_code == 201
        ann_id = ann.json()["data"]["id"]
        assert (
            await client.get(f"/api/v1/announcements/{ann_id}", headers=emp_h)
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/announcements/{ann_id}/publish", headers=emp_h)
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/announcements/{ann_id}/publish", headers=hr_h)
        ).status_code == 200
        ack = await client.post(f"/api/v1/announcements/{ann_id}/read", headers=emp_h)
        assert ack.status_code == 200
        assert ack.json()["data"]["acknowledged"] is True

        # 4. NOTIFICATIONS: emit with idempotency, unread count, cross-employee blocked, read-all
        notif_svc = NotificationService(notif_repo)
        n1 = await notif_svc.emit_event(
            recipient_employee_id=store.emp_id,
            title="Payslip Published",
            body="December payslip is ready",
            notif_type="Payroll",
            route_destination="/app/payroll/payslips",
            idempotency_key="pay-dec-emp104",
        )
        n1_dup = await notif_svc.emit_event(
            recipient_employee_id=store.emp_id,
            title="Payslip Published",
            body="December payslip is ready",
            notif_type="Payroll",
            route_destination="/app/payroll/payslips",
            idempotency_key="pay-dec-emp104",
        )
        assert n1.id == n1_dup.id
        assert (await client.get("/api/v1/notifications/unread-count", headers=emp_h)).json()[
            "data"
        ]["unread_count"] == 1
        assert (
            await client.patch(f"/api/v1/notifications/{n1.id}/read", headers=other_h)
        ).status_code == 403
        assert (
            await client.post("/api/v1/notifications/read-all", headers=emp_h)
        ).status_code == 200
        assert (await client.get("/api/v1/notifications/unread-count", headers=emp_h)).json()[
            "data"
        ]["unread_count"] == 0

        # 5. PERFORMANCE: cycle & 4-stage review workflow (Self -> Manager -> HR Completed)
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
        assert cyc.status_code == 201
        cyc_id = cyc.json()["data"]["id"]
        rev = await client.post(
            "/api/v1/performance/reviews",
            headers=hr_h,
            json={
                "cycle_id": cyc_id,
                "employee_id": str(store.emp_id),
                "reviewer_manager_id": str(store.mgr_id),
            },
        )
        assert rev.status_code == 201
        rev_id = rev.json()["data"]["id"]
        # Invalid rating (>5) rejected
        assert (
            await client.patch(
                f"/api/v1/performance/reviews/{rev_id}",
                headers=emp_h,
                json={"self_summary": "Done", "self_rating": 6},
            )
        ).status_code == 422
        assert (
            await client.post(
                f"/api/v1/performance/reviews/{rev_id}/submit",
                headers=emp_h,
                json={"self_summary": "Delivered mobile UI", "self_rating": 5},
            )
        ).status_code == 200
        assert (
            await client.post(
                f"/api/v1/performance/reviews/{rev_id}/submit",
                headers=mgr_h,
                json={"action": "submit", "manager_feedback": "Strong execution"},
            )
        ).status_code == 200
        fin = await client.post(
            f"/api/v1/performance/reviews/{rev_id}/complete",
            headers=hr_h,
            json={"hr_comment": "Finalized"},
        )
        assert fin.status_code == 200
        assert fin.json()["data"]["stage"] == "Completed"

        # 6. Admin Roles Listing & Role Assignment
        roles_resp = await client.get("/api/v1/roles", headers=hr_h)
        assert roles_resp.status_code == 200
        assert any(r["code"] == "super_admin" for r in roles_resp.json()["data"])
        # HR Admin cannot change roles -> 403; Super Admin can promote employee -> manager
        assert (
            await client.patch(
                f"/api/v1/employees/{store.emp_id}/role",
                headers=hr_h,
                json={"role_code": "manager"},
            )
        ).status_code == 403
        promoted = await client.patch(
            f"/api/v1/employees/{store.emp_id}/role",
            headers=super_h,
            json={"role_code": "manager"},
        )
        assert promoted.status_code == 200
        assert promoted.json()["data"]["role"] == "manager"
        # Super Admin cannot self-demote
        assert (
            await client.patch(
                f"/api/v1/employees/{store.super_id}/role",
                headers=super_h,
                json={"role_code": "employee"},
            )
        ).status_code == 409
