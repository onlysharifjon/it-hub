"""audit_logs va call_activities'ga branch_id — filiallar bir-birining audit va
qo'ng'iroq tarixini ko'rmasin.

Mavjud yozuvlar asosiy filialga biriktiriladi; umumiy obyektlar auditi
(tarif, dars, bayram, ilova sozlamalari ...) NULL — filial ma'lumoti emas, hamma filialda ko'rinadi.

Revision ID: 20261201b_branch_audit_activity
Revises: 20261201a_branches
"""
from alembic import op
import sqlalchemy as sa

revision = '20261201b_branch_audit_activity'
down_revision = '20261201a_branches'
branch_labels = None
depends_on = None

GLOBAL_AUDIT_TYPES = (
    "tariff", "holiday", "lesson", "parent_release_config", "event", "branch", "course",
    "lead_stage", "lead_source", "discipline_code", "expense_category", "finance_setting",
)


def upgrade():
    op.add_column("audit_logs", sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True))
    types = ", ".join(f"'{t}'" for t in GLOBAL_AUDIT_TYPES)
    op.execute(f"UPDATE audit_logs SET branch_id = default_branch_id() WHERE entity_type NOT IN ({types})")
    op.create_index("ix_audit_logs_branch_id", "audit_logs", ["branch_id"])

    op.add_column("call_activities", sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True))
    op.execute("UPDATE call_activities SET branch_id = default_branch_id()")
    op.alter_column("call_activities", "branch_id", nullable=False, server_default=sa.text("default_branch_id()"))
    op.create_index("ix_call_activities_branch_id", "call_activities", ["branch_id"])


def downgrade():
    op.drop_index("ix_call_activities_branch_id", table_name="call_activities")
    op.drop_column("call_activities", "branch_id")
    op.drop_index("ix_audit_logs_branch_id", table_name="audit_logs")
    op.drop_column("audit_logs", "branch_id")
