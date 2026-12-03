"""groups.is_test — test guruhlar CRM ro'yxatlarida ko'rinmasin.

Belgilanadi:
  * nomi "TEST" bilan boshlanadigan guruhlar;
  * faol a'zolari bor va ularning hammasi test talaba (students.is_test) bo'lgan guruhlar.

Revision ID: 20261203d_group_is_test
Revises: 20261203c_student_is_test
"""
from alembic import op
import sqlalchemy as sa

revision = '20261203d_group_is_test'
down_revision = '20261203c_student_is_test'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("groups")}
    if "is_test" not in cols:
        op.add_column("groups", sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.create_index("ix_groups_is_test", "groups", ["is_test"])
    op.execute(
        "UPDATE groups SET is_test = true "
        "WHERE upper(name) LIKE 'TEST %' OR upper(name) LIKE 'TEST—%' "
        "OR (EXISTS (SELECT 1 FROM group_students gs WHERE gs.group_id = groups.id AND gs.left_at IS NULL) "
        "    AND NOT EXISTS (SELECT 1 FROM group_students gs JOIN students s ON s.id = gs.student_id "
        "                    WHERE gs.group_id = groups.id AND gs.left_at IS NULL AND NOT s.is_test))"
    )


def downgrade():
    op.drop_index("ix_groups_is_test", table_name="groups")
    op.drop_column("groups", "is_test")
