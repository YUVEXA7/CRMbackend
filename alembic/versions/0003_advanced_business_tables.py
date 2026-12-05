"""Advanced business tables (Payroll, Documents, Announcements, Notifications, Performance).

Revision ID: 0003_advanced_business_tables
Revises: 0002_core_business_tables
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_advanced_business_tables"
down_revision: str | Sequence[str] | None = "0002_core_business_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payroll_periods",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_label", sa.String(length=64), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payroll_periods")),
        sa.UniqueConstraint("period_label", name=op.f("uq_payroll_periods_period_label")),
    )

    op.create_table(
        "payroll_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payroll_period_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_count", sa.Integer(), nullable=False),
        sa.Column("gross_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("deductions_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("total_outlay", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_by_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewed_by_employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_by_employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "approved_by_employee_id IS NULL OR approved_by_employee_id <> created_by_employee_id",
            name=op.f("ck_payroll_runs_dual_control_approver_not_creator"),
        ),
        sa.ForeignKeyConstraint(["approved_by_employee_id"], ["employees.id"], name=op.f("fk_payroll_runs_approved_by_employee_id_employees")),
        sa.ForeignKeyConstraint(["created_by_employee_id"], ["employees.id"], name=op.f("fk_payroll_runs_created_by_employee_id_employees")),
        sa.ForeignKeyConstraint(["payroll_period_id"], ["payroll_periods.id"], name=op.f("fk_payroll_runs_payroll_period_id_payroll_periods")),
        sa.ForeignKeyConstraint(["reviewed_by_employee_id"], ["employees.id"], name=op.f("fk_payroll_runs_reviewed_by_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payroll_runs")),
        sa.UniqueConstraint("payroll_period_id", name=op.f("uq_payroll_runs_payroll_period_id")),
    )

    op.create_table(
        "payroll_run_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payroll_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("gross_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("deductions_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("net_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_payroll_run_items_employee_id_employees")),
        sa.ForeignKeyConstraint(["payroll_run_id"], ["payroll_runs.id"], name=op.f("fk_payroll_run_items_payroll_run_id_payroll_runs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payroll_run_items")),
        sa.UniqueConstraint("payroll_run_id", "employee_id", name="uq_payroll_item_run_emp"),
    )

    op.create_table(
        "payroll_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payroll_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=False),
        sa.Column("to_status", sa.String(length=24), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_payroll_approvals_actor_employee_id_employees")),
        sa.ForeignKeyConstraint(["payroll_run_id"], ["payroll_runs.id"], name=op.f("fk_payroll_approvals_payroll_run_id_payroll_runs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payroll_approvals")),
    )

    op.create_table(
        "payslips",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payroll_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("month_label", sa.String(length=64), nullable=False),
        sa.Column("gross_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("deductions_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("net_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_payslips_employee_id_employees")),
        sa.ForeignKeyConstraint(["payroll_run_id"], ["payroll_runs.id"], name=op.f("fk_payslips_payroll_run_id_payroll_runs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payslips")),
        sa.UniqueConstraint("payroll_run_id", "employee_id", name="uq_payslip_run_emp"),
    )
    op.create_index("ix_payslips_employee_status", "payslips", ["employee_id", "status"])

    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_bucket", sa.String(length=120), nullable=False),
        sa.Column("storage_object_path", sa.String(length=500), nullable=False),
        sa.Column("uploaded_by_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("access_level", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_employee_id"], ["employees.id"], name=op.f("fk_documents_owner_employee_id_employees")),
        sa.ForeignKeyConstraint(["uploaded_by_employee_id"], ["employees.id"], name=op.f("fk_documents_uploaded_by_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("storage_object_path", name=op.f("uq_documents_storage_object_path")),
    )
    op.create_index("ix_documents_owner_status", "documents", ["owner_employee_id", "status"])

    op.create_table(
        "announcements",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("audience", sa.String(length=64), nullable=False),
        sa.Column("author_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["author_employee_id"], ["employees.id"], name=op.f("fk_announcements_author_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_announcements")),
    )
    op.create_index("ix_announcements_status_pub", "announcements", ["status", "published_at"])

    op.create_table(
        "announcement_acknowledgements",
        sa.Column("announcement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["announcement_id"], ["announcements.id"], name=op.f("fk_announcement_acknowledgements_announcement_id_announcements"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_announcement_acknowledgements_employee_id_employees"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("announcement_id", "employee_id", name=op.f("pk_announcement_acknowledgements")),
    )

    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recipient_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("route_destination", sa.String(length=120), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["recipient_employee_id"], ["employees.id"], name=op.f("fk_notifications_recipient_employee_id_employees"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_notifications_idempotency_key")),
    )
    op.create_index("ix_notifications_recipient", "notifications", ["recipient_employee_id", "created_at"])

    op.create_table(
        "notification_preferences",
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attendance_alerts", sa.Boolean(), nullable=False),
        sa.Column("leave_updates", sa.Boolean(), nullable=False),
        sa.Column("task_updates", sa.Boolean(), nullable=False),
        sa.Column("payroll_notifications", sa.Boolean(), nullable=False),
        sa.Column("announcement_notifications", sa.Boolean(), nullable=False),
        sa.Column("performance_notifications", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_notification_preferences_employee_id_employees"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("employee_id", name=op.f("pk_notification_preferences")),
    )

    op.create_table(
        "performance_cycles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("period_label", sa.String(length=80), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_performance_cycles")),
    )

    op.create_table(
        "performance_goals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("metric", sa.String(length=120), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("progress", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("notes", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_employee_id"], ["employees.id"], name=op.f("fk_performance_goals_owner_employee_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_performance_goals")),
    )

    op.create_table(
        "performance_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cycle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_manager_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("self_summary", sa.Text(), nullable=False),
        sa.Column("strengths", sa.Text(), nullable=False),
        sa.Column("challenges", sa.Text(), nullable=False),
        sa.Column("improvements", sa.Text(), nullable=False),
        sa.Column("self_rating", sa.SmallInteger(), nullable=True),
        sa.Column("is_draft", sa.Boolean(), nullable=False),
        sa.Column("returned_for_changes", sa.Boolean(), nullable=False),
        sa.Column("manager_feedback", sa.Text(), nullable=False),
        sa.Column("hr_comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "self_rating IS NULL OR (self_rating >= 1 AND self_rating <= 5)",
            name=op.f("ck_performance_reviews_valid_self_rating_range"),
        ),
        sa.ForeignKeyConstraint(["cycle_id"], ["performance_cycles.id"], name=op.f("fk_performance_reviews_cycle_id_performance_cycles")),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_performance_reviews_employee_id_employees")),
        sa.ForeignKeyConstraint(["reviewer_manager_id"], ["employees.id"], name=op.f("fk_performance_reviews_reviewer_manager_id_employees")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_performance_reviews")),
        sa.UniqueConstraint("cycle_id", "employee_id", name="uq_perf_review_cycle_emp"),
    )

    op.create_table(
        "performance_review_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("review_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_stage", sa.String(length=32), nullable=False),
        sa.Column("to_stage", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_employee_id"], ["employees.id"], name=op.f("fk_performance_review_history_actor_employee_id_employees")),
        sa.ForeignKeyConstraint(["review_id"], ["performance_reviews.id"], name=op.f("fk_performance_review_history_review_id_performance_reviews"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_performance_review_history")),
    )


def downgrade() -> None:
    op.drop_table("performance_review_history")
    op.drop_table("performance_reviews")
    op.drop_table("performance_goals")
    op.drop_table("performance_cycles")
    op.drop_table("notification_preferences")
    op.drop_index("ix_notifications_recipient", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("announcement_acknowledgements")
    op.drop_index("ix_announcements_status_pub", table_name="announcements")
    op.drop_table("announcements")
    op.drop_index("ix_documents_owner_status", table_name="documents")
    op.drop_table("documents")
    op.drop_index("ix_payslips_employee_status", table_name="payslips")
    op.drop_table("payslips")
    op.drop_table("payroll_approvals")
    op.drop_table("payroll_run_items")
    op.drop_table("payroll_runs")
    op.drop_table("payroll_periods")
