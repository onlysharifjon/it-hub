"""Space kirishini ommaviy o'chirish: minar_accounts.bulk_suspended + minar_space_locks.

Revision ID: 20261207a_space_lock
Revises: 20261203d_group_is_test
"""
from alembic import op
import sqlalchemy as sa

revision = '20261207a_space_lock'
down_revision = '20261203d_group_is_test'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("minar_accounts")}
    if "bulk_suspended" not in cols:
        op.add_column("minar_accounts", sa.Column("bulk_suspended", sa.Boolean(), nullable=False,
                                                  server_default=sa.false()))
    if "minar_space_locks" not in insp.get_table_names():
        op.create_table(
            "minar_space_locks",
            sa.Column("scope", sa.String(40), primary_key=True),
            sa.Column("group_id", sa.Integer(), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=True),
            sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_minar_space_locks_group_id", "minar_space_locks", ["group_id"])


def downgrade():
    op.drop_index("ix_minar_space_locks_group_id", table_name="minar_space_locks")
    op.drop_table("minar_space_locks")
    op.drop_column("minar_accounts", "bulk_suspended")
