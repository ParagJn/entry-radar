"""initial schema: analyses, analysis_payloads, watchlist_items, paper_trades

Revision ID: 0001
Revises:
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "analyses",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("range_start", sa.Date(), nullable=False),
        sa.Column("range_end", sa.Date(), nullable=False),
        sa.Column("n_days", sa.Integer(), nullable=False),
        sa.Column("last_close", sa.Float(), nullable=False),
        sa.Column("stance", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("risk_label", sa.String(16), nullable=False),
        sa.Column("has_delivery", sa.Boolean(), nullable=False),
        sa.Column("has_deals", sa.Boolean(), nullable=False),
        sa.Column("narrated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('yahoo', 'csv')", name=op.f("ck_analyses_source")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyses")),
    )
    op.create_index("ix_analyses_owner_created", "analyses", ["owner_id", "created_at"])
    op.create_index("ix_analyses_owner_symbol_created", "analyses", ["owner_id", "symbol", "created_at"])

    op.create_table(
        "analysis_payloads",
        sa.Column("analysis_id", sa.String(36), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("result", JSONType, nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["analyses.id"],
            name=op.f("fk_analysis_payloads_analysis_id_analyses"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("analysis_id", name=op.f("pk_analysis_payloads")),
    )

    op.create_table(
        "watchlist_items",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watchlist_items")),
        sa.UniqueConstraint("owner_id", "symbol", name="uq_watchlist_items_owner_symbol"),
    )

    op.create_table(
        "paper_trades",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("analysis_id", sa.String(36), nullable=True),
        sa.Column("rule_id", sa.String(16), nullable=True),
        sa.Column("setup", JSONType, nullable=True),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("stop_price", sa.Float(), nullable=True),
        sa.Column("target_price", sa.Float(), nullable=True),
        sa.Column("quantity", sa.Float(), nullable=True),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("exit_reason", sa.String(16), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f("ck_paper_trades_status")),
        sa.CheckConstraint(
            "exit_reason IS NULL OR exit_reason IN ('target', 'stop', 'trail', 'time', 'manual')",
            name=op.f("ck_paper_trades_exit_reason"),
        ),
        sa.CheckConstraint(
            "status = 'open' OR (exit_date IS NOT NULL AND exit_price IS NOT NULL AND exit_reason IS NOT NULL)",
            name=op.f("ck_paper_trades_closed_has_exit"),
        ),
        sa.CheckConstraint("entry_price > 0", name=op.f("ck_paper_trades_entry_price_positive")),
        sa.CheckConstraint("exit_price IS NULL OR exit_price > 0", name=op.f("ck_paper_trades_exit_price_positive")),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["analyses.id"],
            name=op.f("fk_paper_trades_analysis_id_analyses"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_paper_trades")),
    )
    op.create_index("ix_paper_trades_owner_status", "paper_trades", ["owner_id", "status"])
    op.create_index("ix_paper_trades_owner_symbol", "paper_trades", ["owner_id", "symbol"])


def downgrade() -> None:
    op.drop_table("paper_trades")
    op.drop_table("watchlist_items")
    op.drop_table("analysis_payloads")
    op.drop_table("analyses")
