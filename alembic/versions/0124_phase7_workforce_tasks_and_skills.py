"""Phase 7 Wave 3 tables: Persistent Workforce Tasks (My Day) & HR Skill Assessments.

Revision ID: 0124_phase7_workforce_tasks_and_skills
Revises: 0123_phase5b_whitelabel_receipts_document_vault

Additive only. Both tenant-scoped tables get forced PostgreSQL RLS,
GRANT to avenqo_app, and restrictive platform_business_deny policies.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0124_phase7_workforce_tasks_and_skills"
down_revision = "0123_phase5b_whitelabel_receipts_document_vault"
branch_labels = depends_on = None

TABLES = (
    "workforce_tasks",
    "hr_skill_assessments",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("workforce_tasks"):
        op.create_table(
            "workforce_tasks",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("assignee_user_id", sa.Uuid(), nullable=False),
            sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(220), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("scheduled_date", sa.String(10), nullable=False),
            sa.Column("start_time", sa.String(5), nullable=True),
            sa.Column("end_time", sa.String(5), nullable=True),
            sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("priority", sa.String(16), nullable=False, server_default="medium"),
            sa.Column("status", sa.String(24), nullable=False, server_default="todo"),
            sa.Column("blocker_reason", sa.Text(), nullable=True),
            sa.Column("checklist_json", sa.JSON(), nullable=False),
            sa.Column("linked_document_ids", sa.JSON(), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["assignee_user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        )
        op.create_index("ix_workforce_tasks_company_id", "workforce_tasks", ["company_id"])
        op.create_index("ix_workforce_tasks_assignee_user_id", "workforce_tasks", ["assignee_user_id"])
        op.create_index("ix_workforce_tasks_scheduled_date", "workforce_tasks", ["scheduled_date"])

    if not inspector.has_table("hr_skill_assessments"):
        op.create_table(
            "hr_skill_assessments",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("employee_id", sa.Uuid(), nullable=False),
            sa.Column("skill_key", sa.String(80), nullable=False),
            sa.Column("skill_label", sa.String(160), nullable=False),
            sa.Column("sector_code", sa.String(64), nullable=True),
            sa.Column("level", sa.String(24), nullable=False, server_default="not_evaluated"),
            sa.Column("verified_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("training_proof_ref", sa.String(255), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["employee_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint(
                "company_id",
                "employee_id",
                "skill_key",
                name="uq_hr_skill_assessments_company_emp_skill",
            ),
        )
        op.create_index("ix_hr_skill_assessments_company_id", "hr_skill_assessments", ["company_id"])
        op.create_index("ix_hr_skill_assessments_employee_id", "hr_skill_assessments", ["employee_id"])

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, TABLES)
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    for table in TABLES:
        if has_app_role:
            bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"))
        bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_business_deny ON {table}"))
        bind.execute(sa.text(
            f"CREATE POLICY platform_business_deny ON {table} AS RESTRICTIVE FOR ALL TO PUBLIC "
            "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
            "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
        ))


def downgrade() -> None:
    pass
