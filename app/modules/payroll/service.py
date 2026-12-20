import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.advanced import (
    PayrollApproval,
    PayrollPeriod,
    PayrollRun,
    PayrollRunItem,
    Payslip,
)
from app.models.business import AuditLog
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.payroll.pdf import render_payslip_pdf
from app.modules.payroll.repository import PayrollRepository
from app.modules.payroll.schemas import (
    PayrollCalculateIn,
    PayrollPeriodCreateIn,
    PayrollPeriodOut,
    PayrollPrefillItemOut,
    PayrollRunCreateIn,
    PayrollRunItemOut,
    PayrollRunOut,
    PayrollTransitionIn,
    PayslipOut,
)


def _to_run_out(
    run: PayrollRun, items: list[PayrollRunItemOut] | None = None
) -> PayrollRunOut:
    return PayrollRunOut(
        id=run.id,
        payroll_period_id=run.payroll_period_id,
        period_label=run.period.period_label,
        employee_count=run.employee_count,
        gross_amount=run.gross_amount,
        deductions_amount=run.deductions_amount,
        total_outlay=run.total_outlay,
        status=run.status,
        created_by_employee_id=run.created_by_employee_id,
        created_by_name=run.created_by.full_name,
        reviewed_by_employee_id=run.reviewed_by_employee_id,
        approved_by_employee_id=run.approved_by_employee_id,
        published_at=run.published_at,
        items=items or [],
    )


def _to_payslip_out(p: Payslip) -> PayslipOut:
    return PayslipOut(
        id=p.id,
        payroll_run_id=p.payroll_run_id,
        employee_id=p.employee_id,
        employee_name=p.employee.full_name,
        employee_code=p.employee.employee_code,
        month_label=p.month_label,
        gross_amount=p.gross_amount,
        deductions_amount=p.deductions_amount,
        net_amount=p.net_amount,
        status=p.status,
        published_at=p.published_at,
    )


class PayrollService:
    def __init__(
        self,
        repo: PayrollRepository,
        *,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._email_notifier = email_notifier

    async def list_periods(self) -> list[PayrollPeriodOut]:
        return [
            PayrollPeriodOut(
                id=p.id,
                period_label=p.period_label,
                start_date=p.start_date,
                end_date=p.end_date,
            )
            for p in await self._repo.list_periods()
        ]

    async def create_period(
        self, actor: AuthenticatedEmployeeContext, payload: PayrollPeriodCreateIn
    ) -> PayrollPeriodOut:
        if payload.end_date < payload.start_date:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="Period end_date cannot precede start_date.",
                status_code=422,
            )
        if await self._repo.get_period_by_label(payload.period_label.strip()) is not None:
            raise ConflictError("Payroll period already exists.")

        period = await self._repo.create_period(
            PayrollPeriod(
                period_label=payload.period_label.strip(),
                start_date=payload.start_date,
                end_date=payload.end_date,
            )
        )
        await self._repo.add_audit_log(
            AuditLog(
                actor_employee_id=actor.employee_id,
                action="PAYROLL_PERIOD_CREATED",
                entity_type="payroll_period",
                entity_id=period.id,
                metadata_json={"period_label": period.period_label},
            )
        )
        return PayrollPeriodOut(
            id=period.id,
            period_label=period.period_label,
            start_date=period.start_date,
            end_date=period.end_date,
        )

    async def _build_run_items_out(self, run_id: uuid.UUID) -> list[PayrollRunItemOut]:
        raw_items = await self._repo.list_run_items(run_id)
        if not raw_items:
            return []
        get_by_ids = getattr(self._repo, "get_employees_by_ids", None)
        emp_map = (
            await get_by_ids({i.employee_id for i in raw_items})
            if callable(get_by_ids)
            else {}
        )
        out: list[PayrollRunItemOut] = []
        for item in raw_items:
            emp = emp_map.get(item.employee_id)
            out.append(
                PayrollRunItemOut(
                    employee_id=item.employee_id,
                    employee_name=emp.full_name if emp else str(item.employee_id),
                    employee_code=emp.employee_code if emp else "-",
                    gross_amount=item.gross_amount,
                    deductions_amount=item.deductions_amount,
                    net_amount=item.net_amount,
                )
            )
        return out

    async def list_runs(self, page: int, page_size: int) -> tuple[list[PayrollRunOut], int]:
        runs, total = await self._repo.list_runs(page, page_size)
        return [_to_run_out(r, await self._build_run_items_out(r.id)) for r in runs], total

    async def get_run(self, run_id: uuid.UUID) -> PayrollRunOut:
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        return _to_run_out(run, await self._build_run_items_out(run.id))

    async def get_run_prefill(self, run_id: uuid.UUID) -> list[PayrollPrefillItemOut]:
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        list_active = getattr(self._repo, "list_active_employees", None)
        if not callable(list_active):
            return []
        active_emps = await list_active()
        current_items = {i.employee_id: i for i in await self._repo.list_run_items(run.id)}
        list_latest = getattr(self._repo, "list_latest_items_by_employee", None)
        latest_items = await list_latest() if callable(list_latest) else {}
        out: list[PayrollPrefillItemOut] = []
        for emp in active_emps:
            source = current_items.get(emp.id) or latest_items.get(emp.id)
            dept_name = emp.department.name if getattr(emp, "department", None) else "YUVEXA"
            out.append(
                PayrollPrefillItemOut(
                    employee_id=emp.id,
                    employee_name=emp.full_name,
                    employee_code=emp.employee_code,
                    department=dept_name,
                    gross_amount=source.gross_amount if source else Decimal("0.00"),
                    deductions_amount=source.deductions_amount if source else Decimal("0.00"),
                )
            )
        return out

    async def create_run(
        self, actor: AuthenticatedEmployeeContext, payload: PayrollRunCreateIn
    ) -> PayrollRunOut:
        period = await self._repo.get_period(payload.payroll_period_id)
        if period is None:
            raise NotFoundError("Payroll period not found.")
        if await self._repo.get_run_by_period(period.id) is not None:
            raise ConflictError("A payroll run already exists for this period.")

        run = await self._repo.create_run(
            PayrollRun(
                payroll_period_id=period.id,
                created_by_employee_id=actor.employee_id,
                status="Draft",
            )
        )
        await self._repo.add_approval(
            PayrollApproval(
                payroll_run_id=run.id,
                actor_employee_id=actor.employee_id,
                from_status="None",
                to_status="Draft",
                comment="Payroll run created",
            )
        )
        return _to_run_out(run)

    async def calculate_run(
        self,
        actor: AuthenticatedEmployeeContext,
        run_id: uuid.UUID,
        payload: PayrollCalculateIn,
    ) -> PayrollRunOut:
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status not in ("Draft", "Calculated"):
            raise ConflictError("Approved or published payroll runs cannot be recalculated.")

        seen_emp: set[uuid.UUID] = set()
        run_items: list[PayrollRunItem] = []
        total_gross = Decimal("0.00")
        total_deductions = Decimal("0.00")
        total_net = Decimal("0.00")

        for item in payload.items:
            if item.employee_id in seen_emp:
                raise ConflictError("Duplicate employee in payroll calculation input.")
            seen_emp.add(item.employee_id)

        get_by_ids = getattr(self._repo, "get_employees_by_ids", None)
        if callable(get_by_ids):
            emp_map = await get_by_ids(seen_emp)
            for eid in seen_emp:
                emp = emp_map.get(eid)
                if emp is None or emp.status != "Active":
                    raise AppError(
                        code="INVALID_PAYROLL_EMPLOYEE",
                        message="All payroll items must reference Active employees.",
                        status_code=422,
                    )

        for item in payload.items:
            if item.deductions_amount > item.gross_amount:
                raise AppError(
                    code="INVALID_PAYROLL_AMOUNTS",
                    message="Deductions cannot exceed gross amount.",
                    status_code=422,
                )
            net = (item.gross_amount - item.deductions_amount).quantize(Decimal("0.01"))
            run_items.append(
                PayrollRunItem(
                    payroll_run_id=run.id,
                    employee_id=item.employee_id,
                    gross_amount=item.gross_amount.quantize(Decimal("0.01")),
                    deductions_amount=item.deductions_amount.quantize(Decimal("0.01")),
                    net_amount=net,
                )
            )
            total_gross += item.gross_amount
            total_deductions += item.deductions_amount
            total_net += net

        from_status = run.status
        await self._repo.replace_run_items(run.id, run_items)
        run.employee_count = len(run_items)
        run.gross_amount = total_gross.quantize(Decimal("0.01"))
        run.deductions_amount = total_deductions.quantize(Decimal("0.01"))
        run.total_outlay = total_net.quantize(Decimal("0.01"))
        run.status = "Calculated"
        await self._repo.add_approval(
            PayrollApproval(
                payroll_run_id=run.id,
                actor_employee_id=actor.employee_id,
                from_status=from_status,
                to_status="Calculated",
                comment=f"Calculated for {len(run_items)} employees",
            )
        )
        await self._repo.flush()
        return _to_run_out((await self._repo.get_run(run.id)) or run)

    async def submit_for_review(
        self,
        actor: AuthenticatedEmployeeContext,
        run_id: uuid.UUID,
        payload: PayrollTransitionIn,
    ) -> PayrollRunOut:
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status != "Calculated":
            raise ConflictError("Only Calculated payroll runs can be submitted for review.")
        run.status = "Reviewed"
        run.reviewed_by_employee_id = actor.employee_id
        await self._repo.add_approval(
            PayrollApproval(
                payroll_run_id=run.id,
                actor_employee_id=actor.employee_id,
                from_status="Calculated",
                to_status="Reviewed",
                comment=payload.comment or "Submitted for approval",
            )
        )
        await self._repo.flush()
        return _to_run_out((await self._repo.get_run(run.id)) or run)

    async def approve_run(
        self,
        actor: AuthenticatedEmployeeContext,
        run_id: uuid.UUID,
        payload: PayrollTransitionIn,
    ) -> PayrollRunOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Not authorized to approve payroll runs.")
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status != "Reviewed":
            raise ConflictError("Payroll run must be Reviewed before approval.")
        # Mandatory dual-control rule: creator cannot approve their own payroll run
        if run.created_by_employee_id == actor.employee_id:
            raise ConflictError(
                "Dual-control policy: Creator cannot final-approve their own payroll run."
            )

        run.status = "Approved"
        run.approved_by_employee_id = actor.employee_id
        await self._repo.add_approval(
            PayrollApproval(
                payroll_run_id=run.id,
                actor_employee_id=actor.employee_id,
                from_status="Reviewed",
                to_status="Approved",
                comment=payload.comment or "Approved",
            )
        )
        await self._repo.flush()
        return _to_run_out((await self._repo.get_run(run.id)) or run)

    async def publish_run(
        self,
        actor: AuthenticatedEmployeeContext,
        run_id: uuid.UUID,
        payload: PayrollTransitionIn,
    ) -> PayrollRunOut:
        run = await self._repo.get_run(run_id)
        if run is None:
            raise NotFoundError("Payroll run not found.")
        if run.status != "Approved":
            raise ConflictError("Only Approved payroll runs can be published.")

        now_utc = datetime.now(UTC)
        items = await self._repo.list_run_items(run.id)
        payslips = [
            Payslip(
                payroll_run_id=run.id,
                employee_id=item.employee_id,
                month_label=run.period.period_label,
                gross_amount=item.gross_amount,
                deductions_amount=item.deductions_amount,
                net_amount=item.net_amount,
                status="Published",
                published_at=now_utc,
            )
            for item in items
        ]
        if payslips:
            await self._repo.create_payslips(payslips)

        run.status = "Published"
        run.published_at = now_utc
        await self._repo.add_approval(
            PayrollApproval(
                payroll_run_id=run.id,
                actor_employee_id=actor.employee_id,
                from_status="Approved",
                to_status="Published",
                comment=payload.comment or "Published payslips",
            )
        )
        await self._repo.flush()
        saved_run = (await self._repo.get_run(run.id)) or run
        if self._email_notifier is not None and payslips:
            by_emp = {p.employee_id: p for p in payslips}
            await self._email_notifier.notify_many_employees(
                employee_ids=list(by_emp.keys()),
                category="payroll",
                build_message=lambda emp_id, _: (
                    f"Payslip Published: {saved_run.period.period_label}",
                    f"Your {saved_run.period.period_label} Payslip is Live",
                    "Payroll Published",
                    f"HR has published your monthly payslip for {saved_run.period.period_label}.",
                    [
                        ("Period", saved_run.period.period_label),
                        ("Gross Pay", f"INR {by_emp[emp_id].gross_amount:,.2f}"),
                        ("Deductions", f"INR {by_emp[emp_id].deductions_amount:,.2f}"),
                        ("Net Pay", f"INR {by_emp[emp_id].net_amount:,.2f}"),
                    ],
                ),
            )
        return _to_run_out(saved_run)

    async def list_my_payslips(
        self, actor: AuthenticatedEmployeeContext, page: int, page_size: int
    ) -> tuple[list[PayslipOut], int]:
        items, total = await self._repo.list_my_published_payslips(
            actor.employee_id, page, page_size
        )
        return [_to_payslip_out(p) for p in items], total

    async def get_my_payslip(
        self, actor: AuthenticatedEmployeeContext, payslip_id: uuid.UUID
    ) -> PayslipOut:
        payslip = await self._repo.get_my_published_payslip(actor.employee_id, payslip_id)
        if payslip is None:
            raise NotFoundError("Published payslip not found.")
        return _to_payslip_out(payslip)

    async def get_my_payslip_pdf(
        self, actor: AuthenticatedEmployeeContext, payslip_id: uuid.UUID
    ) -> tuple[bytes, str]:
        payslip = await self._repo.get_my_published_payslip(actor.employee_id, payslip_id)
        if payslip is None:
            raise NotFoundError("Published payslip not found.")
        pdf_bytes = render_payslip_pdf(
            employee_name=payslip.employee.full_name,
            employee_code=payslip.employee.employee_code,
            month_label=payslip.month_label,
            gross_amount=payslip.gross_amount,
            deductions_amount=payslip.deductions_amount,
            net_amount=payslip.net_amount,
            status=payslip.status,
            published_at=payslip.published_at,
        )
        safe_month = "".join(c if c.isalnum() else "-" for c in payslip.month_label).strip("-")
        filename = f"YUVEXA-Payslip-{safe_month}-{payslip.employee.employee_code}.pdf"
        return pdf_bytes, filename
