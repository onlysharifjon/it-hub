"""students.is_test — test talabalar moliya va hisobotlarga ta'sir qilmasin.

Test talaba (App Review akkaunti, Minar Space test akkauntlari ...) haqiqiy o'quvchi
emas: qarzdorlar ro'yxati, daromad, kassa, oylik va statistikaga kirmaydi.

Mavjud test talabalar belgilanadi:
  * Minar Space'da `minar_accounts.is_test` akkaunti bor talabalar;
  * ismi "TEST" bilan boshlanadigan talabalar (masalan "TEST — App Review Farzand").

Revision ID: 20261203c_student_is_test
Revises: 20261201b_branch_audit_activity
"""
from alembic import op
import sqlalchemy as sa

revision = '20261203c_student_is_test'
down_revision = '20261201b_branch_audit_activity'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("students")}
    if "is_test" not in cols:
        op.add_column("students", sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.create_index("ix_students_is_test", "students", ["is_test"])
    op.execute(
        "UPDATE students SET is_test = true "
        "WHERE id IN (SELECT student_id FROM minar_accounts WHERE is_test) "
        "OR upper(full_name) LIKE 'TEST %' OR upper(full_name) LIKE 'TEST—%'"
    )


def downgrade():
    op.drop_index("ix_students_is_test", table_name="students")
    op.drop_column("students", "is_test")
