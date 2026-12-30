"""signal ledger: signals

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-30
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "signals",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=True),
        sa.Column("rule_id", sa.String(8), nullable=False),
        sa.Column("rule_name", sa.String(40), nullable=False),
        sa.Column("signal_date", sa.Date(), nullable=False),
        sa.Column("ref_price", sa.Float(), nullable=False),
        sa.Column("stop", sa.Float(), nullable=True),
        sa.Column("targets", JSONType, nullable=False),
        sa.Column("ceiling", sa.Float(), nullable=True),
        sa.Column("bt_n", sa.Integer(), nullable=False),
        sa.Column("bt_win_rate", sa.Float(), nullable=True),
        sa.Column("bt_thin", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=True),
        sa.Column("entry_price", sa.Float(), nullable=True),
        sa.Column("exit_date", sa.Date(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("exit_reason", sa.String(8), nullable=True),
        sa.Column("ret_pct", sa.Float(), nullable=True),
        sa.Column("last_close", sa.Float(), nullable=True),
        sa.Column("last_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'open', 'closed')", name=op.f("ck_signals_status")),
        sa.CheckConstraint("ref_price > 0", name=op.f("ck_signals_ref_price_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signals")),
        sa.UniqueConstraint("owner_id", "symbol", "rule_id", "signal_date", name="uq_signals_owner_symbol_rule_date"),
    )
    op.create_index("ix_signals_owner_status", "signals", ["owner_id", "status"])
    op.create_index("ix_signals_owner_date", "signals", ["owner_id", "signal_date"])


def downgrade() -> None:
    op.drop_index("ix_signals_owner_date", table_name="signals")
    op.drop_index("ix_signals_owner_status", table_name="signals")
    op.drop_table("signals")
