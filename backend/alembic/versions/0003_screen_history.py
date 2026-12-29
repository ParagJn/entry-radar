"""screener history: screen_runs, screen_run_payloads

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "screen_runs",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("universe_label", sa.String(80), nullable=False),
        sa.Column("matched", sa.Integer(), nullable=False),
        sa.Column("screened", sa.Integer(), nullable=False),
        sa.Column("requested", sa.Integer(), nullable=False),
        sa.Column("n_symbols", sa.Integer(), nullable=False),
        sa.Column("prices_used", sa.Boolean(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('ai', 'manual')", name=op.f("ck_screen_runs_source")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screen_runs")),
    )
    op.create_index("ix_screen_runs_owner_created", "screen_runs", ["owner_id", "created_at"])
    op.create_table(
        "screen_run_payloads",
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("response", JSONType, nullable=False),
        sa.Column("tv_symbols", JSONType, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["screen_runs.id"], name=op.f("fk_screen_run_payloads_run_id_screen_runs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("run_id", name=op.f("pk_screen_run_payloads")),
    )


def downgrade() -> None:
    op.drop_table("screen_run_payloads")
    op.drop_index("ix_screen_runs_owner_created", table_name="screen_runs")
    op.drop_table("screen_runs")
