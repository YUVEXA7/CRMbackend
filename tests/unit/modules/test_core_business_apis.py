import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import jwt
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.dependencies import get_identity_service
from app.main import create_app
from app.models.business import (
    AttendanceAdjustmentRequest,
    AttendanceRecord,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    Project,
    Task,
)
from app.modules.attendance.router import get_attendance_service
from app.modules.attendance.service import AttendanceService
from app.modules.authorization.permissions import ROLE_PERMISSION_MATRIX, RoleCode
from app.modules.employees.router import get_employee_service
from app.modules.employees.service import EmployeeService
from app.modules.identity.service import IdentityService
from app.modules.leaves.router import get_leave_service
from app.modules.leaves.service import LeaveService
from app.modules.projects.router import get_project_service
from app.modules.projects.service import ProjectService
from app.modules.tasks.router import get_task_service
from app.modules.tasks.service import TaskService


def _tok(settings: Settings, auth_uid: uuid.UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(auth_uid),
            "email": "user@yuvexa.co.in",
            "aud": settings.SUPABASE_JWT_AUDIENCE,
            "iss": settings.expected_jwt_issuer,
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )


def _emp_obj(
    *,
    emp_id: uuid.UUID,
    auth_uid: uuid.UUID,
    code: str,
    name: str,
    email: str,
    role_code: RoleCode,
    manager_id: uuid.UUID | None = None,
    dept_id: uuid.UUID | None = None,
    desig_id: uuid.UUID | None = None,
):
    perms = [SimpleNamespace(code=p.value) for p in ROLE_PERMISSION_MATRIX[role_code]]
    return SimpleNamespace(
        id=emp_id,
        auth_user_id=auth_uid,
        employee_code=code,
        full_name=name,
        work_email=email,
        personal_email="personal@example.com",
        phone="+91 98400 00000",
        date_of_birth=date(1997, 8, 15),
        address="Bengaluru",
        emergency_contact="Emergency",
        department_id=dept_id or uuid.uuid4(),
        designation_id=desig_id or uuid.uuid4(),
        department=SimpleNamespace(id=dept_id or uuid.uuid4(), name="Engineering", code="ENG"),
        designation=SimpleNamespace(id=desig_id or uuid.uuid4(), title="Engineer"),
        reporting_manager_id=manager_id,
        role=SimpleNamespace(
            code=role_code.value, label=role_code.value.title(), permissions=perms
        ),
        joining_date=date(2024, 6, 6),
        employment_type="Full-Time",
        office_location="YUVEXA Bengaluru HQ",
        status="Active",
    )


class _InMemoryStore:
    def __init__(self) -> None:
        self.dept_id = uuid.uuid4()
        self.desig_id = uuid.uuid4()
        self.mgr_id = uuid.uuid4()
        self.mgr_auth = uuid.uuid4()
        self.emp_id = uuid.uuid4()
        self.emp_auth = uuid.uuid4()
        self.other_emp_id = uuid.uuid4()
        self.other_emp_auth = uuid.uuid4()
        self.hr_id = uuid.uuid4()
        self.hr_auth = uuid.uuid4()

        self.employees = {
            self.mgr_id: _emp_obj(
                emp_id=self.mgr_id,
                auth_uid=self.mgr_auth,
                code="YUV-101",
                name="Arjun Mehta",
                email="arjun@yuvexa.co.in",
                role_code=RoleCode.MANAGER,
                dept_id=self.dept_id,
                desig_id=self.desig_id,
            ),
            self.emp_id: _emp_obj(
                emp_id=self.emp_id,
                auth_uid=self.emp_auth,
                code="YUV-104",
                name="Aanya Shah",
                email="aanya@yuvexa.co.in",
                role_code=RoleCode.EMPLOYEE,
                manager_id=self.mgr_id,
                dept_id=self.dept_id,
                desig_id=self.desig_id,
            ),
            self.other_emp_id: _emp_obj(
                emp_id=self.other_emp_id,
                auth_uid=self.other_emp_auth,
                code="YUV-109",
                name="Other Employee",
                email="other@yuvexa.co.in",
                role_code=RoleCode.EMPLOYEE,
                manager_id=None,
                dept_id=self.dept_id,
                desig_id=self.desig_id,
            ),
            self.hr_id: _emp_obj(
                emp_id=self.hr_id,
                auth_uid=self.hr_auth,
                code="YUV-102",
                name="Priya Nair",
                email="priya@yuvexa.co.in",
                role_code=RoleCode.HR_ADMIN,
                dept_id=self.dept_id,
                desig_id=self.desig_id,
            ),
        }
        self.attendance: list[AttendanceRecord] = []
        self.adjustments: list[AttendanceAdjustmentRequest] = []
        self.leave_types = {
            uuid.uuid4(): LeaveType(
                id=uuid.uuid4(),
                code="CL",
                name="Casual Leave",
                default_annual_quota=8,
                requires_balance=True,
            )
        }
        self.leave_type_id = next(iter(self.leave_types.values())).id
        self.leave_types = {self.leave_type_id: next(iter(self.leave_types.values()))}
        self.balances = [
            LeaveBalance(
                id=uuid.uuid4(),
                employee_id=self.emp_id,
                leave_type_id=self.leave_type_id,
                year=2026,
                total_days=Decimal("8.0"),
                used_days=Decimal("0.0"),
                pending_days=Decimal("0.0"),
                leave_type=self.leave_types[self.leave_type_id],
            )
        ]
        self.leaves: list[LeaveRequest] = []
        self.projects: list[Project] = []
        self.tasks: list[Task] = []
        self.audit_logs: list = []


class _IdentityRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def get_employee_by_auth_user_id(self, auth_user_id: uuid.UUID):
        return next((e for e in self.s.employees.values() if e.auth_user_id == auth_user_id), None)


class _EmployeeRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def list_employees(self, **kwargs):
        items = list(self.s.employees.values())
        if kwargs.get("search"):
            q = kwargs["search"].lower()
            items = [e for e in items if q in e.full_name.lower() or q in e.employee_code.lower()]
        if kwargs.get("manager_id_scope"):
            items = [e for e in items if e.reporting_manager_id == kwargs["manager_id_scope"]]
        if kwargs.get("employee_id_scope"):
            items = [e for e in items if e.id == kwargs["employee_id_scope"]]
        return items, len(items)

    async def get_by_id(self, employee_id: uuid.UUID):
        return self.s.employees.get(employee_id)

    async def get_names_by_ids(self, employee_ids: set[uuid.UUID]):
        return {
            eid: self.s.employees[eid].full_name for eid in employee_ids if eid in self.s.employees
        }

    async def get_by_code_or_email(self, code: str, email: str):
        return next(
            (
                e
                for e in self.s.employees.values()
                if e.employee_code.lower() == code.lower() or e.work_email.lower() == email.lower()
            ),
            None,
        )

    async def get_role_by_code(self, code: str):
        return (
            SimpleNamespace(id=uuid.uuid4(), code=code) if code in ("employee", "manager") else None
        )

    async def get_team(self, manager_id: uuid.UUID):
        return [e for e in self.s.employees.values() if e.reporting_manager_id == manager_id]

    async def create(self, employee):
        employee.id = uuid.uuid4()
        employee.department = SimpleNamespace(name="Engineering")
        employee.designation = SimpleNamespace(title="Engineer")
        employee.role = SimpleNamespace(code="employee")
        self.s.employees[employee.id] = employee
        return employee

    async def initialize_leave_balances(self, employee_id: uuid.UUID, years: set[int]):
        if not hasattr(self.s, "leave_types") or not hasattr(self.s, "balances"):
            return
        for year in years:
            for lt in self.s.leave_types.values():
                if not lt.requires_balance:
                    continue
                exists = any(
                    b.employee_id == employee_id and b.leave_type_id == lt.id and b.year == year
                    for b in self.s.balances
                )
                if not exists:
                    self.s.balances.append(
                        LeaveBalance(
                            id=uuid.uuid4(),
                            employee_id=employee_id,
                            leave_type_id=lt.id,
                            year=year,
                            total_days=Decimal(lt.default_annual_quota),
                            used_days=Decimal("0.0"),
                            pending_days=Decimal("0.0"),
                            leave_type=lt,
                        )
                    )

    async def update(self, employee):
        return employee

    async def list_departments(self):
        return [SimpleNamespace(id=self.s.dept_id, name="Engineering", code="ENG")]

    async def list_designations(self):
        return [SimpleNamespace(id=self.s.desig_id, title="Engineer")]

    async def list_roles(self):
        return [
            SimpleNamespace(
                code="employee",
                label="Employee",
                description="Standard employee",
                permissions=[SimpleNamespace(code="dashboard:read")],
            ),
            SimpleNamespace(
                code="super_admin",
                label="Super Admin",
                description="Organization admin",
                permissions=[SimpleNamespace(code="dashboard:read")],
            ),
        ]

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)


class _AttendanceRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def get_by_employee_and_date(self, employee_id: uuid.UUID, attendance_date: date):
        return next(
            (
                r
                for r in self.s.attendance
                if r.employee_id == employee_id and r.attendance_date == attendance_date
            ),
            None,
        )

    async def get_by_id(self, attendance_id: uuid.UUID):
        return next((r for r in self.s.attendance if r.id == attendance_id), None)

    async def list_records(self, **kwargs):
        items = self.s.attendance
        if kwargs.get("employee_id"):
            items = [r for r in items if r.employee_id == kwargs["employee_id"]]
        if kwargs.get("manager_id_scope"):
            items = [
                r for r in items if r.employee.reporting_manager_id == kwargs["manager_id_scope"]
            ]
        return items, len(items)

    async def get_monthly_records(self, employee_id: uuid.UUID, year: int, month: int):
        return [
            r
            for r in self.s.attendance
            if r.employee_id == employee_id
            and r.attendance_date.year == year
            and r.attendance_date.month == month
        ]

    async def save_record(self, record: AttendanceRecord):
        if getattr(record, "id", None) is None:
            record.id = uuid.uuid4()
            record.employee = self.s.employees[record.employee_id]
            self.s.attendance.append(record)
        return record

    async def add_audit(self, log):
        self.s.audit_logs.append(log)

    async def list_adjustments(self, *, employee_id=None, status=None):
        items = self.s.adjustments
        if employee_id is not None:
            items = [a for a in items if a.employee_id == employee_id]
        if status is not None:
            items = [a for a in items if a.status == status]
        return items

    async def get_adjustment_by_id(self, adj_id: uuid.UUID):
        return next((a for a in self.s.adjustments if a.id == adj_id), None)

    async def get_pending_adjustment_for_date(self, employee_id: uuid.UUID, attendance_date: date):
        return None

    async def save_adjustment(self, adj):
        adj.id = uuid.uuid4()
        adj.employee = self.s.employees[adj.employee_id]
        self.s.adjustments.append(adj)
        return adj


class _LeaveRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def list_types(self):
        return list(self.s.leave_types.values())

    async def get_type_by_id(self, leave_type_id: uuid.UUID):
        return self.s.leave_types.get(leave_type_id)

    async def list_balances(self, employee_id: uuid.UUID, year: int):
        return [b for b in self.s.balances if b.employee_id == employee_id and b.year == year]

    async def get_balance(self, employee_id: uuid.UUID, leave_type_id: uuid.UUID, year: int):
        return next(
            (
                b
                for b in self.s.balances
                if b.employee_id == employee_id
                and b.leave_type_id == leave_type_id
                and b.year == year
            ),
            None,
        )

    async def has_overlapping_request(
        self, employee_id: uuid.UUID, start_date: date, end_date: date
    ):
        return any(
            r.employee_id == employee_id
            and r.stage not in ("Rejected", "Cancelled")
            and r.start_date <= end_date
            and r.end_date >= start_date
            for r in self.s.leaves
        )

    async def create_request(self, req: LeaveRequest):
        req.id = uuid.uuid4()
        req.employee = self.s.employees[req.employee_id]
        req.leave_type = self.s.leave_types[req.leave_type_id]
        req.created_at = datetime.now(UTC)
        req.history = []
        self.s.leaves.append(req)
        return req

    async def get_by_id(self, leave_id: uuid.UUID):
        return next((r for r in self.s.leaves if r.id == leave_id), None)

    async def list_requests(self, **kwargs):
        items = self.s.leaves
        if kwargs.get("employee_id"):
            items = [r for r in items if r.employee_id == kwargs["employee_id"]]
        if kwargs.get("stage"):
            items = [r for r in items if r.stage == kwargs["stage"]]
        if kwargs.get("manager_id_scope"):
            items = [
                r for r in items if r.employee.reporting_manager_id == kwargs["manager_id_scope"]
            ]
        return items, len(items)

    async def list_approved_for_calendar(self, **kwargs):
        return [r for r in self.s.leaves if r.stage == "Approved"]

    async def add_history(self, entry):
        entry.created_at = datetime.now(UTC)
        req = next(r for r in self.s.leaves if r.id == entry.leave_request_id)
        req.history.append(entry)

    async def list_holidays(self, year: int):
        return []

    async def flush(self):
        return None


class _ProjectRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def get_employee(self, employee_id: uuid.UUID):
        return self.s.employees.get(employee_id)

    async def get_by_id(self, project_id: uuid.UUID):
        return next((p for p in self.s.projects if p.id == project_id), None)

    async def list_projects(self, **kwargs):
        items = self.s.projects
        if kwargs.get("member_employee_id"):
            uid = kwargs["member_employee_id"]
            items = [
                p
                for p in items
                if p.owner_employee_id == uid or any(m.employee_id == uid for m in p.members)
            ]
        return items, len(items)

    async def create(self, project: Project, member_ids: set[uuid.UUID]):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            name=project.name,
            description=project.description,
            owner_employee_id=project.owner_employee_id,
            owner=self.s.employees[project.owner_employee_id],
            start_date=project.start_date,
            end_date=project.end_date,
            status=project.status,
            priority=project.priority,
            progress=project.progress,
            members=[
                SimpleNamespace(employee_id=uid, employee=self.s.employees[uid])
                for uid in member_ids
            ],
        )
        self.s.projects.append(obj)
        return obj

    async def add_member(self, project_id: uuid.UUID, employee_id: uuid.UUID):
        proj = await self.get_by_id(project_id)
        if not any(m.employee_id == employee_id for m in proj.members):
            proj.members.append(
                SimpleNamespace(employee_id=employee_id, employee=self.s.employees[employee_id])
            )
        return proj

    async def remove_member(self, project_id: uuid.UUID, employee_id: uuid.UUID):
        proj = await self.get_by_id(project_id)
        proj.members = [m for m in proj.members if m.employee_id != employee_id]
        return proj

    async def flush(self):
        return None

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)


class _TaskRepo:
    def __init__(self, store: _InMemoryStore) -> None:
        self.s = store

    async def get_employee(self, employee_id: uuid.UUID):
        return self.s.employees.get(employee_id)

    async def get_project(self, project_id: uuid.UUID):
        return next((p for p in self.s.projects if p.id == project_id), None)

    async def get_by_id(self, task_id: uuid.UUID):
        return next((t for t in self.s.tasks if t.id == task_id), None)

    async def list_tasks(self, **kwargs):
        items = self.s.tasks
        if kwargs.get("assignee_id"):
            items = [t for t in items if t.primary_assignee_id == kwargs["assignee_id"]]
        if kwargs.get("manager_id_scope"):
            items = [
                t for t in items if t.assignee.reporting_manager_id == kwargs["manager_id_scope"]
            ]
        return items, len(items)

    async def create(self, task: Task):
        obj = SimpleNamespace(
            id=uuid.uuid4(),
            task_code=task.task_code,
            project_id=task.project_id,
            project=await self.get_project(task.project_id),
            title=task.title,
            description=task.description,
            assigned_by_employee_id=task.assigned_by_employee_id,
            assigned_by=self.s.employees[task.assigned_by_employee_id],
            primary_assignee_id=task.primary_assignee_id,
            assignee=self.s.employees[task.primary_assignee_id],
            priority=task.priority,
            status=task.status,
            progress=task.progress,
            due_date=task.due_date,
            created_at=datetime.now(UTC),
            comments=[],
            activity=[],
        )
        self.s.tasks.append(obj)
        return obj

    async def add_activity(self, activity):
        activity.created_at = datetime.now(UTC)
        t = await self.get_by_id(activity.task_id)
        t.activity.append(activity)

    async def add_comment(self, comment):
        comment.id = uuid.uuid4()
        comment.created_at = datetime.now(UTC)
        t = await self.get_by_id(comment.task_id)
        t.comments.append(comment)

    async def add_audit_log(self, log):
        self.s.audit_logs.append(log)

    async def flush(self):
        return None


def _build_test_app(settings: Settings, store: _InMemoryStore):
    app = create_app(settings)
    app.dependency_overrides[get_identity_service] = lambda: IdentityService(_IdentityRepo(store))
    app.dependency_overrides[get_employee_service] = lambda: EmployeeService(_EmployeeRepo(store))
    app.dependency_overrides[get_attendance_service] = lambda: AttendanceService(
        _AttendanceRepo(store)
    )
    app.dependency_overrides[get_leave_service] = lambda: LeaveService(_LeaveRepo(store))
    app.dependency_overrides[get_project_service] = lambda: ProjectService(_ProjectRepo(store))
    app.dependency_overrides[get_task_service] = lambda: TaskService(_TaskRepo(store))
    return app


async def test_core_business_apis_end_to_end_and_security(test_settings: Settings) -> None:
    store = _InMemoryStore()
    app = _build_test_app(test_settings, store)

    emp_h = {"Authorization": f"Bearer {_tok(test_settings, store.emp_auth)}"}
    mgr_h = {"Authorization": f"Bearer {_tok(test_settings, store.mgr_auth)}"}
    hr_h = {"Authorization": f"Bearer {_tok(test_settings, store.hr_auth)}"}
    other_h = {"Authorization": f"Bearer {_tok(test_settings, store.other_emp_auth)}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # 1. Unauthenticated blocked across modules
        assert (await client.get("/api/v1/employees")).status_code == 401
        assert (await client.post("/api/v1/attendance/check-in")).status_code == 401
        assert (await client.get("/api/v1/leaves/me")).status_code == 401
        assert (await client.get("/api/v1/tasks/me")).status_code == 401
        assert (await client.get("/api/v1/projects/me")).status_code == 401

        # 2. Employees: self-update allowed, restricted fields forbidden, IDOR blocked, HR create
        me_upd = await client.patch(
            "/api/v1/employees/me",
            headers=emp_h,
            json={"phone": "+91 99999 88888"},
        )
        assert me_upd.status_code == 200
        assert (
            await client.patch(
                "/api/v1/employees/me",
                headers=emp_h,
                json={"phone": "abcdefghij"},
            )
        ).status_code == 422
        assert (
            await client.patch(
                "/api/v1/employees/me",
                headers=emp_h,
                json={"phone": "123456"},
            )
        ).status_code == 422
        assert (
            await client.patch("/api/v1/employees/me", headers=emp_h, json={"role": "super_admin"})
        ).status_code == 422
        assert (
            await client.get(f"/api/v1/employees/{store.other_emp_id}", headers=emp_h)
        ).status_code == 403
        assert (
            await client.get(f"/api/v1/employees/{store.mgr_id}/team", headers=mgr_h)
        ).status_code == 200
        assert (
            await client.post(
                "/api/v1/employees",
                headers=emp_h,
                json={
                    "employee_code": "YUV-200",
                    "full_name": "Unauthorized",
                    "work_email": "unauth@yuvexa.co.in",
                    "phone": "+91 90000 00000",
                    "department_id": str(store.dept_id),
                    "designation_id": str(store.desig_id),
                    "joining_date": "2026-12-01",
                },
            )
        ).status_code == 403
        hr_create = await client.post(
            "/api/v1/employees",
            headers=hr_h,
            json={
                "employee_code": "YUV-200",
                "full_name": "New Hire",
                "work_email": "newhire@yuvexa.co.in",
                "phone": "+91 90000 00000",
                "department_id": str(store.dept_id),
                "designation_id": str(store.desig_id),
                "reporting_manager_id": str(store.mgr_id),
                "joining_date": "2026-12-01",
            },
        )
        assert hr_create.status_code == 201
        new_hire_data = hr_create.json()["data"]
        assert new_hire_data["reporting_manager_name"] == store.employees[store.mgr_id].full_name
        new_hire_id = uuid.UUID(new_hire_data["id"])
        assert any(b.employee_id == new_hire_id and b.year == 2026 for b in store.balances)
        # HR can update employee phone and reporting manager name resolves
        hr_upd = await client.patch(
            f"/api/v1/employees/{new_hire_id}",
            headers=hr_h,
            json={"phone": "+91 90000 12345"},
        )
        assert hr_upd.status_code == 200
        assert hr_upd.json()["data"]["phone"] == "+91 90000 12345"
        assert (
            await client.post(
                "/api/v1/employees",
                headers=hr_h,
                json={
                    "employee_code": "YUV-201",
                    "full_name": "Invalid Domain",
                    "work_email": "external@gmail.com",
                    "phone": "+91 90000 00001",
                    "department_id": str(store.dept_id),
                    "designation_id": str(store.desig_id),
                    "joining_date": "2026-12-01",
                },
            )
        ).status_code == 422

        # 3. Attendance: check-in, duplicate, <4h Absent, 4h-9h Half Day, >=9h Completed, HR edit
        assert (await client.post("/api/v1/attendance/check-out", headers=emp_h)).status_code == 409
        ci = await client.post("/api/v1/attendance/check-in", headers=emp_h, json={})
        assert ci.status_code == 200
        att_id = ci.json()["data"]["id"]
        assert (
            await client.post("/api/v1/attendance/check-in", headers=emp_h, json={})
        ).status_code == 409
        co_absent = await client.post("/api/v1/attendance/check-out", headers=emp_h)
        assert co_absent.status_code == 200
        assert co_absent.json()["data"]["status"] == "Absent"
        # Cannot check in again after <4h Absent check-out
        assert (
            await client.post("/api/v1/attendance/check-in", headers=emp_h, json={})
        ).status_code == 409

        # 4h..<9h shift -> Half Day
        ci_half = await client.post("/api/v1/attendance/check-in", headers=mgr_h, json={})
        assert ci_half.status_code == 200
        mgr_rec = next(r for r in store.attendance if str(r.id) == ci_half.json()["data"]["id"])
        mgr_rec.check_in_at = datetime.now(UTC) - timedelta(hours=4, minutes=15)
        co_half = await client.post("/api/v1/attendance/check-out", headers=mgr_h)
        assert co_half.status_code == 200
        assert co_half.json()["data"]["status"] == "Half Day"
        assert 240 <= co_half.json()["data"]["total_minutes"] < 540
        assert (
            await client.post("/api/v1/attendance/check-in", headers=mgr_h, json={})
        ).status_code == 409

        # Full 9h+ shift for another employee -> Completed
        ci_full = await client.post("/api/v1/attendance/check-in", headers=other_h, json={})
        assert ci_full.status_code == 200
        other_rec = next(r for r in store.attendance if str(r.id) == ci_full.json()["data"]["id"])
        other_rec.check_in_at = datetime.now(UTC) - timedelta(hours=9, minutes=5)
        co_full = await client.post("/api/v1/attendance/check-out", headers=other_h)
        assert co_full.status_code == 200
        assert co_full.json()["data"]["status"] == "Completed"
        assert co_full.json()["data"]["total_minutes"] >= 540
        assert (
            await client.patch(
                f"/api/v1/attendance/{att_id}",
                headers=emp_h,
                json={"status": "Present", "reason": "Self edit"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/attendance/{att_id}",
                headers=hr_h,
                json={"status": "Present", "reason": "Verified reception log"},
            )
        ).status_code == 200

        # 4. Leave: submit, invalid dates, overlap, no HR bypass, manager -> HR flow
        assert (
            await client.post(
                "/api/v1/leaves",
                headers=emp_h,
                json={
                    "leave_type_id": str(store.leave_type_id),
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-18",
                    "reason": "Invalid range",
                },
            )
        ).status_code == 422
        lv = await client.post(
            "/api/v1/leaves",
            headers=emp_h,
            json={
                "leave_type_id": str(store.leave_type_id),
                "start_date": "2026-12-20",
                "end_date": "2026-12-21",
                "reason": "Family event",
            },
        )
        assert lv.status_code == 201
        lv_id = lv.json()["data"]["id"]
        # Overlap rejected
        assert (
            await client.post(
                "/api/v1/leaves",
                headers=emp_h,
                json={
                    "leave_type_id": str(store.leave_type_id),
                    "start_date": "2026-12-21",
                    "end_date": "2026-12-22",
                    "reason": "Overlap",
                },
            )
        ).status_code == 409
        # HR cannot bypass Manager
        assert (
            await client.post(
                f"/api/v1/leaves/{lv_id}/hr-approval",
                headers=hr_h,
                json={"approve": True},
            )
        ).status_code == 409
        # Manager approves -> PendingHr, then HR approves -> Approved
        assert (
            await client.post(
                f"/api/v1/leaves/{lv_id}/manager-approval",
                headers=mgr_h,
                json={"approve": True},
            )
        ).status_code == 200
        hr_lv = await client.post(
            f"/api/v1/leaves/{lv_id}/hr-approval",
            headers=hr_h,
            json={"approve": True},
        )
        assert hr_lv.status_code == 200
        assert hr_lv.json()["data"]["stage"] == "Approved"

        # 5. Projects: create, add/remove member, owner removal blocked, unauthorized create blocked
        assert (
            await client.post(
                "/api/v1/projects",
                headers=emp_h,
                json={
                    "name": "Unauthorized",
                    "description": "Blocked",
                    "start_date": "2026-12-01",
                    "end_date": "2026-12-31",
                },
            )
        ).status_code == 403
        proj = await client.post(
            "/api/v1/projects",
            headers=mgr_h,
            json={
                "name": "YUVEXA Mobile",
                "description": "Core platform",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "member_ids": [str(store.emp_id)],
            },
        )
        assert proj.status_code == 201
        proj_id = proj.json()["data"]["id"]
        assert (
            await client.delete(
                f"/api/v1/projects/{proj_id}/members/{store.mgr_id}",
                headers=mgr_h,
            )
        ).status_code == 409
        assert (await client.get(f"/api/v1/projects/{proj_id}", headers=other_h)).status_code == 403

        # 6. Tasks: create, unauthorized assign, status transition, restricted edit blocked
        assert (
            await client.post(
                "/api/v1/tasks",
                headers=emp_h,
                json={
                    "project_id": proj_id,
                    "title": "Blocked task",
                    "description": "Emp cannot create",
                    "assignee_id": str(store.emp_id),
                    "due_date": "2026-12-15",
                },
            )
        ).status_code == 403
        # Manager cannot assign outside their team
        assert (
            await client.post(
                "/api/v1/tasks",
                headers=mgr_h,
                json={
                    "project_id": proj_id,
                    "title": "Cross-team task",
                    "description": "Should fail",
                    "assignee_id": str(store.other_emp_id),
                    "due_date": "2026-12-15",
                },
            )
        ).status_code == 403
        tsk = await client.post(
            "/api/v1/tasks",
            headers=mgr_h,
            json={
                "project_id": proj_id,
                "title": "Build API tests",
                "description": "Cover all modules",
                "assignee_id": str(store.emp_id),
                "due_date": "2026-12-15",
            },
        )
        assert tsk.status_code == 201
        tsk_id = tsk.json()["data"]["id"]
        # Employee cannot edit title
        assert (
            await client.patch(
                f"/api/v1/tasks/{tsk_id}",
                headers=emp_h,
                json={"title": "Hacked title"},
            )
        ).status_code == 403
        # Employee completes task, then Completed -> To Do is rejected
        assert (
            await client.patch(
                f"/api/v1/tasks/{tsk_id}/status",
                headers=emp_h,
                json={"status": "Completed"},
            )
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/tasks/{tsk_id}/status",
                headers=emp_h,
                json={"status": "To Do"},
            )
        ).status_code == 409

        # 7. Attendance Adjustments: submit -> employee sees own, HR sees all & decides
        adj = await client.post(
            "/api/v1/attendance/adjustments",
            headers=emp_h,
            json={
                "attendance_date": "2026-12-10",
                "requested_check_in": "09:15:00",
                "requested_check_out": "18:30:00",
                "reason": "Biometric scanner offline",
                "supporting_note": "Visitor badge signed at reception",
            },
        )
        assert adj.status_code == 201
        adj_id = adj.json()["data"]["id"]
        emp_adjs = await client.get("/api/v1/attendance/adjustments", headers=emp_h)
        assert emp_adjs.status_code == 200
        assert len(emp_adjs.json()["data"]) == 1
        other_adjs = await client.get("/api/v1/attendance/adjustments", headers=other_h)
        assert other_adjs.status_code == 200
        assert other_adjs.json()["data"] == []
        hr_adjs = await client.get("/api/v1/attendance/adjustments", headers=hr_h)
        assert hr_adjs.status_code == 200
        assert len(hr_adjs.json()["data"]) == 1
        assert (
            await client.post(
                f"/api/v1/attendance/adjustments/{adj_id}/approve",
                headers=emp_h,
                json={"comment": "Self approve"},
            )
        ).status_code == 403
        hr_adj_approve = await client.post(
            f"/api/v1/attendance/adjustments/{adj_id}/approve",
            headers=hr_h,
            json={"comment": "Verified"},
        )
        assert hr_adj_approve.status_code == 200
        assert hr_adj_approve.json()["data"]["status"] == "Approved"
