"""Filiallar (branches): `branches` jadvali + filialga bog'liq jadvallarda `branch_id`.

Mavjud barcha yozuvlar "Asosiy filial"ga biriktiriladi. Admin rolidagi xodimlar
global qoladi (users.branch_id = NULL — barcha filiallarni ko'radi), qolgan
xodimlar asosiy filialga biriktiriladi. finance_accounts.code endi filial
ichida unique (har filialning o'z "Asosiy kassa"si va "Onlayn" hisobi bo'ladi).

Revision ID: 20261201a_branches
Revises: 20261103a_group_learning
"""
from alembic import op
import sqlalchemy as sa

revision = '20261201a_branches'
down_revision = '20261103a_group_learning'
branch_labels = None
depends_on = None

SCOPED = [
    "students", "groups", "payments", "expenses", "leads",
    "computers", "computer_rentals", "finance_accounts", "finance_transactions",
]


def upgrade():
    op.create_table(
        "branches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("city", sa.String(120), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_branches_id", "branches", ["id"])
    op.execute("INSERT INTO branches (name, is_default, is_active) VALUES ('Asosiy filial', true, true)")

    op.add_column("users", sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True))
    op.create_index("ix_users_branch_id", "users", ["branch_id"])
    op.execute(
        "UPDATE users SET branch_id = (SELECT id FROM branches WHERE is_default) WHERE role <> 'admin'"
    )

    # Filialni bilmaydigan kod (Space API relizlari, eski versiyaga rollback)
    # yozganda ham yozuv asosiy filialga tushsin — DB darajasidagi default.
    op.execute(
        "CREATE OR REPLACE FUNCTION default_branch_id() RETURNS integer LANGUAGE sql STABLE AS "
        "$$ SELECT id FROM branches ORDER BY is_default DESC, id LIMIT 1 $$"
    )

    for t in SCOPED:
        op.add_column(t, sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True))
        op.execute(f"UPDATE {t} SET branch_id = (SELECT id FROM branches WHERE is_default)")
        op.alter_column(t, "branch_id", nullable=False, server_default=sa.text("default_branch_id()"))
        op.create_index(f"ix_{t}_branch_id", t, ["branch_id"])

    op.drop_constraint("finance_accounts_code_key", "finance_accounts", type_="unique")
    op.create_unique_constraint("uq_finance_account_branch_code", "finance_accounts", ["branch_id", "code"])


def downgrade():
    op.drop_constraint("uq_finance_account_branch_code", "finance_accounts", type_="unique")
    op.create_unique_constraint("finance_accounts_code_key", "finance_accounts", ["code"])
    for t in SCOPED + ["users"]:
        op.drop_index(f"ix_{t}_branch_id", table_name=t)
        op.drop_column(t, "branch_id")
    op.execute("DROP FUNCTION IF EXISTS default_branch_id()")
    op.drop_index("ix_branches_id", table_name="branches")
    op.drop_table("branches")
