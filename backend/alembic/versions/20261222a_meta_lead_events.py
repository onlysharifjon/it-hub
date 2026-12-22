"""Store leadgen IDs durably before acknowledging a Meta webhook."""
from alembic import op
import sqlalchemy as sa

revision = "20261222a_meta_lead_events"
down_revision = "20261203b_merge_arena_branches"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "meta_lead_events",
        sa.Column("leadgen_id", sa.String(32), primary_key=True),
        sa.Column("page_id", sa.String(32), nullable=False),
        sa.Column("form_id", sa.String(32)),
        sa.Column("ad_id", sa.String(32)),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("next_attempt", sa.DateTime()),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(64)),
        sa.Column("processed_at", sa.DateTime()),
        sa.Column("capture_id", sa.Integer(), sa.ForeignKey("facebook_leads.id", ondelete="SET NULL")),
    )
    op.create_index("ix_meta_lead_events_next_attempt", "meta_lead_events", ["next_attempt"])


def downgrade():
    op.drop_table("meta_lead_events")
