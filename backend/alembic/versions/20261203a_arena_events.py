"""Durable Arena modes, private records and match review."""

import sqlalchemy as sa
from alembic import op

revision = "20261203a_arena_events"
down_revision = "20261103a_group_learning"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "minar_arena_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id", sa.Integer(), sa.ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("match_id", sa.String(96), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("outcome", sa.String(12), nullable=False),
        sa.Column("own_score", sa.Integer(), nullable=False),
        sa.Column("opponent_score", sa.Integer()),
        sa.Column("opponents", sa.Text(), nullable=False),
        sa.Column("mistakes", sa.Text(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("account_id", "mode", "match_id", name="uq_arena_history_player_round"),
    )
    op.create_index(
        "ix_arena_history_player_time", "minar_arena_history", ["account_id", "finished_at", "id"]
    )
    op.create_table(
        "minar_arena_records",
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("minar_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("best_ms", sa.Integer()),
        sa.Column("best_trace", sa.Text()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_table(
        "minar_arena_classrooms",
        sa.Column("code", sa.String(8), primary_key=True),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("content_id", sa.Integer(), sa.ForeignKey("minar_content.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("topic", sa.String(250), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.Column("questions", sa.Text(), nullable=False),
        sa.Column("seats", sa.Text(), nullable=False),
    )
    op.create_index("ix_minar_arena_classrooms_group_id", "minar_arena_classrooms", ["group_id"])
    op.create_table(
        "minar_arena_contests",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("code", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column(
            "host_id", sa.Integer(), sa.ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_minar_arena_contests_code", "minar_arena_contests", ["code"], unique=True)
    op.create_index("ix_minar_arena_contests_expires_at", "minar_arena_contests", ["expires_at"])
    op.create_table(
        "minar_arena_contest_seats",
        sa.Column(
            "contest_id",
            sa.String(32),
            sa.ForeignKey("minar_arena_contests.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("minar_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("seat", sa.Integer(), nullable=False),
        sa.UniqueConstraint("contest_id", "seat", name="uq_arena_contest_seat"),
    )
    op.create_index("ix_minar_arena_contest_seats_account_id", "minar_arena_contest_seats", ["account_id"])


def downgrade():
    for table in (
        "minar_arena_contest_seats",
        "minar_arena_contests",
        "minar_arena_classrooms",
        "minar_arena_records",
        "minar_arena_history",
    ):
        op.drop_table(table)
