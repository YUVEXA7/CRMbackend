import uuid
from decimal import Decimal

from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.integrations.workflow_email import WorkflowEmailNotifierProtocol
from app.models.advanced import (
    PerformanceCycle,
    PerformanceGoal,
    PerformanceReview,
    PerformanceReviewHistory,
)
from app.modules.authorization.permissions import RoleCode
from app.modules.authorization.policies import AuthenticatedEmployeeContext
from app.modules.performance.repository import PerformanceRepository
from app.modules.performance.schemas import (
    CycleCreateIn,
    CycleOut,
    GoalCreateIn,
    GoalOut,
    GoalProgressIn,
    ReviewCompleteIn,
    ReviewCreateIn,
    ReviewOut,
    ReviewSelfDraftIn,
    ReviewSubmitIn,
)


def _to_cycle(c: PerformanceCycle) -> CycleOut:
    return CycleOut(
        id=c.id,
        name=c.name,
        period_label=c.period_label,
        start_date=c.start_date,
        end_date=c.end_date,
        status=c.status,
    )


def _to_goal(g: PerformanceGoal) -> GoalOut:
    return GoalOut(
        id=g.id,
        owner_employee_id=g.owner_employee_id,
        title=g.title,
        description=g.description,
        category=g.category,
        metric=g.metric,
        start_date=g.start_date,
        target_date=g.target_date,
        priority=g.priority,
        status=g.status,
        progress=float(g.progress),
        notes=list(g.notes),
    )


def _to_review(r: PerformanceReview) -> ReviewOut:
    return ReviewOut(
        id=r.id,
        cycle_id=r.cycle_id,
        cycle_name=r.cycle.name,
        employee_id=r.employee_id,
        employee_name=r.employee.full_name,
        reviewer_manager_id=r.reviewer_manager_id,
        stage=r.stage,
        self_summary=r.self_summary,
        strengths=r.strengths,
        challenges=r.challenges,
        improvements=r.improvements,
        self_rating=r.self_rating,
        is_draft=r.is_draft,
        returned_for_changes=r.returned_for_changes,
        manager_feedback=r.manager_feedback,
        hr_comment=r.hr_comment,
        created_at=r.created_at,
    )


class PerformanceService:
    def __init__(
        self,
        repo: PerformanceRepository,
        *,
        email_notifier: WorkflowEmailNotifierProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._email_notifier = email_notifier

    async def list_cycles(self) -> list[CycleOut]:
        return [_to_cycle(c) for c in await self._repo.list_cycles()]

    async def create_cycle(self, payload: CycleCreateIn) -> CycleOut:
        if payload.end_date < payload.start_date:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="Cycle end_date cannot precede start_date.",
                status_code=422,
            )
        cycle = await self._repo.create_cycle(
            PerformanceCycle(
                name=payload.name.strip(),
                period_label=payload.period_label.strip(),
                start_date=payload.start_date,
                end_date=payload.end_date,
                status="Active",
            )
        )
        return _to_cycle(cycle)

    async def list_goals(self, actor: AuthenticatedEmployeeContext) -> list[GoalOut]:
        owner_filter = (
            None
            if actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
            else actor.employee_id
        )
        return [_to_goal(g) for g in await self._repo.list_goals(owner_filter)]

    async def create_goal(
        self, actor: AuthenticatedEmployeeContext, payload: GoalCreateIn
    ) -> GoalOut:
        if payload.target_date < payload.start_date:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="Goal target_date cannot precede start_date.",
                status_code=422,
            )
        target_owner = payload.owner_employee_id or actor.employee_id
        if target_owner != actor.employee_id:
            if actor.role_code == RoleCode.EMPLOYEE:
                raise ForbiddenError("Employees can only create personal goals.")
            target_emp = await self._repo.get_employee(target_owner)
            if target_emp is None or target_emp.status != "Active":
                raise AppError(
                    code="INVALID_GOAL_OWNER",
                    message="Goal assignee must be an active employee.",
                    status_code=422,
                )
            if (
                actor.role_code == RoleCode.MANAGER
                and target_emp.reporting_manager_id != actor.employee_id
            ):
                raise ForbiddenError("Managers can only assign goals to their direct reports.")
        goal = await self._repo.create_goal(
            PerformanceGoal(
                owner_employee_id=target_owner,
                title=payload.title.strip(),
                description=payload.description.strip(),
                category=payload.category.strip(),
                metric=payload.metric.strip(),
                start_date=payload.start_date,
                target_date=payload.target_date,
                priority=payload.priority,
                status="In Progress",
                progress=Decimal("0"),
                notes=[],
            )
        )
        return _to_goal(goal)

    async def update_goal_progress(
        self,
        actor: AuthenticatedEmployeeContext,
        goal_id: uuid.UUID,
        payload: GoalProgressIn,
    ) -> GoalOut:
        goal = await self._repo.get_goal(goal_id)
        if goal is None:
            raise NotFoundError("Goal not found.")
        if goal.owner_employee_id != actor.employee_id and actor.role_code not in (
            RoleCode.HR_ADMIN,
            RoleCode.SUPER_ADMIN,
        ):
            raise ForbiddenError("Not authorized to update this goal.")
        goal.progress = Decimal(str(round(payload.progress, 3)))
        goal.status = "Completed" if payload.progress >= 1.0 else "In Progress"
        if payload.note.strip():
            goal.notes = [payload.note.strip(), *list(goal.notes)]
        await self._repo.flush()
        return _to_goal(goal)

    async def create_review(
        self, actor: AuthenticatedEmployeeContext, payload: ReviewCreateIn
    ) -> ReviewOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can initiate performance reviews.")
        if payload.employee_id == payload.reviewer_manager_id:
            raise ConflictError("An employee cannot be assigned as their own reviewer.")
        cycle = await self._repo.get_cycle(payload.cycle_id)
        if cycle is None:
            raise NotFoundError("Performance cycle not found.")
        emp = await self._repo.get_employee(payload.employee_id)
        mgr = await self._repo.get_employee(payload.reviewer_manager_id)
        if emp is None or emp.status != "Active" or mgr is None or mgr.status != "Active":
            raise AppError(
                code="INVALID_PARTICIPANTS",
                message="Employee and reviewer manager must be active employees.",
                status_code=422,
            )
        if await self._repo.get_review_by_cycle_emp(cycle.id, emp.id) is not None:
            raise ConflictError("A review already exists for this employee in this cycle.")

        rev = await self._repo.create_review(
            PerformanceReview(
                cycle_id=cycle.id,
                employee_id=emp.id,
                reviewer_manager_id=mgr.id,
                stage="PendingSelfReview",
            )
        )
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=emp.id,
                category="performance",
                subject=f"Appraisal Cycle Opened: {cycle.name}",
                heading="Self-Review Assigned",
                badge_label="PendingSelfReview",
                summary=f"HR ({actor.full_name}) opened your appraisal review for {cycle.name}.",
                details=[
                    ("Cycle", cycle.name),
                    ("Reviewer", mgr.full_name),
                ],
            )
        return _to_review(rev)

    async def list_reviews(
        self,
        actor: AuthenticatedEmployeeContext,
        *,
        only_mine: bool,
        page: int,
        page_size: int,
    ) -> tuple[list[ReviewOut], int]:
        emp_filter: uuid.UUID | None = None
        mgr_filter: uuid.UUID | None = None
        if only_mine or actor.role_code == RoleCode.EMPLOYEE:
            emp_filter = actor.employee_id
        elif actor.role_code == RoleCode.MANAGER:
            mgr_filter = actor.employee_id
        items, total = await self._repo.list_reviews(
            employee_id=emp_filter,
            reviewer_manager_id=mgr_filter,
            page=page,
            page_size=page_size,
        )
        return [_to_review(r) for r in items], total

    async def get_review(
        self, actor: AuthenticatedEmployeeContext, review_id: uuid.UUID
    ) -> ReviewOut:
        rev = await self._repo.get_review(review_id)
        if rev is None:
            raise NotFoundError("Performance review not found.")
        is_admin = actor.role_code in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN)
        is_owner = rev.employee_id == actor.employee_id
        is_reviewer = rev.reviewer_manager_id == actor.employee_id
        if not (is_admin or is_owner or is_reviewer):
            raise ForbiddenError("Not authorized to view this performance review.")
        return _to_review(rev)

    async def save_self_draft(
        self,
        actor: AuthenticatedEmployeeContext,
        review_id: uuid.UUID,
        payload: ReviewSelfDraftIn,
    ) -> ReviewOut:
        rev = await self._repo.get_review(review_id)
        if rev is None:
            raise NotFoundError("Performance review not found.")
        if rev.employee_id != actor.employee_id:
            raise ForbiddenError("Only the review owner can edit self-assessment.")
        if rev.stage != "PendingSelfReview":
            raise ConflictError("Self-assessment can only be edited in PendingSelfReview stage.")

        rev.self_summary = payload.self_summary
        rev.strengths = payload.strengths
        rev.challenges = payload.challenges
        rev.improvements = payload.improvements
        rev.self_rating = payload.self_rating
        rev.is_draft = True
        await self._repo.flush()
        return _to_review(rev)

    async def submit_stage(
        self,
        actor: AuthenticatedEmployeeContext,
        review_id: uuid.UUID,
        payload: ReviewSubmitIn,
    ) -> ReviewOut:
        rev = await self._repo.get_review(review_id)
        if rev is None:
            raise NotFoundError("Performance review not found.")

        if rev.stage == "PendingSelfReview":
            if rev.employee_id != actor.employee_id:
                raise ForbiddenError("Only the review owner can submit self-assessment.")
            if payload.action == "return":
                raise ConflictError("Cannot return a review in PendingSelfReview stage.")
            summary = (payload.self_summary or rev.self_summary).strip()
            rating = payload.self_rating or rev.self_rating
            if not summary or rating is None:
                raise AppError(
                    code="INCOMPLETE_SELF_REVIEW",
                    message="Self-summary and rating (1-5) are required.",
                    status_code=422,
                )
            rev.self_summary = summary
            if payload.strengths is not None:
                rev.strengths = payload.strengths
            if payload.challenges is not None:
                rev.challenges = payload.challenges
            if payload.improvements is not None:
                rev.improvements = payload.improvements
            rev.self_rating = rating
            rev.is_draft = False
            rev.returned_for_changes = False
            rev.stage = "PendingManagerReview"
            await self._repo.add_history(
                PerformanceReviewHistory(
                    review_id=rev.id,
                    actor_employee_id=actor.employee_id,
                    from_stage="PendingSelfReview",
                    to_stage="PendingManagerReview",
                    comment="Self-review submitted",
                )
            )
            await self._repo.flush()
            if self._email_notifier is not None:
                await self._email_notifier.notify_employee(
                    employee_id=rev.reviewer_manager_id,
                    category="performance",
                    subject=f"Appraisal Review Ready: {rev.employee.full_name}",
                    heading="Self-Review Submitted",
                    badge_label="Pending Manager Review",
                    summary=(
                        f"{rev.employee.full_name} submitted self-assessment for "
                        f"{rev.cycle.name}."
                    ),
                    details=[("Cycle", rev.cycle.name), ("Employee", rev.employee.full_name)],
                )
            return _to_review(rev)

        if rev.stage == "PendingManagerReview":
            if rev.reviewer_manager_id != actor.employee_id:
                raise ForbiddenError("Only the assigned reviewer manager can review this stage.")
            feedback = (payload.manager_feedback or "").strip()
            if not feedback:
                raise AppError(
                    code="FEEDBACK_REQUIRED",
                    message="Manager feedback is required.",
                    status_code=422,
                )
            rev.manager_feedback = feedback
            if payload.action == "return":
                rev.stage = "PendingSelfReview"
                rev.returned_for_changes = True
                to_stage = "PendingSelfReview"
            else:
                rev.stage = "PendingHr"
                to_stage = "PendingHr"
            await self._repo.add_history(
                PerformanceReviewHistory(
                    review_id=rev.id,
                    actor_employee_id=actor.employee_id,
                    from_stage="PendingManagerReview",
                    to_stage=to_stage,
                    comment=feedback,
                )
            )
            await self._repo.flush()
            if self._email_notifier is not None:
                returned = payload.action == "return"
                await self._email_notifier.notify_employee(
                    employee_id=rev.employee_id,
                    category="performance",
                    subject=(
                        f"Appraisal Returned for Updates: {rev.cycle.name}"
                        if returned
                        else f"Manager Reviewed Appraisal: {rev.cycle.name}"
                    ),
                    heading=(
                        "Appraisal Returned for Changes"
                        if returned
                        else "Appraisal Forwarded to HR"
                    ),
                    badge_label=to_stage,
                    summary=(
                        f"{actor.full_name} returned your self-review with feedback."
                        if returned
                        else f"{actor.full_name} reviewed your appraisal and forwarded it to HR."
                    ),
                    details=[("Cycle", rev.cycle.name), ("Feedback", feedback)],
                )
            return _to_review(rev)

        raise ConflictError("Review cannot be submitted in its current stage.")

    async def complete_hr_review(
        self,
        actor: AuthenticatedEmployeeContext,
        review_id: uuid.UUID,
        payload: ReviewCompleteIn,
    ) -> ReviewOut:
        if actor.role_code not in (RoleCode.HR_ADMIN, RoleCode.SUPER_ADMIN):
            raise ForbiddenError("Only HR Admin or Super Admin can complete performance reviews.")
        rev = await self._repo.get_review(review_id)
        if rev is None:
            raise NotFoundError("Performance review not found.")
        if rev.stage != "PendingHr":
            raise ConflictError("Performance review must be in PendingHr stage before completion.")
        rev.stage = "Completed"
        rev.hr_comment = payload.hr_comment
        await self._repo.add_history(
            PerformanceReviewHistory(
                review_id=rev.id,
                actor_employee_id=actor.employee_id,
                from_stage="PendingHr",
                to_stage="Completed",
                comment=payload.hr_comment,
            )
        )
        await self._repo.flush()
        if self._email_notifier is not None:
            await self._email_notifier.notify_employee(
                employee_id=rev.employee_id,
                category="performance",
                subject=f"Appraisal Completed: {rev.cycle.name}",
                heading="Performance Review Completed",
                badge_label="Completed",
                summary=f"HR ({actor.full_name}) finalized your performance review.",
                details=[("Cycle", rev.cycle.name), ("HR Comment", payload.hr_comment)],
            )
        return _to_review(rev)
