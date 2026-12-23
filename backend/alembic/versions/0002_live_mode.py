"""live mode: live_txns, price_quotes, tax_settings, tax_carry_forward

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "live_txns",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("fees_paise", sa.BigInteger(), nullable=False),
        sa.Column("stt_paise", sa.BigInteger(), nullable=False),
        sa.Column("rule_id", sa.String(16), nullable=True),
        sa.Column("analysis_id", sa.String(36), nullable=True),
        sa.Column("stop_paise", sa.BigInteger(), nullable=True),
        sa.Column("target_paise", sa.BigInteger(), nullable=True),
        sa.Column("setup", JSONType, nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("side IN ('buy', 'sell')", name=op.f("ck_live_txns_side")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_live_txns_quantity_positive")),
        sa.CheckConstraint("price_paise > 0", name=op.f("ck_live_txns_price_positive")),
        sa.CheckConstraint("fees_paise >= 0", name=op.f("ck_live_txns_fees_non_negative")),
        sa.CheckConstraint("stt_paise >= 0", name=op.f("ck_live_txns_stt_non_negative")),
        sa.CheckConstraint("stop_paise IS NULL OR stop_paise > 0", name=op.f("ck_live_txns_stop_positive")),
        sa.CheckConstraint("target_paise IS NULL OR target_paise > 0", name=op.f("ck_live_txns_target_positive")),
        sa.CheckConstraint(
            "side = 'buy' OR (rule_id IS NULL AND analysis_id IS NULL AND stop_paise IS NULL "
            "AND target_paise IS NULL AND setup IS NULL)",
            name=op.f("ck_live_txns_sell_has_no_plan"),
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["analyses.id"],
            name=op.f("fk_live_txns_analysis_id_analyses"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_live_txns")),
    )
    op.create_index("ix_live_txns_owner_symbol_date", "live_txns", ["owner_id", "symbol", "txn_date"])
    op.create_index("ix_live_txns_owner_date", "live_txns", ["owner_id", "txn_date"])

    op.create_table(
        "price_quotes",
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('yahoo', 'manual')", name=op.f("ck_price_quotes_source")),
        sa.CheckConstraint("price_paise > 0", name=op.f("ck_price_quotes_price_positive")),
        sa.PrimaryKeyConstraint("symbol", name=op.f("pk_price_quotes")),
    )

    op.create_table(
        "tax_settings",
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("holding_months", sa.Integer(), nullable=False),
        sa.Column("stcg_rate_bp", sa.Integer(), nullable=False),
        sa.Column("ltcg_rate_bp", sa.Integer(), nullable=False),
        sa.Column("ltcg_exemption_paise", sa.BigInteger(), nullable=False),
        sa.Column("cess_bp", sa.Integer(), nullable=False),
        sa.Column("surcharge_bp", sa.Integer(), nullable=False),
        sa.Column("confirmed_on", sa.Date(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("owner_id", name=op.f("pk_tax_settings")),
    )

    op.create_table(
        "tax_carry_forward",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("fy", sa.Integer(), nullable=False),
        sa.Column("stcl_paise", sa.BigInteger(), nullable=False),
        sa.Column("ltcl_paise", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("stcl_paise >= 0", name=op.f("ck_tax_carry_forward_stcl_non_negative")),
        sa.CheckConstraint("ltcl_paise >= 0", name=op.f("ck_tax_carry_forward_ltcl_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tax_carry_forward")),
        sa.UniqueConstraint("owner_id", "fy", name="uq_tax_carry_forward_owner_fy"),
    )


def downgrade() -> None:
    op.drop_table("tax_carry_forward")
    op.drop_table("tax_settings")
    op.drop_table("price_quotes")
    op.drop_index("ix_live_txns_owner_date", table_name="live_txns")
    op.drop_index("ix_live_txns_owner_symbol_date", table_name="live_txns")
    op.drop_table("live_txns")
