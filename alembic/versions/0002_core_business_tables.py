"""Core business tables for Phase 6.4 (Employees audit, Attendance, Leave, Projects, Tasks).

Revision ID: 0002_core_business_tables
Revises: 0001_identity_rbac_baseline
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_core_business_tables"
down_revision: str | Sequence[str] | None = "0001_identity_rbac_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_audit_logs_actor_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index("ix_audit_logs_actor", "audit_logs", ["actor_employee_id"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"])

    op.create_table(
        "attendance_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attendance_date", sa.Date(), nullable=False),
        sa.Column("office_location", sa.String(length=120), nullable=False),
        sa.Column("check_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("check_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_attendance_records_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_records")),
        sa.UniqueConstraint("employee_id", "attendance_date", name="uq_att_employee_date"),
    )
    op.create_index("ix_att_date_status", "attendance_records", ["attendance_date", "status"])
    op.create_index("ix_att_employee_date", "attendance_records", ["employee_id", "attendance_date"])

    op.create_table(
        "attendance_adjustment_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attendance_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attendance_date", sa.Date(), nullable=False),
        sa.Column("original_summary", sa.String(length=150), nullable=False),
        sa.Column("requested_check_in", sa.Time(), nullable=False),
        sa.Column("requested_check_out", sa.Time(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("supporting_note", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reviewed_by_employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["attendance_record_id"], ["attendance_records.id"], name=op.f("fk_attendance_adjustment_requests_attendance_record_id_attendance_records")),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_attendance_adjustment_requests_employee_id_employees")),
        sa.ForeignKeyConstraint(["reviewed_by_employee_id"], ["employees.id"], name=op.f("fk_attendance_adjustment_requests_reviewed_by_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_adjustment_requests")),
    )
    op.create_index("ix_att_adj_status", "attendance_adjustment_requests", ["status", "created_at"])

    op.create_table(
        "attendance_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attendance_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("adjustment_request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("previous_state", postgresql.JSONB(), nullable=True),
        sa.Column("new_state", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_attendance_audit_logs_actor_employee_id_employees")),
        sa.ForeignKeyConstraint(["adjustment_request_id"], ["attendance_adjustment_requests.id"], name=op.f("fk_attendance_audit_logs_adjustment_request_id_attendance_adjustment_requests")),
        sa.ForeignKeyConstraint(["attendance_record_id"], ["attendance_records.id"], name=op.f("fk_attendance_audit_logs_attendance_record_id_attendance_records")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_audit_logs")),
    )

    op.create_table(
        "organization_holidays",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("holiday_type", sa.String(length=64), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organization_holidays")),
        sa.UniqueConstraint("holiday_date", name=op.f("uq_organization_holidays_holiday_date")),
    )

    op.create_table(
        "leave_types",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("default_annual_quota", sa.Integer(), nullable=False),
        sa.Column("requires_balance", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_types")),
        sa.UniqueConstraint("code", name=op.f("uq_leave_types_code")),
        sa.UniqueConstraint("name", name=op.f("uq_leave_types_name")),
    )

    op.create_table(
        "leave_balances",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("leave_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("total_days", sa.Numeric(precision=5, scale=1), nullable=False),
        sa.Column("used_days", sa.Numeric(precision=5, scale=1), nullable=False),
        sa.Column("pending_days", sa.Numeric(precision=5, scale=1), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_leave_balances_employee_id_employees")),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], name=op.f("fk_leave_balances_leave_type_id_leave_types")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_balances")),
        sa.UniqueConstraint("employee_id", "leave_type_id", "year", name="uq_leave_balance_emp_year"),
    )

    op.create_table(
        "leave_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_code", sa.String(length=32), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("leave_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("days_count", sa.Numeric(precision=5, scale=1), nullable=False),
        sa.Column("day_portion", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("manager_note", sa.Text(), nullable=True),
        sa.Column("hr_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name=op.f("ck_leave_requests_leave_dates_valid")),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_leave_requests_employee_id_employees")),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], name=op.f("fk_leave_requests_leave_type_id_leave_types")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_requests")),
        sa.UniqueConstraint("request_code", name=op.f("uq_leave_requests_request_code")),
    )
    op.create_index("ix_leave_emp_dates", "leave_requests", ["employee_id", "start_date", "end_date"])
    op.create_index("ix_leave_stage", "leave_requests", ["stage"])

    op.create_table(
        "leave_approval_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("leave_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_order", sa.SmallInteger(), nullable=False),
        sa.Column("step_role", sa.String(length=24), nullable=False),
        sa.Column("assigned_approver_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["assigned_approver_id"], ["employees.id"], name=op.f("fk_leave_approval_steps_assigned_approver_id_employees")),
        sa.ForeignKeyConstraint(["leave_request_id"], ["leave_requests.id"], name=op.f("fk_leave_approval_steps_leave_request_id_leave_requests"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_approval_steps")),
    )

    op.create_table(
        "leave_approval_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("leave_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_stage", sa.String(length=32), nullable=False),
        sa.Column("to_stage", sa.String(length=32), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_leave_approval_history_actor_employee_id_employees")),
        sa.ForeignKeyConstraint(["leave_request_id"], ["leave_requests.id"], name=op.f("fk_leave_approval_history_leave_request_id_leave_requests"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_approval_history")),
    )

    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("progress", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name=op.f("ck_projects_project_dates_valid")),
        sa.ForeignKeyConstraint(["owner_employee_id"], ["employees.id"], name=op.f("fk_projects_owner_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index("ix_projects_owner", "projects", ["owner_employee_id"])
    op.create_index("ix_projects_status", "projects", ["status"])

    op.create_table(
        "project_members",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_project_members_employee_id_employees"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_project_members_project_id_projects"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", "employee_id", name=op.f("pk_project_members")),
    )

    op.create_table(
        "tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_code", sa.String(length=32), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("assigned_by_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("primary_assignee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("progress", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["assigned_by_employee_id"], ["employees.id"], name=op.f("fk_tasks_assigned_by_employee_id_employees")),
        sa.ForeignKeyConstraint(["primary_assignee_id"], ["employees.id"], name=op.f("fk_tasks_primary_assignee_id_employees")),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_tasks_project_id_projects"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("task_code", name=op.f("uq_tasks_task_code")),
    )
    op.create_index("ix_tasks_assignee_status", "tasks", ["primary_assignee_id", "status"])
    op.create_index("ix_tasks_project", "tasks", ["project_id"])

    op.create_table(
        "task_comments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["author_employee_id"], ["employees.id"], name=op.f("fk_task_comments_author_employee_id_employees")),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], name=op.f("fk_task_comments_task_id_tasks"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task_comments")),
    )

    op.create_table(
        "task_activity",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_task_activity_actor_employee_id_employees")),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], name=op.f("fk_task_activity_task_id_tasks"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task_activity")),
    )


def downgrade() -> None:
    op.drop_table("task_activity")
    op.drop_table("task_comments")
    op.drop_index("ix_tasks_project", table_name="tasks")
    op.drop_index("ix_tasks_assignee_status", table_name="tasks")
    op.drop_table("tasks")
    op.drop_table("project_members")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_index("ix_projects_owner", table_name="projects")
    op.drop_table("projects")
    op.drop_table("leave_approval_history")
    op.drop_table("leave_approval_steps")
    op.drop_index("ix_leave_stage", table_name="leave_requests")
    op.drop_index("ix_leave_emp_dates", table_name="leave_requests")
    op.drop_table("leave_requests")
    op.drop_table("leave_balances")
    op.drop_table("leave_types")
    op.drop_table("organization_holidays")
    op.drop_table("attendance_audit_logs")
    op.drop_index("ix_att_adj_status", table_name="attendance_adjustment_requests")
    op.drop_table("attendance_adjustment_requests")
    op.drop_index("ix_att_employee_date", table_name="attendance_records")
    op.drop_index("ix_att_date_status", table_name="attendance_records")
    op.drop_table("attendance_records")
    op.drop_index("ix_audit_logs_entity", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor", table_name="audit_logs")
    op.drop_table("audit_logs")
